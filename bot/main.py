import asyncio
import logging
import sys
import os
import time
from aiogram import Bot, Dispatcher
from apscheduler.schedulers.asyncio import AsyncIOScheduler
from aiohttp import web

# Import project modules
from bot import config
from bot.db.models import init_db
from bot.db import queries
from bot.handlers import start, subscription, filters, fallback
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

from aiogram.utils.web_app import safe_parse_webapp_init_data

def verify_telegram_init_data(init_data: str, token: str) -> dict | None:
    """Verifies Telegram WebApp initData string using aiogram's official validator."""
    if not init_data:
        return None
    try:
        # Validate and parse using aiogram's safe utility
        web_app_data = safe_parse_webapp_init_data(token=token, init_data=init_data)
        user_dict = {
            "id": web_app_data.user.id,
            "first_name": web_app_data.user.first_name,
            "last_name": web_app_data.user.last_name,
            "username": web_app_data.user.username,
            "language_code": web_app_data.user.language_code
        }
        return user_dict
    except ValueError as val_err:
        logger.error(f"Telegram WebApp signature validation failed: {val_err}")
    except Exception as e:
        logger.error(f"Error parsing Telegram WebApp init data: {e}")
    return None

async def handle_ping(request):
    """Simple ping handler for Render health checks."""
    return web.Response(text="OK")

async def handle_get_filters(request):
    """API endpoint to get user filters."""
    init_data = request.query.get("init_data", "")
    user_data = verify_telegram_init_data(init_data, config.BOT_TOKEN)
    
    if not user_data:
        return web.json_response({"error": "Invalid auth signature"}, status=403)
        
    user_id = user_data["id"]
    
    try:
        filters = await queries.get_user_filters(config.DB_PATH, user_id)
        lang = await queries.get_user_language(config.DB_PATH, user_id)
        
        # Add language to response payload
        filters["language"] = lang
        return web.json_response(filters)
    except Exception as e:
        logger.error(f"Error fetching filters for user {user_id}: {e}")
        return web.json_response({"error": "Internal server error"}, status=500)

async def update_telegram_dashboard(bot: Bot, user_id: int, message_id: int):
    """Asynchronously edits the Telegram filters dashboard message to show updated settings."""
    from bot.locales import LOCALES
    from bot.handlers.filters import get_housing_label, get_gender_label
    from aiogram.types import InlineKeyboardMarkup, InlineKeyboardButton, WebAppInfo
    
    try:
        filters = await queries.get_user_filters(config.DB_PATH, user_id)
        lang = await queries.get_user_language(config.DB_PATH, user_id)
        
        price_min = filters.get("price_min", 0)
        price_max = filters.get("price_max", 600)
        housing_type = filters.get("housing_type")
        minus_words = filters.get("minus_words", [])
        gender_filter = filters.get("gender_filter", "any")

        minus_words_str = ", ".join(minus_words) if minus_words else ("žiadne" if lang == "sk" else "нет")
        housing_label = get_housing_label(housing_type, lang)
        gender_label = get_gender_label(gender_filter, lang)

        text = LOCALES[lang]["filters_menu"].format(
            price_min=price_min,
            price_max=price_max,
            housing_type=housing_label,
            gender_filter=gender_label,
            minus_words=minus_words_str
        )

        btn_webapp_text = {
            "ru": "📱 Открыть настройки (Web App)",
            "sk": "📱 Otvoriť nastavenia (Web App)",
            "uk": "📱 Відкрити налаштування (Web App)"
        }.get(lang, "📱 Открыть настройки (Web App)")

        kb = InlineKeyboardMarkup(inline_keyboard=[
            [
                InlineKeyboardButton(text=btn_webapp_text, web_app=WebAppInfo(url=f"{config.WEBAPP_URL}?msg_id={message_id}"))
            ],
            [
                InlineKeyboardButton(text=LOCALES[lang]["btn_language"], callback_data="filter:change_lang"),
                InlineKeyboardButton(text=LOCALES[lang]["btn_close"], callback_data="filter:close")
            ]
        ])

        await bot.edit_message_text(
            chat_id=user_id,
            message_id=message_id,
            text=text,
            reply_markup=kb,
            parse_mode="HTML"
        )
        logger.info(f"Successfully edited filters message {message_id} for user {user_id}")
    except Exception as e:
        logger.error(f"Failed to edit filters message {message_id} for user {user_id}: {e}")

