import re
import time
import random
import httpx
import logging
import asyncio
import urllib.parse
import xml.etree.ElementTree as ET
from datetime import datetime, timezone, timedelta
from email.utils import parsedate_to_datetime
from bs4 import BeautifulSoup
from bot.config import HEADERS, EXCLUDE_LOCATIONS, EXCLUDE_KEYWORDS, GIRLS_KEYWORDS, BAZOS_PROXY, DB_PATH
from bot.parsers.base import detect_housing_type, is_listing_excluded, is_girls_only, is_demand_listing
from bot.db import queries as db_queries
import html

logger = logging.getLogger(__name__)

# Per-city cooldown timestamps (unix seconds) when Bazoš returns 403/429 across all proxies
_BAZOS_COOLDOWN_UNTIL: dict[str, float] = {}
_BAZOS_COOLDOWN_SECS = 1800  # 30 min backoff on ban signal

_BAZOS_CITY_CONFIG = {
    "nitra": {
        "zip": "94901",
        "radius": 5,
        "location_default": "Nitra",
        "queries": ["izba", "garsonka", "1-izbovy", "2-izbovy", "3-izbovy", "4-izbovy"],
        "max_new_details": 15,
    },
    "bratislava": {
        "zip": "81101",
        "radius": 15,
        "location_default": "Bratislava",
        "queries": ["izba", "garsonka", "izbovy"],
        "max_new_details": 12,
    },
}

def get_bazos_proxies() -> list[str]:
    """Parses BAZOS_PROXY environment variable supporting comma/newline separated proxies."""
    raw = (BAZOS_PROXY or "").strip()
    if not raw:
        return []
    return [p.strip() for p in re.split(r"[,;\n\r]+", raw) if p.strip()]

async def fetch_rss_with_failover(url: str, proxies: list[str], start_idx: int) -> tuple[httpx.Response | None, int]:
    """Fetches an RSS URL, automatically rotating through proxies upon 403, 429, or network errors.

    Returns (response, new_active_index).
    """
    candidates = proxies if proxies else [None]
    max_attempts = max(len(candidates) * 2, 2)
    idx = start_idx

    for attempt in range(max_attempts):
        proxy = candidates[idx % len(candidates)]
        is_relay = bool(proxy and ("?url=" in proxy or "&url=" in proxy))
        proxy_name = (proxy.split("//")[-1].split("/")[0] if is_relay else proxy.split("@")[-1]) if proxy else "direct"
        
        client_kwargs = {
            "timeout": 20.0,
            "follow_redirects": True,
            "headers": HEADERS,
        }
        request_url = url
        if is_relay:
            request_url = f"{proxy}{urllib.parse.quote(url, safe='')}"
        elif proxy:
            client_kwargs["proxy"] = proxy

        try:
            async with httpx.AsyncClient(**client_kwargs) as client:
                resp = await client.get(request_url)

                if resp.status_code in (403, 429):
                    logger.warning(
                        f"Bazoš returned HTTP {resp.status_code} with proxy {proxy_name}. "
                        f"Rotating to next backup proxy..."
                    )
                    idx = (idx + 1) % len(candidates)
                    await asyncio.sleep(1.5)
                    continue

                if resp.status_code == 200:
                    return resp, idx

                logger.error(f"Bazoš returned HTTP {resp.status_code} with proxy {proxy_name}.")
                idx = (idx + 1) % len(candidates)
                await asyncio.sleep(1.5)

        except (httpx.ProxyError, httpx.ConnectError, httpx.TimeoutException, httpx.ConnectTimeout) as net_err:
            logger.warning(
                f"Network/proxy failure on {proxy_name}: {net_err}. "
                f"Rotating to next backup proxy..."
            )
            idx = (idx + 1) % len(candidates)
            await asyncio.sleep(1.5)
        except Exception as e:
            logger.error(f"Unexpected error fetching Bazoš via {proxy_name}: {e}")
            idx = (idx + 1) % len(candidates)
            await asyncio.sleep(1.5)

    return None, idx

