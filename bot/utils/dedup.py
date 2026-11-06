"""
Deduplication utilities for real estate listings.
Provides text sanitization and token-set fuzzy matching to detect reposts and cross-platform duplicates.

All pair-level decision logic lives in `compare_listings()` — a pure function with no DB access.
`bot.db.queries.find_duplicate_candidate` and the offline replay test both call it, so the test
exercises exactly the same code as production.
"""

import html
import json
from pathlib import Path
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
    "župné námestie", "zupne namestie", "župné", "zupne", "široká", "siroka",
    "pivovarská", "pivovarska", "tehelná", "tehelna", "cintorínska", "cintorinska",
    "šúdolská", "sudolska", "slnečná pláň", "slnecna plan", "na slnečnej pláni", "na slnecnej plani"
]


_WORD_CHARS = r"\wáäčďéíĺľňóôŕšťúýž"


def _street_pattern(s: str) -> re.Pattern:
    """Word-boundary pattern that also accepts Slovak case endings: 'potravinárska' matches 'Potravinárskej',
    'kmeťova' matches 'Kmeťovej'. Guards 'južná' and 'slnečná' against common non-street phrases."""
    if s[-1] in "aá" and " " not in s[-3:]:
        body = re.escape(s[:-1]) + r"(?:á|a|ej|ou|u|ú)"
    else:
        body = re.escape(s)
    if s in ("južná", "juzna", "slnečná", "slnecna"):
        return re.compile(
            rf"(?<![{_WORD_CHARS}]){body}(?![{_WORD_CHARS}])(?!\s+(?:stran|orient|izb|byt|kuchyn|obyvac|teras|balkon|lodzi|plan|pláň))",
            re.IGNORECASE,
        )
    return re.compile(rf"(?<![{_WORD_CHARS}]){body}(?![{_WORD_CHARS}])")


_STREET_RES = [(s, _street_pattern(s)) for s in NITRA_STREETS]

