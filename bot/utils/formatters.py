import html
import logging
import asyncio
import re
from aiogram import Bot
from bot.locales import LOCALES
from bot.parsers.base import strip_accents
from bot.utils.dedup import get_listing_streets_and_districts, get_street_info

logger = logging.getLogger(__name__)

# Patterns matching Nitra city parts and neighborhoods (including declensions like "na Chrenovej", "v Čermáni")
NEIGHBORHOOD_PATTERNS = [
    ("Staré Mesto", re.compile(r"\b(?:star[eé][ho\s]+mest[aoe]|v\s+centre|centrum)\b", re.IGNORECASE)),
    ("Chrenová", re.compile(r"\bchrenov[aáeéiyou]\b", re.IGNORECASE)),
    ("Klokočina", re.compile(r"\bkloko[cč]in[aáeéiyou]\b", re.IGNORECASE)),
    ("Čermáň", re.compile(r"\b[cč]erm[aá][nň][aáeéiu]?\b", re.IGNORECASE)),
    ("Diely", re.compile(r"\b(?:diely|dieloch)\b", re.IGNORECASE)),
    ("Párovce", re.compile(r"\b(?:p[aá]rovc[aáeéiuo]|p[aá]rovsk[eé]\s+h[aá]je)\b", re.IGNORECASE)),
    ("Zobor", re.compile(r"\bzobor[aáeéiu]?\b", re.IGNORECASE)),
    ("Kalvária", re.compile(r"\bkalv[aá]ri[aáeéiu]\b", re.IGNORECASE)),
    ("Šindolka", re.compile(r"\b[sš]indolk[aáeéiyou]\b", re.IGNORECASE)),
    ("Viničky", re.compile(r"\bvini[cč]k[aáeéiyou]\b", re.IGNORECASE)),
    ("Dražovce", re.compile(r"\bdra[zž]ovc[aáeéiuo]\b", re.IGNORECASE)),
    ("Mlynárce", re.compile(r"\bmlyn[aá]rc[aáeéiuo]\b", re.IGNORECASE)),
    ("Krškany", re.compile(r"\bkr[sš]kan[aáeéiyou]\b", re.IGNORECASE)),
    ("Kynek", re.compile(r"\bkynek[aáeéiu]?\b", re.IGNORECASE)),
    ("Janíkovce", re.compile(r"\bjan[ií]kovc[aáeéiuo]\b", re.IGNORECASE)),
    ("Šúdol", re.compile(r"\b[sš][uú]dol[aáeéiu]?\b", re.IGNORECASE)),
]

# Major Nitra streets mapped to their neighborhood as fallback
STREET_TO_NEIGHBORHOOD = {
    "okánika": "Chrenová",
    "andreja hlinku": "Chrenová",
    "karpatská": "Chrenová",
    "bajkalská": "Chrenová",
    "ždiarska": "Chrenová",
    "za humnami": "Chrenová",
    "botanická": "Chrenová",
    "lomnická": "Chrenová",
    "nábrežie mládeže": "Staré Mesto",
    "sládkovičova": "Staré Mesto",
    "farská": "Staré Mesto",
    "štúrova": "Staré Mesto",
    "štefánikova": "Staré Mesto",
    "mostná": "Staré Mesto",
    "palánok": "Staré Mesto",
    "ďurková": "Staré Mesto",
    "kupecká": "Staré Mesto",
    "cintorínska": "Staré Mesto",
    "hodžova": "Staré Mesto",
    "fraňa mojtu": "Staré Mesto",
    "podzámska": "Staré Mesto",
    "župné námestie": "Staré Mesto",
    "priehradná": "Staré Mesto",
    "potravinárska": "Čermáň",
    "dolnočermánska": "Čermáň",
    "golianova": "Čermáň",
    "hornostavská": "Čermáň",
    "kmeťova": "Klokočina",
    "čajkovského": "Klokočina",
    "jurkovičova": "Klokočina",
    "dunajská": "Klokočina",
    "na hôrke": "Klokočina",
    "petzwalova": "Klokočina",
    "murániho": "Klokočina",
    "tokajská": "Diely",
    "ružová": "Zobor",
    "dolnohorská": "Zobor",
    "bellova": "Párovce",
}

