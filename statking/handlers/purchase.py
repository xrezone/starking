"""
Модуль для покупки дополнительных запросов за звёзды.
"""

import logging
from datetime import datetime
from aiogram import Router, F
from aiogram.types import CallbackQuery, Message, InlineKeyboardMarkup, InlineKeyboardButton, LabeledPrice
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select

from db.models import User, Transaction, TransactionStatus
from services.settings import get_setting
from utils.i18n import get_text, get_user_language, DEFAULT_LANGUAGE

router = Router()


@router.callback_query(F.data == "menu:buy_requests")
async def show_buy_requests_menu(callback: CallbackQuery, session: AsyncSession):
    stmt = select(User).where(User.telegram_id == callback.from_user.id)
    result = await session.execute(stmt)
    user = result.scalar_one_or_none()
    if not user:
        await callback.answer("Ошибка", show_alert=True)
        return

    lang = user.language or DEFAULT_LANGUAGE

    price_per_request = int(await get_setting(session, "price_per_request", "5"))

    options = [
        (10, price_per_request * 10),
        (25, price_per_request * 25),
        (50, price_per_request * 50),
        (100, price_per_request * 100),
    ]

    text = (
        get_text(lang, "buy_requests_title") + "\n\n" +
        get_text(lang, "buy_requests_price", price=price_per_request) + "\n" +
        get_text(lang, "buy_requests_current", count=user.bonus_requests) + "\n\n" +
        get_text(lang, "buy_requests_choose")
    )

    keyboard_buttons = []
    for count, stars in options:
        keyboard_buttons.append([InlineKeyboardButton(
            text=f"{count} {get_text(lang, 'requests')} = {stars} ⭐",
            callback_data=f"buy:requests:{count}"
        )])
    keyboard_buttons.append([InlineKeyboardButton(text=get_text(lang, "btn_back"), callback_data="menu:back")])

    keyboard = InlineKeyboardMarkup(inline_keyboard=keyboard_buttons)

    await callback.message.edit_text(text, reply_markup=keyboard)
    await callback.answer()


@router.callback_query(F.data.startswith("buy:requests:"))
async def process_requests_purchase(callback: CallbackQuery, session: AsyncSession):
    count = int(callback.data.split(":")[2])
    stmt = select(User).where(User.telegram_id == callback.from_user.id)
    result = await session.execute(stmt)
    user = result.scalar_one_or_none()
    if not user:
        await callback.answer("Ошибка", show_alert=True)
        return

    lang = user.language or DEFAULT_LANGUAGE

    price_per_request = int(await get_setting(session, "price_per_request", "5"))
    total_stars = count * price_per_request

    title = f"{count} {get_text(lang, 'requests')}"
    description = get_text(lang, "buy_requests_description", count=count)
    payload = f"req_{callback.from_user.id}_{total_stars}"

    await callback.bot.send_invoice(
        chat_id=callback.from_user.id,
        title=title,
        description=description,
        payload=payload,
        currency="XTR",
        prices=[LabeledPrice(label=title, amount=total_stars)],
        start_parameter="buy_requests",
    )
    await callback.answer()


async def handle_requests_purchase(message: Message, session: AsyncSession, payload: str, lang: str):
    # payload format: req_<user_id>_<amount>
    parts = payload.split("_")
    if len(parts) != 3:
        await message.answer("Ошибка платежа.")
        return
    _, user_id_str, amount_str = parts
    try:
        user_id = int(user_id_str)
        amount = int(amount_str)
    except ValueError:
        await message.answer("Ошибка платежа.")
        return

    stmt = select(User).where(User.telegram_id == user_id)
    result = await session.execute(stmt)
    user = result.scalar_one_or_none()
    if not user:
        await message.answer("Пользователь не найден.")
        return

    price_per_request = int(await get_setting(session, "price_per_request", "5"))
    requests_bought = amount // price_per_request
    if requests_bought == 0:
        await message.answer(get_text(lang, "payment_insufficient"))
        return

    user.bonus_requests += requests_bought

    transaction = Transaction(
        user_id=user.id,
        amount_stars=amount,
        subscription_type=f"requests_{requests_bought}",
        telegram_payment_charge_id=message.successful_payment.telegram_payment_charge_id,
        status=TransactionStatus.COMPLETED,
        completed_at=datetime.utcnow()
    )
    session.add(transaction)
    await session.commit()

    from handlers.start import _get_available_requests  # чтобы не было циклического импорта
    available = _get_available_requests(user)
    await message.answer(
        get_text(lang, "payment_success_requests", count=requests_bought, available=available),
        reply_markup=InlineKeyboardMarkup(inline_keyboard=[
            [InlineKeyboardButton(text=get_text(lang, "btn_back"), callback_data="menu:back")]
        ])
    )