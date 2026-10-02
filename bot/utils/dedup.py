"""
Deduplication utilities for real estate listings.
Provides text sanitization and token-set fuzzy matching to detect reposts and cross-platform duplicates.
"""

import re
import rapidfuzz

# Agency boilerplate patterns on Bazos and Nehnutelnosti
AGENCY_BOILERPLATE_PATTERNS = [
    r"zabezpe[cč]ujeme\s+kompletn[yý]\s+pr[aá]vny\s+servis.*",
    r"v\s+cene\s+je\s+zahrnut[yý]\s+kompletn[yý]\s+pr[aá]vny\s+servis.*",
    r"energetick[yý]\s+certifik[aá]t.*",
    r"makl[eé]r:.*",
    r"kontakt\s*:\s*\+?\d+.*",
    r"obhliadky\s+s[uú]\s+mo[zž]n[eé].*",
    r"bli[zž][sš][ií]e\s+inform[aá]cie.*"
]

NITRA_DISTRICTS = [
    "chrenova", "chrenová", "klokocina", "klokočina", "zobor", "cerman", "čermáň",
    "diely", "stare mesto", "staré mesto", "parovce", "párovce", "drazovce", "dražovce",
    "krskany", "krškany", "kynek"
]

NITRA_STREETS = [
    "ľudovíta okánika", "l. okánika", "okánika", "trieda andreja hlinku", "trieda a. hlinku",
    "tr. a. hlinku", "nábrežie mládeže", "nabrezie mladeze", "škultétyho", "skultetyho",
    "farská", "farska", "štúrova", "sturova", "štefánikova", "stefanikova", "mostná", "mostna",
    "palánok", "palanok", "ďurková", "durkova", "sládkovičova", "sladkovicova", "8. mája", "8 maja",
    "potravinárska", "potravinarska", "hornostavská", "hornostavska", "lomnická", "lomnicka",
    "piaristická", "piaristicka", "cintorínska", "cintorinska", "čajkovského", "cajkovskeho",
    "dolnočermánska", "dolnocermanska", "kmeťova", "kmetova", "hodžova", "hodzova",
    "kupecká", "kupecka", "dúhové bývanie", "duhove byvanie", "orbis", "tabáň", "taban",
    "zelené dvory", "zelene dvory", "brezový háj", "brezovy haj", "viničky", "vinicky",
    "tokajská", "tokajska", "petzwalova", "murániho", "golianova"
]


def extract_location_entities(text: str) -> tuple[set[str], set[str]]:
    """Extracts known districts and normalized street keys from text."""
    t = (text or "").lower()
    districts = {d for d in NITRA_DISTRICTS if d in t}
    streets = set()
    for s in NITRA_STREETS:
        if s in t:
            if "okánik" in s:
                streets.add("okánika")
            elif "hlinku" in s:
                streets.add("andreja hlinku")
            elif "nabrezie" in s or "nábrežie" in s:
                streets.add("nábrežie mládeže")
            elif "8" in s and "máj" in s:
                streets.add("8. mája")
            else:
                streets.add(s)
    return districts, streets


def get_listing_streets_and_districts(title: str, description: str, location: str) -> tuple[set[str], set[str]]:
    """
    Extracts canonical districts and streets with priority:
    1. Location column (primary explicit street)
    2. Title (secondary explicit street)
    3. Full text fallback
    """
    loc_districts, loc_streets = extract_location_entities(location or "")
    if loc_streets:
        all_districts, _ = extract_location_entities(f"{title or ''} {location or ''}")
        return all_districts, loc_streets

    title_districts, title_streets = extract_location_entities(title or "")
    if title_streets:
        return title_districts or loc_districts, title_streets

    return extract_location_entities(f"{title or ''} {description or ''} {location or ''}")


def clean_listing_text(source: str, title: str, description: str) -> str:
    """
    Cleans up redundant whitespace and strips known trailing contact/legal footers.
    Retains all core description and amenities for both flat and room portals.
    """
    t = f"{title or ''} {description or ''}"

    src = (source or "").lower()
    if src != "spolubyvanie":
        # Agency footer cutoff on bazos & nehnutelnosti
        for pat in AGENCY_BOILERPLATE_PATTERNS:
            t = re.split(pat, t, flags=re.IGNORECASE)[0]

    # Normalize whitespaces
    return " ".join(t.split())


def calculate_similarity(text1: str, text2: str) -> float:
    """Calculates token_set_ratio between two strings (0.0 to 100.0)."""
    if not text1 or not text2:
        return 0.0
    return float(rapidfuzz.fuzz.token_set_ratio(text1, text2))