# Residential projects → the street they stand on (agencies use either name)
_STREET_ALIASES = {
    "duhove byvanie": "potravinarska",
    "orbis": "piaristicka",
    "taban": "palanok",
    "zelene dvory": "hornostavska",
    "slnecna plan": "na slnecnej plani",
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


# ── OpenStreetMap Nitra Streets Dictionary (713 streets + coordinates) ──

_OSM_STREETS_DB: dict[str, dict] = {}
_OSM_SHORT_INDEX: dict[str, dict] = {}
_OSM_EXTRA_RES: list[tuple[str, re.Pattern, re.Pattern]] = []

try:
    _osm_path = Path(__file__).resolve().parent / "nitra_streets.json"
    if _osm_path.exists():
        _osm_raw = json.loads(_osm_path.read_text(encoding="utf-8"))
        _OSM_STREETS_DB = _osm_raw.get("streets", {})
        _core_norm = {strip_accents(s) for s in NITRA_STREETS}
        for _k, _info in _OSM_STREETS_DB.items():
            _OSM_SHORT_INDEX[_k] = _info
            _sk = _info.get("short_key")
            if _sk and _sk not in _OSM_SHORT_INDEX:
                _OSM_SHORT_INDEX[_sk] = _info
            # Build guarded regexes for additional OSM streets not in core NITRA_STREETS
            if _sk and len(_sk) >= 4 and _sk not in _core_norm and _sk not in _LOCATION_STOPWORDS:
                _name_low = (_info.get("name") or _sk).lower()
                if _name_low[-1] in "aá" and " " not in _name_low[-3:]:
                    _body = re.escape(strip_accents(_name_low[:-1])) + r"(?:a|ej|ou|u)"
                else:
                    _body = re.escape(_sk)
                _rx_plain = re.compile(rf"(?<![a-z0-9]){_body}(?![a-z0-9])")
                _rx_ctx = re.compile(
                    rf"(?:\bul(?:ic[aiouy]?|\.)\s+{_body}\b|\bna\s+ulici\s+{_body}\b|\b{_body}\s+ul(?:ic[aiouy]?|\.))",
                    re.IGNORECASE,
                )
                _OSM_EXTRA_RES.append((_sk, _rx_plain, _rx_ctx))
except Exception:
    pass


def _canonical_street(s: str) -> str:
    if "okánik" in s or "okanik" in s:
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


def get_street_info(street_key: str) -> dict | None:
    """Returns {'name', 'short_key', 'neighborhood', 'lat', 'lon'} from nitra_streets.json for any street key."""
    if not street_key:
        return None
    canon = _canonical_street(street_key.lower())
    norm = strip_accents(canon)
    return _OSM_SHORT_INDEX.get(norm) or _OSM_SHORT_INDEX.get(canon)


def extract_location_entities(text: str, is_location_col: bool = False) -> tuple[set[str], set[str]]:
    """Extracts known districts and normalized street keys from text (word-boundary matching)."""
    t = (text or "").lower()
    districts = {strip_accents(d) for d in NITRA_DISTRICTS if d in t}
    streets = {_canonical_street(s) for s, rx in _STREET_RES if rx.search(t)}
    if not streets and _OSM_EXTRA_RES:
        t_norm = strip_accents(t)
        if is_location_col:
            for sk, rx_plain, _ in _OSM_EXTRA_RES:
                if rx_plain.search(t_norm):
                    streets.add(sk)
        elif "ul" in t_norm:
            for sk, _, rx_ctx in _OSM_EXTRA_RES:
                if rx_ctx.search(t_norm):
                    streets.add(sk)
    return districts, streets


def get_listing_streets_and_districts(title: str, description: str, location: str) -> tuple[set[str], set[str]]:
    """
    Extracts canonical districts and streets with priority:
    1. Location column (primary explicit street)
    2. Title (secondary explicit street)
    3. Full text fallback
    """
    loc_districts, loc_streets = extract_location_entities(location or "", is_location_col=True)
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


_FLOOR_RE = re.compile(
    r"(?:(?<!\d)(\d{1,2})\s*(?:\.|/\s*\d{1,2})\s*(?:posch|podla[zž])|(?:poschod(?:ie|ia|í|i)|podla[zž](?:ie|ia|í|i)?)\s*[:\-]?\s*(\d{1,2})\b)",
    re.IGNORECASE,
)


def extract_floor(title: str, description: str = "") -> int | None:
    m = _FLOOR_RE.search(normalize_text(f"{title or ''} {description or ''}"))
    if not m:
        return None
    val = m.group(1) or m.group(2)
    return int(val) if val else None


_SPOLU_ROOM_TYPE_RE = re.compile(r"(\d)\s*L\s*izb", re.IGNORECASE)
_DESC_SHARED_BED_RE = re.compile(
    r"(?:\bv\s*([234])\s*[-.]?\s*lozkov\w*\s+izb|\b(dvoj|troj)lozkov\w*\s+izb)",
    re.IGNORECASE,
)


def extract_spolu_room_type(title: str, description: str = "") -> int | None:
    """Spolubyvanie room type: 1 = separate 1-bed room (1L izba), 2+ = shared multi-bed room (bed spot).
    Checks description first in case author left default '1L izba' in title but wrote '1 miesto v 2 lôžkovej izbe'."""
    norm_d = strip_accents(normalize_text(description).lower())
    md = _DESC_SHARED_BED_RE.search(norm_d)
    if md:
        if md.group(1):
            return int(md.group(1))
        return 2 if md.group(2) == "dvoj" else 3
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
    image_url: str = "", image_hash: str | None = None,
    total_monthly_price: int | None = None,
    subtype: str | None = None,
    area_m2: float | None = None,
    floor: int | None = None,
) -> dict:
    title = (title or "").strip()
    description = (description or "").strip()
    location = (location or "").strip()
    image_url = (image_url or "").strip()
    src = (source or "").lower()
    districts, streets = get_listing_streets_and_districts(title, description, location)
    is_spolu = src == "spolubyvanie"
    clean_img = image_url.split("?")[0].strip() if image_url else ""
    effective_price = total_monthly_price if (total_monthly_price and total_monthly_price > 0) else (price or 0)
    resolved_rooms = None if is_spolu else extract_room_count(title, description)
    resolved_area = area_m2 if area_m2 is not None else (None if is_spolu else extract_area(title, description))
    resolved_floor = floor if floor is not None else (None if is_spolu else extract_floor(title, description))
    return {
        "source": src,
        "is_spolu": is_spolu,
        "title": title,
        "price": effective_price,
        "raw_price": price or 0,
        "total_monthly_price": total_monthly_price,
        "subtype": subtype,
        "clean": clean_listing_text(src, title, description),
        "districts": districts,
        "streets": streets,
        "loc_tokens": location_tokens(location),
        "phones": extract_phones(f"{title} {description}"),
        "image_url": image_url,
        "clean_img": clean_img,
        "image_hash": image_hash,
        "rooms": resolved_rooms,
        "area": resolved_area,
        "floor": resolved_floor,
        "room_type": extract_spolu_room_type(title, description) if is_spolu else None,
        "gender": extract_gender(description) if is_spolu else None,
    }


