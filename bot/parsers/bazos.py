import re
import httpx
import logging
import asyncio
from datetime import datetime, timezone
from bs4 import BeautifulSoup
from bot.config import HEADERS, EXCLUDE_LOCATIONS, EXCLUDE_KEYWORDS, GIRLS_KEYWORDS
from bot.parsers.base import parse_price, detect_housing_type, is_excluded, is_girls_only, is_older_than_days, is_demand_listing

logger = logging.getLogger(__name__)

async def fetch_bazos() -> list[dict]:
    """Fetches Nitra rental listings from reality.bazos.sk."""
    queries = ['izba', 'garsonka', '1-izbovy', '2-izbovy', '3-izbovy']
    listings_dict = {}

    async with httpx.AsyncClient(timeout=20.0, follow_redirects=True, headers=HEADERS) as client:
        # Warm up session with the main site to establish session cookies
        try:
            r_warm = await client.get("https://reality.bazos.sk/")
            logger.info(f"Bazoš session warm-up status: {r_warm.status_code}")
            await asyncio.sleep(1.0)
        except Exception as warm_err:
            logger.warning(f"Bazoš warm-up failed: {warm_err}")

        for q in queries:
            limit = 450 if q == 'izba' else 1000
            # Target reality.bazos.sk directly with Nitra zip 94901 and radius 5 km
            url = f"https://reality.bazos.sk/?hledat={q}&hlokalita=94901&humkreis=5&cenaod=&cenado={limit}"
            logger.info(f"Fetching Bazoš listings for '{q}' from: {url}")
            
            try:
                response = await client.get(url)
                if response.status_code != 200:
                    logger.error(f"Bazoš query '{q}' returned status {response.status_code}")
                    continue
                # Respectful delay between requests
                await asyncio.sleep(1.5)
            except Exception as e:
                logger.error(f"Error fetching Bazoš query '{q}': {e}")
                continue

            soup = BeautifulSoup(response.text, 'html.parser')
            raw_items = soup.find_all('div', class_='inzeraty')

            for idx, item in enumerate(raw_items):
                try:
                    # 1. Link & Title
                    title_tag = item.find('h2', class_='nadpis')
                    if not title_tag or not title_tag.find('a'):
                        continue
                    
                    link = title_tag.find('a')['href']
                    # Ensure we are matching absolute links on reality.bazos.sk
                    if not link.startswith('https://reality.bazos.sk'):
                        # If relative link, convert to absolute
                        if link.startswith('/'):
                            link = f"https://reality.bazos.sk{link}"
                        else:
                            continue

                    if link in listings_dict:
                        continue

                    title = title_tag.find('a').text.strip()

                    # 2. Description
                    desc_tag = item.find('div', class_='popis')
                    description = desc_tag.text.strip() if desc_tag else ""

                    # 3. Price
                    price_tag = item.find('div', class_='inzeratycena')
                    price_str = price_tag.text.strip() if price_tag else "0"
                    price = parse_price(price_str)

                    # Filter out placeholders & price limits
                    if price <= 10 or price > limit:
                        continue

                    # 4. Location
                    loc_tag = item.find('div', class_='inzeratylok')
                    location = loc_tag.text.strip().replace('\n', ' ') if loc_tag else "Nitra"

                    # 5. Image URL
                    img_tag = item.find('img', class_='obrazek')
                    image_url = img_tag['src'] if img_tag and img_tag.get('src') else ""
                    if image_url and ('empty.gif' in image_url or 'obrazek.gif' in image_url):
                        image_url = ""

                    # 6. Date
                    date_tag = item.find('span', class_='velikost10')
                    date_str = ""
                    if date_tag:
                        match = re.search(r'\[(.*?)\]', date_tag.text)
                        if match:
                            date_str = match.group(1)

                    if is_older_than_days(date_str, 7):
                        continue

                    if is_demand_listing(title, description):
                        continue

                    # Exclusions check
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
                    logger.error(f"Error parsing Bazoš item {idx} on query '{q}': {e}")
                    continue

    return list(listings_dict.values())
