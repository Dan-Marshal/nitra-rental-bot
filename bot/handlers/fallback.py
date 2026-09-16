from aiogram import Router, F
from aiogram.types import Message
from bot.config import DB_PATH
from bot.db import queries
from bot.locales import LOCALES
from bot.handlers.start import get_main_keyboard

router = Router()

@router.message(F.text & ~F.text.startswith("/"))
async def handle_unknown_text_message(message: Message):
    """Fallback handler: catches unhandled non-command text and restores the persistent keyboard."""
    user_id = message.from_user.id
    lang = await queries.get_user_language(DB_PATH, user_id)
    await message.answer(
        LOCALES[lang]["welcome"],
        reply_markup=get_main_keyboard(lang),
        parse_mode="HTML"
    )
