import logging
import time
import html
from datetime import datetime, timezone
from aiogram import Router, F
from aiogram.filters import Command, CommandStart, CommandObject
from aiogram.types import Message, CallbackQuery, InlineKeyboardMarkup, InlineKeyboardButton, ReplyKeyboardMarkup, KeyboardButton
from bot.config import DB_PATH
from bot.db import queries
from bot.locales import LOCALES

logger = logging.getLogger(__name__)
router = Router()

async def get_lang(user_id: int) -> str:
    """Helper to get user language, fallback to 'ru'."""
    return await queries.get_user_language(DB_PATH, user_id)

def get_main_keyboard(lang: str) -> ReplyKeyboardMarkup:
    """Generates localized persistent reply keyboard."""
    kb = ReplyKeyboardMarkup(
        keyboard=[
            [
                KeyboardButton(text=LOCALES[lang]["menu_last_listings"])
            ],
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
        is_persistent=True,
        one_time_keyboard=False
    )
    return kb


_DM_TYPE_MAP = {
    "r": "room",
    "h": "shared",
    "s": "studio",
    "a": "apartment",
}


def parse_dommap_payload(args: str) -> dict | None:
    """Parse compact Dommap deep-link payload like `dm_p0-700_ta_gm_luk`."""
    if not args or not args.startswith("dm_"):
        return None

    parsed: dict = {}
    for token in args.split("_")[1:]:
        if not token:
            continue
        if token.startswith("p") and "-" in token[1:]:
            try:
                lo_s, hi_s = token[1:].split("-", 1)
                lo = max(0, min(5000, int(lo_s))) if lo_s else 0
                hi = max(lo, min(5000, int(hi_s))) if hi_s else 3000
                parsed["price_min"] = lo
                parsed["price_max"] = hi
            except ValueError:
                pass
        elif token == "tall":
            parsed["housing_type"] = None
        elif token.startswith("t") and len(token) > 1:
            types = []
            for ch in token[1:]:
                mapped = _DM_TYPE_MAP.get(ch)
                if mapped and mapped not in types:
                    types.append(mapped)
            parsed["housing_type"] = ",".join(types) if types else None
        elif token == "gm":
            parsed["gender_filter"] = "male"
        elif token == "gf":
            parsed["gender_filter"] = "female"
        elif token == "ga":
            parsed["gender_filter"] = "any"
        elif token in ("luk", "lsk", "lru"):
            parsed["language"] = token[1:]
        elif token == "cba":
            parsed["city"] = "bratislava"
        elif token == "cni":
            parsed["city"] = "nitra"

    return parsed if parsed else None


@router.message(CommandStart())
async def cmd_start(message: Message, command: CommandObject):
    user_id = message.from_user.id
    username = message.from_user.username
    first_name = message.from_user.first_name

    # Register user in DB
    await queries.get_or_create_user(DB_PATH, user_id, username, first_name)

    dm = parse_dommap_payload((command.args or "").strip())
    if dm:
        if dm.get("language") in ("uk", "sk", "ru"):
            await queries.update_user_language(DB_PATH, user_id, dm["language"])
        if "price_min" in dm:
            await queries.update_user_filter(DB_PATH, user_id, "price_min", dm["price_min"])
        if "price_max" in dm:
            await queries.update_user_filter(DB_PATH, user_id, "price_max", dm["price_max"])
        if "housing_type" in dm:
            await queries.update_user_filter(DB_PATH, user_id, "housing_type", dm["housing_type"])
        if "gender_filter" in dm:
            await queries.update_user_filter(DB_PATH, user_id, "gender_filter", dm["gender_filter"])
        if "city" in dm:
            await queries.update_user_filter(DB_PATH, user_id, "city", dm["city"])

        lang = await get_lang(user_id)
        confirm_text = {
            "uk": "✅ <b>Фільтри з Dommap застосовано!</b>\n\nТепер бот знає, яке житло ви шукаєте. Перевірте налаштування нижче — коли з’явиться відповідний варіант, ви отримаєте сповіщення першими.",
            "sk": "✅ <b>Filtre z Dommap boli uložené!</b>\n\nBot teraz pozná vaše kritériá. Skontrolujte nastavenia nižšie — keď pribudne vhodná ponuka, dostanete okamžité upozornenie.",
            "ru": "✅ <b>Фильтры с Dommap применены!</b>\n\nТеперь бот знает, какое жильё вы ищете. Проверьте настройки ниже — как только появится подходящий вариант, вы получите уведомление первым.",
        }.get(lang, "✅ <b>Фильтры с Dommap применены!</b>")

        await message.answer(confirm_text, reply_markup=get_main_keyboard(lang), parse_mode="HTML")
        from bot.handlers.filters import send_filters_menu
        await send_filters_menu(message, user_id)
        return

    lang = await get_lang(user_id)
    await message.answer(
        LOCALES[lang]["welcome"],
        reply_markup=get_main_keyboard(lang),
        parse_mode="HTML"
    )


@router.message(Command("help"))
async def cmd_help(message: Message):
    user_id = message.from_user.id
    await queries.get_or_create_user(DB_PATH, user_id, message.from_user.username, message.from_user.first_name)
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
        async with queries.db_connection(DB_PATH) as conn:
            row = await conn.fetchrow("""
                SELECT expires_at FROM subscriptions 
                WHERE user_id = $1 AND expires_at > $2 AND is_active = 1
                ORDER BY expires_at DESC LIMIT 1
            """, user_id, datetime.now(timezone.utc).isoformat())
            expires_at_str = row["expires_at"] if row else "unknown"
                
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
        
    async with queries.db_connection(DB_PATH) as conn:
        # 1. Total users
        total_users = await conn.fetchval("SELECT COUNT(*) FROM users")
            
        # 2. Active premium subscriptions
        now_str = datetime.now(timezone.utc).isoformat()
        active_subs = await conn.fetchval("SELECT COUNT(*) FROM subscriptions WHERE is_active = 1 AND expires_at > $1", now_str)
            
        # 3. Total listings
        total_listings = await conn.fetchval("SELECT COUNT(*) FROM listings")
            
        # 4. Listings in last 24h
        from datetime import timedelta
        day_ago = (datetime.now(timezone.utc) - timedelta(days=1)).isoformat()
        listings_24h = await conn.fetchval("SELECT COUNT(*) FROM listings WHERE first_seen > $1", day_ago)
            
        # 5. Language breakdown
        lang_rows = await conn.fetch("SELECT language, COUNT(*) FROM users GROUP BY language")
            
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


from bot.scheduler.jobs import passes_filters
from bot.utils.formatters import send_listing_card

# Dictionary to track last search request time per user_id to prevent spam
last_search_time = {}

@router.message(F.text.in_([LOCALES["ru"]["menu_last_listings"], LOCALES["uk"]["menu_last_listings"], LOCALES["sk"]["menu_last_listings"]]))
async def text_trigger_last_listings(message: Message):
    user_id = message.from_user.id
    lang = await get_lang(user_id)
    
    # 1. Check premium subscription
    is_active = await queries.has_active_subscription(DB_PATH, user_id)
    if not is_active:
        error_msg = {
            "ru": "⭐ <b>Эта функция доступна только для подписчиков с активной Premium-подпиской.</b>\n\nАктивировать её можно по кнопке «Подписка» или командой /subscribe.",
            "uk": "⭐ <b>Ця функція доступна лише для підписників з активною Premium-підпискою.</b>\n\nАктивувати її можна кнопкою «Підписка» або командою /subscribe.",
            "sk": "⭐ <b>Táto funkcia je dostupná iba pre predplatiteľov s aktívnym Premium predplatným.</b>\n\nAktivovať si ho môžete tlačidlom „Predplatné“ alebo príkazom /subscribe."
        }.get(lang, "⭐ <b>Эта функция доступна только для Premium-подписчиков.</b>")
        await message.answer(error_msg, parse_mode="HTML")
        return

    # 2. Anti-spam / Cooldown check (60 seconds)
    now = time.time()
    cooldown = 60.0
    if user_id in last_search_time:
        elapsed = now - last_search_time[user_id]
        if elapsed < cooldown:
            remaining = int(cooldown - elapsed)
            cooldown_msg = {
                "ru": f"⏳ <b>Пожалуйста, подождите {remaining} сек.</b> перед повторным запросом, чтобы не спамить бота.",
                "uk": f"⏳ <b>Будь ласка, зачекайте {remaining} сек.</b> перед повторним запитом, щоб не спамити бота.",
                "sk": f"⏳ <b>Počkajte prosím {remaining} sek.</b> pred ďalším dopytom, aby ste nespamovali bota."
            }.get(lang, f"⏳ Please wait {remaining} sec.")
            await message.answer(cooldown_msg, parse_mode="HTML")
            return

    # Record timestamp
    last_search_time[user_id] = now

    searching_msg = {
        "ru": "🔍 <b>Ищу последние подходящие объявления...</b>",
        "uk": "🔍 <b>Шукаю останні відповідні оголошення...</b>",
        "sk": "🔍 <b>Hľadám najnovšie vyhovujúce inzeráty...</b>"
    }.get(lang, "🔍 Searching...")
    status_msg = await message.answer(searching_msg, parse_mode="HTML")

    try:
        # 3. Get user filters
        filters = await queries.get_user_filters(DB_PATH, user_id)
        
        # 4. Get last 100 listings to filter
        latest_listings = await queries.get_latest_listings(DB_PATH, 100)
        
        # 5. Filter them in Python using passes_filters
        matching = []
        for l in latest_listings:
            if passes_filters(l, filters):
                # Skip commercial/garage
                if l.get("housing_type") in ["commercial", "garage"]:
                    continue
                matching.append(l)
                if len(matching) >= 10:
                    break

        if not matching:
            no_listings_msg = {
                "ru": "😔 <b>За последнее время не найдено объявлений, подходящих под ваши фильтры.</b>\n\nКак только что-то появится на рынке, бот сразу пришлет это вам!",
                "uk": "😔 <b>За останній час не знайдено оголошень, що відповідають вашим фільтрам.</b>\n\nЩойно щось з'явиться на ринку, бот одразу надішле це вам!",
                "sk": "😔 <b>Za posledné obdobie sa nenašli žiadne inzeráty vyhovujúce vašim filtrom.</b>\n\nHneď ako sa niečo objaví na trhu, bot vám to okamžite pošle!"
            }.get(lang, "No matching listings found.")
            await status_msg.edit_text(no_listings_msg, parse_mode="HTML")
            return

        # Delete "searching..." status message
        await status_msg.delete()

        # 6. Send matching listings one by one with a small delay
        import asyncio
        for l in matching:
            try:
                await send_listing_card(
                    bot=message.bot,
                    chat_id=user_id,
                    listing=l,
                    lang=lang,
                    is_channel=False,
                    is_alert=False
                )
            except Exception as send_err:
                logger.error(f"Error sending search result item: {send_err}")
                
            # Avoid hitting Telegram limits
            await asyncio.sleep(0.3)

    except Exception as e:
        logger.error(f"Error during user listings search: {e}")
        error_msg = {
            "ru": "❌ Произошла ошибка при поиске объявлений. Попробуйте позже.",
            "uk": "❌ Виникла помилка під час пошуку оголошень. Спробуйте пізніше.",
            "sk": "❌ Pri hľadaní inzerátov sa vyskytla chyba. Skúste to neskôr."
        }.get(lang, "❌ Error during search.")
        try:
            await status_msg.edit_text(error_msg, parse_mode="HTML")
        except Exception:
            await message.answer(error_msg, parse_mode="HTML")