def detect_neighborhood(title: str, description: str, location: str) -> str | None:
    """Scans location, title, and description (in priority order) for known Nitra neighborhoods,
    falling back to nitra_streets.json (713 OSM streets) and curated street mappings."""
    # 1. Direct explicit neighborhood check (location -> title -> description)
    for part in (location or "", title or "", description or ""):
        for name, rx in NEIGHBORHOOD_PATTERNS:
            if rx.search(part):
                return name

    # 2. Fallback: derive neighborhood from recognized street
    _, streets = get_listing_streets_and_districts(title, description, location)
    for s in streets:
        info = get_street_info(s)
        if info and info.get("neighborhood"):
            return info["neighborhood"]
        if s in STREET_TO_NEIGHBORHOOD:
            return STREET_TO_NEIGHBORHOOD[s]

    return None

def housing_type_to_lang(ht: str, lang: str) -> str:
    """Translates housing type to user language."""
    if lang not in LOCALES:
        lang = "ru"
    mapping = {
        "room": LOCALES[lang]["housing_room"],
        "studio": LOCALES[lang]["housing_studio"],
        "apartment": LOCALES[lang]["housing_apartment"],
        "shared": LOCALES[lang]["housing_shared"]
    }
    return mapping.get(ht, LOCALES[lang]["housing_all"])

def format_structured_bullets(desc: str) -> str:
    """Bolds parameter names, strips bullet dots, and removes 'not specified' or redundant lines."""
    lines = []
    ignored_patterns = ["не указан", "не вказан", "nie je uveden", "neuveden", "n/a"]
    for line in desc.splitlines():
        line = line.strip().replace("**", "")
        while line and line[0] in ("•", "-", "*", "·"):
            line = line[1:].strip()
        if not line or line.startswith("💡"):
            continue
        if ":" in line:
            parts = line.split(":", 1)
            raw_key = parts[0].strip()
            val = parts[1].strip()

            # Skip lines where value indicates not specified or empty
            val_lower = val.lower()
            if any(p in val_lower for p in ignored_patterns) or not val:
                continue

            tokens = raw_key.split(" ")
            prefix_tokens, label_tokens = [], []
            found_word = False
            for t in tokens:
                if not found_word and not any(c.isalnum() for c in t):
                    prefix_tokens.append(t)
                else:
                    found_word = True
                    label_tokens.append(t)
            prefix_str = (" ".join(prefix_tokens) + " ") if prefix_tokens else ""
            label_str = " ".join(label_tokens)
            if label_str:
                lines.append(f"{prefix_str}<b>{label_str}:</b> {val}")
            else:
                lines.append(f"<b>{raw_key}:</b> {val}")
        else:
            lines.append(line)
    return "\n".join(lines)


