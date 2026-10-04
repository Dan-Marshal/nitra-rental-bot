"""
Deduplication utilities for real estate listings.
Provides text sanitization and token-set fuzzy matching to detect reposts and cross-platform duplicates.

All pair-level decision logic lives in `compare_listings()` — a pure function with no DB access.
`bot.db.queries.find_duplicate_candidate` and the offline replay test both call it, so the test
exercises exactly the same code as production.
"""

import html
import re
import unicodedata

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
    "diely", "stare mesto", "staré mesto", "centrum", "parovce", "párovce", "drazovce", "dražovce",
    "krskany", "krškany", "kynek", "kalvaria", "kalvária", "sindolka", "šindolka",
    "mlynarce", "mlynárce", "janikovce", "janíkovce", "sudol", "šúdol", "vinicky", "viničky"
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
    "tokajská", "tokajska", "petzwalova", "murániho", "golianova",
    # Streets in Klokočina, Chrenová, and central Nitra
    "novomeského", "novomeskeho", "l. novomeského", "l. novomeskeho",
    "dlhá", "dlha", "výstavná", "vystavna", "párovská", "parovska",
    "južná", "juzna", "špitálska", "spitalska", "smetanova", "smetanová",
    "alexyho", "bizetova", "sitnianska", "tribečská", "tribecska",
    "rázusova", "razusova", "braneckého", "braneckeho", "vajanského", "vajanskeho",
    "hlboká", "hlboka", "tatarkova", "chmeľová dolina", "chmelova dolina",
    "slnečná", "slnecna", "zvolenská", "zvolenska", "cabajská", "cabajska",
    "piesková", "pieskova", "kalinčiakova", "kalinciakova", "schurmannova",
    "mariánska", "marianska", "ružová", "ruzova", "jedlíkova", "jedlikova",
    "kmeťkova", "kmetkova", "durčanského", "durcanskeho", "považská", "povazska",
    "svätourbanská", "svatourbanska", "kremnická", "kremnicka", "lipová", "lipova",
    "sadová", "sadova", "coboriho", "krátka", "kratka", "lúčna", "lucna",
    "vašinova", "vasinova", "hollého", "holleho", "vikárska", "vikarska",
    "tulipánová", "tulipanova", "rybárska", "rybarska", "jelenecká", "jelenecka",
    "moyzesova", "janka kráľa", "janka krala",
    # Added after the 2026-10-03 manual audit
    "benického", "benickeho", "bajkalská", "bajkalska", "karpatská", "karpatska",
    "za humnami", "jurkovičova", "jurkovicova", "botanická", "botanicka",
    "priehradná", "priehradna", "na hôrke", "na horke", "dolnohorská", "dolnohorska",
    "bellova", "polygon", "wilsonovo nábrežie", "wilsonovo nabrezie", "dunajská", "dunajska",
    "podzámska", "podzamska", "ždiarska", "zdiarska", "fraňa mojtu", "frana mojtu",
    "župné námestie", "zupne namestie", "župné", "zupne"
]


_WORD_CHARS = r"\wáäčďéíĺľňóôŕšťúýž"


def _street_pattern(s: str) -> re.Pattern:
    """Word-boundary pattern that also accepts Slovak case endings: 'potravinárska' matches 'Potravinárskej',
    'kmeťova' matches 'Kmeťovej'."""
    if s[-1] in "aá" and " " not in s[-3:]:
        body = re.escape(s[:-1]) + r"(?:á|a|ej|ou|u|ú)"
    else:
        body = re.escape(s)
    return re.compile(rf"(?<![{_WORD_CHARS}]){body}(?![{_WORD_CHARS}])")


_STREET_RES = [(s, _street_pattern(s)) for s in NITRA_STREETS]

# Residential projects → the street they stand on (agencies use either name)
_STREET_ALIASES = {
    "duhove byvanie": "potravinarska",
    "orbis": "piaristicka",
    "taban": "palanok",
    "zelene dvory": "hornostavska",
}

