"""
Модуль личного кабинета пользователя.
"""

import logging
from datetime import datetime, timedelta
from typing import Optional

from aiogram import Router, F
from aiogram.types import CallbackQuery, Message, InlineKeyboardMarkup, InlineKeyboardButton
from aiogram.fsm.context import FSMContext
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select, desc, func

from db.models import User, RequestLog, Referral, SubscriptionType
from utils.i18n import get_text, get_user_language, DEFAULT_LANGUAGE, get_language_name, SUPPORTED_LANGUAGES

router = Router()


@router.callback_query(F.data == "menu:profile")
async def show_profile(callback: CallbackQuery, session: AsyncSession):
    stmt = select(User).where(User.telegram_id == callback.from_user.id)
    result = await session.execute(stmt)
    user = result.scalar_one_or_none()
    if not user:
        await callback.answer("Пользователь не найден.", show_alert=True)
        return

    lang = user.language or DEFAULT_LANGUAGE

    total_requests = await session.scalar(
        select(func.count(RequestLog.id)).where(RequestLog.user_id == user.id)
    )
    requests_last_30 = await session.scalar(
        select(func.count(RequestLog.id))
        .where(RequestLog.user_id == user.id)
        .where(RequestLog.created_at >= datetime.utcnow() - timedelta(days=30))
    )

    sub_status = user.subscription.value.capitalize()
    if user.subscription == SubscriptionType.PREMIUM and user.subscription_expiry:
        if user.subscription_expiry > datetime.utcnow():
            sub_status += f" до {user.subscription_expiry.strftime('%d.%m.%Y')}"
        else:
            sub_status += " (истекла)"

    referrals_count = await session.scalar(
        select(func.count(Referral.id)).where(Referral.referrer_id == user.telegram_id)
    )
    bot_username = (await callback.bot.me()).username
    referral_link = f"https://t.me/{bot_username}?start={user.referral_code}"

    available = _get_available_requests(user)

    text = (
        get_text(lang, "profile_title") + "\n\n" +
        get_text(lang, "profile_id", id=user.telegram_id) + "\n" +
        get_text(lang, "profile_name", name=user.full_name or 'не указано') + "\n" +
        get_text(lang, "profile_username", username=user.username or 'нет') + "\n" +
        get_text(lang, "profile_language", current_lang=user.language) + "\n" +  # изменено
        get_text(lang, "profile_role", role=user.role.value) + "\n\n" +
        get_text(lang, "profile_subscription", sub=sub_status) + "\n" +
        get_text(lang, "profile_total_requests", count=total_requests or 0) + "\n" +
        get_text(lang, "profile_requests_30d", count=requests_last_30 or 0) + "\n" +
        get_text(lang, "profile_bonus", count=user.bonus_requests) + "\n" +
        get_text(lang, "profile_available", count=available) + "\n\n" +
        get_text(lang, "profile_referrals", count=referrals_count) + "\n" +
        get_text(lang, "profile_referral_link", link=referral_link)
    )

    keyboard_buttons = [
        [InlineKeyboardButton(text=get_text(lang, "btn_history"), callback_data="profile:history")],
        [InlineKeyboardButton(text=get_text(lang, "btn_referral"), callback_data="profile:referral")],
        [InlineKeyboardButton(text=get_text(lang, "btn_change_lang"), callback_data="profile:language")],
    ]

    if user.subscription == SubscriptionType.PREMIUM:
        keyboard_buttons.insert(1, [InlineKeyboardButton(text=get_text(lang, "btn_strategy"), callback_data="profile:strategy")])

    keyboard_buttons.append([InlineKeyboardButton(text=get_text(lang, "btn_back"), callback_data="menu:back")])

    keyboard = InlineKeyboardMarkup(inline_keyboard=keyboard_buttons)

    await callback.message.edit_text(text, reply_markup=keyboard)
    await callback.answer()


@router.callback_query(F.data == "profile:history")
async def show_history(callback: CallbackQuery, session: AsyncSession):
    stmt = select(User).where(User.telegram_id == callback.from_user.id)
    result = await session.execute(stmt)
    user = result.scalar_one_or_none()
    if not user:
        await callback.answer("Ошибка", show_alert=True)
        return

    lang = user.language or DEFAULT_LANGUAGE

    stmt = (
        select(RequestLog)
        .where(RequestLog.user_id == user.id)
        .where(RequestLog.created_at >= datetime.utcnow() - timedelta(days=30))
        .order_by(desc(RequestLog.created_at))
        .limit(10)
    )
    result = await session.execute(stmt)
    logs = result.scalars().all()

    if not logs:
        text = get_text(lang, "history_empty")
    else:
        lines = [get_text(lang, "history_title") + "\n"]
        for log in logs:
            date = log.created_at.strftime("%d.%m %H:%M")
            sport = log.sport or "—"
            teams = f"{log.team1 or '?'} - {log.team2 or '?'}"
            req_type = get_text(lang, "search_standard") if log.request_type == "standard" else get_text(lang, "search_favorite")
            lines.append(f"• {date} | {req_type} | {sport} | {teams}")
        text = "\n".join(lines)

    keyboard = InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text=get_text(lang, "btn_back"), callback_data="menu:profile")]
    ])
    await callback.message.edit_text(text, reply_markup=keyboard)
    await callback.answer()


