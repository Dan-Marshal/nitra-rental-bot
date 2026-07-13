import re
import httpx
import logging
import asyncio
from datetime import datetime
from bs4 import BeautifulSoup
from bot.config import HEADERS, EXCLUDE_LOCATIONS, EXCLUDE_KEYWORDS, GIRLS_KEYWORDS
from bot.parsers.base import parse_price, detect_housing_type, is_excluded, is_girls_only, strip_accents

logger = logging.getLogger(__name__)

async def fetch_nehnutelnosti() -> list[dict]:
    """Fetches Nitra rental listings from nehnutelnosti.sk asynchronously."""
    # Garsonky, 1-izbove, 2-izbove, 3-izbove in Nitra up to 600 EUR
    urls = [
        "https://www.nehnutelnosti.sk/nitra/garzonky/prenajom/?cena_do=600",
        "https://www.nehnutelnosti.sk/nitra/1-izbove-byty/prenajom/?cena_do=600",
        "https://www.nehnutelnosti.sk/nitra/2-izbove-byty/prenajom/?cena_do=600",
        "https://www.nehnutelnosti.sk/nitra/3-izbove-byty/prenajom/?cena_do=600"
    ]
    listings_dict = {}

    async with httpx.AsyncClient(timeout=15.0) as client:
        for url in urls:
            logger.info(f"Fetching Nehnutelnosti listings from: {url}")
            try:
                response = await client.get(url, headers=HEADERS, follow_redirects=True)
                response.raise_for_status()
                # Respectful delay between queries
                await asyncio.sleep(1.5)
            except Exception as e:
                logger.error(f"Error fetching Nehnutelnosti url '{url}': {e}")
                continue

            soup = BeautifulSoup(response.text, 'html.parser')
            detail_anchors = soup.find_all("a", href=lambda h: h and "/detail/" in h)

            # Group anchors by detail URL to locate card containers
            by_link = {}
            for a in detail_anchors:
                link = a["href"]
                # Convert relative links to absolute
                if link.startswith("/"):
                    link = f"https://www.nehnutelnosti.sk{link}"
                
                if link not in by_link:
                    by_link[link] = []
                by_link[link].append(a)

            for link, anchors in by_link.items():
                if link in listings_dict:
                    continue

                try:
                    # Find common ancestor representing the card container
                    ancestors = []
                    for a in anchors:
                        curr = a
                        path = []
                        while curr:
                            path.append(curr)
                            curr = curr.parent
                        ancestors.append(path)
                        
                    common = None
                    for node in ancestors[0]:
                        in_all = True
                        for path in ancestors[1:]:
                            if node not in path:
                                in_all = False
                                break
                        if in_all:
                            common = node
                            break
                            
                    if not common:
                        continue
                        
                    # 1. Title
                    h2s = common.find_all("h2")
                    titles = [h.text.strip() for h in h2s if h.text.strip()]
                    title = max(titles, key=len) if titles else "Prenájom v Nitre"
                    
                    # 2. Price
                    text_content = common.text
                    price_matches = re.findall(r'(\d[\d\s]*)\s*€', text_content)
                    prices = []
                    for p in price_matches:
                        val = int(p.replace(" ", "").replace("\xa0", ""))
                        if val > 10:
                            prices.append(val)
                    price = prices[0] if prices else 0
                    
                    # Price filters
                    if price <= 10 or price > 600:
                        continue
                    
                    # 3. Location
                    locations = []
                    for p in common.find_all(["p", "span", "div"]):
                        txt = p.text.strip()
                        if "Nitra" in txt and len(txt) < 80 and txt not in titles and "€" not in txt:
                            locations.append(txt)
                    location = locations[0] if locations else "Nitra"
                    
                    # 4. Image
                    imgs = common.find_all("img")
                    img_srcs = [
                        img.get("src") or img.get("data-src") or img.get("data-original")
                        for img in imgs 
                        if (img.get("src") or img.get("data-src") or img.get("data-original"))
                    ]
                    # Filter for real estate portal images
                    filtered_imgs = [src for src in img_srcs if "unitedclassifieds.sk" in src or "nehnutelnosti.sk" in src]
                    image = filtered_imgs[0] if filtered_imgs else ""
                    
                    # 5. Description
                    description = ""
                    candidate_elements = common.find_all(["p", "span", "div"])
                    best_len = 0
                    for el in candidate_elements:
                        txt = el.text.strip()
                        if title not in txt and f"{price}" not in txt and len(txt) > best_len:
                            if len(txt) < 1500:
                                description = txt
                                best_len = len(txt)
                                
                    if not description:
                        for el in common.find_all("p"):
                            txt = el.text.strip()
                            if len(txt) > 30 and title not in txt:
                                description = txt
                                break
                                
                    description = " ".join(description.split())
                    if len(description) > 300:
                        description = description[:300] + "..."
                        
                    # Apply Exclusions
                    combined_text = f"{title} {description} {location}"
                    if is_excluded(combined_text, EXCLUDE_LOCATIONS, EXCLUDE_KEYWORDS):
                        continue
                    
                    # Exclude parking / rented / reserved from Title
                    norm_title = title.lower()
                    if any(k in norm_title for k in ['parkov', 'garaz', 'statie', 'prenajate', 'rezervovane', 'obsadene']):
                        continue

                    # Girls only checks
                    girls_only, matched_word = is_girls_only(combined_text, GIRLS_KEYWORDS)
                    
                    housing_type = detect_housing_type(title, description)
                    
                    listings_dict[link] = {
                        'url': link,
                        'source': 'nehnutelnosti',
                        'title': title,
                        'description': description,
                        'price': price,
                        'location': location,
                        'image_url': image,
                        'housing_type': housing_type,
                        'girls_only': girls_only,
                        'first_seen': datetime.utcnow().isoformat()
                    }
                except Exception as parse_err:
                    logger.error(f"Error parsing Nehnutelnosti item: {parse_err}")
                    continue

    listings = list(listings_dict.values())
    logger.info(f"Nehnutelnosti: parsed and de-duplicated. Retained {len(listings)} ads.")
    return listings