# Generic words that must not count as a shared location token
_LOCATION_STOPWORDS = {"nitra", "nitre", "okres", "trieda", "ulica", "ulici", "nabrezie",
                       "namestie", "sidlisko", "mesto", "stare", "cast", "lokalita"}


# ── Normalisation helpers ───────────────────────────────────────────

def strip_accents(s: str) -> str:
    return "".join(c for c in unicodedata.normalize("NFD", s or "") if unicodedata.category(c) != "Mn")


def normalize_text(s: str) -> str:
    """Decodes (double-)escaped HTML entities like '&amp;nbsp;' and normalises whitespace."""
    t = html.unescape(html.unescape(s or ""))
    t = t.replace("\xa0", " ").replace("\\r", " ").replace("\\n", " ")
    return " ".join(t.split())


def _canonical_street(s: str) -> str:
    if "okánik" in s:
        return "okánika"
    if "hlinku" in s:
        return "andreja hlinku"
    if "wilson" in s:
        return "wilsonovo nábrežie"
    if "mládež" in s or "mladez" in s:
        return "nábrežie mládeže"
    if "8" in s and ("máj" in s or "maj" in s):
        return "8. mája"
    if "zupn" in s or "župn" in s:
        return "župné námestie"
    key = strip_accents(s)
    return _STREET_ALIASES.get(key, key)


def extract_location_entities(text: str) -> tuple[set[str], set[str]]:
    """Extracts known districts and normalized street keys from text (word-boundary matching)."""
    t = (text or "").lower()
    districts = {strip_accents(d) for d in NITRA_DISTRICTS if d in t}
    streets = {_canonical_street(s) for s, rx in _STREET_RES if rx.search(t)}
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


def location_tokens(location: str) -> set[str]:
    """Meaningful tokens of the raw location column ('Nitra949 01, okres Nitra' -> empty set)."""
    t = strip_accents((location or "").lower())
    t = re.sub(r"\d{3}\s?\d{2}", " ", t)          # postal codes (Bazos: 'Nitra949 01')
    t = re.sub(r"[^a-z\s]", " ", t)
    return {w for w in t.split() if len(w) >= 4 and w not in _LOCATION_STOPWORDS}


# ── Feature extraction ──────────────────────────────────────────────

_ROOM_RE = re.compile(r"(?<![\d,.])([1-6])\s*[-.]?\s*(?:izb|i\b)", re.IGNORECASE)


def extract_room_count(title: str, description: str = "") -> int | None:
    """Flat size: 0 = garsónka, 1..6 = N-izbový. Title first; description only as fallback.
    '1,5-izbový' deliberately returns None (unknown) instead of 5."""
    for part in (title, description):
        t = strip_accents((part or "").lower())
        if not t:
            continue
        if re.search(r"gar[sz]onk", t):
            return 0
        m = _ROOM_RE.search(t)
        if m:
            return int(m.group(1))
    return None


def rooms_conflict(a: int | None, b: int | None) -> bool:
    """Garsónka (0) and 1-izbový (1) are used interchangeably by agencies → not a conflict."""
    if a is None or b is None or a == b:
        return False
    return {a, b} != {0, 1}


_AREA_KEYWORD_RE = re.compile(
    r"(?:vymer|plocha|plochou|rozloh|podlahov|uzitkov|velkost)\D{0,25}?(\d{2,3}(?:[.,]\d{1,2})?)\s*m",
    re.IGNORECASE,
)
_AREA_TITLE_RE = re.compile(r"(\d{2,3}(?:[.,]\d{1,2})?)\s*m\s*[2²]", re.IGNORECASE)


def extract_area(title: str, description: str = "") -> float | None:
    """Flat area in m². Only trusted sources: a number next to výmera/plocha/rozloha, or 'NN m2' in the title.
    A random first 'm²' in the description (balcony, cellar) is NOT used."""
    d = strip_accents(normalize_text(description).lower())
    m = _AREA_KEYWORD_RE.search(d)
    if not m:
        m = _AREA_TITLE_RE.search(strip_accents(normalize_text(title).lower()))
    if not m:
        return None
    val = float(m.group(1).replace(",", "."))
    return val if 10 <= val <= 400 else None


