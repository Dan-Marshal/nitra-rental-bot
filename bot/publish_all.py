import asyncio
import logging
import sys
import html
import os
from aiogram import Bot
import aiosqlite
from bot import config
from bot.db.models import init_db
from bot.scheduler import jobs
from bot.scheduler.jobs import housing_type_to_ru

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
    
    # 1. Ensure directory exists and initialize database schema
    logger.info("Initializing database...")
    os.makedirs(os.path.dirname(db_path), exist_ok=True)
    await init_db(db_path)
    
    # 2. Run the scrapers to populate the fresh database
    logger.info("Running scrapers to fetch fresh weekly listings...")
    await jobs.fetch_all_sources(db_path, bot)
    
    logger.info("Connecting to database to retrieve parsed listings...")
    async with aiosqlite.connect(db_path) as db:
        db.row_factory = aiosqlite.Row
        async with db.execute("SELECT * FROM listings WHERE published_channel = 0") as cursor:
            listings = await cursor.fetchall()
            
    logger.info(f"Found {len(listings)} unpublished listings to post immediately.")
    
    for idx, l in enumerate(listings):
        title = html.escape(l["title"])
        price = l["price"]
        location = html.escape(l["location"])
        source = html.escape(l["source"].capitalize())
        url = l["url"]
        
        desc = l["description"] or ""
        desc_clean = html.escape(" ".join(desc.split()))
        if len(desc_clean) > 250:
            desc_clean = desc_clean[:250] + "..."

        ht_ru = housing_type_to_ru(l["housing_type"])
        price_str = f"{price} € / мес." if price > 0 else "Договорная"

        msg_text = (
            f"🏠 <b>{title}</b>\n\n"
            f"💰 <b>Цена:</b> {price_str}\n"
            f"📍 <b>Локация:</b> {location}\n"
            f"🏢 <b>Тип жилья:</b> {ht_ru}\n"
            f"🌐 <b>Источник:</b> {source}\n\n"
            f"📝 <b>Описание:</b>\n<i>{desc_clean}</i>\n\n"
            f"🔗 <a href='{url}'>Открыть объявление</a>\n"
            f"━━━━━━━━━━━━━━━\n"
            f"👉 <b>Опереди конкурентов:</b> @NitraRentalBot (настройка цен и моментальные пуши)"
        )

        image_url = l.get("image_url")
        success = False
        
        try:
            logger.info(f"[{idx+1}/{len(listings)}] Publishing listing ID {l['id']} - {title}...")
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
                    logger.warning(f"Failed to send photo, sending text instead: {img_err}")
            
            if not success:
                await bot.send_message(
                    chat_id=channel_id,
                    text=msg_text,
                    parse_mode="HTML",
                    disable_web_page_preview=False
                )
                success = True
                
            if success:
                async with aiosqlite.connect(db_path) as db:
                    await db.execute("UPDATE listings SET published_channel = 1 WHERE id = ?", (l["id"],))
                    await db.commit()
                logger.info(f"Listing ID {l['id']} marked as published.")
                
        except Exception as e:
            logger.error(f"Error publishing listing ID {l['id']}: {e}")
            
        # 3 seconds delay to avoid Telegram flood limits
        await asyncio.sleep(3.0)
        
    await bot.session.close()
    logger.info("Successfully finished publishing all historical listings!")

if __name__ == "__main__":
    asyncio.run(main())