async def fetch_bazos(db_path: str = DB_PATH, city: str = "nitra") -> list[dict]:
    """Fetches rental listings from official Bazoš RSS feeds with proxy failover and anti-ban guards."""
    city_slug = (city or "nitra").strip().lower()
    cfg = _BAZOS_CITY_CONFIG.get(city_slug, _BAZOS_CITY_CONFIG["nitra"])

    now_ts = time.time()
    if _BAZOS_COOLDOWN_UNTIL.get(city_slug, 0) > now_ts:
        remaining = int((_BAZOS_COOLDOWN_UNTIL[city_slug] - now_ts) / 60) + 1
        logger.warning(f"Bazoš [{city_slug}] in anti-ban cooldown for ~{remaining}m; skipping cycle.")
        return []

    search_queries = cfg["queries"]
    max_new_details = cfg["max_new_details"]
    details_fetched = 0
    listings_dict = {}

    proxies = get_bazos_proxies()
    # Randomize starting relay/proxy per run to balance load across multiple relays
    active_idx = random.randint(0, len(proxies) - 1) if proxies else 0

    for q in search_queries:
        limit = 450 if q == 'izba' else 3000
        url = (
            f"https://www.bazos.sk/rss.php?hledat={q}&rubriky=reality"
            f"&hlokalita={cfg['zip']}&humkreis={cfg['radius']}&cenaod=&cenado={limit}"
        )
        logger.info(f"Fetching Bazoš [{city_slug}] RSS listings for '{q}' from: {url}")

        response, active_idx = await fetch_rss_with_failover(url, proxies, active_idx)
        if not response or response.status_code != 200:
            logger.error(f"Failed to fetch Bazoš [{city_slug}] RSS for query '{q}' across all proxy attempts.")
            _BAZOS_COOLDOWN_UNTIL[city_slug] = time.time() + _BAZOS_COOLDOWN_SECS
            break

        # Respectful jittered delay between RSS queries
        await asyncio.sleep(random.uniform(2.2, 4.0))

        try:
            root = ET.fromstring(response.text)
        except Exception as parse_err:
            logger.error(f"Error parsing Bazoš RSS XML for query '{q}': {parse_err}")
            continue

        for item in root.findall(".//item"):
            try:
                # 1. Link
                link_tag = item.find("link")
                if link_tag is None or not link_tag.text:
                    continue
                link = link_tag.text.strip()
                if link in listings_dict:
                    continue

                if db_path and await db_queries.listing_exists(db_path, link):
                    continue

                # 2. Date check (skip older than 7 days)
                pub_date_tag = item.find("pubDate")
                if pub_date_tag is not None and pub_date_tag.text:
                    try:
                        pub_dt = parsedate_to_datetime(pub_date_tag.text.strip())
                        if datetime.now(timezone.utc) - pub_dt > timedelta(days=7):
                            continue
                    except Exception:
                        pass

                # 3. Title & Price from RSS title (Format: "Title: Price")
                raw_title = item.find("title").text.strip() if item.find("title") is not None and item.find("title").text else ""
                if not raw_title:
                    continue

                price = 0
                title = raw_title
                if ":" in raw_title:
                    parts = raw_title.rsplit(":", 1)
                    possible_price = re.sub(r"[^\d]", "", parts[1])
                    if possible_price:
                        price = int(possible_price)
                        title = parts[0].strip()

                # Filter out placeholders & price limits
                if price <= 10 or price > limit:
                    continue

                # 4. Description and Image from HTML in <description>
                desc_html = item.find("description").text if item.find("description") is not None and item.find("description").text else ""
                soup = BeautifulSoup(desc_html, "html.parser")
                
                img_tag = soup.find("img")
                image_url = img_tag["src"] if img_tag and img_tag.get("src") else ""
                if image_url and ('empty.gif' in image_url or 'obrazek.gif' in image_url):
                    image_url = ""

                if img_tag:
                    img_tag.decompose()
                description = soup.get_text().strip()

                # Fetch full description, full title & photo gallery from detail page for new listings (capped per cycle)
                images: list[str] = []
                if details_fetched < max_new_details:
                    try:
                        await asyncio.sleep(random.uniform(1.1, 2.2))
                        detail_resp, active_idx = await fetch_rss_with_failover(link, proxies, active_idx)
                        details_fetched += 1
                        if detail_resp and detail_resp.status_code == 200:
                            detail_soup = BeautifulSoup(detail_resp.text, "html.parser")
                            desc_div = detail_soup.find("div", class_="popisdetail")
                            if desc_div:
                                full_desc = desc_div.get_text("\n", strip=True)
                                if len(full_desc) > len(description):
                                    description = full_desc
                            title_h1 = detail_soup.find("h1", class_="nadpisdetail")
                            if title_h1 and title_h1.get_text(strip=True):
                                full_title = title_h1.get_text(strip=True)
                                if len(full_title) > len(title):
                                    title = full_title
                            # Extract all full-res static gallery photos for this specific ad ID
                            m_ad = re.search(r"/inzerat/(\d+)/", link)
                            if m_ad:
                                ad_id = m_ad.group(1)
                                raw_imgs = re.findall(
                                    rf"https://www\.bazos\.sk/img/(\d+)/\d+/{ad_id}\.(?:jpg|jpeg|webp)",
                                    detail_resp.text,
                                )
                                seen_nums = set()
                                ordered = []
                                for num_s in raw_imgs:
                                    if num_s not in seen_nums:
                                        seen_nums.add(num_s)
                                        ordered.append(int(num_s))
                                ordered.sort()
                                folder = ad_id[-3:]
                                images = [f"https://www.bazos.sk/img/{n}/{folder}/{ad_id}.jpg" for n in ordered[:12]]
                                if images and not image_url:
                                    image_url = images[0]
                    except Exception as detail_err:
                        logger.debug(f"Could not fetch Bazoš detail page for {link}: {detail_err}")

                description = html.unescape(description).strip()
                title = html.unescape(title).strip()

                # 5. Skip demand listings
                if is_demand_listing(title, description):
                    continue

                location = cfg["location_default"]

                # 6. Exclusions check (title+location only)
                combined_text = f"{title} {description} {location}"
                if is_listing_excluded(title, location, EXCLUDE_LOCATIONS, EXCLUDE_KEYWORDS):
                    continue

                # Exclusion: parking / garage in title
                norm_title = title.lower()
                if any(k in norm_title for k in ['parkov', 'garaz', 'statie', 'prenajate', 'rezervovane', 'obsadene']):
                    continue

                # Girls-only check
                girls_only, matched_word = is_girls_only(combined_text, GIRLS_KEYWORDS)
                housing_type = detect_housing_type(title, description)

                listings_dict[link] = {
                    'url': link,
                    'source': 'bazos',
                    'city': city_slug,
                    'title': title,
                    'description': description,
                    'price': price,
                    'location': location,
                    'image_url': image_url,
                    'images': images,
                    'housing_type': housing_type,
                    'girls_only': girls_only,
                    'first_seen': datetime.now(timezone.utc).isoformat()
                }

            except Exception as e:
                logger.error(f"Error parsing Bazoš RSS item on query '{q}': {e}")
                continue

    return list(listings_dict.values())
