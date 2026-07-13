import asyncio
import logging
import sys
import html
import os
from aiogram import Bot
import asyncpg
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
    
    # 1. Initialize database schema
    logger.info("Initializing database...")
    await init_db(db_path)
    
    # 2. Run the scrapers to populate the fresh database
    logger.info("Running scrapers to fetch fresh weekly listings...")
    await jobs.fetch_all_sources(db_path, bot)
    
    logger.info("Connecting to database to retrieve parsed listings...")
    conn = await asyncpg.connect(db_path)
    try:
        listings = await conn.fetch("SELECT * FROM listings WHERE published_channel = 0")
        logger.info(f"Found {len(listings)} unpublished listings to post immediately.")
        
        for idx, l in enumerate(listings):
            # 0. Skip demand listings
            if l.get("is_demanded") == 1 or l.get("classification") == "demand":
                await conn.execute("UPDATE listings SET published_channel = 1 WHERE id = $1", l["id"])
                logger.info(f"Listing ID {l['id']} is demand/spam. Skipped.")
                continue

            price = l["price"]
            location = html.escape(l["location"])
            source = html.escape(l["source"].capitalize())
            url = l["url"]
            
            # Use AI translation if available, fallback to Slovak original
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

            image_url = l["image_url"]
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
                    await conn.execute("UPDATE listings SET published_channel = 1 WHERE id = $1", l["id"])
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
                        await asyncio.sleep(3.0)
                    
            except Exception as e:
                logger.error(f"Error publishing listing ID {l['id']}: {e}")
                
            # 3 seconds delay to avoid Telegram flood limits
            await asyncio.sleep(3.0)
    finally:
        await conn.close()
        
    await bot.session.close()
    logger.info("Successfully finished publishing all historical listings!")

if __name__ == "__main__":
    asyncio.run(main())
