"""
Обработчик команды /start и главное меню.
"""

import logging
from datetime import datetime
from typing import Optional
from aiogram import Router, types, F
from aiogram.filters import CommandStart, Command
from aiogram.types import Message, InlineKeyboardMarkup, InlineKeyboardButton, CallbackQuery
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select

from db.models import User, SubscriptionType
from utils.helpers import generate_referral_code
from utils.i18n import get_text, get_user_language, DEFAULT_LANGUAGE, SUPPORTED_LANGUAGES, get_language_name

router = Router()


@router.message(CommandStart(deep_link=True))
async def cmd_start_deep(message: Message, session: AsyncSession, command: CommandStart):
    referrer_id = command.args
    await _register_or_login_user(message, session, referrer_id)


@router.message(CommandStart())
async def cmd_start(message: Message, session: AsyncSession):
    await _register_or_login_user(message, session, None)


async def _register_or_login_user(message: Message, session: AsyncSession, referrer_id: Optional[str]):
    telegram_id = message.from_user.id
    username = message.from_user.username
    full_name = message.from_user.full_name
    lang_code = message.from_user.language_code or DEFAULT_LANGUAGE
    if lang_code not in SUPPORTED_LANGUAGES:
        lang_code = DEFAULT_LANGUAGE

    stmt = select(User).where(User.telegram_id == telegram_id)
    result = await session.execute(stmt)
    user = result.scalar_one_or_none()

    if user is None:
        user = User(
            telegram_id=telegram_id,
            username=username,
            full_name=full_name,
            language=lang_code,
            referral_code=generate_referral_code(telegram_id),
            registered_at=datetime.utcnow(),
        )
        if referrer_id:
            stmt_ref = select(User).where(User.referral_code == referrer_id)
            ref_result = await session.execute(stmt_ref)
            referrer = ref_result.scalar_one_or_none()
            if referrer:
                user.referred_by = referrer.telegram_id
                user.bonus_requests += 3
                referrer.bonus_requests += 3
                from db.models import Referral
                referral = Referral(
                    referrer_id=referrer.telegram_id,
                    referred_id=telegram_id,
                    created_at=datetime.utcnow()
                )
                session.add(referral)
        session.add(user)
        await session.commit()
        logging.info(f"New user registered: {telegram_id} (@{username}), language: {lang_code}")
    else:
        user.last_activity = datetime.utcnow()
        if username:
            user.username = username
        if full_name:
            user.full_name = full_name
        if not user.language:
            user.language = lang_code
        await session.commit()

    await show_main_menu(message, user)


async def show_main_menu(message: Message, user: User):
    lang = user.language or DEFAULT_LANGUAGE
    text = get_text(lang, "welcome", name=user.full_name or 'пользователь') + "\n\n" + \
           get_text(lang, "status", status=user.subscription.value.upper()) + "\n" + \
           get_text(lang, "requests_left", count=_get_available_requests(user)) + "\n\n" + \
           get_text(lang, "main_menu")
    keyboard = InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text=get_text(lang, "btn_analyze"), callback_data="menu:sport")],
        [InlineKeyboardButton(text=get_text(lang, "btn_profile"), callback_data="menu:profile")],
        [InlineKeyboardButton(text=get_text(lang, "btn_subscription"), callback_data="menu:subscription")],
        [InlineKeyboardButton(text=get_text(lang, "btn_buy_requests"), callback_data="menu:buy_requests")],
        [InlineKeyboardButton(text=get_text(lang, "btn_language"), callback_data="menu:language")],
    ])
    await message.answer(text, reply_markup=keyboard)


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


@router.callback_query(F.data == "menu:back")
async def back_to_main_menu(callback: CallbackQuery, session: AsyncSession):
    stmt = select(User).where(User.telegram_id == callback.from_user.id)
    result = await session.execute(stmt)
    user = result.scalar_one_or_none()
    if user:
        await show_main_menu(callback.message, user)
    else:
        await callback.message.edit_text(
            "Пользователь не найден. Нажмите /start для регистрации.",
            reply_markup=InlineKeyboardMarkup(inline_keyboard=[
                [InlineKeyboardButton(text="🚀 /start", callback_data="start")]
            ])
        )
    await callback.answer()


@router.callback_query(F.data == "menu:language")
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
        # Исправлено: передаём lang_name отдельно, чтобы избежать конфликта с параметром lang
        await callback.answer(
            get_text(lang_code, "language_changed", lang_name=get_language_name(lang_code)),
            show_alert=False
        )
    else:
        await callback.answer("Ошибка", show_alert=True)
    from handlers.profile import show_profile
    await show_profile(callback, session)