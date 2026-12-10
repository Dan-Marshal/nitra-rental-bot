"""
Deterministic Tag Extraction + TypeSafe AI (Jev) Classifier + Multilingual Template Builder.

Architecture:
1. Layer 1 (Local Regex & Dedup Extractor — 0 tokens, 0 ms):
   - Extracts room count (garsónka, 1-izbový, 1,5-izbový, 2-izbový, 3-izbový, 4+ izbový).
   - Extracts area in m², floor, pure canonical street (via 713-street OSM dictionary), and Nitra neighborhood.
   - Extracts unambiguous amenities with Slovak negation guards ('bez balkóna' -> False).
   - Extracts all candidate euro amounts from the text to inject into Jev's choice options.
2. Layer 2 (TypeSafe AI Jev `/v1/systemone` — 1 parallel pass, $0 output tokens):
   - Evaluates contextual decisions (`classification`, `property_kind`, `room_or_spot`, `building_type`,
     `utilities`, `deposit`, `furnished`, `condition`, `parking`, `availability`, `pets`, `gender`,
     and `noul` tenant tags) with rich Slovak real-estate instructions.
   - Dynamically maps extracted euro amounts to `utilities` and `deposit` options.
   - Applies calibrated confidence gating so uncertain tags are never hallucinated.
3. Layer 3 (Multilingual Tag Dictionary & Template Stitcher):
   - Decomposes pricing into `base_rent` (`price`), `utilities_fee` (NULL if unspecified), and `total_monthly_price`.
   - Builds 100% consistent `title_ru`, `title_uk`, `description_ru`, `description_uk` from tags,
     including the Slovak room count + American bedroom count (N - 1) clarification and 'в частном доме'
     when `building_type == 'unit_in_house'`.
"""

import asyncio
import json
import logging
import re
import httpx
from bot import config
from bot.parsers.base import strip_accents, is_demand_listing
from bot.utils.dedup import (
    extract_area,
    extract_floor,
    extract_room_count,
    get_listing_streets_and_districts,
    get_street_info,
    normalize_text,
)
from bot.utils.formatters import detect_neighborhood

logger = logging.getLogger(__name__)

JEV_API_URL = "https://api.typesafe.ai/v1/systemone"

# ── Multilingual Tag Dictionary (RU & UK) ────────────────────────────

TAG_LIBRARY = {
    "ru": {
        # Room / Property subtypes for Title (with American N-1 bedroom explanation)
        "subtype_title": {
            "garsonka": "Студия (Garsónka • без отдельной спальни)",
            "1_izb": "1-комнатная квартира (1 общая комната + кухня)",
            "1_5_izb": "1.5-комнатная квартира (гостиная + спальная ниша)",
            "2_izb": "2-комнатная квартира (1 спальня + гостиная)",
            "3_izb": "3-комнатная квартира (2 спальни + гостиная)",
            "4_izb": "4-комнатная квартира (3 спальни + гостиная)",
            "5_plus_izb": "Многокомнатная квартира (4+ спальни)",
            "room_non_walkthrough": "Непроходная отдельная комната",
            "room_walkthrough": "Проходная комната",
            "bed_in_room": "Место в комнате (подселение)",
            "room": "Отдельная комната в квартире",
            "house": "Дом / Таунхаус",
            "apartment_generic": "Квартира в аренду",
        },
        # Variant titles when building_type == 'unit_in_house' (part/floor/flat inside a private family house)
        "subtype_title_in_house": {
            "garsonka": "Студия (Garsónka) в частном доме (без отдельной спальни)",
            "1_izb": "1-комнатная квартира в частном доме (1 общая комната + кухня)",
            "1_5_izb": "1.5-комнатная квартира в частном доме (гостиная + спальная ниша)",
            "2_izb": "2-комнатная квартира в частном доме (1 спальня + гостиная)",
            "3_izb": "3-комнатная квартира в частном доме (2 спальни + гостиная)",
            "4_izb": "4-комнатная квартира в частном доме (3 спальни + гостиная)",
            "5_plus_izb": "Многокомнатная квартира в частном доме (4+ спальни)",
            "room_non_walkthrough": "Непроходная отдельная комната в частном доме",
            "room_walkthrough": "Проходная комната в частном доме",
            "bed_in_room": "Место в комнате (в частном доме)",
            "room": "Отдельная комната в частном доме",
            "house": "Часть частного дома",
            "apartment_generic": "Квартира в частном доме",
        },
        "condition_short": {
            "new_build": "новостройка",
            "renovated": "после ремонта",
            "original": "исходное состояние",
        },
        "utilities": {
            "included": "Включена в стоимость",
            "extra_amount": "Дополнительно (+{amount} € / мес. • всего {total} €)",
            "extra_amount_no_total": "Дополнительно (+{amount} € / мес.)",
            "extra_unspecified": "Оплачивается отдельно (по счётчикам)",
        },
        "deposit": {
            "none": "Без залога",
            "1_month": "1 месяц ({amount} €)",
            "1_month_no_price": "В размере 1 месячной оплаты",
            "2_months": "2 месяца ({amount} €)",
            "2_months_no_price": "В размере 2 месячных оплат",
            "3_months": "3 месяца ({amount} €)",
            "3_months_no_price": "В размере 3 месячных оплат",
            "custom": "{amount} €",
        },
        "availability": {
            "immediately": "Свободна сразу",
            "from_date": "с {date}",
            "by_agreement": "По договорённости",
        },
        "furnished": {
            "full": "Полностью меблирована",
            "partial": "Частично меблирована",
            "unfurnished": "Без мебели",
        },
        "condition_full": {
            "new_build": "Новостройка",
            "renovated": "После ремонта",
            "original": "Исходное состояние",
        },
        "floor_fmt": "{floor}-й этаж",
        "amenities": {
            "balcony": "Балкон",
            "loggia": "Лоджия",
            "terrace": "Терраса",
            "ac": "Кондиционер",
            "parking_included": "Парковка в цене",
            "parking_paid": "Парковка (платная)",
            "parking_free": "Парковка у дома",
            "garage": "Гараж",
            "dishwasher": "Посудомоечная машина",
            "washing_machine": "Стиральная машина",
            "dryer": "Сушильная машина",
            "wifi": "Wi-Fi / Интернет",
            "tv": "Телевизор",
            "elevator": "Лифт",
            "cellar": "Подвал/Кладовка",
        },
        "suitable": {
            "female_only": "Только для девушек",
            "male_only": "Только для парней",
            "students_ok": "Студенты",
            "couples_ok": "Для пары",
            "non_smokers_only": "Некурящие",
            "no_pets": "Без животных",
            "pets_allowed": "Можно с животными",
        },
        "labels": {
            "utilities": "⚡ Коммуналка",
            "deposit": "🔒 Залог (депозит)",
            "availability": "📅 Заселение",
            "furnished": "🛋️ Мебель",
            "specs": "🏢 Характеристики",
            "floor": "🏢 Этаж",
            "condition": "🛠️ Состояние",
            "amenities": "✨ Удобства",
            "suitable": "👥 Подходит для",
        },
    },
    "uk": {
        "subtype_title": {
            "garsonka": "Студія (Garsónka • без окремої спальні)",
            "1_izb": "1-кімнатна квартира (1 загальна кімната + кухня)",
            "1_5_izb": "1.5-кімнатна квартира (вітальня + спальна ніша)",
            "2_izb": "2-кімнатна квартира (1 спальня + вітальня)",
            "3_izb": "3-кімнатна квартира (2 спальні + вітальня)",
            "4_izb": "4-кімнатна квартира (3 спальні + вітальня)",
            "5_plus_izb": "Багатокімнатна квартира (4+ спальні)",
            "room_non_walkthrough": "Непрохідна окрема кімната",
            "room_walkthrough": "Прохідна кімната",
            "bed_in_room": "Місце в кімнаті (підселення)",
            "room": "Окрема кімната в квартирі",
            "house": "Будинок / Таунхаус",
            "apartment_generic": "Квартира в оренду",
        },
        "subtype_title_in_house": {
            "garsonka": "Студія (Garsónka) в приватному будинку (без окремої спальні)",
            "1_izb": "1-кімнатна квартира в приватному будинку (1 загальна кімната + кухня)",
            "1_5_izb": "1.5-кімнатна квартира в приватному будинку (вітальня + спальна ніша)",
            "2_izb": "2-кімнатна квартира в приватному будинку (1 спальня + вітальня)",
            "3_izb": "3-кімнатна квартира в приватному будинку (2 спальні + вітальня)",
            "4_izb": "4-кімнатна квартира в приватному будинку (3 спальні + вітальня)",
            "5_plus_izb": "Багатокімнатна квартира в приватному будинку (4+ спальні)",
            "room_non_walkthrough": "Непрохідна окрема кімната в приватному будинку",
            "room_walkthrough": "Прохідна кімната в приватному будинку",
            "bed_in_room": "Місце в кімнаті (в приватному будинку)",
            "room": "Окрема кімната в приватному будинку",
            "house": "Частина приватного будинку",
            "apartment_generic": "Квартира в приватному будинку",
        },
        "condition_short": {
            "new_build": "новобудова",
            "renovated": "після ремонту",
            "original": "початковий стан",
        },
        "utilities": {
            "included": "Включена у вартість",
            "extra_amount": "Додатково (+{amount} € / міс. • всього {total} €)",
            "extra_amount_no_total": "Додатково (+{amount} € / міс.)",
            "extra_unspecified": "Оплачується окремо (за лічильниками)",
        },
        "deposit": {
            "none": "Без застави",
            "1_month": "1 місяць ({amount} €)",
            "1_month_no_price": "У розмірі 1 місячної оплати",
            "2_months": "2 місяці ({amount} €)",
            "2_months_no_price": "У розмірі 2 місячних оплат",
            "3_months": "3 місяці ({amount} €)",
            "3_months_no_price": "У розмірі 3 місячних оплат",
            "custom": "{amount} €",
        },
        "availability": {
            "immediately": "Вільна одразу",
            "from_date": "з {date}",
            "by_agreement": "За домовленістю",
        },
        "furnished": {
            "full": "Повністю мебльована",
            "partial": "Частково мебльована",
            "unfurnished": "Без меблів",
        },
        "condition_full": {
            "new_build": "Новобудова",
            "renovated": "Після ремонту",
            "original": "Початковий стан",
        },
        "floor_fmt": "{floor}-й поверх",
        "amenities": {
            "balcony": "Балкон",
            "loggia": "Лоджія",
            "terrace": "Тераса",
            "ac": "Кондиціонер",
            "parking_included": "Парковка в ціні",
            "parking_paid": "Парковка (платна)",
            "parking_free": "Парковка біля будинку",
            "garage": "Гараж",
            "dishwasher": "Посудомийна машина",
            "washing_machine": "Пральна машина",
            "dryer": "Сушильна машина",
            "wifi": "Wi-Fi / Інтернет",
            "tv": "Телевізор",
            "elevator": "Ліфт",
            "cellar": "Підвал/Комора",
        },
        "suitable": {
            "female_only": "Тільки для дівчат",
            "male_only": "Тільки для хлопців",
            "students_ok": "Студенти",
            "couples_ok": "Для пари",
            "non_smokers_only": "Некурці",
            "no_pets": "Без тварин",
            "pets_allowed": "Можна з тваринами",
        },
        "labels": {
            "utilities": "⚡ Комуналка",
            "deposit": "🔒 Застава",
            "availability": "📅 Заселення",
            "furnished": "🛋️ Меблі",
            "specs": "🏢 Характеристики",
            "floor": "🏢 Поверх",
            "condition": "🛠️ Стан",
            "amenities": "✨ Зручності",
            "suitable": "👥 Підходить для",
        },
    },
}

