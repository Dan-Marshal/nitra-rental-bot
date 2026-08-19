import html
import logging
import asyncio
from aiogram import Bot
from bot.locales import LOCALES
from bot.parsers.base import strip_accents

logger = logging.getLogger(__name__)

NITRA_NEIGHBORHOODS = ["Staré Mesto", "Chrenová", "Zobor", "Klokočina", "Čermáň", "Dražovce"]

def detect_neighborhood(title: str, description: str, location: str) -> str | None:
    """Scans title, description, and location for known Nitra neighborhoods."""
    text = f"{title} {description} {location}".lower()
    norm_text = strip_accents(text)
    for r in NITRA_NEIGHBORHOODS:
        if strip_accents(r.lower()) in norm_text:
            return r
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

def format_listing_message(l: dict, lang: str = "ru", is_channel: bool = False, is_alert: bool = False) -> str:
    """Generates a localized, HTML-escaped message for a rental listing."""
    if lang not in LOCALES:
        lang = "ru"

    price = l.get("price", 0)
    location = html.escape(l.get("location") or "Nitra")
    source = html.escape((l.get("source") or "web").capitalize())
    url = l.get("url", "")

    # Pick localized title & description from AI translations or fall back to Slovak original
    if lang == "ru" and l.get("title_ru") and l.get("description_ru"):
        title = html.escape(l["title_ru"])
        desc_clean = html.escape(l["description_ru"])
    elif lang == "uk" and l.get("title_uk") and l.get("description_uk"):
        title = html.escape(l["title_uk"])
        desc_clean = html.escape(l["description_uk"])
    else:
        title = html.escape(l.get("title") or "")
        desc = l.get("description") or ""
        desc_clean = html.escape(" ".join(desc.split()))
        max_desc_len = 250 if is_channel else 200
        if len(desc_clean) > max_desc_len:
            desc_clean = desc_clean[:max_desc_len] + "..."

    ht_label = housing_type_to_lang(l.get("housing_type", ""), lang)
    
    # Format localized price string
    price_suffix = "мес." if lang == "ru" else ("міс." if lang == "uk" else "mesiac")
    no_price_label = "Договорная" if lang == "ru" else ("Договірна" if lang == "uk" else "Dohodou")
    price_str = f"{price} € / {price_suffix}" if price > 0 else no_price_label

    region = detect_neighborhood(l.get("title", ""), l.get("description", ""), l.get("location", ""))
    gender_req = "female" if l.get("girls_only") == 1 else (l.get("gender_requirement") or "any")
    gender_label_key = f"gender_{gender_req}_label"
    gender_str = LOCALES[lang].get(gender_label_key, LOCALES[lang].get("gender_any_label", "Для всех 🚻"))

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
            f"👥 <b>Для кого:</b> {gender_str}\n"
            f"🌐 <b>Источник:</b> {source}\n\n"
            f"📝 <b>Описание:</b>\n<i>{desc_clean}</i>\n\n"
            f"🔗 <a href='{url}'>Открыть объявление</a>\n"
            f"━━━━━━━━━━━━━━━\n"
            f"👉 <b>Опереди конкурентов:</b> @NitraRentalBot (настройка цен и моментальные пуши)"
        )
        return msg

    header = f"⚡ <b>{LOCALES[lang]['alert_new']}</b>\n\n" if is_alert else ""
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
        f"👥 <b>{LOCALES[lang]['field_gender']}:</b> {gender_str}\n"
        f"🌐 <b>{LOCALES[lang]['field_source']}:</b> {source}\n\n"
        f"📝 <b>{LOCALES[lang]['field_desc']}:</b>\n<i>{desc_clean}</i>\n\n"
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
