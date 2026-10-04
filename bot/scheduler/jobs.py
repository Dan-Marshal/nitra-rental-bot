import asyncio
import logging
from aiogram import Bot
from bot.db import queries
from bot.parsers.bazos import fetch_bazos
from bot.parsers.spolubyvanie import fetch_spolubyvanie
from bot.parsers.nehnutelnosti import fetch_nehnutelnosti
from bot.utils.ai import analyze_listing_with_ai
from bot.utils.formatters import send_listing_card, detect_neighborhood

logger = logging.getLogger(__name__)


from bot.parsers.base import is_spam_listing

def passes_filters(l: dict, f: dict) -> bool:
    """Checks if a listing matches a user's active filters."""
    # 0. Skip demand and spam listings immediately (AI & local filtering)
    if l.get("is_demanded") == 1 or l.get("classification") in ["demand", "spam"]:
        return False
        
    if is_spam_listing(l.get("title", ""), l.get("description", "")):
        return False

    price = l.get("price", 0)
    
    # 1. Price check
    price_min = f.get("price_min")
    if price_min is not None and price < price_min:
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
        # Match against all available language variations (original + translations)
        title = l.get("title", "").lower()
        desc = l.get("description", "").lower()
        title_ru = l.get("title_ru", "").lower()
        desc_ru = l.get("description_ru", "").lower()
        title_uk = l.get("title_uk", "").lower()
        desc_uk = l.get("description_uk", "").lower()
        combined = f"{title} {desc} {title_ru} {desc_ru} {title_uk} {desc_uk}"
        
        # Accent removal for robust comparison
        from bot.parsers.base import strip_accents
        combined_norm = strip_accents(combined)
        
        for word in minus_words:
            word_norm = strip_accents(word.lower())
            if word_norm in combined_norm:
                return False
                
    return True

_scraper_lock = asyncio.Lock()

async def fetch_all_sources(db_path: str, bot: Bot = None):
    """Orchestrator job: fetches all listings, inserts new ones, then forwards to users."""
    if _scraper_lock.locked():
        logger.info("Scraper job is already running, skipping concurrent execution.")
        return

    async with _scraper_lock:
        logger.info("Starting scraper job for all sources...")
        
        import gc
        all_listings = []
        
        parsers = [
            ("Bazos", lambda: fetch_bazos()),
            ("Spolubyvanie", lambda: fetch_spolubyvanie(db_path)),
            ("Nehnutelnosti", lambda: fetch_nehnutelnosti(db_path))
        ]
        
        for source_name, parser_fn in parsers:
            try:
                logger.info(f"Running parser {source_name}...")
                res = await parser_fn()
                if isinstance(res, list):
                    logger.info(f"Parser {source_name} returned {len(res)} listings.")
                    all_listings.extend(res)
            except Exception as e:
                logger.error(f"Parser {source_name} failed with exception: {e}")
            finally:
                gc.collect()

        new_count = 0
        for l in all_listings:
            # 1. Quick URL check: skip if URL is already in the database
            if await queries.listing_exists(db_path, l.get("url", "")):
                continue

            # Detect neighborhood early for storage and analytics
            l["neighborhood"] = detect_neighborhood(
                l.get("title", ""),
                l.get("description", ""),
                l.get("location", "")
            )

            # Compute image_hash for flats (Bazos / Nehnutelnosti) if photo is present
            image_hash = None
            if l.get("source") != "spolubyvanie" and l.get("image_url"):
                try:
                    from bot.utils.dedup import compute_image_dhash
                    import httpx
                    async with httpx.AsyncClient(timeout=3.0) as img_client:
                        img_resp = await img_client.get(l["image_url"])
                        if img_resp.status_code == 200:
                            image_hash = compute_image_dhash(img_resp.content)
                except Exception as img_err:
                    logger.debug(f"Could not compute image_hash for {l.get('url')}: {img_err}")
            l["image_hash"] = image_hash

            # 2. Check for duplicate/repost using clean text & rapidfuzz token_set_ratio
            is_dup, orig_id, sim_score = await queries.find_duplicate_candidate(
                db_path=db_path,
                source=l.get("source", ""),
                title=l.get("title", ""),
                description=l.get("description", ""),
                price=l.get("price", 0),
                location=l.get("location", ""),
                image_url=l.get("image_url", ""),
                image_hash=image_hash,
            )


            if is_dup:
                logger.info(
                    f"Duplicate detected ({sim_score:.1f}% match with original #{orig_id}): "
                    f"{l.get('title')} ({l.get('url')})"
                )
                l["is_duplicate"] = 1
                l["duplicate_of"] = orig_id
                # Save duplicate to DB for history/analytics
                await queries.add_listing(db_path, l)
                # Update original listing stats (last_seen, repost_count, price)
                await queries.update_original_repost_stats(db_path, orig_id, l.get("price", 0))
                # Do NOT increment new_count -> no user notifications sent
                continue

            # 3. Unique listing: insert with is_duplicate = 0
            l["is_duplicate"] = 0
            l["duplicate_of"] = None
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
                        l["is_demanded"] = 1 if ai_data.get("classification") in ["demand", "spam"] else 0
                        if "housing_type" in ai_data:
                            l["housing_type"] = ai_data["housing_type"]
                except Exception as ai_err:
                    logger.error(f"Failed to process listing {l.get('url')} with DeepSeek: {ai_err}")
                
        logger.info(f"Scraper job finished. Added {new_count} new listings to database.")
        
        # If bot instance is provided, immediately trigger push notifications for paid users
        if bot and new_count > 0:
            await forward_to_subscribers(bot, db_path)

        # Free memory
        del all_listings
        gc.collect()


