import re
import httpx
import logging
import asyncio
import xml.etree.ElementTree as ET
from datetime import datetime, timezone, timedelta
from email.utils import parsedate_to_datetime
from bs4 import BeautifulSoup
from bot.config import HEADERS, EXCLUDE_LOCATIONS, EXCLUDE_KEYWORDS, GIRLS_KEYWORDS, BAZOS_PROXY
from bot.parsers.base import detect_housing_type, is_excluded, is_girls_only, is_demand_listing

logger = logging.getLogger(__name__)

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
        proxy_name = proxy.split("@")[-1] if proxy else "direct"
        
        client_kwargs = {
            "timeout": 20.0,
            "follow_redirects": True,
            "headers": HEADERS,
        }
        if proxy:
            client_kwargs["proxy"] = proxy

        try:
            async with httpx.AsyncClient(**client_kwargs) as client:
                resp = await client.get(url)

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

async def fetch_bazos() -> list[dict]:
    """Fetches Nitra rental listings from official Bazoš RSS feeds with proxy failover."""
    queries = ['izba', 'garsonka', '1-izbovy', '2-izbovy', '3-izbovy', '4-izbovy']
    listings_dict = {}

    proxies = get_bazos_proxies()
    active_idx = 0

    for q in queries:
        limit = 450 if q == 'izba' else 3000
        # Target official Bazoš RSS with Nitra zip 94901 and radius 5 km
        url = f"https://www.bazos.sk/rss.php?hledat={q}&rubriky=reality&hlokalita=94901&humkreis=5&cenaod=&cenado={limit}"
        logger.info(f"Fetching Bazoš RSS listings for '{q}' from: {url}")

        response, active_idx = await fetch_rss_with_failover(url, proxies, active_idx)
        if not response or response.status_code != 200:
            logger.error(f"Failed to fetch Bazoš RSS for query '{q}' across all proxy attempts.")
            continue

        # Respectful delay between queries
        await asyncio.sleep(2.0)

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

                # 5. Skip demand listings
                if is_demand_listing(title, description):
                    continue

                location = "Nitra"

                # 6. Exclusions check
                combined_text = f"{title} {description} {location}"
                if is_excluded(combined_text, EXCLUDE_LOCATIONS, EXCLUDE_KEYWORDS):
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
                    'title': title,
                    'description': description,
                    'price': price,
                    'location': location,
                    'image_url': image_url,
                    'housing_type': housing_type,
                    'girls_only': girls_only,
                    'first_seen': datetime.now(timezone.utc).isoformat()
                }

            except Exception as e:
                logger.error(f"Error parsing Bazoš RSS item on query '{q}': {e}")
                continue

    return list(listings_dict.values())