# Pretty display names for streets that are avenues/embankments/squares rather than 'ул. X'
STREET_DISPLAY_NAMES = {
    "okánika": "ул. Ľ. Okánika",
    "okanika": "ул. Ľ. Okánika",
    "andreja hlinku": "tr. A. Hlinku",
    "wilsonovo nábrežie": "Wilsonovo nábrežie",
    "wilsonovo nabrezie": "Wilsonovo nábrežie",
    "nábrežie mládeže": "Nábrežie mládeže",
    "nabrezie mladeze": "Nábrežie mládeže",
    "8. mája": "ул. 8. mája",
    "8. maja": "ул. 8. mája",
    "župné námestie": "Župné námestie",
    "zupne namestie": "Župné námestie",
    "palanok": "Palánok",
    "palánok": "Palánok",
}


# ── Layer 1: Deterministic Local Regex Extractor ─────────────────────

_NEGATION_CLAUSE_RE = re.compile(r"\b(?:bez|nema|nie\s+je|neobsahuje|ziadn[eyao])\b", re.IGNORECASE)

_AMENITY_PATTERNS = {
    "balcony": re.compile(r"\bbalkon\w*", re.IGNORECASE),
    "loggia": re.compile(r"\b(?:lodzi\w*|loggi\w*)", re.IGNORECASE),
    "terrace": re.compile(r"\bteras\w*", re.IGNORECASE),
    "ac": re.compile(r"\b(?:klimatiz\w*|klim[aou]\b)", re.IGNORECASE),
    "dishwasher": re.compile(r"\b(?:umyvack\w*|myck\w*)", re.IGNORECASE),
    "washing_machine": re.compile(r"\bprack\w*", re.IGNORECASE),
    "dryer": re.compile(r"\bsusick\w*", re.IGNORECASE),
    "cellar": re.compile(r"\b(?:pivnic\w*|kumbal\w*|komor[aouy]\b)", re.IGNORECASE),
    "elevator": re.compile(r"\bvytah\w*", re.IGNORECASE),
    "wifi": re.compile(r"\b(?:wifi|wi-fi|optick\w*\s+internet|internet\s+v\s+cene)", re.IGNORECASE),
    "tv": re.compile(r"\b(?:televizor\w*|smart\s*tv|\btv\b)", re.IGNORECASE),
}


def _has_positive_amenity(rx: re.Pattern, norm_text: str) -> bool:
    """Returns True if `rx` matches in `norm_text` without a preceding negation in the same clause."""
    for m in rx.finditer(norm_text):
        prefix = norm_text[max(0, m.start() - 25) : m.start()]
        for sep in (".", ",", ";", "-", "\n", "|"):
            if sep in prefix:
                prefix = prefix.rsplit(sep, 1)[-1]
        if not _NEGATION_CLAUSE_RE.search(prefix):
            return True
    return False


def _has_negated_balcony(norm_text: str) -> bool:
    """Returns True if balcony/loggia/terrace is explicitly negated (e.g. 'bez balkóna', 'nemá balkón')."""
    return bool(
        re.search(
            r"\b(?:bez|nema|nie\s+je)\s+(?:balkon\w*|lodzi\w*|loggi\w*|teras\w*)",
            norm_text,
            re.IGNORECASE,
        )
    )


_EURO_AMOUNT_RE = re.compile(
    r"(?<!\d)(\d{1,2}[. \t\xa0]\d{3}|\d{2,4})\s*(?:€|eur\b|e\b|,-)",
    re.IGNORECASE,
)

_DATE_RE = re.compile(r"\b(\d{1,2}\.\s*\d{1,2}\.\s*202\d)\b")
_ONE_AND_HALF_RE = re.compile(r"\b1[,.]5\s*[-.]?\s*izb", re.IGNORECASE)
_WORD_ROOM_MAP = [
    (re.compile(r"\bjednoizb\w*", re.IGNORECASE), 1),
    (re.compile(r"\bdvojizb\w*", re.IGNORECASE), 2),
    (re.compile(r"\btrojizb\w*", re.IGNORECASE), 3),
    (re.compile(r"\bstvorizb\w*", re.IGNORECASE), 4),
]


def extract_candidate_euro_amounts(text: str, base_price: int = 0) -> list[int]:
    """Extracts unique euro amounts mentioned in text for dynamic Jev choice options."""
    norm = strip_accents(normalize_text(text).lower())
    found = []
    for m in _EURO_AMOUNT_RE.finditer(norm):
        raw_val = re.sub(r"[^\d]", "", m.group(1))
        if raw_val:
            val = int(raw_val)
            if 15 <= val <= 4000 and val not in found:
                found.append(val)
    return found[:8]