def areas_conflict(a: float | None, b: float | None) -> bool:
    if a is None or b is None:
        return False
    return abs(a - b) > max(4.0, 0.15 * max(a, b))


_FLOOR_RE = re.compile(r"(?<!\d)(\d{1,2})\s*\.\s*posch", re.IGNORECASE)


def extract_floor(title: str, description: str = "") -> int | None:
    m = _FLOOR_RE.search(normalize_text(f"{title or ''} {description or ''}"))
    return int(m.group(1)) if m else None


_SPOLU_ROOM_TYPE_RE = re.compile(r"(\d)\s*L\s*izb", re.IGNORECASE)


def extract_spolu_room_type(title: str) -> int | None:
    """Spolubyvanie room type: 'Ponúkam 2 miesta/1L izba' → 1 (single room). The '2 miesta' part is just
    how many places are free right now and is intentionally ignored."""
    m = _SPOLU_ROOM_TYPE_RE.search(title or "")
    return int(m.group(1)) if m else None


def extract_gender(description: str) -> str | None:
    """Gender requirement from the structured Spolubyvanie block.
    Returns 'female' / 'male' / 'any' when the block is present, None when the format is unknown."""
    d = strip_accents(normalize_text(description).lower())
    m = re.search(r"ponuka pre:(.{0,80})", d)
    if m:
        seg = m.group(1).split("popis bytu")[0]
        if re.search(r"\bzena\b", seg):
            return "female"
        if re.search(r"\bmuz\b", seg):
            return "male"
        return "any"
    m = re.search(r"poziadavka:(.{0,80})", d)
    if m:
        seg = m.group(1)
        if re.search(r"\bpre zena\b", seg):
            return "female"
        if re.search(r"\bpre muz\b", seg):
            return "male"
        return "any"
    return None


# Slovak mobile numbers in any common notation: '0908 046 500', '0908/046500', '+421 908-046-500', '00421908046500'
_PHONE_RE = re.compile(r"(?<!\d)(?:(?:\+|00)\s*421|0)[\s./-]*9(?:[\s./-]*\d){8}(?!\d)")


def extract_phones(text: str) -> frozenset[str]:
    """All mobile phone numbers in the text, normalized to the national form '09XXXXXXXX'."""
    phones = set()
    for m in _PHONE_RE.finditer(text or ""):
        digits = re.sub(r"\D", "", m.group(0))
        if digits.startswith("00421"):
            digits = digits[5:]
        elif digits.startswith("421"):
            digits = digits[3:]
        elif digits.startswith("0"):
            digits = digits[1:]
        if len(digits) == 9:
            phones.add("0" + digits)
    return frozenset(phones)


def gender_conflict(a: str | None, b: str | None) -> bool:
    """True only for an explicit contradiction (female vs male). 'any' / unknown is compatible with both."""
    return a in ("female", "male") and b in ("female", "male") and a != b


def compute_image_dhash(img_bytes: bytes) -> str | None:
    """Lightweight 64-bit difference hash (dHash) using PIL.
    Resizes to 9x8 grayscale and computes horizontal pixel gradient. Returns 16 hex chars."""
    try:
        from PIL import Image
        import io
        img = Image.open(io.BytesIO(img_bytes))
        img = img.convert("L").resize((9, 8), Image.Resampling.LANCZOS)
        pixels = list(img.tobytes())
        diff = []
        for row in range(8):
            for col in range(8):
                diff.append(pixels[row * 9 + col] > pixels[row * 9 + col + 1])
        dec = 0
        hex_chars = []
        for i, val in enumerate(diff):
            if val:
                dec += 2 ** (i % 4)
            if (i % 4) == 3:
                hex_chars.append(hex(dec)[2:])
                dec = 0
        return "".join(hex_chars)
    except Exception:
        return None


