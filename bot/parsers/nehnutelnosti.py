import re
import time
import random
import html
import json
import httpx
import logging
import asyncio
from datetime import datetime, timezone
from bs4 import BeautifulSoup
from bot.config import HEADERS, EXCLUDE_LOCATIONS, EXCLUDE_KEYWORDS, GIRLS_KEYWORDS, DB_PATH
from bot.parsers.base import parse_price, detect_housing_type, is_listing_excluded, is_girls_only, strip_accents
from bot.db import queries

logger = logging.getLogger(__name__)

_NEHN_COOLDOWN_UNTIL: dict[str, float] = {}
_NEHN_COOLDOWN_SECS = 1800  # 30 min backoff on 403/429

_BA_BOROUGH_MARKERS = (
    "bratislava", "stare mesto", "ruzinov", "nove mesto", "petrzalka", "karlova ves",
    "dubravka", "raca", "vrakuna", "podunajske biskupice", "lamac", "devinska nova ves",
    "vajnory", "zahorska bystrica", "devin", "jarovce", "rusovce", "cunovo",
)

async def fetch_nehnutelnosti(db_path: str = DB_PATH, city: str = "nitra") -> list[dict]:
    """Fetches rental listings from nehnutelnosti.sk asynchronously with anti-ban guards."""
    city_slug = (city or "nitra").strip().lower()
    now_ts = time.time()
    if _NEHN_COOLDOWN_UNTIL.get(city_slug, 0) > now_ts:
        remaining = int((_NEHN_COOLDOWN_UNTIL[city_slug] - now_ts) / 60) + 1
        logger.warning(f"Nehnutelnosti [{city_slug}] in anti-ban cooldown for ~{remaining}m; skipping.")
        return []

    url_city = "bratislava" if city_slug == "bratislava" else "nitra"
    default_title = "Prenájom v Bratislave" if city_slug == "bratislava" else "Prenájom v Nitre"
    max_new_details = 15 if city_slug == "bratislava" else 20
    details_fetched = 0

    # Direct search URLs to bypass 301 redirects and preserve filters
    urls = [
        f"https://www.nehnutelnosti.sk/vysledky/garzonky/{url_city}/prenajom?cena_do=3000",
        f"https://www.nehnutelnosti.sk/vysledky/1-izbove-byty/{url_city}/prenajom?cena_do=3000",
        f"https://www.nehnutelnosti.sk/vysledky/2-izbove-byty/{url_city}/prenajom?cena_do=3000",
        f"https://www.nehnutelnosti.sk/vysledky/3-izbove-byty/{url_city}/prenajom?cena_do=3000",
        f"https://www.nehnutelnosti.sk/vysledky/4-izbove-byty/{url_city}/prenajom?cena_do=3000",
    ]
    listings_dict = {}

    async with httpx.AsyncClient(timeout=15.0) as client:
        for url in urls:
            logger.info(f"Fetching Nehnutelnosti [{city_slug}] listings from: {url}")
            try:
                response = await client.get(url, headers=HEADERS, follow_redirects=True)
                if response.status_code in (403, 429):
                    logger.warning(f"Nehnutelnosti [{city_slug}] returned HTTP {response.status_code}; entering 30m cooldown.")
                    _NEHN_COOLDOWN_UNTIL[city_slug] = time.time() + _NEHN_COOLDOWN_SECS
                    break
                response.raise_for_status()
                # Respectful jittered delay between category queries
                await asyncio.sleep(random.uniform(1.8, 3.2))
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
                    # Check database: if already exists, skip to save requests and avoid duplicates
                    if await queries.listing_exists(db_path, link):
                        continue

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
                    title = max(titles, key=len) if titles else default_title
                    
                    # 2. Price (extract from card with separator to avoid digit concatenation)
                    text_content = common.get_text(separator=" ")
                    price_matches = re.findall(
                        r'(?<!\d)(\d{1,2}[. \t\xa0]\d{3}|\d{2,4})\s*(?:€|eur\b)(?!\s*/\s*m[²2])',
                        text_content,
                        re.IGNORECASE,
                    )
                    prices = []
                    for p in price_matches:
                        try:
                            clean_digits = re.sub(r'[^\d]', '', p)
                            if clean_digits:
                                val = int(clean_digits)
                                if 10 < val <= 3500 and val not in prices:
                                    prices.append(val)
                        except (ValueError, TypeError):
                            continue
                    price = prices[0] if prices else 0
                    
                    # Price filters
                    if price <= 10 or price > 3000:
                        continue
                    
                    # 3. Location
                    locations = []
                    for p in common.find_all(["p", "span", "div"]):
                        txt = p.text.strip()
                        txt_norm = strip_accents(txt.lower())
                        city_match = (
                            any(bm in txt_norm for bm in _BA_BOROUGH_MARKERS)
                            if city_slug == "bratislava"
                            else ("nitra" in txt_norm)
                        )
                        if city_match and len(txt) < 80 and txt not in titles and "€" not in txt:
                            locations.append(txt)
                    
                    if not locations:
                        logger.info(f"Skipping non-{city_slug}/sponsored Nehnutelnosti listing: {title} ({link})")
                        continue
                        
                    location = locations[0]
                    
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
                    
                    # 5. Fetch full description, photo gallery, and verify canonical price from detailed page
                    description = ""
                    detailed_desc = ""
                    images: list[str] = []
                    for detail_attempt in range(2):
                        if details_fetched >= max_new_details:
                            break
                        try:
                            await asyncio.sleep(random.uniform(0.8, 1.6))
                            detail_response = await client.get(link, headers=HEADERS, follow_redirects=True)
                            details_fetched += 1
                            if detail_response.status_code in (403, 429):
                                logger.warning(f"Nehnutelnosti detail returned HTTP {detail_response.status_code}; entering 30m cooldown.")
                                _NEHN_COOLDOWN_UNTIL[city_slug] = time.time() + _NEHN_COOLDOWN_SECS
                                break
                            if detail_response.status_code == 200:
                                # Extract static gallery photos (exclude "Podobné v blízkosti" recommended ads)
                                main_html = detail_response.text.split("Podobné v blízkosti")[0].replace("\\u0026", "&")
                                raw_gallery = re.findall(
                                    r'https://img\.unitedclassifieds\.sk/foto/[^"\\\'\s<>]+?e=0',
                                    main_html,
                                )
                                by_pid: dict[str, str] = {}
                                for u in raw_gallery:
                                    cu = html.unescape(u)
                                    m_pid = re.search(r'/foto/([^/]+)/([^?]+)', cu)
                                    if m_pid and m_pid.group(2) not in by_pid:
                                        by_pid[m_pid.group(2)] = cu
                                if by_pid:
                                    images = list(by_pid.values())[:12]
                                    if not image:
                                        image = images[0]
                                # A. Check if detailed page has canonical price (from Next.js state or meta tag)
                                m_det_p = (
                                    re.search(r'\\"price\\":\s*\\"(\d{1,2}[. \t\xa0]\d{3}|\d{2,4})\s*€', detail_response.text)
                                    or re.search(r'"price":\s*"(\d{1,2}[. \t\xa0]\d{3}|\d{2,4})\s*€', detail_response.text)
                                    or re.search(r'<meta\s+name="description"\s+content="[^"]*?(\d{1,2}[. \t\xa0]\d{3}|\d{2,4})\s*€/mes', detail_response.text)
                                )
                                if m_det_p:
                                    try:
                                        p_val = int(re.sub(r'[^\d]', '', m_det_p.group(1)))
                                        if 10 < p_val <= 3500:
                                            price = p_val
                                    except (ValueError, TypeError):
                                        pass

                                # B. First try parsing actual DOM element for description
                                detail_soup = BeautifulSoup(detail_response.text, 'html.parser')
                                desc_tag = detail_soup.find(id='detail-description') or detail_soup.find(id='description')
                                if desc_tag and len(desc_tag.text.strip()) > 30:
                                    detailed_desc = desc_tag.text.strip()
                                    break
                                else:
                                    # 2. Fallback: Search for description in Next.js streaming serialization
                                    matches = re.findall(r'\\"description\\": \\"(.*?)\\"', detail_response.text)
                                    if not matches:
                                        matches = re.findall(r'"description":\s*"(.*?)"', detail_response.text)
                                    if not matches:
                                        matches = re.findall(r'\\\"description\\\":\s*\\\"(.*?)\\\"', detail_response.text)
                                        
                                    if matches:
                                        clean_matches = [
                                            m for m in matches 
                                            if "nehnuteľnosti.sk je inovatívny" not in m.lower() 
                                            and "konečný pôsobí ako ceo" not in m.lower()
                                            and "reality a nehnuteľnosti v realitnej" not in m.lower()
                                        ]
                                        if clean_matches:
                                            best_match = max(clean_matches, key=len)
                                            try:
                                                escaped_match = best_match.replace('"', '\\"')
                                                detailed_desc = json.loads(f'"{escaped_match}"')
                                            except Exception:
                                                detailed_desc = best_match.replace('\\n', '\n').replace('\\"', '"').replace('\\\\', '\\')
                                            break
                            break
                        except Exception as detail_err:
                            if detail_attempt == 0:
                                await asyncio.sleep(1.0)
                                continue
                            logger.warning(f"Could not parse detailed description for {link}: {detail_err}")
                        
                    if detailed_desc:
                        description = detailed_desc
                    else:
                        # Fallback: extract short snippet from listing card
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
                    # Limit to 3000 chars to avoid database overflow but retain full text for AI
                    if len(description) > 3000:
                        description = description[:3000] + "..."
                        
                    # Apply Exclusions (title+location only, avoids false positives on nearby amenities in descriptions)
                    combined_text = f"{title} {description} {location}"
                    if is_listing_excluded(title, location, EXCLUDE_LOCATIONS, EXCLUDE_KEYWORDS):
                        continue
                    
                    # Exclude parking / rented / reserved from Title
                    norm_title = title.lower()
                    
                    # Exclude rented/reserved properties
                    if any(k in norm_title for k in ['prenajate', 'rezervovane', 'obsadene']):
                        continue
                        
                    # Exclude standalone parking slots or garages, but keep residential properties that mention them
                    is_parking_or_garage = any(k in norm_title for k in ['parkov', 'garaz', 'statie'])
                    is_residential = any(r in norm_title for r in ['byt', 'izb', 'garzon', 'apart', 'spolubyv'])
                    if is_parking_or_garage and not is_residential:
                        logger.debug(f"Skipping standalone parking/garage listing: {title}")
                        continue

                    # Girls only checks
                    girls_only, matched_word = is_girls_only(combined_text, GIRLS_KEYWORDS)
                    
                    housing_type = detect_housing_type(title, description)
                    
                    listings_dict[link] = {
                        'url': link,
                        'source': 'nehnutelnosti',
                        'city': city_slug,
                        'title': title,
                        'description': description,
                        'price': price,
                        'location': location,
                        'image_url': image,
                        'images': images,
                        'housing_type': housing_type,
                        'girls_only': girls_only,
                        'first_seen': datetime.now(timezone.utc).isoformat()
                    }
                except Exception as parse_err:
                    logger.error(f"Error parsing Nehnutelnosti item: {parse_err}")
                    continue

    listings = list(listings_dict.values())
    logger.info(f"Nehnutelnosti: parsed and de-duplicated. Retained {len(listings)} ads.")
    return listings