def extract_deterministic_features(
    title: str,
    description: str,
    price: int = 0,
    location: str = "",
    source: str = "",
) -> dict:
    """Layer 1: Extracts 100% deterministic facts from Slovak text using regexes."""
    raw_combined = f"{title or ''} {description or ''}"
    norm_title = strip_accents(normalize_text(title).lower())
    norm_desc = strip_accents(normalize_text(description).lower())
    norm_all = f"{norm_title} {norm_desc}"

    # 1. Room count & Slovak subtype
    is_1_5 = bool(_ONE_AND_HALF_RE.search(norm_all))
    room_cnt = extract_room_count(title or "", description or "")
    if room_cnt is None and not is_1_5:
        for rx, cnt in _WORD_ROOM_MAP:
            if rx.search(norm_all):
                room_cnt = cnt
                break

    # 2. Area & Floor
    area_m2 = extract_area(title or "", description or "")
    if area_m2 is None:
        for m in re.finditer(r"(?<![\d,.])(\d{2,3}(?:[.,]\d{1,2})?)\s*m\s*[2²]", norm_all):
            val = float(m.group(1).replace(",", "."))
            if 18 <= val <= 350:
                prefix = norm_all[max(0, m.start() - 25) : m.start()]
                if not any(k in prefix for k in ("balkon", "lodzi", "teras", "pivnic", "komor")):
                    area_m2 = val
                    break
    floor = extract_floor(title or "", description or "")
    if floor is None and re.search(r"\bprizem(?:ie|i|ia|im)?\b", norm_all):
        floor = 1

    # 3. Neighborhood & Canonical Street (pure official street name from OSM nitra_streets.json, no 'ЖК')
    neighborhood = detect_neighborhood(title or "", description or "", location or "")
    _, streets = get_listing_streets_and_districts(title or "", description or "", location or "")

    street_canonical = None
    street_label = None
    lat = None
    lon = None
    if streets:
        s_first = sorted(streets)[0]
        s_info = get_street_info(s_first)
        if s_info:
            street_canonical = s_info["name"]
            if not neighborhood and s_info.get("neighborhood"):
                neighborhood = s_info["neighborhood"]
            lat = s_info.get("lat")
            lon = s_info.get("lon")
        else:
            street_canonical = s_first.title()

        if s_first in STREET_DISPLAY_NAMES:
            street_label = STREET_DISPLAY_NAMES[s_first]
        elif street_canonical:
            if any(
                w in street_canonical.lower()
                for w in ("námestie", "nábrežie", "trieda", "palánok", "dolina")
            ):
                street_label = street_canonical
            else:
                street_label = f"ул. {street_canonical}"

    # 4. Unambiguous amenities (with negation guards)
    # On Spolubyvanie, 'balkon/terasa' is a single site checkbox meaning 'balcony or terrace' — don't emit both
    norm_for_amenities = re.sub(r"\bbalkon\s*/\s*terasa\b", "balkon", norm_all)
    amenities = []
    for key, rx in _AMENITY_PATTERNS.items():
        if _has_positive_amenity(rx, norm_for_amenities):
            amenities.append(key)
    balcony_negated = _has_negated_balcony(norm_all) and not any(
        k in amenities for k in ("balcony", "loggia", "terrace")
    )

    # 5. Move-in date
    date_match = _DATE_RE.search(raw_combined)
    move_in_date = date_match.group(1).replace(" ", "") if date_match else None
    immediate_kw = bool(
        re.search(r"\b(?:ihned|okamzite|volny\s+ihned|k\s+dispozicii\s+ihned)\b", norm_all)
    )

    # 6. Candidate euro amounts for Jev
    candidate_amounts = extract_candidate_euro_amounts(raw_combined, price)

    # 7. Rule-based fallback signals
    util_fallback = "unknown"
    util_amount_fallback = None
    m_util_extra = (
        re.search(
            r"(?:\+|plus|mesacne)\s*(\d{2,3})\s*(?:,-)?\s*(?:€|eur|e\b)\s*(?:/\s*mes\w*\s*)?(?:/\s*)?(?:za\s+|su\s+)?(?:energi|zalohov)",
            norm_all,
        )
        or re.search(
            r"(?:energi\w*|zalohov\w*\s+platb\w*)\s*(?:su|cca|vo\s+vyske|\+|:|/|-|\()?[\s/]*(\d{2,3})\s*(?:,-)?\s*(?:€|eur|e\b)",
            norm_all,
        )
        or re.search(
            r"(\d{2,3})\s*(?:,-)?\s*(?:€|eur|e\b)\s*(?:/\s*)?(?:mes\w*\s*)?(?:su\s+|za\s+)?(?:energi\w*|zalohov\w*\s+platb\w*)",
            norm_all,
        )
    )
    if m_util_extra:
        amt = int(m_util_extra.group(1))
        if 15 <= amt <= 400:
            util_fallback = "extra"
            util_amount_fallback = amt
    if util_fallback == "unknown":
        if re.search(
            r"\b(?:vratane\s+energi\w*|energie\s+v\s+cene|s\s+energiami|v\s+cene\s+su\s+energie|komplet\s+s\s+energiami)\b",
            norm_all,
        ):
            util_fallback = "included"
        elif re.search(r"(?:\+\s*energie|plus\s+energie|energie\s+sa\s+platia\s+zvlast)", norm_all):
            util_fallback = "extra_unspecified"

    # Deposit fallback
    dep_fallback = "unknown"
    dep_amount_fallback = None
    if re.search(r"\b(?:bez\s+depozitu|bez\s+kaucie|bez\s+zalohy)\b", norm_all):
        dep_fallback = "none"
    else:
        m_dep = re.search(
            r"(?:depozit|kauci[au]|vratn[ay]\s+depozit|zabezpek[au])\D{0,25}?(\d{3,4})\s*(?:€|eur)",
            norm_all,
        )
        if m_dep:
            dep_fallback = "custom"
            dep_amount_fallback = int(m_dep.group(1))
        elif re.search(
            r"(?:(?:depozit|kauci\w*)\D{0,25}?(?:vo\s+vyske\s+)?(?:2|dvoj)\s*[-.]?\s*mesacn\w*|\b(?:2|dvoj)\s*[-.]?\s*mesacn\w*\s+(?:depozit|kauci\w*|najm\w*))",
            norm_all,
        ):
            dep_fallback = "2_months"
            dep_amount_fallback = (price * 2) if price > 0 else None
        elif re.search(
            r"(?:(?:depozit|kauci\w*)\D{0,25}?(?:vo\s+vyske\s+)?(?:1|jedno)\s*[-.]?\s*mesacn\w*|\b(?:1|jedno)\s*[-.]?\s*mesacn\w*\s+(?:depozit|kauci\w*|najm\w*))",
            norm_all,
        ):
            dep_fallback = "1_month"
            dep_amount_fallback = price if price > 0 else None

    # Furnished fallback
    furn_fallback = "unknown"
    if re.search(r"\b(?:nezariaden\w*|bez\s+nabytku|holobyt)\b", norm_all):
        furn_fallback = "unfurnished"
    elif re.search(r"\b(?:ciastocne\s+zariaden\w*|zariaden\w*\s+okrem\s+postel)\b", norm_all):
        furn_fallback = "partial"
    elif re.search(r"\b(?:kompletne\s+zariaden\w*|plne\s+zariaden\w*|zariaden[yia]\b)", norm_all):
        furn_fallback = "full"

    # Condition fallback
    cond_fallback = "unknown"
    if re.search(r"\bnovostavb\w*\b", norm_all):
        cond_fallback = "new_build"
    elif re.search(r"\b(?:rekonstrukci\w*|zrekonstruovan\w*|preroben\w*)\b", norm_all):
        cond_fallback = "renovated"
    elif re.search(r"\bpovodn\w*\s+stav\w*\b", norm_all):
        cond_fallback = "original"

    # Pets fallback
    pets_fallback = "unknown"
    if re.search(
        r"\b(?:bez\s+zvierat|bez\s+domacich\s+zvierat|zvierata\s+nie\s+su\s+povolene|nie\s+zvierata)\b",
        norm_all,
    ):
        pets_fallback = "forbidden"
    elif re.search(
        r"\b(?:zvierata\s+povolene|so\s+zvieratom|psik\s+povoleny|domace\s+zvierata\s+vitane|male\s+zviera\s+povolene)\b",
        norm_all,
    ):
        pets_fallback = "allowed"

    # Gender fallback
    gender_fallback = "any"
    if re.search(
        r"\b(?:len\s+pre\s+zen\w*|pre\s+zenu|pre\s+dievca|pre\s+studentk\w*|iba\s+zeny|iba\s+dievcata|spolubyvajucu)\b",
        norm_all,
    ):
        gender_fallback = "female"
    elif re.search(
        r"\b(?:len\s+pre\s+muz\w*|pre\s+muza|pre\s+chlapca|iba\s+muzi|iba\s+chlapci)\b",
        norm_all,
    ):
        gender_fallback = "male"

    # Parking fallback
    # Strip generic Spolubyvanie checkbox 'parkovanie/garaz' when detecting real private garage / dedicated spot
    spolu_author_text = (
        re.split(r"(?:ponuka pre\s*:|poziadavka\s*:|popis bytu\s*:)", norm_desc, maxsplit=1)[0]
        if source == "spolubyvanie"
        else norm_all
    )
    has_spolu_parking_checkbox = source == "spolubyvanie" and bool(
        re.search(r"\bparkovanie\s*/\s*garaz\b", norm_desc)
    )
    parking_text = spolu_author_text if source == "spolubyvanie" else norm_all
    parking_fallback = "unknown"
    if re.search(r"\b(?:garaz\w*)\b", parking_text) and not re.search(r"^prenajom\s+garaz", norm_title):
        parking_fallback = "garage"
    elif re.search(
        r"\b(?:parkovacie\s+miesto\s+v\s+cene|vlastne\s+parkovacie\s+miesto|vyhradene\s+parkov\w*)\b",
        parking_text,
    ):
        parking_fallback = "dedicated_included"
    elif re.search(
        r"\b(?:bezplatne\s+parkovanie|verejne\s+parkovanie|parkovanie\s+pred\s+domom)\b",
        parking_text,
    ) or has_spolu_parking_checkbox:
        parking_fallback = "public_free"

    # Building type fallback (apartment_building vs unit_in_house vs whole_house)
    building_type_fb = "apartment_building"
    has_rd_metaphor = bool(
        re.search(
            r"(?:ako\s+v\s+rodinnom\s+dome|vyhlad\w*\s+na\s+rodinne\s+domy|stvrt\w*\s+rodinnych\s+domov|zastavb\w*\s+rodinnych\s+domov)",
            norm_all,
        )
    )
    if not has_rd_metaphor:
        if re.search(
            r"(?:\b(?:byt\w*|gar[sz]onk\w*|poschod\w*|izb\w*|apartman\w*|jednotk\w*|cast\w*|prizem\w*)\s+(?:v|vo)\s+rodinnom\s+dome\b|\bv\s+rodinnom\s+dome\b|\bdomcek\s+vo\s+dvore\b)",
            norm_all,
        ):
            building_type_fb = "unit_in_house"
        elif re.search(
            r"\b(?:prenajom\s+rodinneho\s+domu|cely\s+rodinny\s+dom|rodinny\s+dom\s+na\s+prenajom)\b",
            norm_all,
        ):
            building_type_fb = "whole_house"

    # Room vs Bed-spot fallback
    room_or_spot_fb = "unknown"
    room_walkthrough_fb = None
    if re.search(r"\bnepriechodn\w*\b", norm_all):
        room_walkthrough_fb = "room_non_walkthrough"
    elif re.search(r"\bpriechodn\w*\b", norm_all):
        room_walkthrough_fb = "room_walkthrough"

    is_whole_flat_title = bool(
        re.search(r"\b(?:[1-6]\s*[-.]?\s*izb\w*\s+byt|gar[sz]onk|prenajom\s+bytu)\b", norm_title)
    )
    if re.search(
        r"(?:\b[234]\s*l\s*izb|\bv\s*[234]\s*[-.]?\s*lozkov\w*\s+izb|\bdvojlozkov\w*\s+izb|\btrojlozkov\w*\s+izb|\b1\s+miesto\s+v\s+izb|\blozk[oa]\s+v\s+izb|\bpostel\s+v\s+zdielan)",
        norm_all,
    ):
        room_or_spot_fb = "bed_in_room"
    elif not is_whole_flat_title and (
        source == "spolubyvanie"
        or re.search(
            r"(?:\b1\s*l\s*izb|\bprenajom\s+izby|\bizba\s+v\s+\d|\bprenajmem\s+(?:velku\s+|peknu\s+|samostatnu\s+|nepriechodnu\s+|zariadenu\s+)?izbu|\bvolna\s+(?:velka\s+|samostatna\s+|nepriechodna\s+)?izba|\bizba\s+na\s+prenajom|\bsamostatn[au]\s+(?:nepriechodn[au]\s+)?izb[au])",
            norm_all,
        )
    ):
        if not re.search(r"\b(?:cely\s+byt|celeho\s+bytu)\b", norm_all):
            room_or_spot_fb = "separate_room"

    # Extract explicit room area if stated near 'izba' (e.g. 'izba (19m2)', 'izba 18m2')
    room_area_m2 = None
    m_room_area = re.search(r"\bizb[aouy]\b[^.\n]{0,25}?(\d{2})\s*m\s*[2²]", norm_all)
    if m_room_area:
        ra = int(m_room_area.group(1))
        if 10 <= ra <= 38:
            room_area_m2 = ra

    # Short-term / daily / weekend-only rental detector (must NOT trigger on normal monthly listings
    # that merely mention an optional daily rate for external students alongside a monthly rent)
    has_monthly_signal = bool(
        re.search(r"\b(?:mesiac\w*|mesacn\w*|/\s*mes\b|denneho\s+studia)\b", norm_all)
    )
    has_daily_or_weekend_signal = bool(
        re.search(
            r"(?:\bna\s+den\b|/\s*den\b|\bza\s+den\b|\bna\s+noc\b|/\s*noc\b|\bza\s+noc\b|\bvikendov\w*\s+vyucov|\btyzdennych\s+blokov|\biba\s+kratkodob|\blen\s+kratkodob)",
            norm_all,
        )
    )
    is_short_term_fb = (
        (has_daily_or_weekend_signal and not has_monthly_signal)
        or (
            0 < (price or 0) < 80
            and bool(re.search(r"\b(?:externe\w*|dialkov\w*|kratkodob\w*|vikend\w*|na\s+den|na\s+noc)\b", norm_all))
        )
    )

    return {
        "is_1_5": is_1_5,
        "room_count": room_cnt,
        "area_m2": int(round(area_m2)) if area_m2 else None,
        "room_area_m2": room_area_m2,
        "floor": floor,
        "neighborhood": neighborhood,
        "street": street_canonical,
        "street_label": street_label,
        "lat": lat,
        "lon": lon,
        "amenities": amenities,
        "balcony_negated": balcony_negated,
        "move_in_date": move_in_date,
        "immediate_kw": immediate_kw,
        "candidate_amounts": candidate_amounts,
        "norm_all": norm_all,
        "spolu_parking_checkbox_only": (
            has_spolu_parking_checkbox
            and not bool(re.search(r"\b(?:parkov\w*|garaz\w*)\b", spolu_author_text))
        ),
        "fallbacks": {
            "classification": (
                "spam"
                if (
                    re.search(
                        r"\b(?:predam|predame|na\s+predaj|nabytok\s+do\s+detskej)\b", norm_all
                    )
                    or (
                        re.search(r"\b(?:detska\s+izba|decka\s+izba|nabytok|interierove\s+dvere)\b", norm_title)
                        and not re.search(r"\b(?:byt\w*|prenajom|prenajmem|podnajom)\b", norm_title)
                    )
                )
                else "demand"
                if (
                    is_demand_listing(title or "", description or "")
                    or re.search(
                        r"\bhladam(?:e)?\s+(?:miesto|ubytovanie|byvanie|izbu|podnajom)\b", norm_all
                    )
                )
                else "short_term"
                if is_short_term_fb
                else "offer"
            ),
            "building_type": building_type_fb,
            "utilities": util_fallback,
            "utilities_amount": util_amount_fallback,
            "deposit": dep_fallback,
            "deposit_amount": dep_amount_fallback,
            "furnished": furn_fallback,
            "condition": cond_fallback,
            "pets": pets_fallback,
            "gender": gender_fallback,
            "parking": parking_fallback,
            "room_or_spot": room_or_spot_fb,
            "room_walkthrough": room_walkthrough_fb,
            "students_ok": bool(re.search(r"\bstudent\w*\b", norm_all)),
            "couples_ok": bool(re.search(r"\b(?:pre\s+par|aj\s+pre\s+par)\b", norm_all)),
            "non_smokers_only": bool(re.search(r"\b(?:nefajciar\w*|bez\s+fajcenia)\b", norm_all)),
        },
    }


