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

async def fetch_bazos() -> list[dict]:
    """Fetches Nitra rental listings from official Bazoš RSS feeds (bypasses cloud IP 403 blocks)."""
    queries = ['izba', 'garsonka', '1-izbovy', '2-izbovy', '3-izbovy']
    listings_dict = {}

    client_kwargs = {
        "timeout": 20.0,
        "follow_redirects": True,
        "headers": HEADERS,
    }
    if BAZOS_PROXY and BAZOS_PROXY.strip():
        client_kwargs["proxy"] = BAZOS_PROXY.strip()

    async with httpx.AsyncClient(**client_kwargs) as client:
        for q in queries:
            limit = 450 if q == 'izba' else 1000
            # Target official Bazoš RSS with Nitra zip 94901 and radius 5 km
            url = f"https://www.bazos.sk/rss.php?hledat={q}&rubriky=reality&hlokalita=94901&humkreis=5&cenaod=&cenado={limit}"
            logger.info(f"Fetching Bazoš RSS listings for '{q}' from: {url}")
            
            response = None
            for attempt in range(2):
                try:
                    response = await client.get(url)
                    if response.status_code == 429:
                        logger.warning(f"Bazoš RSS query '{q}' returned 429, waiting 3s before retry...")
                        await asyncio.sleep(3.0)
                        continue
                    if response.status_code != 200:
                        logger.error(f"Bazoš RSS query '{q}' returned status {response.status_code}")
                        break
                    break
                except Exception as e:
                    logger.error(f"Error fetching Bazoš RSS query '{q}': {e}")
                    break

            if not response or response.status_code != 200:
                continue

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
