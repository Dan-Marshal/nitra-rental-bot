from aiogram import Router, F
from aiogram.filters import Command
from aiogram.types import Message, PreCheckoutQuery, LabeledPrice
from bot.config import DB_PATH, SUBSCRIPTION_PRICE_STARS
from bot.db import queries
from bot.locales import LOCALES
from bot.handlers.start import get_main_keyboard

router = Router()

async def get_lang(user_id: int) -> str:
    return await queries.get_user_language(DB_PATH, user_id)

@router.message(Command("subscribe"))
async def cmd_subscribe(message: Message):
    user_id = message.from_user.id
    lang = await get_lang(user_id)
    
    # Check active subscription
    is_active = await queries.has_active_subscription(DB_PATH, user_id)
    if is_active:
        await message.answer(
            LOCALES[lang]["subscribe_active"],
            reply_markup=get_main_keyboard(lang),
            parse_mode="HTML"
        )
    
    # Send invoice in preferred language
    await message.answer_invoice(
        title=LOCALES[lang]["invoice_title"],
        description=LOCALES[lang]["invoice_desc"],
        payload=f"sub_30d_{user_id}",
        provider_token="",  # Must be empty for Telegram Stars
        currency="XTR",
        prices=[
            LabeledPrice(label="Nitra Rental Bot Premium", amount=SUBSCRIPTION_PRICE_STARS)
        ]
    )

@router.pre_checkout_query()
async def process_pre_checkout(pre_checkout_query: PreCheckoutQuery):
    await pre_checkout_query.answer(ok=True)

@router.message(F.successful_payment)
async def process_successful_payment(message: Message):
    user_id = message.from_user.id
    lang = await get_lang(user_id)
    payment_info = message.successful_payment
    
    # Save subscription
    await queries.add_subscription(
        db_path=DB_PATH,
        user_id=user_id,
        stars_paid=payment_info.total_amount,
        payload=payment_info.invoice_payload,
        duration_days=30
    )
    
    await message.answer(LOCALES[lang]["pay_success"], reply_markup=get_main_keyboard(lang), parse_mode="HTML")