# ── Layer 2: TypeSafe AI (Jev) `/v1/systemone` Client ────────────────

def _extract_jev_choice(answers: dict, key: str, min_confidence: float = 0.55) -> str | None:
    """Safely extracts the selected choice from Jev's response with confidence gating."""
    ans = answers.get(key)
    if not isinstance(ans, dict):
        return None
    selected = ans.get("choice") or ans.get("selected")
    probs = ans.get("probabilities") or {}
    if not selected and probs and isinstance(probs, dict):
        selected = max(probs, key=probs.get)
    conf = ans.get("confidence")
    if conf is None and probs and selected in probs:
        conf = probs[selected]
    if conf is not None and float(conf) < min_confidence:
        return None
    return selected


def _extract_jev_noul(answers: dict, key: str, threshold: float = 0.72) -> bool:
    """Safely extracts a boolean decision from a Jev `noul` probability."""
    ans = answers.get(key)
    if isinstance(ans, (int, float)):
        return float(ans) >= threshold
    if isinstance(ans, dict):
        val = ans.get("noul")
        if val is None:
            val = ans.get("true", ans.get("probability", 0.0))
        try:
            return float(val) >= threshold
        except (TypeError, ValueError):
            return False
    return False


async def call_jev_classifier(
    title: str,
    description: str,
    price: int,
    candidate_amounts: list[int],
) -> dict | None:
    """Calls TypeSafe AI's Jev model (`POST /v1/systemone`) with rich Slovak real-estate context."""
    api_key = config.TYPESAFE_API_KEY
    if not api_key:
        return None

    # Build dynamic criteria for utilities using candidate euro numbers found on the page
    utilities_criteria = {
        "included": (
            "Utilities/energy bills (energie) are included in the stated rental price AND no separate euro "
            "amount for utilities is mentioned (vrátane energií, energie v cene)."
        ),
        "extra_unspecified": (
            "Utilities/energy bills (energie) are paid separately on top of rent, but no exact euro amount "
            "is specified (+ energie, energie sa platia zvlášť)."
        ),
        "unknown": "Utilities/energy bills are not mentioned in the listing.",
    }
    for amt in candidate_amounts:
        if amt != price and 15 <= amt <= 400:
            utilities_criteria[f"extra_{amt}"] = (
                f"Monthly utilities/energy bills (energie / zálohové platby) are explicitly stated as {amt} € "
                f"per month (either added on top of base rent '+ {amt} € energie' or broken down inside the total price)."
            )

    # Build dynamic criteria for deposit using candidate euro numbers found on the page
    deposit_criteria = {
        "none": "Explicitly states no security deposit is required (bez depozitu, bez kaucie).",
        "1_month": "Security deposit (depozit / kaucia) is equal to 1 month's rent (1-mesačný nájom).",
        "2_months": "Security deposit (depozit / kaucia) is equal to 2 months' rent (2-mesačný nájom).",
        "3_months": "Security deposit (depozit / kaucia) is equal to 3 months' rent (3-mesačný nájom).",
        "unknown": "Security deposit (depozit / kaucia) is not mentioned in the listing.",
    }
    for amt in candidate_amounts:
        if amt >= 100:
            deposit_criteria[f"amount_{amt}"] = (
                f"Security deposit (depozit / vratná kaucia / zábezpeka) is explicitly {amt} €."
            )

    payload = {
        "model": getattr(config, "JEV_MODEL", "jev-latest") or "jev-latest",
        "state": {
            "title": (title or "").strip(),
            "listed_price_eur": price,
            "description": (description or "").strip()[:2500],
        },
        "questions": {
            "classification": {
                "type": "choice",
                "instructions": (
                    "Classify the true intent of this Slovak ad. Always check the description text: "
                    "on spolubyvanie.sk, students looking for a room often leave the default title 'Ponúkam 1 miesto' "
                    "while writing 'Hľadám podnájom / hľadám miesto na bývanie' in the description ('demand'). "
                    "Ads offering ONLY daily, nightly, or weekend accommodation (e.g. '20 eur na deň', 'počas víkendových vyučovaní', "
                    "'len pre študentov externého štúdia', hotel/penzión) with NO regular monthly rental option are 'short_term' — "
                    "however, if an ad offers regular monthly rent (e.g. '145 eur/mesiac pre denné štúdium') and merely mentions "
                    "an extra daily option for part-time students, it is a regular 'offer'. "
                    "Ads selling furniture or goods ('Predám detskú izbu / nábytok / posteľ / skriňu / dvere') are 'spam', "
                    "whereas a 3-room apartment for rent that mentions 'detská izba' as one of its rooms is an 'offer'."
                ),
                "criteria": {
                    "offer": "Offering a real residential apartment, house, room, or bed-spot for regular monthly long-term rent (prenájom, ponúkam bývanie).",
                    "short_term": "Offering ONLY short-term, daily, nightly, or weekend-only stays (na deň, na noc, víkendové vyučovanie, týždenné bloky, hotel/penzión) with no standard monthly rent.",
                    "demand": "A tenant/student looking or searching for a place/room to rent (hľadám podnájom/byt/izbu/miesto na bývanie).",
                    "spam": "Selling furniture (detská izba, posteľ, skrine, predám), property for sale, commercial ad, or gibberish.",
                },
            },
            "property_kind": {
                "type": "choice",
                "instructions": "What exact type of property is being rented out?",
                "criteria": {
                    "room_non_walkthrough": "A private, non-walkthrough single room in a shared flat/house (samostatná nepriechodná izba, 1L izba).",
                    "room_walkthrough": "A walkthrough room in a shared flat/house (priechodná izba).",
                    "bed_in_room": "A bed or shared spot inside a room with another roommate (1 miesto v 2-lôžkovej izbe, 2L/3L izba, lôžko v zdieľanej izbe).",
                    "studio": "A studio flat / garsónka (garzónka, garsónka).",
                    "apartment": "A whole 1-room, 2-room, 3-room, or larger apartment (celý byt na prenájom).",
                    "house": "An entire house or family home (celý rodinný dom).",
                    "commercial": "Office, retail, warehouse, salon, or business space (kancelária, obchodný priestor, sklad).",
                    "garage": "A standalone garage or parking spot only (garáž, parkovacie miesto).",
                },
            },
            "room_or_spot": {
                "type": "choice",
                "instructions": (
                    "Determine whether the tenant is renting an entire apartment/house, a whole private room to themselves, "
                    "or just a bed/spot inside a shared room. Note: on spolubyvanie.sk, 'Ponúkam 1 miesto/1L izba' means a "
                    "1-bed private room ('separate_room') UNLESS the description states 'v 2-lôžkovej izbe' / 'spolubývajúcu do izby'. "
                    "Conversely, '2L izba', '3L izba', or '1 miesto v 2-lôžkovej izbe' means a bed/spot inside a shared room ('bed_in_room')."
                ),
                "criteria": {
                    "whole_unit": "Renting an entire independent apartment, studio (garsónka), or house (celý byt, garsónka, rodinný dom).",
                    "separate_room": "Renting an entire private/separate room in a shared flat or house (samostatná izba, nepriechodná izba, priechodná izba, 1L izba).",
                    "bed_in_room": "Renting only a bed or spot inside a room shared with another roommate (miesto v 2-lôžkovej izbe, 2L/3L izba, lôžko v izbe).",
                },
            },
            "price_scope": {
                "type": "choice",
                "instructions": (
                    "Determine whether the listed price ({listed_price_eur} €) is the total rental price "
                    "for the entire property, or if it is a price per person, per student, or per bed. "
                    "For example, if an ad for a 2/3/4-room flat lists 220 € or 250 € in the price box, but writes "
                    "'220 eur/osoba/mesiac' or 'vhodné pre 4 študentov', the listed price is 'per_person'."
                ),
                "criteria": {
                    "total_rent": "The listed price is the full monthly rent for the entire apartment, house, studio, or private room.",
                    "per_person": "The listed price is stated per person, per student, or per bed (za osobu, na osobu, za lôžko, pre jedného študenta), while the entire flat costs more or is shared among multiple people.",
                },
            },
            "building_type": {
                "type": "choice",
                "instructions": (
                    "In Nitra (especially Zobor, Krškany, Mlynárce, Dražovce, Šúdol, Kynek), landlords often rent out "
                    "a studio, 1-room/2-room apartment, floor, or room located INSIDE a private family house "
                    "('byt v rodinnom dome', 'garsónka v rodinnom dome', 'samostatná bytová jednotka v rodinnom dome', "
                    "'poschodie v rodinnom dome', 'izba v rodinnom dome', 'domček vo dvore'). Classify those as 'unit_in_house'. "
                    "Classify standard residential apartment buildings ('bytový dom', 'panelák', 'tehlový bytový dom', 'novostavba') "
                    "as 'apartment_building'. Classify renting an entire standalone house ('celý rodinný dom') as 'whole_house'. "
                    "Important: ignore marketing comparisons like 'pocit súkromia ako v rodinnom dome' or 'výhľad na rodinné domy' — "
                    "those are still 'apartment_building'."
                ),
                "criteria": {
                    "apartment_building": "Standard multi-unit apartment building or residential block (bytový dom, panelák, novostavba).",
                    "unit_in_house": "An apartment, studio, floor, or room located inside a private family house or courtyard house (byt/garsónka/poschodie/izba v rodinnom dome, domček vo dvore).",
                    "whole_house": "An entire standalone family house or townhouse rented as a whole (celý rodinný dom, vila).",
                },
            },
            "utilities": {
                "type": "choice",
                "instructions": (
                    "How are monthly utilities (energie / zálohové platby) billed? If the text states a specific "
                    "euro amount for utilities (e.g., '550 € + 120 € energie' or '670 € vrátane energií (550 € nájom + 120 € energie)'), "
                    "always select the matching 'extra_<amount>' option so we can record the exact utilities fee."
                ),
                "criteria": utilities_criteria,
            },
            "deposit": {
                "type": "choice",
                "instructions": "What is the required security deposit (depozit / vratná kaucia / zábezpeka)?",
                "criteria": deposit_criteria,
            },
            "furnished": {
                "type": "choice",
                "instructions": (
                    "Determine the furnishing level according to Slovak rental norms. In Slovakia, an 'unfurnished' "
                    "apartment ('nezariadený', 'bez nábytku', 'holobyt') still includes bathroom fixtures (sink, toilet, shower/tub), "
                    "a kitchen counter/stove ('kuchynská linka so spotrebičmi'), and sometimes a built-in hallway wardrobe "
                    "('vstavaná skriňa / rolldor') — if it has NO beds, sofa, or living room furniture, select 'unfurnished'. "
                    "Select 'partial' ('čiastočne zariadený') when it has some furniture/appliances but explicitly lacks key "
                    "sleeping/living items (e.g., 'zariadený okrem postele / sedačky' or an unfurnished bedroom). "
                    "Select 'full' ('kompletne / plne zariadený', 'zariadený') when it is move-in ready with sleeping furniture "
                    "(bed/sofa), storage, and basic appliances (fridge, washing machine)."
                ),
                "criteria": {
                    "full": "Fully furnished and move-in ready with bed/sofa, storage furniture, and appliances (kompletne / plne zariadený).",
                    "partial": "Partially furnished — has some furniture/appliances but missing a bed, sofa, or second room furniture (čiastočne zariadený).",
                    "unfurnished": "Unfurnished — no beds or living furniture; only bathroom fixtures, kitchen cabinets/stove, or built-in closet (nezariadený, bez nábytku, holobyt).",
                    "unknown": "Furnishing state is not mentioned in the text.",
                },
            },
            "condition": {
                "type": "choice",
                "instructions": "What is the building/renovation condition of the property?",
                "criteria": {
                    "new_build": "New build / newly constructed building (novostavba).",
                    "renovated": "Renovated or reconstructed (po rekonštrukcii, prerobený).",
                    "original": "Original unrenovated condition (pôvodný stav).",
                    "unknown": "Condition is not mentioned.",
                },
            },
            "parking": {
                "type": "choice",
                "instructions": (
                    "What parking arrangement is mentioned for this residential property? "
                    "Note: on spolubyvanie.sk, the generic site checkbox 'Popis bytu: ... | parkovanie/garáž' "
                    "only means general/street parking near the building ('public_free'), NOT a dedicated private parking spot included in rent."
                ),
                "criteria": {
                    "dedicated_included": "Dedicated private parking spot or garage is included in the rent (vlastné/vyhradené parkovacie miesto v cene).",
                    "dedicated_paid": "Dedicated parking spot or garage available for an extra fee.",
                    "public_free": "Free or public street/outdoor parking near the building (bezproblémové / verejné parkovanie).",
                    "unknown": "Parking is not mentioned.",
                },
            },
            "availability": {
                "type": "choice",
                "instructions": "When is the property available for move-in (voľný)?",
                "criteria": {
                    "immediately": "Available immediately (voľný ihneď, okamžite k dispozícii).",
                    "from_date": "Available starting from a specific date or month.",
                    "by_agreement": "Available by mutual agreement (po dohode).",
                    "unknown": "Move-in availability is not mentioned.",
                },
            },
            "pets": {
                "type": "choice",
                "instructions": "Are pets (domáce zvieratá / pes / mačka) allowed?",
                "criteria": {
                    "allowed": "Pets are explicitly allowed or welcome (zvieratá povolené, so zvieratkom).",
                    "forbidden": "Pets are forbidden (bez zvierat, zvieratá nie sú povolené).",
                    "unknown": "Pet policy is not mentioned.",
                },
            },
            "gender": {
                "type": "choice",
                "instructions": "Does the listing restrict tenants to a specific gender?",
                "criteria": {
                    "female": "Strictly for women/girls/female students only (len pre ženu, dievča, študentku).",
                    "male": "Strictly for men/guys/male students only (len pre muža, chlapca, študenta).",
                    "any": "Open to any gender, couples, or no gender restriction stated.",
                },
            },
            "students_ok": {
                "type": "noul",
                "instructions": "The listing explicitly mentions that students are welcome (vhodné pre študentov / študentky).",
            },
            "couples_ok": {
                "type": "noul",
                "instructions": "The listing explicitly mentions that couples are welcome (vhodné pre pár / dvojicu).",
            },
            "non_smokers_only": {
                "type": "noul",
                "instructions": "The listing explicitly requires non-smokers only (nefajčiari, nefajčiarsky byt).",
            },
        },
    }

    headers = {
        "Content-Type": "application/json",
        "Authorization": f"Bearer {api_key}",
    }

    for attempt in range(1, 3):
        try:
            async with httpx.AsyncClient(timeout=15.0) as client:
                resp = await client.post(JEV_API_URL, headers=headers, json=payload)
                if resp.status_code != 200:
                    logger.error(
                        f"Jev API error (attempt {attempt}/2): HTTP {resp.status_code} - {resp.text[:300]}"
                    )
                    if attempt < 2:
                        await asyncio.sleep(0.8)
                        continue
                    return None

                data = resp.json()
                answers = data.get("answers") or data.get("results") or data
                if not isinstance(answers, dict):
                    return None

                return {
                    "classification": _extract_jev_choice(answers, "classification", 0.50),
                    "property_kind": _extract_jev_choice(answers, "property_kind", 0.50),
                    "room_or_spot": _extract_jev_choice(answers, "room_or_spot", 0.50),
                    "price_scope": _extract_jev_choice(answers, "price_scope", 0.50),
                    "building_type": _extract_jev_choice(answers, "building_type", 0.55),
                    "utilities": _extract_jev_choice(answers, "utilities", 0.55),
                    "deposit": _extract_jev_choice(answers, "deposit", 0.55),
                    "furnished": _extract_jev_choice(answers, "furnished", 0.60),
                    "condition": _extract_jev_choice(answers, "condition", 0.60),
                    "parking": _extract_jev_choice(answers, "parking", 0.60),
                    "availability": _extract_jev_choice(answers, "availability", 0.60),
                    "pets": _extract_jev_choice(answers, "pets", 0.60),
                    "gender": _extract_jev_choice(answers, "gender", 0.60),
                    "students_ok": _extract_jev_noul(answers, "students_ok", 0.72),
                    "couples_ok": _extract_jev_noul(answers, "couples_ok", 0.72),
                    "non_smokers_only": _extract_jev_noul(answers, "non_smokers_only", 0.72),
                }
        except Exception as e:
            logger.error(f"Exception calling Jev API (attempt {attempt}/2): {e}")
            if attempt < 2:
                await asyncio.sleep(0.8)
    return None