def price_diff_pct(p1: int, p2: int) -> float:
    """Relative price difference in percent: |p1 - p2| / max(p1, p2) * 100."""
    hi = max(p1 or 0, p2 or 0)
    if hi <= 0:
        return 0.0
    return abs((p1 or 0) - (p2 or 0)) / hi * 100.0


def compare_listings(a: dict, b: dict) -> tuple[bool, float, str]:
    """
    Decides whether two listings (feature dicts from build_features) are the same offer.
    Returns (is_duplicate, score, reason). Vetoes are checked first: any explicit contradiction
    between the two listings blocks the merge. Missing data never vetoes (fail-open).
    """
    p_pct = price_diff_pct(a["price"], b["price"])
    both_spolu = a["is_spolu"] and b["is_spolu"]

    # When perceptual photo hash matches (difference <= 5 bits), allow up to 25% price difference
    # (handles cases where one portal listed without utilities and another with utilities)
    has_same_img = False
    if not a["is_spolu"] and not b["is_spolu"]:
        img_dist = image_hash_distance(a.get("image_hash"), b.get("image_hash"))
        if img_dist is not None and img_dist <= 5:
            has_same_img = True

    max_price_pct = 5.0 if both_spolu else (25.0 if has_same_img else 10.0)
    if p_pct > max_price_pct:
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
    phone_pct_limit = 3.5 if both_spolu else 6.0
    if a["phones"] & b["phones"] and a["is_spolu"] == b["is_spolu"] and p_pct <= phone_pct_limit:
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
        # 1. Identical / clean image URL match (within 10% price window)
        if a["clean_img"] and b["clean_img"] and a["clean_img"] == b["clean_img"] and p_pct <= 10.0:
            return True, 100.0, "same_image_url"
        # 2. Perceptual dHash match (difference <= 5 bits out of 64, within 25% price window)
        img_dist = image_hash_distance(a.get("image_hash"), b.get("image_hash"))
        if img_dist is not None and img_dist <= 5 and p_pct <= 25.0:
            return True, 100.0, "same_image_hash"

    # ── Spolubyvanie rules (strict: rooms all have similar prices, so require c_sim >= 75% for auto-merge) ──
    if both_spolu:
        same_loc = bool(a["loc_tokens"] and a["loc_tokens"] == b["loc_tokens"])
        c_sim = calculate_similarity(a["clean"], b["clean"])
        if ((same_street or same_loc) and p_pct <= 3.5
                and a["room_type"] is not None and a["room_type"] == b["room_type"]
                and c_sim >= 75.0):
            return True, c_sim, "spolu:same_street_text"

    if len(a["clean"]) < 25 or len(b["clean"]) < 25:
        return False, 0.0, "skip:text_too_short"

    c_sim = calculate_similarity(a["clean"], b["clean"])
    t_sim = calculate_similarity(a["title"], b["title"])
    score = max(c_sim, t_sim)

    # 1. Confirmed same street + standard price window (<= 6%) + real text overlap (>= 75%)
    if not both_spolu and same_street and p_pct <= 6.0 and c_sim >= 75.0:
        return True, score, "same_street"

    # 1b. Confirmed same street + practically identical title (>= 95%) + strict price window (<= 3%).
    #     Covers portals where the scraped description is junk (agency bio, 'XY s.r.o. 2 izbový byt Prenájom').
    if not both_spolu and same_street and t_sim >= 95.0 and p_pct <= 3.0:
        return True, score, "same_street_title"

    # 2. Near-identical title + strict price window (<= 3.5%) + some text overlap (>= 60%).
    #    Never for two Spolubyvanie listings: their titles are a fixed template ('Ponúkam 1 miesto/1L izba').
    if not both_spolu and t_sim >= 90.0 and p_pct <= 3.5 and c_sim >= 60.0:
        return True, score, "title"

    # 3. High full-text similarity + standard price window (<= 6%) + reasonable title overlap
    if not both_spolu and c_sim >= 82.0 and p_pct <= 6.0 and t_sim >= 70.0:
        return True, score, "text"

    # 4. Near-identical copy-paste (c_sim >= 92% and t_sim >= 85%) with price adjustment up to 10%
    if not both_spolu and c_sim >= 92.0 and t_sim >= 85.0 and p_pct <= 10.0:
        return True, score, "text_price_drop"

    return False, score, "no_match"


# ── Jev Top-15 Probabilistic Deduplicator ───────────────────────────