@router.callback_query(F.data == "profile:strategy")
async def show_strategy(callback: CallbackQuery, session: AsyncSession):
    stmt = select(User).where(User.telegram_id == callback.from_user.id)
    result = await session.execute(stmt)
    user = result.scalar_one_or_none()
    if user.subscription != SubscriptionType.PREMIUM:
        await callback.answer("Эта функция доступна только для подписчиков Premium.", show_alert=True)
        return

    lang = user.language or DEFAULT_LANGUAGE
    text = get_text(lang, "strategy_title") + "\n\n" + get_text(lang, "strategy_text")

    keyboard = InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text=get_text(lang, "btn_back"), callback_data="menu:profile")]
    ])
    await callback.message.edit_text(text, reply_markup=keyboard)
    await callback.answer()


@router.callback_query(F.data == "profile:referral")
async def show_referral_info(callback: CallbackQuery, session: AsyncSession):
    stmt = select(User).where(User.telegram_id == callback.from_user.id)
    result = await session.execute(stmt)
    user = result.scalar_one_or_none()
    if not user:
        await callback.answer("Ошибка", show_alert=True)
        return

    lang = user.language or DEFAULT_LANGUAGE

    referrals_count = await session.scalar(
        select(func.count(Referral.id)).where(Referral.referrer_id == user.telegram_id)
    )
    total_bonus_earned = referrals_count * 3

    bot_username = (await callback.bot.me()).username
    referral_link = f"https://t.me/{bot_username}?start={user.referral_code}"

    text = get_text(lang, "referral_title") + "\n\n" + \
           get_text(lang, "referral_text",
                    link=referral_link,
                    count=referrals_count,
                    bonus=total_bonus_earned,
                    current=user.bonus_requests)

    keyboard = InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text=get_text(lang, "btn_back"), callback_data="menu:profile")]
    ])
    await callback.message.edit_text(text, reply_markup=keyboard)
    await callback.answer()


@router.callback_query(F.data == "profile:language")
async def choose_language(callback: CallbackQuery, session: AsyncSession):
    stmt = select(User).where(User.telegram_id == callback.from_user.id)
    result = await session.execute(stmt)
    user = result.scalar_one_or_none()
    if not user:
        await callback.answer("Ошибка", show_alert=True)
        return

    lang = user.language or DEFAULT_LANGUAGE
    buttons = []
    for code in SUPPORTED_LANGUAGES:
        name = get_language_name(code)
        buttons.append([InlineKeyboardButton(text=name, callback_data=f"lang:{code}")])
    buttons.append([InlineKeyboardButton(text=get_text(lang, "btn_back"), callback_data="menu:profile")])
    keyboard = InlineKeyboardMarkup(inline_keyboard=buttons)
    await callback.message.edit_text(get_text(lang, "language_choose"), reply_markup=keyboard)
    await callback.answer()


@router.callback_query(F.data.startswith("lang:"))
async def language_selected(callback: CallbackQuery, session: AsyncSession):
    lang_code = callback.data.split(":", 1)[1]
    stmt = select(User).where(User.telegram_id == callback.from_user.id)
    result = await session.execute(stmt)
    user = result.scalar_one_or_none()
    if user:
        user.language = lang_code
        await session.commit()
        await callback.answer(
            get_text(lang_code, "language_changed", lang_name=get_language_name(lang_code)),
            show_alert=False
        )
    else:
        await callback.answer("Ошибка", show_alert=True)
    await show_profile(callback, session)


def _get_available_requests(user: User) -> int:
    base_limits = {
        SubscriptionType.FREE: 5,
        SubscriptionType.PREMIUM: 50,
    }
    limit = base_limits.get(user.subscription, 0)
    if user.subscription == SubscriptionType.PREMIUM and user.subscription_expiry:
        if user.subscription_expiry < datetime.utcnow():
            user.subscription = SubscriptionType.FREE
            user.subscription_expiry = None
            limit = base_limits[SubscriptionType.FREE]

    used = user.requests_used
    bonus = user.bonus_requests
    available = limit + bonus - used
    return max(0, available)