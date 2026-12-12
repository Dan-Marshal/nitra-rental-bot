import re
import unicodedata
from datetime import datetime, timedelta, timezone

def is_older_than_days(date_str: str, max_days: int = 7) -> bool:
    """Checks if a Slovak date string represents a listing older than max_days."""
    if not date_str:
        return False
    
    date_str_clean = date_str.lower().strip()
    
    # Handle Slovak shortcuts
    if "dnes" in date_str_clean:
        return False
    if "vcera" in strip_accents(date_str_clean):
        return False
        
    try:
        # Standardize format DD.MM.YYYY
        clean_str = date_str_clean.replace(" ", "")
        parts = [p for p in clean_str.split('.') if p]
        if len(parts) == 3:
            day = int(parts[0])
            month = int(parts[1])
            year = int(parts[2])
            listing_date = datetime(year, month, day)
            
            age = datetime.now(timezone.utc) - listing_date.replace(tzinfo=timezone.utc)
            if age.days > max_days:
                return True
    except Exception:
        pass
        
    return False

def strip_accents(text: str) -> str:
    """Removes Slovak accents/diacritics from text for robust matching."""
    if not text:
        return ""
    return "".join(
        c for c in unicodedata.normalize('NFD', text) 
        if unicodedata.category(c) != 'Mn'
    )

def parse_price(price_str: str) -> int:
    """Extracts numeric price from price string."""
    if not price_str:
        return 0
    clean_str = re.sub(r'[^\d]', '', price_str)
    return int(clean_str) if clean_str else 0

def detect_housing_type(title: str, description: str) -> str:
    """Detects housing type based on title and description.
    
    Returns 'room' | 'studio' | 'apartment' | 'shared' | 'unknown'.
    """
    text = strip_accents(f"{title} {description}").lower()
    
    # Check for roommate/shared first
    if any(k in text for k in ["spolubyvanie", "spolubyvajuci", "hladam spolubyv", "hladam izbu"]):
        return "shared"
        
    # Check for room
    if any(k in text for k in ["samostatna izba", "nepriechodna izba", "prenajom izby", "volna izba"]):
        return "room"
        
    # Check for studio / 1-room flat
    if any(k in text for k in ["garsonka", "garzonka", "1-garsonka", "garsónk", "1-izbovy", "1 izbovy", "1,5-izbovy", "1.5-izbovy", "jednoizbov"]):
        return "studio"
        
    # Check for 2+ room apartment
    if any(k in text for k in ["2-izbovy", "3-izbovy", "4-izbovy", "2 izbovy", "3 izbovy", "4 izbovy", "dvojizbov", "trojizbov", "byt", "apartman"]):
        return "apartment"
        
    # Specific fallback rules
    if "izba" in text:
        return "room"
        
    return "unknown"

def is_excluded(text: str, exclude_locations: list[str], exclude_keywords: list[str]) -> bool:
    """Checks if the normalized text contains excluded locations or keywords."""
    norm_text = strip_accents(text).lower()
    
    # Check locations
    for loc in exclude_locations:
        if loc in norm_text:
            return True
            
    # Check keywords
    for kw in exclude_keywords:
        if kw in norm_text:
            return True
            
    return False


_RESIDENTIAL_TITLE_TOKENS = (
    "byt", "izb", "garson", "garzon", "mezonet", "apartm", "spolubyv", "lozko", "miesto"
)


def is_listing_excluded(
    title: str,
    location: str,
    exclude_locations: list[str],
    exclude_keywords: list[str],
) -> bool:
    """Checks excluded locations on title+location and commercial keywords on title only.

    Avoids false positives where residential descriptions mention nearby amenities
    ("reštaurácie", "kaviarne", "obchodné centrum") or "realitná kancelária".
    """
    norm_title = strip_accents(title or "").lower()
    norm_header = strip_accents(f"{title or ''} {location or ''}").lower()

    for loc in exclude_locations:
        if strip_accents(loc).lower() in norm_header:
            return True

    # If the title explicitly names residential housing, do not reject on words like "budov"
    # (e.g. "2-izbový byt v historickej budove"). Genuine commercial listings are still caught by AI.
    if not any(tok in norm_title for tok in _RESIDENTIAL_TITLE_TOKENS):
        for kw in exclude_keywords:
            if strip_accents(kw).lower() in norm_title:
                return True

    return False