# ── Layer 3: Merge Tags & Stitch Localized Title / Description ───────

def merge_tags(det: dict, jev: dict | None, price: int, source: str = "") -> dict:
    """Combines Layer 1 deterministic features with Layer 2 Jev decisions."""
    fb = det["fallbacks"]
    jev = jev or {}

    classification = jev.get("classification") or fb["classification"] or "offer"
    if fb["classification"] == "short_term" and classification == "offer":
        classification = "short_term"

    property_kind = jev.get("property_kind")
    jev_ros = jev.get("room_or_spot")
    fb_ros = fb.get("room_or_spot")
    room_or_spot = jev_ros if jev_ros and jev_ros != "unknown" else fb_ros

    room_cnt = det["room_count"]
    is_1_5 = det["is_1_5"]

    # Determine canonical subtype & DB housing_type
    room_layout = "unknown"
    if property_kind in ("commercial", "garage"):
        subtype = property_kind
        db_housing_type = property_kind
    elif room_or_spot == "bed_in_room" or property_kind == "bed_in_room":
        subtype = "bed_in_room"
        db_housing_type = "shared"
    elif room_or_spot == "separate_room" or (
        room_or_spot != "whole_unit"
        and property_kind in ("room_non_walkthrough", "room_walkthrough")
    ):
        if fb.get("room_walkthrough") == "room_non_walkthrough":
            room_layout = "non_walkthrough"
        elif (
            fb.get("room_walkthrough") == "room_walkthrough"
            or property_kind == "room_walkthrough"
        ):
            room_layout = "walkthrough"
        subtype = "room"
        db_housing_type = "room"
    elif room_cnt == 0 or property_kind == "studio":
        subtype = "garsonka"
        db_housing_type = "studio"
    elif is_1_5:
        subtype = "1_5_izb"
        db_housing_type = "studio"
    elif room_cnt == 1:
        subtype = "1_izb"
        db_housing_type = "studio"
    elif room_cnt == 2:
        subtype = "2_izb"
        db_housing_type = "apartment"
    elif room_cnt == 3:
        subtype = "3_izb"
        db_housing_type = "apartment"
    elif room_cnt == 4:
        subtype = "4_izb"
        db_housing_type = "apartment"
    elif room_cnt and room_cnt >= 5:
        subtype = "5_plus_izb"
        db_housing_type = "apartment"
    elif property_kind == "house":
        subtype = "house"
        db_housing_type = "apartment"
    else:
        subtype = "apartment_generic"
        db_housing_type = "apartment"

    # Determine building_type ('apartment_building' | 'unit_in_house' | 'whole_house')
    jev_bt = jev.get("building_type")
    if subtype == "house":
        building_type = "whole_house"
    elif jev_bt in ("apartment_building", "unit_in_house", "whole_house"):
        building_type = jev_bt
    else:
        building_type = fb["building_type"]

    # Rooms total for PostgreSQL (NULL for rooms/shared/commercial/garage)
    rooms_total = None if db_housing_type in ("room", "shared", "commercial", "garage") else room_cnt

    # Utilities & 3-field Financial Decomposition (base_rent, utilities_fee, total_monthly_price)
    jev_util = jev.get("utilities")
    util_status = "unknown"
    util_amount = None
    if jev_util and jev_util != "unknown":
        if jev_util == "included":
            util_status = "included"
            if fb["utilities_amount"]:
                util_amount = fb["utilities_amount"]
        elif jev_util == "extra_unspecified":
            util_status = "extra_unspecified"
            if fb["utilities_amount"]:
                util_status = "extra"
                util_amount = fb["utilities_amount"]
        elif jev_util.startswith("extra_"):
            try:
                util_amount = int(jev_util.split("_", 1)[1])
                util_status = "extra"
            except ValueError:
                util_status = "extra_unspecified"
    else:
        util_status = fb["utilities"]
        util_amount = fb["utilities_amount"]

    # Recover base price from text if scraper listed 0 or 1 EUR ('Cena: V texte' / 'Dohodou')
    effective_listed_price = price or 0
    if effective_listed_price <= 10 and det["candidate_amounts"]:
        rent_cands = [
            a
            for a in det["candidate_amounts"]
            if a != util_amount and (120 <= a <= 2500)
        ]
        if rent_cands:
            effective_listed_price = rent_cands[0]

    # Sanity guard & JEV price_scope: detect "price per person" / "per student" masquerading as whole apartment rent
    norm_all = det.get("norm_all", "")
    jev_price_scope = jev.get("price_scope")

    is_per_person_indicated = (jev_price_scope == "per_person") or (
        subtype in ("2_izb", "3_izb", "4_izb", "5_plus_izb")
        and effective_listed_price < 450
        and any(
            k in norm_all
            for k in (
                "osoba/mesiac",
                "osoba / mesiac",
                "za osobu",
                "na osobu",
                "za studenta",
                "na studenta",
                "pre studentov",
                "pre 1 studenta",
                "partiu",
                "lozka",
                "lozko",
            )
        )
    )

    if is_per_person_indicated:
        # Check if the description provides the full whole-apartment price (e.g. 'Byt je pre štyroch/ 220 eur/ osoba/ mesiac alebo 880eur/ mesiac')
        m_full = re.search(
            r"(?:cena|prenajom|najom|najomne|alebo|spolu|cely\s+byt\s+(?:za)?|komplet\s+za)\D{0,20}?(\d{1,2}[. \t\xa0]\d{3}|\d{3,4})\s*(?:eur|€)",
            norm_all,
        )
        if m_full:
            found_p = int(re.sub(r"[^\d]", "", m_full.group(1)))
            if found_p >= 450:
                effective_listed_price = found_p
        else:
            # If no full-flat price is provided, this is a student bed or shared spot, NOT an entire apartment
            subtype = "bed_in_room"
            db_housing_type = "shared"
            rooms_total = None
    elif subtype in ("2_izb", "3_izb", "4_izb", "5_plus_izb") and effective_listed_price < 450:
        # Fallback check if text explicitly has a higher full-flat price
        # (e.g. scraper grabbed a broken partial number like 200 instead of 1200)
        m_full = re.search(
            r"(?:cena|prenajom|najom|najomne|alebo|spolu|cely\s+byt\s+(?:za)?|komplet\s+za)\D{0,20}?(\d{1,2}[. \t\xa0]\d{3}|\d{3,4})\s*(?:eur|€)",
            norm_all,
        )
        if m_full:
            found_p = int(re.sub(r"[^\d]", "", m_full.group(1)))
            if found_p >= 450:
                effective_listed_price = found_p
        elif det.get("candidate_amounts"):
            valid_rents = [a for a in det["candidate_amounts"] if 450 <= a <= 3500]
            if valid_rents:
                effective_listed_price = valid_rents[0]

    base_rent = effective_listed_price
    utilities_fee = util_amount  # Strictly None (SQL NULL) when not stated as a number
    total_monthly_price = effective_listed_price if effective_listed_price > 0 else None

    if utilities_fee is not None and effective_listed_price > utilities_fee:
        diff_base = effective_listed_price - utilities_fee
        norm_all = det.get("norm_all", "")
        # Check if the text decomposes effective_listed_price = diff_base + utilities_fee
        # (e.g. listed_price = 670, text says '550 € + 120 € energie')
        is_already_total = (
            diff_base in det["candidate_amounts"]
            and diff_base != utilities_fee
            and diff_base >= 80
        ) or bool(
            re.search(
                rf"(?:spolu|celkom|celkova\s+cena|vratane\s+energi\w*)\D{{0,20}}?{effective_listed_price}\b|\b{effective_listed_price}\s*(?:€|eur)\s*vratane\s+energi",
                norm_all,
            )
        )
        if is_already_total:
            base_rent = diff_base
            total_monthly_price = effective_listed_price
            util_status = "extra"
        else:
            base_rent = effective_listed_price
            total_monthly_price = effective_listed_price + utilities_fee
            util_status = "extra"

    # Deposit resolution (use total_monthly_price or base_rent for 1_month / 2_months)
    jev_dep = jev.get("deposit")
    dep_status = "unknown"
    dep_amount = None
    ref_price = total_monthly_price or base_rent or price
    if jev_dep and jev_dep != "unknown":
        if jev_dep in ("none", "1_month", "2_months", "3_months"):
            dep_status = jev_dep
            mult = {"1_month": 1, "2_months": 2, "3_months": 3}.get(jev_dep)
            if mult and ref_price and ref_price > 0:
                dep_amount = ref_price * mult
        elif jev_dep.startswith("amount_"):
            try:
                dep_amount = int(jev_dep.split("_", 1)[1])
                if ref_price and ref_price > 0 and dep_amount in (ref_price, base_rent):
                    dep_status = "1_month"
                else:
                    dep_status = "custom"
            except ValueError:
                pass
    if dep_status == "unknown":
        dep_status = fb["deposit"]
        dep_amount = fb["deposit_amount"]

    # Furnished & Condition
    furnished = (
        jev.get("furnished") if jev.get("furnished") not in (None, "unknown") else fb["furnished"]
    )
    condition = (
        jev.get("condition") if jev.get("condition") not in (None, "unknown") else fb["condition"]
    )

    # Availability
    avail_jev = jev.get("availability")
    if det["move_in_date"]:
        availability = "from_date"
    elif det["immediate_kw"] or avail_jev == "immediately":
        availability = "immediately"
    elif avail_jev in ("by_agreement", "from_date"):
        availability = "by_agreement"
    else:
        availability = "unknown"

    # Pets & Gender
    pets = jev.get("pets") if jev.get("pets") not in (None, "unknown") else fb["pets"]
    gender = jev.get("gender") if jev.get("gender") not in (None, "any") else fb["gender"]

    # Amenities list (merge regex amenities + parking)
    amenities = list(det["amenities"])
    parking = jev.get("parking") if jev.get("parking") not in (None, "unknown") else fb["parking"]
    if det.get("spolu_parking_checkbox_only") and parking in ("dedicated_included", "garage"):
        parking = "public_free"
    if parking == "garage" and "garage" not in amenities:
        amenities.append("garage")
    elif parking == "dedicated_included" and "parking_included" not in amenities:
        amenities.append("parking_included")
    elif parking == "dedicated_paid" and "parking_paid" not in amenities:
        amenities.append("parking_paid")
    elif parking == "public_free" and "parking_free" not in amenities:
        amenities.append("parking_free")

    # Suitable / Tenant rules
    suitable = []
    if gender == "female":
        suitable.append("female_only")
    elif gender == "male":
        suitable.append("male_only")
    if jev.get("couples_ok") or fb["couples_ok"]:
        suitable.append("couples_ok")
    if jev.get("students_ok") or fb["students_ok"]:
        suitable.append("students_ok")
    if jev.get("non_smokers_only") or fb["non_smokers_only"]:
        suitable.append("non_smokers_only")
    if pets == "forbidden":
        suitable.append("no_pets")
    elif pets == "allowed":
        suitable.append("pets_allowed")

    resolved_area = (
        det.get("room_area_m2") or (det["area_m2"] if (det["area_m2"] or 0) <= 38 else None)
        if db_housing_type in ("room", "shared")
        else det["area_m2"]
    )

    return {
        "classification": classification,
        "price_scope": jev_price_scope or ("per_person" if is_per_person_indicated else "total_rent"),
        "housing_type": db_housing_type,
        "subtype": subtype,
        "room_layout": room_layout,
        "building_type": building_type,
        "rooms_total": rooms_total,
        "area_m2": resolved_area,
        "floor": det["floor"],
        "neighborhood": det["neighborhood"],
        "street": det["street"],
        "street_label": det["street_label"],
        "lat": det["lat"],
        "lon": det["lon"],
        "base_rent": base_rent if base_rent and base_rent > 0 else None,
        "utilities": util_status,
        "utilities_amount": utilities_fee,
        "total_monthly_price": total_monthly_price,
        "deposit": dep_status,
        "deposit_amount": dep_amount,
        "availability": availability,
        "move_in_date": det["move_in_date"],
        "furnished": furnished,
        "condition": condition,
        "pets": pets,
        "gender_requirement": gender or "any",
        "amenities": amenities,
        "balcony_negated": det["balcony_negated"],
        "suitable": suitable,
    }


