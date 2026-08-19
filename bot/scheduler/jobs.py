import asyncio
import logging
import html
from aiogram import Bot
from bot.db import queries
from bot.locales import LOCALES
from bot.parsers.bazos import fetch_bazos
from bot.parsers.spolubyvanie import fetch_spolubyvanie
from bot.parsers.nehnutelnosti import fetch_nehnutelnosti
from bot.utils.ai import analyze_listing_with_ai

logger = logging.getLogger(__name__)


def housing_type_to_ru(ht: str) -> str:
    mapping = {
        "room": "Комната 🛏️",
        "studio": "Гарсонка (студия) 🚪",
        "apartment": "Квартира 🏠",
        "shared": "Совместная аренда 👥"
    }
    return mapping.get(ht, "Любой тип")


def housing_type_to_lang(ht: str, lang: str) -> str:
    mapping = {
        "room": LOCALES[lang]["housing_room"],
        "studio": LOCALES[lang]["housing_studio"],
        "apartment": LOCALES[lang]["housing_apartment"],
        "shared": LOCALES[lang]["housing_shared"]
    }
    return mapping.get(ht, LOCALES[lang]["housing_all"])


def detect_neighborhood(title: str, description: str, location: str) -> str | None:
    """Scans title, description, and location for known Nitra neighborhoods."""
    regions = ["Staré Mesto", "Chrenová", "Zobor", "Klokočina", "Čermáň", "Dražovce"]
    from bot.parsers.base import strip_accents
    text = f"{title} {description} {location}".lower()
    norm_text = strip_accents(text)
    for r in regions:
        if strip_accents(r.lower()) in norm_text:
            return r
    return None


def passes_filters(l: dict, f: dict) -> bool:
    """Checks if a listing matches a user's active filters."""
    # 0. Skip demand listings immediately (AI filtering)
    if l.get("is_demanded") == 1 or l.get("classification") == "demand":
        return False

    price = l.get("price", 0)
    
    # 1. Price check
    if price < f.get("price_min", 0):
        return False
    price_max = f.get("price_max")
    if price_max is not None and price > price_max:
        return False
        
    # 2. Housing type check
    # If filter is set (not None/all), check if listing housing_type is in allowed types
    if f.get("housing_type"):
        user_types = [t.strip() for t in f["housing_type"].split(",") if t.strip()]
        if user_types and l.get("housing_type") not in user_types:
            return False
        
    # 3. Gender check
    gender_req = "female" if l.get("girls_only") == 1 else (l.get("gender_requirement") or "any")
    user_gender = f.get("gender_filter", "any")
    
    if user_gender == "male" and gender_req == "female":
        return False
    if user_gender == "female" and gender_req == "male":
        return False
    
    # 4. Minus-words check
    minus_words = f.get("minus_words", [])
    if minus_words:
        # Match using lowercase combined text
        title = l.get("title", "").lower()
        desc = l.get("description", "").lower()
        combined = f"{title} {desc}"
        
        # Simple accent removal for comparison
        from bot.parsers.base import strip_accents
        combined_norm = strip_accents(combined)
        
        for word in minus_words:
            word_norm = strip_accents(word.lower())
            if word_norm in combined_norm:
                return False
                
    return True


