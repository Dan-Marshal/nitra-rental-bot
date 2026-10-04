import asyncio
import logging
import sys
from aiogram import Bot
from bot import config
from bot.db.models import init_db
from bot.db import queries
from bot.scheduler import jobs
from bot.utils.formatters import send_listing_card

# Setup logging
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
    handlers=[logging.StreamHandler(sys.stdout)]
)
logger = logging.getLogger("publish_all")

async def main():
    if not config.BOT_TOKEN:
        logger.error("BOT_TOKEN is not set! Exiting.")
        return
        
    bot = Bot(token=config.BOT_TOKEN)
    db_path = config.DB_PATH
    channel_id = config.CHANNEL_ID
    
    # 1. Initialize database schema
    logger.info("Initializing database...")
    await init_db(db_path)
    
    # 2. Run the scrapers to populate the fresh database
    logger.info("Running scrapers to fetch fresh weekly listings...")
    await jobs.fetch_all_sources(db_path, bot)
    
    logger.info("Connecting to database to retrieve parsed listings...")
    async with queries.db_connection(db_path) as conn:
        listings = await conn.fetch("SELECT * FROM listings WHERE published_channel = 0 AND is_duplicate = 0 ORDER BY first_seen ASC")
        logger.info(f"Found {len(listings)} unpublished listings to process.")
        
        for idx, l in enumerate(listings):
            # 0. Skip demand and spam listings
            if l.get("is_demanded") == 1 or l.get("classification") in ["demand", "spam"]:
                await queries.mark_published(db_path, l["id"])
                logger.info(f"Listing ID {l['id']} is demand/spam. Skipped.")
                continue

            # Skip commercial and garage
            if l.get("housing_type") in ["commercial", "garage"]:
                await queries.mark_published(db_path, l["id"])
                logger.info(f"Listing ID {l['id']} is commercial/garage. Skipped.")
                continue

            # Skip expensive listings over 600 EUR for the free public channel
            price = l.get("price", 0)
            if price > 600:
                await queries.mark_published(db_path, l["id"])
                logger.info(f"Listing ID {l['id']} price ({price} €) exceeds free channel limit (600 €). Skipped.")
                continue

            try:
                logger.info(f"[{idx+1}/{len(listings)}] Publishing listing ID {l['id']} - {l.get('title')}...")
                success = await send_listing_card(
                    bot=bot,
                    chat_id=channel_id,
                    listing=l,
                    lang="ru",
                    is_channel=True
                )
                
                if success:
                    await queries.mark_published(db_path, l["id"])
                    logger.info(f"Listing ID {l['id']} marked as published.")
                    
                    # Send promo every 5 posts
                    if (idx + 1) % 5 == 0:
                        logger.info("Sending selling promo post to channel...")
                        promo_text = (
                            "⏱️ <b>Пока вы читаете этот пост, кто-то уже звонит хозяину.</b>\n\n"
                            "Здесь объявления выходят с задержкой до 60 минут — лучшие комнаты до 300€ успевают забрать.\n\n"
                            "Хотите получать уведомление о жилье через 10 секунд после публикации и с фильтром по бюджету?\n\n"
                            "👉 Подключить @NitraRentalBot (всего 100 ⭐️)"
                        )
                        await bot.send_message(chat_id=channel_id, text=promo_text, parse_mode="HTML")
                        await asyncio.sleep(2.0)
                    
            except Exception as e:
                logger.error(f"Error publishing listing ID {l['id']}: {e}")
                
            # 2.5 seconds delay to avoid Telegram flood limits
            await asyncio.sleep(2.5)
            
    await bot.session.close()
    logger.info("Successfully finished publishing all historical listings!")

if __name__ == "__main__":
    asyncio.run(main())