def format_listing_message(l: dict, lang: str = "ru", is_channel: bool = False, is_alert: bool = False) -> str:
    """Generates a localized, HTML-escaped message for a rental listing."""
    if lang not in LOCALES:
        lang = "ru"

    price = l.get("price") or 0
    location = html.escape(l.get("location") or "Nitra")
    source = html.escape((l.get("source") or "web").capitalize())
    url = l.get("url", "")

    # Pick localized title & description from AI translations or fall back to Slovak original
    title = ""
    desc_clean = ""
    has_ai_title = False
    if lang == "ru":
        if l.get("title_ru"):
            title = html.escape(l["title_ru"])
            has_ai_title = True
        if l.get("description_ru"):
            desc_clean = html.escape(l["description_ru"])
    elif lang == "uk":
        if l.get("title_uk"):
            title = html.escape(l["title_uk"])
            has_ai_title = True
        if l.get("description_uk"):
            desc_clean = html.escape(l["description_uk"])

    if not title:
        title = html.escape(html.unescape(l.get("title") or ""))

    if not desc_clean and not has_ai_title:
        desc = html.unescape(l.get("description") or "")
        desc_clean = html.escape(" ".join(desc.split()))
        max_desc_len = 250 if is_channel else 200
        if len(desc_clean) > max_desc_len:
            desc_clean = desc_clean[:max_desc_len] + "..." 

    ht_label = housing_type_to_lang(l.get("housing_type", ""), lang)
    
    # Format localized price string
    price_suffix = "мес." if lang == "ru" else ("міс." if lang == "uk" else "mesiac")
    no_price_label = "Договорная" if lang == "ru" else ("Договірна" if lang == "uk" else "Dohodou")
    price_str = f"{price} € / {price_suffix}" if price > 0 else no_price_label

    region = l.get("neighborhood") or detect_neighborhood(l.get("title", ""), l.get("description", ""), l.get("location", ""))
    gender_req = "female" if l.get("girls_only") == 1 else (l.get("gender_requirement") or "any")
    gender_label_key = f"gender_{gender_req}_label"
    gender_str = LOCALES[lang].get(gender_label_key, LOCALES[lang].get("gender_any_label", "Для всех 🚻"))

    has_structured_desc = has_ai_title or any(k in desc_clean for k in ("⚡", "🔒", "📅", "🛋️", "🏢", "🛠️", "✨", "👥", "💡", "•"))
    if not desc_clean:
        desc_section = ""
    elif not has_structured_desc:
        desc_section = f"📝 <b>{LOCALES[lang]['field_desc']}:</b>\n<i>{desc_clean}</i>\n\n"
    else:
        desc_body = format_structured_bullets(desc_clean)
        desc_section = f"{desc_body}\n\n" if desc_body else ""

    show_gender = (gender_req in ("female", "male")) or (not has_structured_desc)
    gender_line_channel = f"👥 <b>Для кого:</b> {gender_str}\n" if show_gender else ""
    gender_line_alert = f"👥 <b>{LOCALES[lang]['field_gender']}:</b> {gender_str}\n" if show_gender else ""

    if is_channel:
        msg = (
            f"🏠 <b>{title}</b>\n\n"
            f"💰 <b>Цена:</b> {price_str}\n"
            f"📍 <b>Локация:</b> {location}\n"
        )
        if region:
            msg += f"📍 <b>Район:</b> {region}\n"
        msg += (
            f"🏢 <b>Тип жилья:</b> {ht_label}\n"
            f"{gender_line_channel}"
            f"🌐 <b>Источник:</b> {source}\n\n"
            f"{desc_section}"
            f"🔗 <a href='{url}'>Открыть объявление</a>\n"
            f"━━━━━━━━━━━━━━━\n"
            f"👉 <b>Опереди конкурентов:</b> @NitraRentalBot (настройка цен и моментальные пуши)"
        )
        return msg

    header = f"{LOCALES[lang]['alert_new']}\n\n" if is_alert else ""
    msg = (
        f"{header}"
        f"🏠 <b>{title}</b>\n"
        f"💰 <b>{LOCALES[lang]['field_price']}:</b> {price_str}\n"
        f"📍 <b>{LOCALES[lang]['field_location']}:</b> {location}\n"
    )
    if region:
        msg += f"📍 <b>{LOCALES[lang]['field_region']}:</b> {region}\n"
    msg += (
        f"🏢 <b>{LOCALES[lang]['field_type']}:</b> {ht_label}\n"
        f"{gender_line_alert}"
        f"🌐 <b>{LOCALES[lang]['field_source']}:</b> {source}\n\n"
        f"{desc_section}"
        f"🔗 <a href='{url}'>{LOCALES[lang]['field_link']}</a>"
    )
    return msg


async def send_listing_card(
    bot: Bot,
    chat_id: int | str,
    listing: dict,
    lang: str = "ru",
    is_channel: bool = False,
    is_alert: bool = False
) -> bool:
    """Sends a listing card as photo with caption, falling back to text message on error."""
    msg_text = format_listing_message(listing, lang=lang, is_channel=is_channel, is_alert=is_alert)
    image_url = listing.get("image_url")
    
    if image_url:
        try:
            await bot.send_photo(
                chat_id=chat_id,
                photo=image_url,
                caption=msg_text,
                parse_mode="HTML"
            )
            return True
        except Exception as img_err:
            logger.warning(f"Failed to send image to {chat_id}, falling back to text: {img_err}")

    try:
        await bot.send_message(
            chat_id=chat_id,
            text=msg_text,
            parse_mode="HTML",
            disable_web_page_preview=False
        )
        return True
    except Exception as send_err:
        logger.error(f"Failed to send listing text message to {chat_id}: {send_err}")
        return False