async def publish_to_channel(bot: Bot, db_path: str, channel_id: str, delay_minutes: int = 45):
    """Finds listings older than delay_minutes and publishes them to the free channel."""
    logger.info("Starting publisher job for channel...")
    unpublished = await queries.get_unpublished_listings(db_path, delay_minutes)
    
    if not unpublished:
        logger.info("No unpublished listings found matching delay criteria.")
        return
        
    logger.info(f"Found {len(unpublished)} listings to publish to channel.")
    
    for l in unpublished:
        # 0. Skip demand and spam listings
        if l.get("is_demanded") == 1 or l.get("classification") in ["demand", "spam"] or is_spam_listing(l.get("title", ""), l.get("description", "")):
            await queries.mark_published(db_path, l["id"])
            logger.info(f"Listing ID {l['id']} classified as demand/spam. Marked published and skipped.")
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

        # Last-mile dedup: re-check against all older listings right before posting
        try:
            is_dup, orig_id, sim_score = await queries.find_duplicate_candidate(
                db_path=db_path,
                source=l.get("source", ""),
                title=l.get("title", ""),
                description=l.get("description", ""),
                price=price,
                location=l.get("location", ""),
                before_id=l["id"],
                image_url=l.get("image_url", ""),
                image_hash=l.get("image_hash"),
            )
        except Exception as dedup_err:

            logger.error(f"Pre-publish dedup check failed for listing ID {l['id']}: {dedup_err}. Postponed.")
            continue
        if is_dup and orig_id and orig_id != l["id"]:
            await queries.mark_as_duplicate(db_path, l["id"], orig_id)
            await queries.update_original_repost_stats(db_path, orig_id, price)
            logger.info(f"Listing ID {l['id']} is a repost of #{orig_id} ({sim_score:.1f}). Not published.")
            continue

        try:
            success = await send_listing_card(
                bot=bot,
                chat_id=channel_id,
                listing=l,
                lang="ru",
                is_channel=True
            )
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
                if l.get("is_demanded") == 1 or l.get("classification") in ["demand", "spam"] or is_spam_listing(l.get("title", ""), l.get("description", "")):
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

                try:
                    success = await send_listing_card(
                        bot=bot,
                        chat_id=user_id,
                        listing=l,
                        lang=lang,
                        is_channel=False,
                        is_alert=True
                    )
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
