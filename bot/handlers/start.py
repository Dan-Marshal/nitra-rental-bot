from aiogram import Router, F
from aiogram.filters import Command, CommandStart
from aiogram.types import Message, CallbackQuery, InlineKeyboardMarkup, InlineKeyboardButton, ReplyKeyboardMarkup, KeyboardButton
from bot.config import DB_PATH
from bot.db import queries
from bot.locales import LOCALES
import aiosqlite
from datetime import datetime

router = Router()

async def get_lang(user_id: int) -> str:
    """Helper to get user language, fallback to 'ru'."""
    return await queries.get_user_language(DB_PATH, user_id)

def get_main_keyboard(lang: str) -> ReplyKeyboardMarkup:
    """Generates localized persistent reply keyboard."""
    # Row 1: Filters & Subscribe
    # Row 2: Status & Language
    kb = ReplyKeyboardMarkup(
        keyboard=[
            [
                KeyboardButton(text=LOCALES[lang]["menu_filters"]),
                KeyboardButton(text=LOCALES[lang]["menu_subscribe"])
            ],
            [
                KeyboardButton(text=LOCALES[lang]["menu_status"]),
                KeyboardButton(text=LOCALES[lang]["menu_lang"])
            ]
        ],
        resize_keyboard=True,
        persistent=True
    )
    return kb

@router.message(CommandStart())
@router.message(Command("help"))
async def cmd_start(message: Message):
    user_id = message.from_user.id
    username = message.from_user.username
    first_name = message.from_user.first_name
    
    # Register user in DB (default language is 'ru')
    await queries.get_or_create_user(DB_PATH, user_id, username, first_name)
    
    lang = await get_lang(user_id)
    await message.answer(
        LOCALES[lang]["welcome"], 
        reply_markup=get_main_keyboard(lang), 
        parse_mode="HTML"
    )

@router.message(Command("status"))
async def cmd_status(message: Message):
    user_id = message.from_user.id
    lang = await get_lang(user_id)
    await show_status(message, user_id, lang)

async def show_status(message: Message, user_id: int, lang: str):
    """Internal helper to show subscription status."""
    is_active = await queries.has_active_subscription(DB_PATH, user_id)
    
    if is_active:
        async with aiosqlite.connect(DB_PATH) as db:
            async with db.execute("""
                SELECT expires_at FROM subscriptions 
                WHERE user_id = ? AND expires_at > ? AND is_active = 1
                ORDER BY expires_at DESC LIMIT 1
            """, (user_id, datetime.utcnow().isoformat())) as cursor:
                row = await cursor.fetchone()
                expires_at_str = row[0] if row else "unknown"
                
        try:
            dt = datetime.fromisoformat(expires_at_str)
            formatted_date = dt.strftime("%d.%m.%Y o %H:%M" if lang == "sk" else "%d.%m.%Y в %H:%M")
        except Exception:
            formatted_date = expires_at_str

        status_text = LOCALES[lang]["status_active"].format(date=formatted_date)
    else:
        status_text = LOCALES[lang]["status_inactive"]
        
    await message.answer(status_text, reply_markup=get_main_keyboard(lang), parse_mode="HTML")

@router.message(Command("language"))
async def cmd_language(message: Message):
    user_id = message.from_user.id
    lang = await get_lang(user_id)
    await show_language_selection(message, lang)

async def show_language_selection(message: Message, lang: str):
    """Internal helper to send inline language options."""
    kb = InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="🇺🇦 Українська", callback_data="lang:uk")],
        [InlineKeyboardButton(text="🇸🇰 Slovenčina", callback_data="lang:sk")],
        [InlineKeyboardButton(text="🇷🇺 Русский", callback_data="lang:ru")]
    ])
    await message.answer(LOCALES[lang]["lang_prompt"], reply_markup=kb, parse_mode="HTML")

@router.callback_query(F.data.startswith("lang:"))
async def process_lang_choice(callback: CallbackQuery):
    user_id = callback.from_user.id
    choice = callback.data.split(":")[1]
    
    # Save choice in database
    await queries.update_user_language(DB_PATH, user_id, choice)
    await callback.answer()
    
    # Send confirmation and welcome message on the new language
    await callback.message.answer(LOCALES[choice]["lang_changed"], parse_mode="HTML")
    await callback.message.delete()
    
    # Show welcome message with the new Reply Keyboard
    await callback.message.answer(
        LOCALES[choice]["welcome"], 
        reply_markup=get_main_keyboard(choice), 
        parse_mode="HTML"
    )

# ── Reply Keyboard Text Triggers ─────────────────────────────────────

