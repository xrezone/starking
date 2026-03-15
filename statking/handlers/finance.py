"""
Модуль для финансовых команд администратора (просмотр баланса звёзд, транзакций).
"""

import logging
from datetime import datetime, timedelta
from aiogram import Router, F, Bot
from aiogram.types import Message, CallbackQuery, InlineKeyboardMarkup, InlineKeyboardButton
from aiogram.filters import Command
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select, func, desc

from db.models import User, Transaction, TransactionStatus, UserRole
from utils.i18n import get_text, DEFAULT_LANGUAGE

router = Router()


async def is_admin(user_id: int, session: AsyncSession) -> bool:
    user = await session.get(User, user_id)
    return user and user.role == UserRole.ADMIN


@router.message(Command("balance"))
async def cmd_balance(message: Message, bot: Bot, session: AsyncSession):
    """Показать баланс звёзд бота (только для админа)."""
    if not await is_admin(message.from_user.id, session):
        await message.answer("У вас нет прав администратора.")
        return

    # Для админа используем язык по умолчанию или можно сохранять язык админа, но пока default
    lang = DEFAULT_LANGUAGE

    try:
        total_stars_earned = await session.scalar(
            select(func.sum(Transaction.amount_stars)).where(Transaction.status == TransactionStatus.COMPLETED)
        ) or 0

        total_transactions = await session.scalar(
            select(func.count(Transaction.id)).where(Transaction.status == TransactionStatus.COMPLETED)
        ) or 0

        stmt = (
            select(Transaction, User.telegram_id, User.username)
            .join(User, Transaction.user_id == User.id)
            .order_by(desc(Transaction.created_at))
            .limit(5)
        )
        result = await session.execute(stmt)
        recent = result.all()

        text = (
            get_text(lang, "finance_title") + "\n\n" +
            get_text(lang, "finance_total_stars", stars=total_stars_earned) + "\n" +
            get_text(lang, "finance_total_transactions", count=total_transactions) + "\n\n" +
            get_text(lang, "finance_recent_transactions") + "\n"
        )
        for trans, tg_id, uname in recent:
            text += f"• {trans.created_at.strftime('%d.%m %H:%M')} – @{uname or tg_id} – {trans.amount_stars} ⭐ – {trans.subscription_type or get_text(lang, 'requests')}\n"

        text += "\n" + get_text(lang, "finance_withdraw_info")

        await message.answer(text)
    except Exception as e:
        logging.error(f"Error in balance command: {e}", exc_info=True)
        await message.answer(get_text(lang, "finance_error"))