def render_from_tags(tags: dict, lang: str = "ru") -> tuple[str, str]:
    """Deterministically builds (title, description) in `lang` from structured tags."""
    lib = TAG_LIBRARY.get(lang, TAG_LIBRARY["ru"])

    # 1. Build Title (use 'subtype_title_in_house' when building_type == 'unit_in_house')
    title_dict = (
        lib["subtype_title_in_house"]
        if tags.get("building_type") == "unit_in_house"
        else lib["subtype_title"]
    )
    title_key = tags["subtype"]
    if title_key == "room":
        rl = tags.get("room_layout")
        if rl == "non_walkthrough":
            title_key = "room_non_walkthrough"
        elif rl == "walkthrough":
            title_key = "room_walkthrough"
    base_title = title_dict.get(
        title_key, title_dict.get("apartment_generic", lib["subtype_title"]["apartment_generic"])
    )
    meta_parts = []
    if tags.get("area_m2"):
        meta_parts.append(f"{tags['area_m2']} м²")
    cond_short = lib["condition_short"].get(tags.get("condition") or "")
    if cond_short:
        meta_parts.append(cond_short)

    title_str = base_title
    if meta_parts:
        title_str += f", {', '.join(meta_parts)}"

    loc_parts = []
    if tags.get("neighborhood"):
        loc_parts.append(tags["neighborhood"])
    street_lbl = tags.get("street_label")
    if street_lbl and street_lbl not in (tags.get("neighborhood") or ""):
        if lang == "uk" and street_lbl.startswith("ул. "):
            street_lbl = "вул. " + street_lbl[4:]
        loc_parts.append(street_lbl)
    if loc_parts:
        title_str += f" — {' ('.join(loc_parts) + ')' if len(loc_parts) == 2 else loc_parts[0]}"

    # 2. Build Structured Description Lines (matching format_structured_bullets in formatters.py)
    lines = []
    labels = lib["labels"]

    # ⚡ Utilities
    u_stat = tags.get("utilities")
    u_amt = tags.get("utilities_amount")
    tot_price = tags.get("total_monthly_price")
    if u_stat == "included":
        lines.append(f"{labels['utilities']}: {lib['utilities']['included']}")
    elif u_stat == "extra" and u_amt:
        if tot_price and tot_price > u_amt:
            lines.append(
                f"{labels['utilities']}: {lib['utilities']['extra_amount'].format(amount=u_amt, total=tot_price)}"
            )
        else:
            lines.append(
                f"{labels['utilities']}: {lib['utilities']['extra_amount_no_total'].format(amount=u_amt)}"
            )
    elif u_stat == "extra_unspecified":
        lines.append(f"{labels['utilities']}: {lib['utilities']['extra_unspecified']}")

    # 🔒 Deposit
    d_stat = tags.get("deposit")
    d_amt = tags.get("deposit_amount")
    if d_stat == "none":
        lines.append(f"{labels['deposit']}: {lib['deposit']['none']}")
    elif d_stat in ("1_month", "2_months", "3_months"):
        if d_amt:
            lines.append(f"{labels['deposit']}: {lib['deposit'][d_stat].format(amount=d_amt)}")
        else:
            lines.append(f"{labels['deposit']}: {lib['deposit'][f'{d_stat}_no_price']}")
    elif d_stat == "custom" and d_amt:
        lines.append(f"{labels['deposit']}: {lib['deposit']['custom'].format(amount=d_amt)}")

    # 📅 Availability
    av = tags.get("availability")
    if av == "immediately":
        lines.append(f"{labels['availability']}: {lib['availability']['immediately']}")
    elif av == "from_date" and tags.get("move_in_date"):
        lines.append(
            f"{labels['availability']}: {lib['availability']['from_date'].format(date=tags['move_in_date'])}"
        )
    elif av == "by_agreement":
        lines.append(f"{labels['availability']}: {lib['availability']['by_agreement']}")

    # 🛋️ Furniture, Condition & Floor
    furn_parts = []
    has_furn = tags.get("furnished") in lib["furnished"]
    has_cond = tags.get("condition") in lib["condition_full"]
    has_floor = bool(tags.get("floor"))
    if has_furn:
        furn_parts.append(lib["furnished"][tags["furnished"]])
    if has_cond:
        furn_parts.append(lib["condition_full"][tags["condition"]])
    if has_floor:
        furn_parts.append(lib["floor_fmt"].format(floor=tags["floor"]))
    if furn_parts:
        if has_furn:
            spec_label = labels["furnished"]
        elif has_cond and has_floor:
            spec_label = labels["specs"]
        elif has_cond:
            spec_label = labels["condition"]
        else:
            spec_label = labels["floor"]
        lines.append(f"{spec_label}: {' • '.join(furn_parts)}")

    # ✨ Amenities
    am_labels = [lib["amenities"][a] for a in tags.get("amenities", []) if a in lib["amenities"]]
    if am_labels:
        lines.append(f"{labels['amenities']}: {', '.join(am_labels)}")

    # 👥 Suitable for
    suit_labels = [lib["suitable"][s] for s in tags.get("suitable", []) if s in lib["suitable"]]
    if suit_labels:
        lines.append(f"{labels['suitable']}: {', '.join(suit_labels)}")

    return title_str, "\n".join(lines)