async def fetch_all_sources(db_path: str, bot: Bot = None):
    """Orchestrator job: fetches all listings, inserts new ones, then forwards to users."""
    logger.info("Starting scraper job for all sources...")
    
    # Fetch from all parsers in parallel
    try:
        results = await asyncio.gather(
            fetch_bazos(),
            fetch_spolubyvanie(),
            fetch_nehnutelnosti(),
            return_exceptions=True
        )
    except Exception as e:
        logger.error(f"Critical error gathering parser runs: {e}")
        return

    all_listings = []
    for idx, res in enumerate(results):
        source_name = ["Bazos", "Spolubyvanie", "Nehnutelnosti"][idx]
        if isinstance(res, Exception):
            logger.error(f"Parser {source_name} failed with exception: {res}")
        elif isinstance(res, list):
            logger.info(f"Parser {source_name} returned {len(res)} listings.")
            all_listings.extend(res)

    new_count = 0
    for l in all_listings:
        # Check for reposts / duplicates with same content/price in recent history
        if await queries.is_duplicate_listing(db_path, l.get("source", ""), l.get("title", ""), l.get("description", ""), l.get("price", 0)):
            logger.info(f"Skipping repost/duplicate listing: {l.get('title')} ({l.get('url')})")
            continue

        # returns True if inserted, False if duplicate
        inserted = await queries.add_listing(db_path, l)
        if inserted:
            new_count += 1
            # Run DeepSeek AI to analyze listing
            try:
                ai_data = await analyze_listing_with_ai(l["title"], l["description"])
                if ai_data:
                    await queries.update_listing_ai_data(db_path, l["url"], ai_data)
                    # Update local item dict so notifications sent right after this use translated fields
                    l.update(ai_data)
                    l["is_pets_allowed"] = 1 if ai_data.get("pets_allowed") else 0
                    l["is_balcony"] = 1 if ai_data.get("has_balcony") else 0
                    l["is_demanded"] = 1 if ai_data.get("classification") == "demand" else 0
                    if "housing_type" in ai_data:
                        l["housing_type"] = ai_data["housing_type"]
            except Exception as ai_err:
                logger.error(f"Failed to process listing {l.get('url')} with DeepSeek: {ai_err}")
            
    logger.info(f"Scraper job finished. Added {new_count} new listings to database.")
    
    # If bot instance is provided, immediately trigger push notifications for paid users
    if bot and new_count > 0:
        await forward_to_subscribers(bot, db_path)


