"""
Модуль для управления подпиской Premium.
"""

import logging
from datetime import datetime, timedelta
from aiogram import Router, F
from aiogram.types import CallbackQuery, Message, InlineKeyboardMarkup, InlineKeyboardButton, LabeledPrice, PreCheckoutQuery
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select

from db.models import User, SubscriptionType, Transaction, TransactionStatus
from config import settings
from handlers.purchase import handle_requests_purchase
from utils.i18n import get_text, get_user_language, DEFAULT_LANGUAGE

router = Router()

SUBSCRIPTION_PRICE = 1000  # Premium стоит 1000 звёзд
SUBSCRIPTION_LIMIT = 50     # 50 запросов


@router.callback_query(F.data == "menu:subscription")
async def show_subscription_menu(callback: CallbackQuery, session: AsyncSession):
    stmt = select(User).where(User.telegram_id == callback.from_user.id)
    result = await session.execute(stmt)
    user = result.scalar_one_or_none()
    if not user:
        await callback.answer("Ошибка", show_alert=True)
        return

    lang = user.language or DEFAULT_LANGUAGE

    # Функция для расчёта доступных запросов (можно импортировать, но для простоты скопируем)
    def _get_available(u):
        base = 5 if u.subscription == SubscriptionType.FREE else 50
        if u.subscription == SubscriptionType.PREMIUM and u.subscription_expiry and u.subscription_expiry < datetime.utcnow():
            base = 5
        return base + u.bonus_requests - u.requests_used

    text = (
        get_text(lang, "subscription_title") + "\n\n" +
        get_text(lang, "subscription_status", status=user.subscription.value.upper()) + "\n" +
        get_text(lang, "subscription_available", count=_get_available(user)) + "\n\n" +
        get_text(lang, "subscription_features") + "\n\n" +
        get_text(lang, "btn_buy_premium")
    )

    keyboard = InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text=get_text(lang, "btn_buy_premium"), callback_data="sub:buy:premium")],
        [InlineKeyboardButton(text=get_text(lang, "btn_back"), callback_data="menu:back")]
    ])

    await callback.message.edit_text(text, reply_markup=keyboard)
    await callback.answer()


@router.callback_query(F.data == "sub:buy:premium")
async def process_premium_purchase(callback: CallbackQuery, session: AsyncSession):
    stmt = select(User).where(User.telegram_id == callback.from_user.id)
    result = await session.execute(stmt)
    user = result.scalar_one_or_none()
    if not user:
        await callback.answer("Пользователь не найден.", show_alert=True)
        return

    lang = user.language or DEFAULT_LANGUAGE

    title = get_text(lang, "subscription_title")
    description = get_text(lang, "subscription_features")
    payload = f"sub_premium_{callback.from_user.id}_{datetime.utcnow().timestamp()}"

    await callback.bot.send_invoice(
        chat_id=callback.from_user.id,
        title=title,
        description=description,
        payload=payload,
        currency="XTR",
        prices=[LabeledPrice(label=title, amount=SUBSCRIPTION_PRICE)],
        start_parameter="subscription",
    )
    await callback.answer()


@router.pre_checkout_query()
async def pre_checkout_handler(pre_checkout_query: PreCheckoutQuery):
    await pre_checkout_query.answer(ok=True)


@router.message(F.successful_payment)
async def successful_payment_handler(message: Message, session: AsyncSession):
    payload = message.successful_payment.invoice_payload
    user_id = message.from_user.id

    stmt = select(User).where(User.telegram_id == user_id)
    result = await session.execute(stmt)
    user = result.scalar_one_or_none()
    if not user:
        await message.answer("Пользователь не найден.")
        return

    lang = user.language or DEFAULT_LANGUAGE

    if payload.startswith("sub_premium_"):
        if user:
            user.subscription = SubscriptionType.PREMIUM
            user.subscription_expiry = datetime.utcnow() + timedelta(days=30)
            user.requests_used = 0
            transaction = Transaction(
                user_id=user.id,
                amount_stars=message.successful_payment.total_amount,
                subscription_type="premium",
                telegram_payment_charge_id=message.successful_payment.telegram_payment_charge_id,
                status=TransactionStatus.COMPLETED,
                completed_at=datetime.utcnow()
            )
            session.add(transaction)
            await session.commit()
            await message.answer(
                get_text(lang, "payment_success_premium"),
                reply_markup=InlineKeyboardMarkup(inline_keyboard=[
                    [InlineKeyboardButton(text=get_text(lang, "btn_back"), callback_data="menu:back")]
                ])
            )
        else:
            await message.answer("Ошибка: пользователь не найден.")
    elif payload.startswith("req_"):
        await handle_requests_purchase(message, session, payload, lang)
    else:
        await message.answer(get_text(lang, "payment_error"))