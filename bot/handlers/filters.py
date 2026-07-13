import re
from aiogram import Router, F
from aiogram.filters import Command
from aiogram.types import Message, CallbackQuery, InlineKeyboardMarkup, InlineKeyboardButton
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import StatesGroup, State
from bot.config import DB_PATH
from bot.db import queries
from bot.locales import LOCALES

router = Router()

class FilterStates(StatesGroup):
    waiting_for_price = State()
    waiting_for_minus_words = State()

async def get_lang(user_id: int) -> str:
    return await queries.get_user_language(DB_PATH, user_id)

def get_housing_label(ht: str, lang: str) -> str:
    if not ht:
        return LOCALES[lang]["housing_all"]
    mapping = {
        "room": LOCALES[lang]["housing_room"],
        "studio": LOCALES[lang]["housing_studio"],
        "apartment": LOCALES[lang]["housing_apartment"],
        "shared": LOCALES[lang]["housing_shared"],
    }
    return mapping.get(ht, LOCALES[lang]["housing_all"])

def get_gender_label(gf: str, lang: str) -> str:
    mapping = {
        "male": LOCALES[lang]["gender_male"],
        "female": LOCALES[lang]["gender_female"],
        "any": LOCALES[lang]["gender_any"]
    }
    return mapping.get(gf, LOCALES[lang]["gender_any"])

async def send_filters_menu(message: Message, user_id: int):
    """Generates and sends the main filters menu in the preferred language."""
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

    kb = InlineKeyboardMarkup(inline_keyboard=[
        [
            InlineKeyboardButton(text=LOCALES[lang]["btn_price"], callback_data="filter:set_price"),
            InlineKeyboardButton(text=LOCALES[lang]["btn_housing"], callback_data="filter:set_housing")
        ],
        [
            InlineKeyboardButton(text=LOCALES[lang]["btn_gender"], callback_data="filter:set_gender"),
            InlineKeyboardButton(text=LOCALES[lang]["btn_minus"], callback_data="filter:set_minus")
        ],
        [
            InlineKeyboardButton(text=LOCALES[lang]["btn_language"], callback_data="filter:change_lang")
        ],
        [
            InlineKeyboardButton(text=LOCALES[lang]["btn_close"], callback_data="filter:close")
        ]
    ])

    await message.answer(text, reply_markup=kb, parse_mode="HTML")

@router.message(Command("filters"))
async def cmd_filters(message: Message):
    user_id = message.from_user.id
    await queries.get_or_create_user(DB_PATH, user_id, message.from_user.username, message.from_user.first_name)
    await send_filters_menu(message, user_id)

@router.callback_query(F.data == "filter:close")
async def cb_close_filters(callback: CallbackQuery):
    await callback.message.delete()
    await callback.answer()

# ── Price filter flow ───────────────────────────────────────────────

@router.callback_query(F.data == "filter:set_price")
async def cb_set_price(callback: CallbackQuery, state: FSMContext):
    user_id = callback.from_user.id
    lang = await get_lang(user_id)
    await callback.message.answer(LOCALES[lang]["price_prompt"], parse_mode="HTML")
    await state.set_state(FilterStates.waiting_for_price)
    await callback.answer()

@router.message(FilterStates.waiting_for_price)
async def process_price_input(message: Message, state: FSMContext):
    text = message.text.strip().replace(" ", "")
    user_id = message.from_user.id
    lang = await get_lang(user_id)

    match = re.match(r"^(\d+)-(\d+)$", text)
    if match:
        p_min = int(match.group(1))
        p_max = int(match.group(2))
    elif text.isdigit():
        p_min = 0
        p_max = int(text)
    else:
        await message.answer(LOCALES[lang]["price_invalid"], parse_mode="HTML")
        return

    if p_min < 0: p_min = 0
    if p_max > 2000: p_max = 2000
    if p_min > p_max:
        p_min, p_max = p_max, p_min

    await queries.update_user_filter(DB_PATH, user_id, "price_min", p_min)
    await queries.update_user_filter(DB_PATH, user_id, "price_max", p_max)
    
    await state.clear()
    await message.answer(LOCALES[lang]["price_updated"])
    await send_filters_menu(message, user_id)