def is_girls_only(text: str, girls_keywords: list[str]) -> tuple[bool, str]:
    """Checks if the listing specifies 'girls only'."""
    norm_text = strip_accents(text).lower()
    
    # Explicit combinations
    for keyword in ["pre zenu", "pre dievca", "len zeny", "len dievcata", "pre studentku", "pre studentky"]:
        norm_kw = strip_accents(keyword)
        if norm_kw in norm_text:
            return True, keyword
            
    for kw in girls_keywords:
        if kw in norm_text:
            return True, kw
            
    return False, ""

def is_demand_listing(title: str, description: str) -> bool:
    """Classifies if the listing is a 'demand' (user looking for a room) rather than an 'offer'.
    
    Returns True if it is a demand and should be filtered out.
    """
    text = strip_accents(f"{title} {description}").lower()
    
    # Positive signals for OFFER (someone is renting out)
    offer_signals = [
        "ponukam", "prenajmem", "dam do prenajmu", "volna izba", 
        "volny byt", "volne izby", "volna od", "volny od", "volne od",
        "k dispozicii", "ponukame"
    ]
    
    # If there is a strong offer signal, it's an offer!
    if any(sig in text for sig in offer_signals):
        return False
        
    # Demand signals (someone looking to rent)
    demand_signals = [
        "hladam izbu", "hladam ubytovanie", "hladam podnajom", 
        "hladam byt", "hladam spolubyvanie", "hladam samostatnu",
        "hladame izbu", "hladame byt", "hladame podnajom",
        "surne hladam", "hlada nepriechodnu", "hladam jedno",
        "hladam 1-izbovy", "hladam 2-izbovy", "sme 2 studentky a hladame",
        "studenti hladaju", "studentka hlada"
    ]
    
    # Specific patterns for looking
    if any(sig in text for sig in demand_signals):
        return True
        
    # Special check: if title starts with "hladam" or description is mostly "hladam..."
    if text.startswith("hladam") or text.startswith("hladame"):
        return True
        
    return False

def is_spam_listing(title: str, description: str) -> bool:
    """Detects if a listing is spam, a troll/test ad, Telegram channel promo, or illegal content."""
    title_str = (title or "").lower()
    desc_str = (description or "").lower()
    combined_raw = f"{title_str} {desc_str}"
    combined_norm = strip_accents(combined_raw)
    
    # 1. Test / Troll keywords
    test_keywords = [
        "test", "skuska", "pokus", "testing", "asdf", "qwerty", 
        "lorem ipsum", "iba skuska", "len test"
    ]
    words = re.findall(r'\b\w+\b', combined_norm)
    for kw in test_keywords:
        if kw in words or f" {kw} " in f" {combined_norm} ":
            # If the entire description is just "test" or test + emojis
            if len(words) <= 8:
                return True
                
    # 2. Telegram promotion / external links spam
    promo_signals = [
        "t.me/", "telegram.me", "telegram.dog", "teleg.run", 
        "t.me/+", "joinchat", "bit.ly/", "tinyurl.com", "t.me/joinchat"
    ]
    if any(sig in combined_raw for sig in promo_signals):
        return True
        
    # Check for unsolicited @channel / @bot promotions
    if re.search(r'@\w{4,}(channel|bot|group|chat|vip|trade|money|sub)\b', combined_raw):
        return True

    # 3. Scam, Crypto, Illegal, Drugs, Escort keywords
    illegal_keywords = [
        "krypto", "crypto", "bitcoin", "usdt", "rychly zarobok", 
        "pasivny prijem", "piko", "pervitin", "marihuan", "travka", 
        "escort", "erotik", "intimy", "erotika", "privat sex"
    ]
    for ik in illegal_keywords:
        if ik in combined_norm:
            return True

    # 4. Empty / non-informative garbage (only emojis/symbols, almost no real letters)
    alpha_chars = [c for c in combined_raw if c.isalpha()]
    if len(alpha_chars) < 12 and len(combined_raw) > 5:
        # e.g. "test 🙂👍🫶😊❤️✨ 🐕‍🍹🍺🥗🍝👉🏡🚗🤖" has only 4 letters ("test")
        return True

    return False