async def verify_top_candidates_with_jev(
    target_f: dict,
    scored_candidates: list[tuple[int, dict, float]],
    threshold: float = 0.80,
) -> tuple[bool, int | None, float, dict[int, float]]:
    """
    Evaluates a target listing against up to 15 most similar non-vetoed candidates
    in a single parallel pass via TypeSafe AI's Jev (`POST /v1/systemone`).

    `scored_candidates`: list of (candidate_id, candidate_features, text_sim_score)
                         sorted by descending text_sim_score (up to 15 items).
    Returns:
        (is_duplicate, matched_candidate_id, best_prob_pct, all_probabilities_by_id)
    """
    from bot import config
    import httpx

    api_key = getattr(config, "TYPESAFE_API_KEY", "") or ""
    if not api_key or not scored_candidates:
        return False, None, 0.0, {}

    top_cands = scored_candidates[:15]

    candidates_state = {}
    questions = {}
    choice_criteria = {
        "none": "The target listing is a distinct, unique rental property and does NOT match any candidate."
    }

    for cid, cf, sim in top_cands:
        key = f"cand_{cid}"
        candidates_state[key] = {
            "id": cid,
            "source": cf.get("source"),
            "price_eur": cf.get("price"),
            "rooms": cf.get("rooms"),
            "area_m2": cf.get("area"),
            "floor": cf.get("floor"),
            "streets": sorted(cf.get("streets") or []),
            "districts": sorted(cf.get("districts") or []),
            "title": cf.get("title", "")[:160],
            "text": cf.get("clean", "")[:600],
            "fuzzy_score": round(sim, 1),
        }
        questions[f"dup_{cid}"] = {
            "type": "noul",
            "instructions": (
                f"Are 'target' and '{key}' offering the exact same physical rental unit "
                f"(apartment or room), even if reworded, reposted later, or listed by a different agency? "
                f"Be strict: two different apartments in the same building or street are NOT duplicates."
            ),
        }
        choice_criteria[key] = f"Target is the exact same physical property as {key} (ID #{cid})."

    questions["best_match"] = {
        "type": "choice",
        "instructions": (
            "Select which candidate represents the exact same physical rental unit as 'target', "
            "or select 'none' if 'target' is a different property."
        ),
        "criteria": choice_criteria,
    }

    payload = {
        "model": getattr(config, "JEV_MODEL", "jev-latest") or "jev-latest",
        "state": {
            "target": {
                "source": target_f.get("source"),
                "price_eur": target_f.get("price"),
                "rooms": target_f.get("rooms"),
                "area_m2": target_f.get("area"),
                "floor": target_f.get("floor"),
                "streets": sorted(target_f.get("streets") or []),
                "districts": sorted(target_f.get("districts") or []),
                "title": target_f.get("title", "")[:160],
                "text": target_f.get("clean", "")[:800],
            },
            "candidates": candidates_state,
        },
        "questions": questions,
    }

    headers = {
        "Content-Type": "application/json",
        "Authorization": f"Bearer {api_key}",
    }

    try:
        async with httpx.AsyncClient(timeout=18.0) as client:
            resp = await client.post("https://api.typesafe.ai/v1/systemone", headers=headers, json=payload)
            if resp.status_code != 200:
                return False, None, 0.0, {}

            data = resp.json()
            answers = data.get("answers") or data.get("results") or data
            if not isinstance(answers, dict):
                return False, None, 0.0, {}

            probs_by_id: dict[int, float] = {}
            for cid, _, _ in top_cands:
                ans = answers.get(f"dup_{cid}")
                p = 0.0
                if isinstance(ans, (int, float)):
                    p = float(ans)
                elif isinstance(ans, dict):
                    val = ans.get("noul")
                    if val is None:
                        val = ans.get("true", ans.get("probability", 0.0))
                    try:
                        p = float(val)
                    except (TypeError, ValueError):
                        p = 0.0
                probs_by_id[cid] = round(p, 4)

            if not probs_by_id:
                return False, None, 0.0, {}

            best_cid = max(probs_by_id, key=probs_by_id.get)
            best_prob = probs_by_id[best_cid]

            # Rooms (Spolubývanie) have short generic texts and uniform prices, so require >= 87% confidence
            effective_threshold = max(threshold, 0.87) if target_f.get("is_spolu") else threshold
            if best_prob >= effective_threshold:
                return True, best_cid, round(best_prob * 100.0, 1), probs_by_id

            return False, None, round(best_prob * 100.0, 1), probs_by_id
    except Exception:
        return False, None, 0.0, {}