def image_hash_distance(h1: str | None, h2: str | None) -> int | None:
    """Hamming distance between two 16-hex-char dHash strings (0 to 64).
    Returns None if either hash is missing or invalid."""
    if not h1 or not h2 or len(h1) != 16 or len(h2) != 16:
        return None
    try:
        v1 = int(h1, 16)
        v2 = int(h2, 16)
        return bin(v1 ^ v2).count("1")
    except ValueError:
        return None


# ── Text similarity ─────────────────────────────────────────────────

def clean_listing_text(source: str, title: str, description: str) -> str:
    """
    Cleans up redundant whitespace and strips known trailing contact/legal footers.
    For Spolubyvanie, strips template boilerplate ('Ponuka pre:', 'Popis bytu:...') so similarity
    measures the author's genuine text only.
    """
    src = (source or "").lower()
    desc = description or ""

    if src == "spolubyvanie":
        desc = re.split(r"(?:Ponuka pre\s*:|Požiadavka\s*:|Popis bytu\s*:)", desc, flags=re.IGNORECASE)[0]
        t = normalize_text(desc)
    else:
        t = normalize_text(f"{title or ''} {desc}")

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


# ── Pair decision (single source of truth) ─────────────────────────

def build_features(
    source: str, title: str, description: str, price: int, location: str,
    image_url: str = "", image_hash: str | None = None
) -> dict:
    title = (title or "").strip()
    description = (description or "").strip()
    location = (location or "").strip()
    image_url = (image_url or "").strip()
    src = (source or "").lower()
    districts, streets = get_listing_streets_and_districts(title, description, location)
    is_spolu = src == "spolubyvanie"
    clean_img = image_url.split("?")[0].strip() if image_url else ""
    return {
        "source": src,
        "is_spolu": is_spolu,
        "title": title,
        "price": price or 0,
        "clean": clean_listing_text(src, title, description),
        "districts": districts,
        "streets": streets,
        "loc_tokens": location_tokens(location),
        "phones": extract_phones(f"{title} {description}"),
        "image_url": image_url,
        "clean_img": clean_img,
        "image_hash": image_hash,
        "rooms": None if is_spolu else extract_room_count(title, description),
        "area": None if is_spolu else extract_area(title, description),
        "floor": None if is_spolu else extract_floor(title, description),
        "room_type": extract_spolu_room_type(title) if is_spolu else None,
        "gender": extract_gender(description) if is_spolu else None,
    }


