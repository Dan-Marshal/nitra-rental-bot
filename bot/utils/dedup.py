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
    r"spolo[cč]nos[tť]\s+.*?\s+v[aá]m\s+pon[uú]ka.*",
    r"energetick[yý]\s+certifik[aá]t.*",
    r"makl[eé]r:.*",
    r"kontakt\s*:\s*\+?\d+.*",
    r"obhliadky\s+s[uú]\s+mo[zž]n[eé].*",
    r"bli[zž][sš][ií]e\s+inform[aá]cie.*"
]

SPOLUBYVANIE_CHECKLIST_MARKERS = [
    "Popis bytu:",
    "Popis izby:",
    "Ponuka pre:"
]


def clean_listing_text(source: str, title: str, description: str) -> str:
    """
    Strips portal-generated templates, agency footers, and checkboxes,
    retaining ONLY the author's custom description of the accommodation.
    """
    t = f"{title or ''} {description or ''}"

    src = (source or "").lower()
    if src == "spolubyvanie":
        # On spolubyvanie, cutoff checklist boilerplate
        for marker in SPOLUBYVANIE_CHECKLIST_MARKERS:
            if marker in t:
                t = t.split(marker)[0]
    else:
        # Agency boilerplate cutoff on bazos & nehnutelnosti
        for pat in AGENCY_BOILERPLATE_PATTERNS:
            t = re.split(pat, t, flags=re.IGNORECASE)[0]

    # Normalize whitespaces
    return " ".join(t.split())


def calculate_similarity(text1: str, text2: str) -> float:
    """Calculates token_set_ratio between two strings (0.0 to 100.0)."""
    if not text1 or not text2:
        return 0.0
    return float(rapidfuzz.fuzz.token_set_ratio(text1, text2))