# ── Housing type filter flow ────────────────────────────────────────

@router.callback_query(F.data == "filter:set_housing")
async def cb_set_housing(callback: CallbackQuery):
    user_id = callback.from_user.id
    lang = await get_lang(user_id)
    
    kb = InlineKeyboardMarkup(inline_keyboard=[
        [
            InlineKeyboardButton(text=LOCALES[lang]["housing_room"], callback_data="housing:room"),
            InlineKeyboardButton(text=LOCALES[lang]["housing_studio"], callback_data="housing:studio")
        ],
        [
            InlineKeyboardButton(text=LOCALES[lang]["housing_apartment"], callback_data="housing:apartment"),
            InlineKeyboardButton(text=LOCALES[lang]["housing_shared"], callback_data="housing:shared")
        ],
        [
            InlineKeyboardButton(text=LOCALES[lang]["housing_all"], callback_data="housing:all")
        ]
    ])
    await callback.message.edit_text(
        LOCALES[lang]["housing_prompt"],
        reply_markup=kb,
        parse_mode="HTML"
    )
    await callback.answer()

@router.callback_query(F.data.startswith("housing:"))
async def process_housing_choice(callback: CallbackQuery):
    user_id = callback.from_user.id
    choice = callback.data.split(":")[1]
    
    value = None if choice == "all" else choice
    await queries.update_user_filter(DB_PATH, user_id, "housing_type", value)
    
    await callback.answer()
    await callback.message.delete()
    await send_filters_menu(callback.message, user_id)

# ── Gender filter flow ──────────────────────────────────────────────

@router.callback_query(F.data == "filter:set_gender")
async def cb_set_gender(callback: CallbackQuery):
    user_id = callback.from_user.id
    lang = await get_lang(user_id)
    
    kb = InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text=LOCALES[lang]["gender_male"], callback_data="gender:male")],
        [InlineKeyboardButton(text=LOCALES[lang]["gender_female"], callback_data="gender:female")],
        [InlineKeyboardButton(text=LOCALES[lang]["gender_any"], callback_data="gender:any")]
    ])
    await callback.message.edit_text(
        LOCALES[lang]["gender_prompt"],
        reply_markup=kb,
        parse_mode="HTML"
    )
    await callback.answer()

@router.callback_query(F.data.startswith("gender:"))
async def process_gender_choice(callback: CallbackQuery):
    user_id = callback.from_user.id
    choice = callback.data.split(":")[1]
    
    await queries.update_user_filter(DB_PATH, user_id, "gender_filter", choice)
    await callback.answer()
    await callback.message.delete()
    await send_filters_menu(callback.message, user_id)

# ── Minus words filter flow ──────────────────────────────────────────

@router.callback_query(F.data == "filter:set_minus")
async def cb_set_minus(callback: CallbackQuery, state: FSMContext):
    user_id = callback.from_user.id
    lang = await get_lang(user_id)
    await callback.message.answer(LOCALES[lang]["minus_prompt"], parse_mode="HTML")
    await state.set_state(FilterStates.waiting_for_minus_words)
    await callback.answer()

@router.message(FilterStates.waiting_for_minus_words)
async def process_minus_words_input(message: Message, state: FSMContext):
    text = message.text.strip().lower()
    user_id = message.from_user.id
    lang = await get_lang(user_id)

    # Check for empty word input
    if text in ["ziadne", "žiadne", "none", "no", "0", "zmazat", "нет", "ні", "очистить"]:
        words = []
    else:
        words = [w.strip() for w in text.split(",") if w.strip()]

    await queries.update_user_filter(DB_PATH, user_id, "minus_words", words)
    await state.clear()
    
    await message.answer(LOCALES[lang]["minus_updated"])
    await send_filters_menu(message, user_id)

# ── Language selection directly from filters ────────────────────────

@router.callback_query(F.data == "filter:change_lang")
async def cb_change_lang(callback: CallbackQuery):
    user_id = callback.from_user.id
    lang = await get_lang(user_id)
    
    # Selection in order: ukrainian, slovak, russian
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
    # Return to filters menu in the new language
    await send_filters_menu(callback.message, user_id)
