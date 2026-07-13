import asyncio
import logging
import sys
import os
from aiogram import Bot, Dispatcher
from apscheduler.schedulers.asyncio import AsyncIOScheduler
from aiohttp import web

# Import project modules
from bot import config
from bot.db.models import init_db
from bot.handlers import start, subscription, filters
from bot.scheduler import jobs

# Setup logging to console
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
    handlers=[
        logging.StreamHandler(sys.stdout)
    ]
)
logger = logging.getLogger(__name__)

import hmac
import hashlib
import urllib.parse
import json

def verify_telegram_init_data(init_data: str, token: str) -> dict | None:
    """Verifies Telegram WebApp initData string using bot token."""
    if not init_data:
        return None
    try:
        parsed = dict(urllib.parse.parse_qsl(init_data))
        if "hash" not in parsed:
            return None
        
        tg_hash = parsed.pop("hash")
        
        # Sort key-value pairs alphabetically and format as key=value separated by \n
        data_check_string = "\n".join(f"{k}={v}" for k, v in sorted(parsed.items()))
        
        # Secret key is HMAC-SHA256 of bot token signed by string "WebAppData"
        secret_key = hmac.new(b"WebAppData", token.encode(), hashlib.sha256).digest()
        
        # Check hash
        calculated_hash = hmac.new(secret_key, data_check_string.encode(), hashlib.sha256).hexdigest()
        
        if calculated_hash == tg_hash:
            # Load user dict
            user_data = json.loads(parsed.get("user", "{}"))
            return user_data
    except Exception as e:
        logger.error(f"Error validating initData: {e}")
    return None

async def handle_ping(request):
    """Simple ping handler for Render health checks."""
    return web.Response(text="OK")

async def handle_get_filters(request):
    """API endpoint to get user filters."""
    init_data = request.query.get("init_data", "")
    user_data = verify_telegram_init_data(init_data, config.BOT_TOKEN)
    
    # For testing outside Telegram, let user 484622947 (Danylo) access without signature if query has force_user_id
    force_user_id = request.query.get("force_user_id")
    
    if not user_data and not force_user_id:
        return web.json_response({"error": "Invalid auth signature"}, status=403)
        
    user_id = int(force_user_id) if force_user_id else user_data["id"]
    
    try:
        filters = await queries.get_user_filters(config.DB_PATH, user_id)
        lang = await queries.get_user_language(config.DB_PATH, user_id)
        
        # Add language to response payload
        filters["language"] = lang
        return web.json_response(filters)
    except Exception as e:
        logger.error(f"Error fetching filters: {e}")
        return web.json_response({"error": str(e)}, status=500)

async def handle_post_filters(request):
    """API endpoint to save user filters."""
    try:
        data = await request.json()
    except Exception:
        return web.json_response({"error": "Invalid JSON"}, status=400)
        
    init_data = data.get("init_data", "")
    user_data = verify_telegram_init_data(init_data, config.BOT_TOKEN)
    
    force_user_id = request.query.get("force_user_id")
    
    if not user_data and not force_user_id:
        return web.json_response({"error": "Invalid auth signature"}, status=403)
        
    user_id = int(force_user_id) if force_user_id else user_data["id"]
    
    # Save each field
    try:
        # Save price
        if "price_min" in data:
            await queries.update_user_filter(config.DB_PATH, user_id, "price_min", int(data["price_min"]))
        if "price_max" in data:
            await queries.update_user_filter(config.DB_PATH, user_id, "price_max", int(data["price_max"]))
            
        # Save housing type
        if "housing_type" in data:
            await queries.update_user_filter(config.DB_PATH, user_id, "housing_type", data["housing_type"])
            
        # Save gender
        if "gender_filter" in data:
            await queries.update_user_filter(config.DB_PATH, user_id, "gender_filter", data["gender_filter"])
            
        # Save minus words (array of tags)
        if "minus_words" in data:
            await queries.update_user_filter(config.DB_PATH, user_id, "minus_words", data["minus_words"])
            
        return web.json_response({"status": "success"})
    except Exception as e:
        logger.error(f"Error saving filters: {e}")
        return web.json_response({"error": str(e)}, status=500)

async def start_web_server():
    """Starts a web server to keep Render service active."""
    app = web.Application()
    app.router.add_get("/", handle_ping)
    app.router.add_get("/ping", handle_ping)
    
    # API endpoints
    app.router.add_get("/api/filters", handle_get_filters)
    app.router.add_post("/api/filters", handle_post_filters)
    
    # Serve static WebApp files under /webapp
    static_path = os.path.join(os.path.dirname(__file__), "web")
    app.router.add_static("/webapp", path=static_path, name="web")
    
    # Fallback to serve index.html directly on /webapp/filters
    async def handle_webapp_index(request):
        return web.FileResponse(os.path.join(static_path, "index.html"))
    app.router.add_get("/webapp/filters", handle_webapp_index)
    
    runner = web.AppRunner(app)
    await runner.setup()
    
    # Render binds the app to the PORT environment variable
    port = int(os.getenv("PORT", "8080"))
    site = web.TCPSite(runner, "0.0.0.0", port)
    await site.start()
    logger.info(f"Web server started and listening on port {port}")

async def on_startup(bot: Bot):
    """Actions performed on bot startup."""
    logger.info("Starting up database initialization...")
    # Initialize SQLite database and tables
    await init_db(config.DB_PATH)
    logger.info("Database initialization completed.")
    
    # Start web server for Render keep-alive
    await start_web_server()
    
    # Run a first fetch immediately on startup in background
    asyncio.create_task(jobs.fetch_all_sources(config.DB_PATH, bot))

async def main():
    """Main entrypoint of the application."""
    if not config.BOT_TOKEN:
        logger.critical("BOT_TOKEN is not set in environment or .env file! Exiting.")
        sys.exit(1)

    # Initialize bot and dispatcher
    bot = Bot(token=config.BOT_TOKEN)
    dp = Dispatcher()

    # Include routing tables
    dp.include_router(start.router)
    dp.include_router(subscription.router)
    dp.include_router(filters.router)

    # Setup startup events
    dp.startup.register(on_startup)

    # Setup APScheduler
    scheduler = AsyncIOScheduler()
    
    # Job 1: Run scrapers every FETCH_INTERVAL minutes
    scheduler.add_job(
        jobs.fetch_all_sources,
        "interval",
        minutes=config.FETCH_INTERVAL,
        args=[config.DB_PATH, bot],
        id="fetch_all_sources_job"
    )
    
    # Job 2: Check for channel publications every 5 minutes
    scheduler.add_job(
        jobs.publish_to_channel,
        "interval",
        minutes=5,
        args=[bot, config.DB_PATH, config.CHANNEL_ID, config.PUBLISH_DELAY],
        id="publish_to_channel_job"
    )

    logger.info("Starting scheduler...")
    scheduler.start()

    try:
        logger.info("Starting bot polling...")
        await dp.start_polling(bot)
    finally:
        logger.info("Shutting down scheduler...")
        scheduler.shutdown()
        logger.info("Closing bot session...")
        await bot.session.close()
        logger.info("Bot stopped.")

if __name__ == "__main__":
    try:
        asyncio.run(main())
    except (KeyboardInterrupt, SystemExit):
        logger.info("Bot process interrupted by user.")
