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
        
    # Check for studio
    if any(k in text for k in ["garsonka", "1-garsonka", "garsónk"]):
        return "studio"
        
    # Check for apartment
    if any(k in text for k in ["1-izbovy", "2-izbovy", "3-izbovy", "1 izbovy", "2 izbovy", "3 izbovy", "byt", "apartman"]):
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