async def handle_post_filters(request):
    """API endpoint to save user filters."""
    try:
        data = await request.json()
    except Exception:
        return web.json_response({"error": "Invalid JSON"}, status=400)
        
    init_data = data.get("init_data", "")
    user_data = verify_telegram_init_data(init_data, config.BOT_TOKEN)
    
    if not user_data:
        return web.json_response({"error": "Invalid auth signature"}, status=403)
        
    user_id = user_data["id"]
    message_id = data.get("message_id")
    
    # Save each field
    try:
        # Validate and save prices
        p_min = None
        p_max = None
        if "price_min" in data:
            try:
                p_min = int(data["price_min"])
                if p_min < 0 or p_min > 5000:
                    return web.json_response({"error": "price_min must be between 0 and 5000"}, status=400)
            except (ValueError, TypeError):
                return web.json_response({"error": "Invalid price_min format"}, status=400)

        if "price_max" in data:
            try:
                p_max = int(data["price_max"])
                if p_max < 0 or p_max > 5000:
                    return web.json_response({"error": "price_max must be between 0 and 5000"}, status=400)
            except (ValueError, TypeError):
                return web.json_response({"error": "Invalid price_max format"}, status=400)

        if p_min is not None and p_max is not None and p_min > p_max:
            return web.json_response({"error": "price_min cannot be greater than price_max"}, status=400)

        if p_min is not None:
            await queries.update_user_filter(config.DB_PATH, user_id, "price_min", p_min)
        if p_max is not None:
            await queries.update_user_filter(config.DB_PATH, user_id, "price_max", p_max)
            
        # Save housing type
        if "housing_type" in data:
            await queries.update_user_filter(config.DB_PATH, user_id, "housing_type", data["housing_type"])
            
        # Save gender
        if "gender_filter" in data:
            await queries.update_user_filter(config.DB_PATH, user_id, "gender_filter", data["gender_filter"])
            
        # Save minus words (array of tags)
        if "minus_words" in data:
            await queries.update_user_filter(config.DB_PATH, user_id, "minus_words", data["minus_words"])
            
        # Trigger background telegram dashboard message update
        if message_id is not None:
            try:
                parsed_msg_id = int(message_id)
                bot = request.app.get("bot")
                if bot:
                    asyncio.create_task(update_telegram_dashboard(bot, user_id, parsed_msg_id))
            except (ValueError, TypeError):
                pass
            
        return web.json_response({"status": "success"})
    except Exception as e:
        logger.error(f"Error saving filters for user {user_id}: {e}")
        return web.json_response({"error": "Internal server error"}, status=500)

# In-memory history of API requests per client IP to support rate limiting
ip_request_history = {}

@web.middleware
async def rate_limit_middleware(request, handler):
    """Simple in-memory rate limiter middleware for /api/ endpoints.
    Allows up to 30 requests per minute per IP address.
    """
    if request.path.startswith("/api/"):
        # Render reverse proxy forwards client IP in X-Forwarded-For header
        peername = request.headers.get("X-Forwarded-For") or request.remote
        if peername:
            now = time.time()
            cutoff = now - 60.0
            
            # Clean up history for the peer and check limits
            history = ip_request_history.get(peername, [])
            history = [t for t in history if t > cutoff]
            
            if len(history) >= 30:
                logger.warning(f"Rate limit exceeded for IP: {peername}")
                return web.json_response(
                    {"error": "Too many requests. Please try again later."},
                    status=429
                )
                
            history.append(now)
            ip_request_history[peername] = history
            
            # Periodically prune stale IP keys to prevent memory leak
            if len(ip_request_history) > 500:
                stale_ips = [ip for ip, timestamps in ip_request_history.items() if not timestamps or timestamps[-1] <= cutoff]
                for ip in stale_ips:
                    ip_request_history.pop(ip, None)
            
    return await handler(request)

@web.middleware
async def security_headers_middleware(request, handler):
    """Adds security headers (CSP, X-Content-Type-Options) to all responses."""
    response = await handler(request)
    response.headers["Content-Security-Policy"] = (
        "default-src 'self'; "
        "script-src 'self' https://telegram.org; "
        "style-src 'self' 'unsafe-inline' https://fonts.googleapis.com; "
        "font-src 'self' https://fonts.gstatic.com; "
        "connect-src 'self'; "
        "img-src 'self' data:;"
    )
    response.headers["X-Content-Type-Options"] = "nosniff"
    return response

