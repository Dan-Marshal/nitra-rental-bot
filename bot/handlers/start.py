from aiogram import Router, F
from aiogram.filters import Command, CommandStart
from aiogram.types import Message, CallbackQuery, InlineKeyboardMarkup, InlineKeyboardButton, ReplyKeyboardMarkup, KeyboardButton
from bot.config import DB_PATH
from bot.db import queries
from bot.locales import LOCALES
import asyncpg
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
        conn = await asyncpg.connect(DB_PATH)
        try:
            row = await conn.fetchrow("""
                SELECT expires_at FROM subscriptions 
                WHERE user_id = $1 AND expires_at > $2 AND is_active = 1
                ORDER BY expires_at DESC LIMIT 1
            """, user_id, datetime.utcnow().isoformat())
            expires_at_str = row["expires_at"] if row else "unknown"
        finally:
            await conn.close()
                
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
        
    conn = await asyncpg.connect(DB_PATH)
    try:
        # 1. Total users
        total_users = await conn.fetchval("SELECT COUNT(*) FROM users")
            
        # 2. Active premium subscriptions
        now_str = datetime.utcnow().isoformat()
        active_subs = await conn.fetchval("SELECT COUNT(*) FROM subscriptions WHERE is_active = 1 AND expires_at > $1", now_str)
            
        # 3. Total listings
        total_listings = await conn.fetchval("SELECT COUNT(*) FROM listings")
            
        # 4. Listings in last 24h
        from datetime import timedelta
        day_ago = (datetime.utcnow() - timedelta(days=1)).isoformat()
        listings_24h = await conn.fetchval("SELECT COUNT(*) FROM listings WHERE first_seen > $1", day_ago)
            
        # 5. Language breakdown
        lang_rows = await conn.fetch("SELECT language, COUNT(*) FROM users GROUP BY language")
    finally:
        await conn.close()
            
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
        await message.answer("❌ Формат: <code>/grant &lt;user_id или @username&gt; &lt;days&gt;</code>", parse_mode="HTML")
        return
        
    target_input = args[1]
    
    try:
        days = int(args[2])
    except ValueError:
        await message.answer("❌ Количество дней должно быть числом.", parse_mode="HTML")
        return
        
    try:
        target_user_id = int(target_input)
    except ValueError:
        # Resolve username from database
        target_user_id = await queries.get_user_id_by_username(DB_PATH, target_input)
        if not target_user_id:
            await message.answer(f"❌ Пользователь <code>{target_input}</code> не найден в базе данных (ему нужно запустить бота хотя бы один раз).", parse_mode="HTML")
            return
        
    await queries.add_subscription(
        db_path=DB_PATH,
        user_id=target_user_id,
        stars_paid=0,
        payload=f"granted_by_admin_{days}_days",
        duration_days=days
    )
    
    await message.answer(f"✅ Пользователю <code>{target_input}</code> (ID: <code>{target_user_id}</code>) успешно выдана подписка на <b>{days}</b> дней!", parse_mode="HTML")
