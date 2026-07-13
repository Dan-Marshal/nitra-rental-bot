from aiogram import Router, F
from aiogram.filters import Command
from aiogram.types import Message, CallbackQuery, InlineKeyboardMarkup, InlineKeyboardButton, WebAppInfo
from bot.config import DB_PATH, WEBAPP_URL
from bot.db import queries
from bot.locales import LOCALES

router = Router()

async def get_lang(user_id: int) -> str:
    return await queries.get_user_language(DB_PATH, user_id)

def get_housing_label(ht: str, lang: str) -> str:
    if not ht:
        return LOCALES[lang]["housing_all"]
    
    # Can handle comma-separated housing types in label
    types = ht.split(",")
    mapping = {
        "room": LOCALES[lang]["housing_room"],
        "studio": LOCALES[lang]["housing_studio"],
        "apartment": LOCALES[lang]["housing_apartment"],
        "shared": LOCALES[lang]["housing_shared"],
    }
    
    labels = [mapping.get(t.strip(), LOCALES[lang]["housing_all"]) for t in types if t.strip()]
    return ", ".join(labels) if labels else LOCALES[lang]["housing_all"]

def get_gender_label(gf: str, lang: str) -> str:
    mapping = {
        "male": LOCALES[lang]["gender_male"],
        "female": LOCALES[lang]["gender_female"],
        "any": LOCALES[lang]["gender_any"]
    }
    return mapping.get(gf, LOCALES[lang]["gender_any"])

async def send_filters_menu(message: Message, user_id: int):
    """Generates and sends the main filters dashboard with Web App open button."""
    lang = await get_lang(user_id)
    filters = await queries.get_user_filters(DB_PATH, user_id)
    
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

    # Localized Web App button text
    btn_webapp_text = {
        "ru": "📱 Открыть настройки (Web App)",
        "sk": "📱 Otvoriť nastavenia (Web App)",
        "uk": "📱 Відкрити налаштування (Web App)"
    }.get(lang, "📱 Открыть настройки (Web App)")

    # If it is a new message from command
    if not message.from_user.is_bot:
        sent_message = await message.answer(text, parse_mode="HTML")
        msg_id = sent_message.message_id
        
        kb = InlineKeyboardMarkup(inline_keyboard=[
            [
                InlineKeyboardButton(text=btn_webapp_text, web_app=WebAppInfo(url=f"{WEBAPP_URL}?msg_id={msg_id}"))
            ],
            [
                InlineKeyboardButton(text=LOCALES[lang]["btn_language"], callback_data="filter:change_lang"),
                InlineKeyboardButton(text=LOCALES[lang]["btn_close"], callback_data="filter:close")
            ]
        ])
        await sent_message.edit_reply_markup(reply_markup=kb)
    else:
        # If editing an existing dashboard
        msg_id = message.message_id
        kb = InlineKeyboardMarkup(inline_keyboard=[
            [
                InlineKeyboardButton(text=btn_webapp_text, web_app=WebAppInfo(url=f"{WEBAPP_URL}?msg_id={msg_id}"))
            ],
            [
                InlineKeyboardButton(text=LOCALES[lang]["btn_language"], callback_data="filter:change_lang"),
                InlineKeyboardButton(text=LOCALES[lang]["btn_close"], callback_data="filter:close")
            ]
        ])
        await message.edit_text(text, reply_markup=kb, parse_mode="HTML")

@router.message(Command("filters"))
async def cmd_filters(message: Message):
    user_id = message.from_user.id
    await queries.get_or_create_user(DB_PATH, user_id, message.from_user.username, message.from_user.first_name)
    await send_filters_menu(message, user_id)

# Handle text reply-keyboard clicks as well
@router.message(F.text.in_(["⚙️ Фильтры", "⚙️ Filtre", "⚙️ Фільтри"]))
async def menu_filters_click(message: Message):
    user_id = message.from_user.id
    await send_filters_menu(message, user_id)

@router.callback_query(F.data == "filter:close")
async def cb_close_filters(callback: CallbackQuery):
    await callback.message.delete()
    await callback.answer()

# ── Language selection ──────────────────────────────────────────────

@router.callback_query(F.data == "filter:change_lang")
async def cb_change_lang(callback: CallbackQuery):
    user_id = callback.from_user.id
    lang = await get_lang(user_id)
    
    kb = InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="🇺🇦 Українська", callback_data="filter_lang:uk")],
        [InlineKeyboardButton(text="🇸🇰 Slovenčina", callback_data="filter_lang:sk")],
        [InlineKeyboardButton(text="🇷🇺 Русский", callback_data="filter_lang:ru")]
    ])
    
    await callback.message.edit_text(
        LOCALES[lang]["lang_prompt"],
        reply_markup=kb,
        parse_mode="HTML"
    )
    await callback.answer()

@router.callback_query(F.data.startswith("filter_lang:"))
async def process_filter_lang_choice(callback: CallbackQuery):
    user_id = callback.from_user.id
    choice = callback.data.split(":")[1]
    
    await queries.update_user_language(DB_PATH, user_id, choice)
    await callback.answer()
    await callback.message.delete()
    
    # Return to filters menu with the new language
    await send_filters_menu(callback.message, user_id)