@router.message(F.text.in_([LOCALES["ru"]["menu_filters"], LOCALES["uk"]["menu_filters"], LOCALES["sk"]["menu_filters"]]))
async def text_trigger_filters(message: Message):
    user_id = message.from_user.id
    # We import send_filters_menu dynamically to avoid circular import issues
    from bot.handlers.filters import send_filters_menu
    await send_filters_menu(message, user_id)

@router.message(F.text.in_([LOCALES["ru"]["menu_subscribe"], LOCALES["uk"]["menu_subscribe"], LOCALES["sk"]["menu_subscribe"]]))
async def text_trigger_subscribe(message: Message):
    # Call the subscribe flow directly
    from bot.handlers.subscription import cmd_subscribe
    await cmd_subscribe(message)

@router.message(F.text.in_([LOCALES["ru"]["menu_status"], LOCALES["uk"]["menu_status"], LOCALES["sk"]["menu_status"]]))
async def text_trigger_status(message: Message):
    user_id = message.from_user.id
    lang = await get_lang(user_id)
    await show_status(message, user_id, lang)

@router.message(F.text.in_([LOCALES["ru"]["menu_lang"], LOCALES["uk"]["menu_lang"], LOCALES["sk"]["menu_lang"]]))
async def text_trigger_lang(message: Message):
    user_id = message.from_user.id
    lang = await get_lang(user_id)
    await show_language_selection(message, lang)

@router.message(Command("admin"))
async def cmd_admin(message: Message):
    user_id = message.from_user.id
    # Only Danylo (484622947) has access
    if user_id != 484622947:
        return
        
    async with aiosqlite.connect(DB_PATH) as db:
        # 1. Total users
        async with db.execute("SELECT COUNT(*) FROM users") as c:
            total_users = (await c.fetchone())[0]
            
        # 2. Active premium subscriptions
        now_str = datetime.utcnow().isoformat()
        async with db.execute("SELECT COUNT(*) FROM subscriptions WHERE is_active = 1 AND expires_at > ?", (now_str,)) as c:
            active_subs = (await c.fetchone())[0]
            
        # 3. Total listings
        async with db.execute("SELECT COUNT(*) FROM listings") as c:
            total_listings = (await c.fetchone())[0]
            
        # 4. Listings in last 24h
        from datetime import timedelta
        day_ago = (datetime.utcnow() - timedelta(days=1)).isoformat()
        async with db.execute("SELECT COUNT(*) FROM listings WHERE first_seen > ?", (day_ago,)) as c:
            listings_24h = (await c.fetchone())[0]
            
        # 5. Language breakdown
        async with db.execute("SELECT language, COUNT(*) FROM users GROUP BY language") as c:
            lang_rows = await c.fetchall()
            
    lang_stats = []
    for row in lang_rows:
        lang_stats.append(f"  • {row[0].upper()}: {row[1]}")
    lang_stats_str = "\n".join(lang_stats) if lang_stats else "  • нет данных"
            
    stats_text = (
        "📈 <b>АДМИН-ПАНЕЛЬ СТАТИСТИКИ</b> 📊\n\n"
        f"👥 <b>Пользователей в боте:</b> {total_users}\n"
        f"⭐ <b>Активных премиум-подписок:</b> {active_subs}\n\n"
        f"🏠 <b>Объявлений в базе:</b> {total_listings}\n"
        f"🆕 <b>Новых за последние 24 часа:</b> {listings_24h}\n\n"
        f"🌐 <b>Языки пользователей:</b>\n{lang_stats_str}\n\n"
        "<i>Данные обновляются в реальном времени.</i>"
    )
    
    await message.answer(stats_text, parse_mode="HTML")

@router.message(Command("grant"))
async def cmd_grant(message: Message):
    user_id = message.from_user.id
    # Only Danylo has access
    if user_id != 484622947:
        return
        
    args = message.text.split()
    if len(args) < 3:
        await message.answer("❌ Формат: <code>/grant &lt;user_id&gt; &lt;days&gt;</code>", parse_mode="HTML")
        return
        
    try:
        target_user_id = int(args[1])
        days = int(args[2])
    except ValueError:
        await message.answer("❌ ID пользователя и количество дней должны быть числами.", parse_mode="HTML")
        return
        
    await queries.add_subscription(
        db_path=DB_PATH,
        user_id=target_user_id,
        stars_paid=0,
        payload=f"granted_by_admin_{days}_days",
        duration_days=days
    )
    
    await message.answer(f"✅ Пользователю <code>{target_user_id}</code> успешно выдана подписка на <b>{days}</b> дней!", parse_mode="HTML")