async def start_web_server(bot: Bot):
    """Starts a web server to keep Render service active."""
    app = web.Application(middlewares=[rate_limit_middleware, security_headers_middleware])
    app["bot"] = bot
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
    
    # Initialize global database connection pool
    import asyncpg
    logger.info("Initializing asyncpg connection pool...")
    queries.db_pool = await asyncpg.create_pool(
        config.DB_PATH,
        min_size=1,
        max_size=4
    )
    logger.info("Connection pool initialized successfully.")
    
    # Register bot commands for the persistent Telegram Menu button
    from aiogram.types import BotCommand, BotCommandScopeDefault
    commands = [
        BotCommand(command="start", description="Главное меню / Меню"),
        BotCommand(command="filters", description="Настройки фильтров"),
        BotCommand(command="status", description="Статус подписки"),
        BotCommand(command="subscribe", description="Оформить Premium"),
        BotCommand(command="language", description="Сменить язык"),
        BotCommand(command="help", description="Помощь"),
    ]
    try:
        await bot.set_my_commands(commands, scope=BotCommandScopeDefault())
        logger.info("Bot commands successfully registered.")
    except Exception as cmd_err:
        logger.warning(f"Failed to set bot commands: {cmd_err}")

    # Start web server for Render keep-alive
    await start_web_server(bot)
    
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

    # Include routing tables in strict priority order:
    # 1. subscription (invoices, payments, /subscribe)
    # 2. filters (/filters, language callbacks)
    # 3. start (commands, menu button text triggers)
    # 4. fallback (catches unhandled plain text and restores persistent keyboard)
    dp.include_router(subscription.router)
    dp.include_router(filters.router)
    dp.include_router(start.router)
    dp.include_router(fallback.router)

    # Setup startup events
    dp.startup.register(on_startup)

    # Setup APScheduler with staggered city schedules to avoid request bursts
    from apscheduler.triggers.cron import CronTrigger
    scheduler = AsyncIOScheduler()
    
    # Job 1a: Nitra scrapers at :00, :20, :40
    scheduler.add_job(
        jobs.fetch_all_sources,
        CronTrigger(minute="0,20,40"),
        args=[config.DB_PATH, bot, "nitra"],
        id="fetch_all_sources_job",
        max_instances=1,
        coalesce=True
    )

    # Job 1b: Bratislava scrapers staggered at :10, :30, :50 (enabled via ENABLE_BRATISLAVA=1)
    if config.ENABLE_BRATISLAVA:
        scheduler.add_job(
            jobs.fetch_all_sources,
            CronTrigger(minute="10,30,50"),
            args=[config.DB_PATH, bot, "bratislava"],
            id="fetch_bratislava_sources_job",
            max_instances=1,
            coalesce=True
        )
        logger.info("Bratislava staggered scraper enabled (Cron minute=10,30,50).")
    
    # Job 2: Check for channel publications every 5 minutes
    scheduler.add_job(
        jobs.publish_to_channel,
        "interval",
        minutes=5,
        args=[bot, config.DB_PATH, config.CHANNEL_ID, config.PUBLISH_DELAY],
        id="publish_to_channel_job",
        max_instances=1,
        coalesce=True
    )

    # Job 3: Daily cluster liveness check & Time-to-Rent (days_on_market) tracking
    scheduler.add_job(
        jobs.check_listings_liveness,
        "interval",
        hours=24,
        args=[config.DB_PATH],
        id="check_listings_liveness_job",
        max_instances=1,
        coalesce=True
    )

    # Job 4: Push fresh public listings snapshots to Dommap Cloudflare KV every 20 minutes
    from bot.utils.dommap_sync import sync_all_cities_snapshots
    scheduler.add_job(
        sync_all_cities_snapshots,
        "interval",
        minutes=20,
        args=[config.DB_PATH],
        id="sync_dommap_snapshot_job",
        max_instances=1,
        coalesce=True
    )

    logger.info("Starting scheduler...")
    scheduler.start()

    try:
        logger.info("Starting bot polling...")
        await dp.start_polling(bot)
    finally:
        logger.info("Shutting down scheduler...")
        scheduler.shutdown()
        
        # Safely shut down database connection pool
        if queries.db_pool:
            logger.info("Closing database connection pool...")
            await queries.db_pool.close()
            
        logger.info("Closing bot session...")
        await bot.session.close()
        logger.info("Bot stopped.")

if __name__ == "__main__":
    try:
        asyncio.run(main())
    except (KeyboardInterrupt, SystemExit):
        logger.info("Bot process interrupted by user.")
