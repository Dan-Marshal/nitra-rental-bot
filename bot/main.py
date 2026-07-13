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

async def handle_ping(request):
    """Simple ping handler for Render health checks."""
    return web.Response(text="OK")

async def start_web_server():
    """Starts a web server to keep Render service active."""
    app = web.Application()
    app.router.add_get("/", handle_ping)
    app.router.add_get("/ping", handle_ping)
    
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