async def publish_to_channel(bot: Bot, db_path: str, channel_id: str, delay_minutes: int = 45):
    """Finds listings older than delay_minutes and publishes them to the free channel."""
    logger.info("Starting publisher job for channel...")
    unpublished = await queries.get_unpublished_listings(db_path, delay_minutes)
    
    if not unpublished:
        logger.info("No unpublished listings found matching delay criteria.")
        return
        
    logger.info(f"Found {len(unpublished)} listings to publish to channel.")
    
    for l in unpublished:
        # 0. Skip demand listings
        if l.get("is_demanded") == 1 or l.get("classification") == "demand":
            await queries.mark_published(db_path, l["id"])
            logger.info(f"Listing ID {l['id']} classified as demand by AI. Marked published and skipped.")
            continue

        # Skip commercial and garage listings
        if l.get("housing_type") in ["commercial", "garage"]:
            await queries.mark_published(db_path, l["id"])
            logger.info(f"Listing ID {l['id']} classified as {l.get('housing_type')} by AI. Marked published and skipped.")
            continue

        price = l["price"]

        # Skip expensive listings over 600 EUR for the free public channel
        if price > 600:
            await queries.mark_published(db_path, l["id"])
            logger.info(f"Listing ID {l['id']} price ({price} €) exceeds free channel limit (600 €). Marked published and skipped.")
            continue
        location = html.escape(l["location"])
        source = html.escape(l["source"].capitalize())
        url = l["url"]

        # Use AI translations if available, fallback to Slovak original
        if l.get("title_ru") and l.get("description_ru"):
            title = html.escape(l["title_ru"])
            desc_clean = html.escape(l["description_ru"])
        else:
            title = html.escape(l["title"])
            desc = l["description"] or ""
            desc_clean = html.escape(" ".join(desc.split()))
            if len(desc_clean) > 250:
                desc_clean = desc_clean[:250] + "..."

        ht_ru = housing_type_to_ru(l["housing_type"])
        price_str = f"{price} € / мес." if price > 0 else "Договорная"
        
        region = detect_neighborhood(l.get("title", ""), l.get("description", ""), l.get("location", ""))
        gender_req = "female" if l.get("girls_only") == 1 else (l.get("gender_requirement") or "any")
        gender_str = "Для всех 🚻" if gender_req == "any" else ("Только девушки 🚺" if gender_req == "female" else "Только парни 🚹")

        msg_text = (
            f"🏠 <b>{title}</b>\n\n"
            f"💰 <b>Цена:</b> {price_str}\n"
            f"📍 <b>Локация:</b> {location}\n"
        )
        if region:
            msg_text += f"📍 <b>Район:</b> {region}\n"
        msg_text += (
            f"🏢 <b>Тип жилья:</b> {ht_ru}\n"
            f"👥 <b>Для кого:</b> {gender_str}\n"
            f"🌐 <b>Источник:</b> {source}\n\n"
            f"📝 <b>Описание:</b>\n<i>{desc_clean}</i>\n\n"
            f"🔗 <a href='{url}'>Открыть объявление</a>\n"
            f"━━━━━━━━━━━━━━━\n"
            f"👉 <b>Опереди конкурентов:</b> @NitraRentalBot (настройка цен и моментальные пуши)"
        )

        image_url = l.get("image_url")
        success = False
        
        try:
            if image_url:
                try:
                    await bot.send_photo(
                        chat_id=channel_id,
                        photo=image_url,
                        caption=msg_text,
                        parse_mode="HTML"
                    )
                    success = True
                except Exception as img_err:
                    logger.warning(f"Failed to send image {image_url} to channel, sending text instead: {img_err}")
            
            if not success:
                await bot.send_message(
                    chat_id=channel_id,
                    text=msg_text,
                    parse_mode="HTML",
                    disable_web_page_preview=False
                )
                success = True
                
            if success:
                await queries.mark_published(db_path, l["id"])
                logger.info(f"Listing ID {l['id']} successfully published to channel.")
                
                # Check total published count to insert promo posts
                try:
                    async with queries.db_connection(db_path) as conn:
                        published_count = await conn.fetchval("SELECT COUNT(*) FROM listings WHERE published_channel = 1") or 0
                    
                    if published_count > 0 and published_count % 5 == 0:
                        logger.info("Published count is a multiple of 5. Sending selling promo post to channel...")
                        promo_text = (
                            "⏱️ <b>Пока вы читаете этот пост, кто-то уже звонит хозяину.</b>\n\n"
                            "Здесь объявления выходят с задержкой до 60 минут — лучшие комнаты до 300€ успевают забрать.\n\n"
                            "Хотите получать уведомление о жилье через 10 секунд после публикации и с фильтром по бюджету?\n\n"
                            "👉 Подключить @NitraRentalBot (всего 100 ⭐️)"
                        )
                        await bot.send_message(chat_id=channel_id, text=promo_text, parse_mode="HTML")
                        await asyncio.sleep(2.0)
                except Exception as promo_err:
                    logger.error(f"Error sending promo to channel: {promo_err}")
                
        except Exception as e:
            logger.error(f"Error publishing listing ID {l['id']} to channel: {e}")
            
        # Slow down to respect Telegram's rate limits
        await asyncio.sleep(2.0)