def compare_listings(a: dict, b: dict) -> tuple[bool, float, str]:
    """
    Decides whether two listings (feature dicts from build_features) are the same offer.
    Returns (is_duplicate, score, reason). Vetoes are checked first: any explicit contradiction
    between the two listings blocks the merge. Missing data never vetoes (fail-open).
    """
    p_diff = abs(a["price"] - b["price"])
    if p_diff > 30:
        return False, 0.0, "veto:price"

    # ── Vetoes ──
    if a["room_type"] is not None and b["room_type"] is not None and a["room_type"] != b["room_type"]:
        return False, 0.0, "veto:room_type"
    if gender_conflict(a["gender"], b["gender"]):
        return False, 0.0, "veto:gender"
    if rooms_conflict(a["rooms"], b["rooms"]):
        return False, 0.0, "veto:rooms"
    if areas_conflict(a["area"], b["area"]):
        return False, 0.0, "veto:area"
    if a["floor"] is not None and b["floor"] is not None and a["floor"] != b["floor"]:
        return False, 0.0, "veto:floor"
    if a["loc_tokens"] and b["loc_tokens"] and not (a["loc_tokens"] & b["loc_tokens"]):
        return False, 0.0, "veto:location_column"

    same_street = bool(a["streets"] and b["streets"] and (a["streets"] & b["streets"]))
    if a["streets"] and b["streets"] and not same_street:
        return False, 0.0, "veto:street"
    if a["districts"] and b["districts"] and not (a["districts"] & b["districts"]) and not same_street:
        return False, 0.0, "veto:district"

    # ── Same phone number ──
    if a["phones"] & b["phones"] and a["is_spolu"] == b["is_spolu"] and p_diff <= 15:
        if a["is_spolu"]:
            return True, 100.0, "same_phone"
        else:
            # For flats: agencies post multiple different flats with the same broker phone.
            # Require at least one corroborating link (same street, matching photos, or description similarity >= 40%)
            has_photo_match = bool(
                (a["clean_img"] and b["clean_img"] and a["clean_img"] == b["clean_img"]) or
                (image_hash_distance(a.get("image_hash"), b.get("image_hash")) is not None and
                 image_hash_distance(a.get("image_hash"), b.get("image_hash")) <= 5)
            )
            c_sim = calculate_similarity(a["clean"], b["clean"])
            t_sim = calculate_similarity(a["title"], b["title"])
            if same_street or has_photo_match or max(c_sim, t_sim) >= 40.0:
                return True, 100.0, "same_phone"


    # ── Same photos (for flats: Bazos & Nehnutelnosti) ──
    if not a["is_spolu"] and not b["is_spolu"]:
        # 1. Identical / clean image URL match
        if a["clean_img"] and b["clean_img"] and a["clean_img"] == b["clean_img"] and p_diff <= 30:
            return True, 100.0, "same_image_url"
        # 2. Perceptual dHash match (difference <= 5 bits out of 64)
        img_dist = image_hash_distance(a.get("image_hash"), b.get("image_hash"))
        if img_dist is not None and img_dist <= 5 and p_diff <= 30:
            return True, 100.0, "same_image_hash"

    # ── Spolubyvanie rules ──
    if a["is_spolu"] and b["is_spolu"]:
        # Specific confirmed street (Viničky, Tokajská, Murániho, Petzwalova, Golianova, Novomeského)
        if same_street and p_diff <= 5 and a["room_type"] is not None and a["room_type"] == b["room_type"]:
            return True, 100.0, "spolu:same_street_room"

        # Broad zone (Centrum, or same location token without confirmed street): require text similarity
        same_loc = bool(a["loc_tokens"] and a["loc_tokens"] == b["loc_tokens"])
        c_sim = calculate_similarity(a["clean"], b["clean"])
        if (same_loc and p_diff <= 5
                and a["room_type"] is not None and a["room_type"] == b["room_type"]
                and c_sim >= 65.0):
            return True, c_sim, "spolu:broad_zone_text"



    if len(a["clean"]) < 25 or len(b["clean"]) < 25:
        return False, 0.0, "skip:text_too_short"

    c_sim = calculate_similarity(a["clean"], b["clean"])
    t_sim = calculate_similarity(a["title"], b["title"])
    score = max(c_sim, t_sim)

    # 1. Confirmed same street + close price + real text overlap (title alone is not enough)
    if same_street and p_diff <= 20 and c_sim >= 75.0:
        return True, score, "same_street"

    # 1b. Confirmed same street + practically identical title + practically same price.
    #     Covers portals where the scraped description is junk (agency bio, 'XY s.r.o. 2 izbový byt Prenájom').
    if same_street and t_sim >= 95.0 and p_diff <= 10:
        return True, score, "same_street_title"

    # 2. Near-identical title + close price + some text overlap.
    #    Never for two Spolubyvanie listings: their titles are a fixed template ('Ponúkam 1 miesto/1L izba').
    if not (a["is_spolu"] and b["is_spolu"]) and t_sim >= 90.0 and p_diff <= 15 and c_sim >= 60.0:
        return True, score, "title"

    # 3. High full-text similarity + close price + reasonable title overlap
    if c_sim >= 82.0 and p_diff <= 20 and t_sim >= 70.0:
        return True, score, "text"

    return False, score, "no_match"
