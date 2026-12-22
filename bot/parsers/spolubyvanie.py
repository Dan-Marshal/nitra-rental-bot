import re
import time
import random
import httpx
import logging
import asyncio
from datetime import datetime, timezone
from bs4 import BeautifulSoup
from bot.config import HEADERS, EXCLUDE_LOCATIONS, EXCLUDE_KEYWORDS, GIRLS_KEYWORDS
from bot.parsers.base import parse_price, detect_housing_type, is_listing_excluded, is_girls_only, strip_accents, is_older_than_days, is_demand_listing

logger = logging.getLogger(__name__)

_SPOLU_COOLDOWN_UNTIL: dict[str, float] = {}
_SPOLU_COOLDOWN_SECS = 1800

async def fetch_spolubyvanie(db_path: str = None, city: str = "nitra") -> list[dict]:
    """Fetches rental listings from spolubyvanie.sk for the given city."""
    city_slug = (city or "nitra").strip().lower()
    now_ts = time.time()
    if _SPOLU_COOLDOWN_UNTIL.get(city_slug, 0) > now_ts:
        remaining = int((_SPOLU_COOLDOWN_UNTIL[city_slug] - now_ts) / 60) + 1
        logger.warning(f"Spolubývanie [{city_slug}] in anti-ban cooldown for ~{remaining}m; skipping.")
        return []

    url_city = "bratislava" if city_slug == "bratislava" else "nitra"
    default_loc = "Bratislava" if city_slug == "bratislava" else "Nitra"
    url = f"https://www.spolubyvanie.sk/byty-prenajom-{url_city}"
    logger.info(f"Fetching Spolubývanie [{city_slug}] listings from: {url}")
    
    listings = []
    seen_fingerprints = set()
    details_fetched = 0
    max_new_details = 8

    async with httpx.AsyncClient(timeout=15.0) as client:
        try:
            response = await client.get(url, headers=HEADERS)
            if response.status_code in (403, 429):
                logger.warning(f"Spolubývanie [{city_slug}] returned HTTP {response.status_code}; entering 30m cooldown.")
                _SPOLU_COOLDOWN_UNTIL[city_slug] = time.time() + _SPOLU_COOLDOWN_SECS
                return []
            response.raise_for_status()
        except Exception as e:
            logger.error(f"Error fetching Spolubývanie: {e}")
            return []

        soup = BeautifulSoup(response.text, 'html.parser')
        table = soup.find('table', class_='rwd-table')
        if not table:
            logger.warning("Spolubývanie table ('rwd-table') not found.")
            return []

        rows = table.find_all('tr')

        for idx, row in enumerate(rows):
            tds = row.find_all('td')
            if len(tds) < 3:
                continue

            try:
                # 1. Link & Image
                popis_td = row.find('td', class_='popis')
                a_tag = popis_td.find('a') if popis_td else None
                if not a_tag or not a_tag.get('href'):
                    continue
                    
                relative_link = a_tag['href']
                if relative_link.startswith("/"):
                    link = f"https://www.spolubyvanie.sk{relative_link}"
                else:
                    link = relative_link
                    
                foto_td = row.find('td', class_='fotka')
                image_url = ""
                if foto_td:
                    img_tag = foto_td.find('img')
                    if img_tag:
                        src = img_tag.get('src', '')
                        if src and 'people_kresl.gif' not in src:
                            if src.startswith("/"):
                                image_url = f"https://www.spolubyvanie.sk{src}"
                            else:
                                image_url = src

                # 2. Description & Full Detail
                desc_div = popis_td.find('div', class_='popis_link') if popis_td else None
                short_description = desc_div.text.strip() if desc_div else ""

                gender_tag = popis_td.find('div', class_='detail_link') if popis_td else None
                gender_text = gender_tag.text.strip() if gender_tag else ""

                description = short_description
                if gender_text:
                    description = f"{description}\nPožiadavka: {gender_text}"

                # Try to fetch full description and requirement tags from detail page
                should_fetch_detail = True
                if db_path:
                    from bot.db import queries
                    if await queries.listing_exists(db_path, link):
                        should_fetch_detail = False

                if should_fetch_detail and details_fetched < max_new_details:
                    # Respect Spolubyvanie robots.txt Crawl-delay: 5 (+ jitter)
                    await asyncio.sleep(random.uniform(5.0, 6.5))
                    details_fetched += 1
                    try:
                        detail_res = await client.get(link, headers=HEADERS, timeout=8.0)
                        if detail_res.status_code == 200:
                            detail_soup = BeautifulSoup(detail_res.text, 'html.parser')
                            full_desc_el = detail_soup.find('div', class_='detail_n_popis')
                            if full_desc_el and full_desc_el.text.strip():
                                full_desc = full_desc_el.text.strip()
                                
                                # Extract additional requirement lines (e.g. "Ponuka pre: 1 osobu | žena | 20-29 rokov")
                                req_lines = []
                                for radek in detail_soup.find_all('div', class_='detail_radek'):
                                    txt = radek.text.strip()
                                    if any(k in txt for k in ["Ponuka pre:", "Popis izby:", "Popis bytu:"]):
                                        req_lines.append(txt)
                                req_suffix = ("\n" + " | ".join(req_lines)) if req_lines else ""
                                description = f"{full_desc}{req_suffix}".strip()
                    except Exception as detail_err:
                        logger.debug(f"Could not fetch detail page for {link}: {detail_err}")

                # 3. Title
                info_td = row.find('td', class_='informace')
                typ_div = info_td.find('div', class_='typ') if info_td else None
                title = typ_div.find('strong').text.strip() if typ_div and typ_div.find('strong') else "Ponuka spolubývania"

                # 4. Price
                cena_div = info_td.find('div', class_='cena') if info_td else None
                price_str = cena_div.text.strip() if cena_div else "0"
                price = parse_price(price_str)

                # Determine price limit (450 EUR for room/roommate, 1000 EUR if renting whole apartment)
                price_limit = 450
                combined_text_low = f"{title.lower()} {description.lower()}"
                if any(k in combined_text_low for k in ['cely byt', 'prenajom bytu', 'celého bytu', 'celý byt']):
                    price_limit = 3000

                if price < 80 or price > price_limit:
                    continue

                # 5. Location
                loc_div = None
                if info_td:
                    for d in info_td.find_all('div'):
                        style = d.get('style', '')
                        if 'color:#966F00' in style.replace(' ', ''):
                            loc_div = d
                            break
                location = loc_div.text.strip() if loc_div else default_loc

                # 6. Date
                misto_td = row.find('td', class_='misto')
                datum_div = misto_td.find('div', class_='datum') if misto_td else None
                date_str = datum_div.find('b').text.strip() if datum_div and datum_div.find('b') else ""

                if is_older_than_days(date_str, 7):
                    continue

                # 7. Gender/Girls only explicit tag check
                gender_tag = popis_td.find('div', class_='detail_link') if popis_td else None
                gender_text = gender_tag.text.strip() if gender_tag else ""
                
                combined_text = f"{title} {description} {location} {gender_text}"
                
                # Exclude demand listings ("hľadám...")
                if is_demand_listing(title, description):
                    continue
                
                # Apply Exclusions (title+location only)
                if is_listing_excluded(title, location, EXCLUDE_LOCATIONS, EXCLUDE_KEYWORDS):
                    continue

                # Exclude parking/garage in title
                norm_title = title.lower()
                if any(k in norm_title for k in ['parkov', 'garaz', 'statie', 'prenajate', 'rezervovane', 'obsadene']):
                    continue

                # Girls only checks
                girls_only, matched_word = is_girls_only(combined_text, GIRLS_KEYWORDS)
                
                # Spolubyvanie listings are always shared housing type
                housing_type = "shared"

                # In-memory deduplication check
                desc_fingerprint = re.sub(r'\W+', '', strip_accents((description or "").lower()))[:80]
                title_fingerprint = re.sub(r'\W+', '', strip_accents((title or "").lower()))
                fingerprint = (price, title_fingerprint, desc_fingerprint)
                if fingerprint in seen_fingerprints:
                    logger.info(f"Skipping in-memory duplicate Spolubývanie listing: {title} ({link})")
                    continue
                seen_fingerprints.add(fingerprint)

                listings.append({
                    'url': link,
                    'source': 'spolubyvanie',
                    'city': city_slug,
                    'title': title,
                    'description': description,
                    'price': price,
                    'location': location,
                    'image_url': image_url,
                    'housing_type': housing_type,
                    'girls_only': girls_only,
                    'first_seen': datetime.now(timezone.utc).isoformat()
                })

            except Exception as e:
                logger.error(f"Error parsing Spolubývanie item {idx}: {e}")
                continue

    return listings