async def forward_to_subscribers(bot: Bot, db_path: str):
    """Forwards matching unsent listings to paid premium subscribers instantly."""
    logger.info("Starting instant notification dispatcher for subscribers...")
    subscribers = await queries.get_active_subscribers(db_path)
    
    if not subscribers:
        logger.info("No active paid subscribers found.")
        return
        
    logger.info(f"Dispatching to {len(subscribers)} active subscribers.")
    
    for user in subscribers:
        user_id = user["user_id"]
        lang = user.get("language", "ru")
        if lang not in ["ru", "uk", "sk"]:
            lang = "ru"
        try:
            # 1. Get user filters
            filters = await queries.get_user_filters(db_path, user_id)
            
            # 2. Get unsent listings
            unsent = await queries.get_unsent_for_user(db_path, user_id)
            if not unsent:
                continue
                
            sent_to_this_user = 0
            for l in unsent:
                # 3. Check filters & AI classification
                if l.get("is_demanded") == 1 or l.get("classification") == "demand":
                    # Mark as sent anyway so we don't evaluate it again
                    await queries.mark_sent_to_user(db_path, user_id, l["id"])
                    continue

                # Skip commercial and garage listings
                if l.get("housing_type") in ["commercial", "garage"]:
                    await queries.mark_sent_to_user(db_path, user_id, l["id"])
                    continue

                if not passes_filters(l, filters):
                    await queries.mark_sent_to_user(db_path, user_id, l["id"])
                    continue

                price = l["price"]
                location = html.escape(l["location"])
                source = html.escape(l["source"].capitalize())
                url = l["url"]
                
                # Check for AI translation matching user language
                if lang == "ru" and l.get("title_ru") and l.get("description_ru"):
                    title = html.escape(l["title_ru"])
                    desc_clean = html.escape(l["description_ru"])
                elif lang == "uk" and l.get("title_uk") and l.get("description_uk"):
                    title = html.escape(l["title_uk"])
                    desc_clean = html.escape(l["description_uk"])
                else:
                    title = html.escape(l["title"])
                    desc = l["description"] or ""
                    desc_clean = html.escape(" ".join(desc.split()))
                    if len(desc_clean) > 200:
                        desc_clean = desc_clean[:200] + "..."

                ht_label = housing_type_to_lang(l["housing_type"], lang)
                
                # Format price depending on language
                price_suffix = "мес." if lang == "ru" else ("міс." if lang == "uk" else "mesiac")
                price_str = f"{price} € / {price_suffix}" if price > 0 else ("Договорная" if lang == "ru" else ("Договірна" if lang == "uk" else "Dohodou"))

                region = detect_neighborhood(l.get("title", ""), l.get("description", ""), l.get("location", ""))
                gender_req = "female" if l.get("girls_only") == 1 else (l.get("gender_requirement") or "any")
                gender_label_key = f"gender_{gender_req}_label"
                gender_str = LOCALES[lang].get(gender_label_key, LOCALES[lang].get("gender_any_label", "Для всех 🚻"))

                msg_text = (
                    f"⚡ <b>{LOCALES[lang]['alert_new']}</b>\n\n"
                    f"🏠 <b>{title}</b>\n"
                    f"💰 <b>{LOCALES[lang]['field_price']}:</b> {price_str}\n"
                    f"📍 <b>{LOCALES[lang]['field_location']}:</b> {location}\n"
                )
                if region:
                    msg_text += f"📍 <b>{LOCALES[lang]['field_region']}:</b> {region}\n"
                msg_text += (
                    f"🏢 <b>{LOCALES[lang]['field_type']}:</b> {ht_label}\n"
                    f"👥 <b>{LOCALES[lang]['field_gender']}:</b> {gender_str}\n"
                    f"🌐 <b>{LOCALES[lang]['field_source']}:</b> {source}\n\n"
                    f"📝 <b>{LOCALES[lang]['field_desc']}:</b>\n<i>{desc_clean}</i>\n\n"
                    f"🔗 <a href='{url}'>{LOCALES[lang]['field_link']}</a>"
                )

                image_url = l.get("image_url")
                success = False
                
                try:
                    if image_url:
                        try:
                            await bot.send_photo(
                                chat_id=user_id,
                                photo=image_url,
                                caption=msg_text,
                                parse_mode="HTML"
                            )
                            success = True
                        except Exception as img_err:
                            logger.warning(f"Failed to send image to user {user_id}, sending text: {img_err}")
                    
                    if not success:
                        await bot.send_message(
                            chat_id=user_id,
                            text=msg_text,
                            parse_mode="HTML",
                            disable_web_page_preview=False
                        )
                        success = True
                        
                    if success:
                        await queries.mark_sent_to_user(db_path, user_id, l["id"])
                        sent_to_this_user += 1
                        
                except Exception as send_err:
                    logger.error(f"Error sending message to user {user_id}: {send_err}")
                    break
                    
                await asyncio.sleep(0.5)
                
            if sent_to_this_user > 0:
                logger.info(f"Sent {sent_to_this_user} new alerts to user {user_id}.")
                
        except Exception as u_err:
            logger.error(f"Error running dispatcher loop for user {user_id}: {u_err}")
            continue