async def analyze_listing_with_ai(
    title: str,
    description: str,
    price: int = 0,
    location: str = "",
    source: str = "",
) -> dict | None:
    """Classifies a Slovak listing using Layer 1 (Regex) + Layer 2 (Jev) and stitches RU/UK texts."""
    det = extract_deterministic_features(
        title=title,
        description=description,
        price=price,
        location=location,
        source=source,
    )

    jev_result = await call_jev_classifier(
        title=title,
        description=description,
        price=price,
        candidate_amounts=det["candidate_amounts"],
    )

    tags = merge_tags(det, jev_result, price=price, source=source)
    title_ru, desc_ru = render_from_tags(tags, lang="ru")
    title_uk, desc_uk = render_from_tags(tags, lang="uk")

    has_pos_balcony = any(k in tags["amenities"] for k in ("balcony", "loggia", "terrace"))
    if has_pos_balcony:
        is_balcony_val = 1
    elif tags.get("balcony_negated"):
        is_balcony_val = -1
    else:
        is_balcony_val = 0

    pets_val = tags.get("pets", "unknown")
    if pets_val == "allowed":
        is_pets_val = 1
    elif pets_val == "forbidden":
        is_pets_val = -1
    else:
        is_pets_val = 0

    return {
        "classification": tags["classification"],
        "housing_type": tags["housing_type"],
        "subtype": tags["subtype"],
        "building_type": tags["building_type"],
        "rooms_total": tags["rooms_total"],
        "area_m2": tags["area_m2"],
        "floor": tags["floor"],
        "street": tags["street"],
        "neighborhood": tags["neighborhood"],
        "base_rent": tags["base_rent"],
        "utilities_status": tags["utilities"],
        "utilities_fee": tags["utilities_amount"],
        "total_monthly_price": tags["total_monthly_price"],
        "deposit_status": tags["deposit"],
        "deposit_amount": tags["deposit_amount"],
        "pets_policy": pets_val,
        "furnished_status": tags["furnished"],
        "property_condition": tags["condition"],
        "gender_requirement": tags["gender_requirement"],
        "pets_allowed": pets_val == "allowed",
        "is_pets_allowed": is_pets_val,
        "has_balcony": has_pos_balcony,
        "is_balcony": is_balcony_val,
        "title_ru": title_ru,
        "description_ru": desc_ru,
        "title_uk": title_uk,
        "description_uk": desc_uk,
        "tags_json": json.dumps(tags, ensure_ascii=False),
    }
