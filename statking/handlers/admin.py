"""
Модуль для административных команд: управление пользователями, блокировки, выдача подписок, статистика.
"""

import logging
from datetime import datetime, timedelta
from typing import Optional

from aiogram import Router, F
from aiogram.types import CallbackQuery, Message, InlineKeyboardMarkup, InlineKeyboardButton
from aiogram.filters import Command
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select, func, and_, or_

from db.models import User, RequestLog, SubscriptionType, UserRole
from config import settings
from utils.i18n import get_text, get_user_language, DEFAULT_LANGUAGE

# Создаём роутер для этого модуля
router = Router()


async def is_admin(user_id: int, session: AsyncSession) -> bool:
    """Проверяет, является ли пользователь администратором."""
    stmt = select(User).where(User.telegram_id == user_id)
    result = await session.execute(stmt)
    user = result.scalar_one_or_none()
    return user is not None and user.role == UserRole.ADMIN


class AdminStates(StatesGroup):
    waiting_for_user_id_to_manage = State()
    waiting_for_subscription_type = State()
    waiting_for_duration_days = State()


@router.message(Command("admin"))
async def admin_panel(message: Message, session: AsyncSession):
    """Вход в админ-панель (доступно только администраторам)."""
    if not await is_admin(message.from_user.id, session):
        await message.answer("У вас нет прав администратора.")
        return

    # Получаем язык администратора (если есть)
    stmt = select(User).where(User.telegram_id == message.from_user.id)
    result = await session.execute(stmt)
    admin_user = result.scalar_one_or_none()
    lang = admin_user.language if admin_user else DEFAULT_LANGUAGE

    text = get_text(lang, "admin_panel_title")
    keyboard = InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text=get_text(lang, "admin_users_manage"), callback_data="admin:users")],
        [InlineKeyboardButton(text=get_text(lang, "admin_stats"), callback_data="admin:stats")],
        [InlineKeyboardButton(text=get_text(lang, "admin_blocks"), callback_data="admin:blocks")],
        [InlineKeyboardButton(text=get_text(lang, "admin_give_sub"), callback_data="admin:give_sub")],
        [InlineKeyboardButton(text=get_text(lang, "admin_finance"), callback_data="admin:finance")],
        [InlineKeyboardButton(text=get_text(lang, "admin_settings"), callback_data="admin:settings")],
        [InlineKeyboardButton(text=get_text(lang, "admin_web"), callback_data="admin:web")],
        [InlineKeyboardButton(text=get_text(lang, "btn_back"), callback_data="menu:back")]
    ])
    await message.answer(text, reply_markup=keyboard, parse_mode="HTML")


@router.callback_query(F.data.startswith("admin:"))
async def admin_actions(callback: CallbackQuery, session: AsyncSession, state: FSMContext):
    """Обработка кнопок админ-панели."""
    if not await is_admin(callback.from_user.id, session):
        await callback.answer("Доступ запрещён.", show_alert=True)
        return

    stmt = select(User).where(User.telegram_id == callback.from_user.id)
    result = await session.execute(stmt)
    admin_user = result.scalar_one_or_none()
    lang = admin_user.language if admin_user else DEFAULT_LANGUAGE

    action = callback.data.split(":", 1)[1]

    if action == "users":
        await admin_user_management(callback, session, state, lang)
    elif action == "stats":
        await admin_statistics(callback, session, lang)
    elif action == "blocks":
        await admin_block_list(callback, session, lang)
    elif action == "give_sub":
        await ask_user_id_for_subscription(callback, state, lang)
    elif action == "finance":
        await callback.message.edit_text(
            get_text(lang, "admin_finance_web") + f"\nhttp://{settings.WEB_HOST}:{settings.WEB_PORT}/finance",
            reply_markup=InlineKeyboardMarkup(inline_keyboard=[
                [InlineKeyboardButton(text=get_text(lang, "btn_back"), callback_data="admin:back")]
            ])
        )
    elif action == "settings":
        await callback.message.edit_text(
            get_text(lang, "admin_settings_web") + f"\nhttp://{settings.WEB_HOST}:{settings.WEB_PORT}/settings",
            reply_markup=InlineKeyboardMarkup(inline_keyboard=[
                [InlineKeyboardButton(text=get_text(lang, "btn_back"), callback_data="admin:back")]
            ])
        )
    elif action == "web":
        await callback.message.edit_text(
            get_text(lang, "admin_web_info") + f"\nhttp://{settings.WEB_HOST}:{settings.WEB_PORT}\n\n" +
            get_text(lang, "admin_login") + f": {settings.ADMIN_USERNAME}\n" +
            get_text(lang, "admin_password") + f": {settings.ADMIN_PASSWORD}",
            reply_markup=InlineKeyboardMarkup(inline_keyboard=[
                [InlineKeyboardButton(text=get_text(lang, "btn_back"), callback_data="admin:back")]
            ])
        )
    elif action == "back":
        await admin_panel(callback.message, session)
    await callback.answer()


async def admin_user_management(callback: CallbackQuery, session: AsyncSession, state: FSMContext, lang: str):
    """Список последних пользователей и запрос ID для управления."""
    stmt = select(User).order_by(User.registered_at.desc()).limit(10)
    result = await session.execute(stmt)
    users = result.scalars().all()

    lines = [f"<b>{get_text(lang, 'admin_last_users')}</b>\n"]
    for u in users:
        status = "🔴 " + get_text(lang, "admin_blocked") if u.is_blocked else "🟢 " + get_text(lang, "admin_active")
        lines.append(f"• {u.telegram_id} | @{u.username or 'no username'} | {u.subscription.value} | {status}")
    text = "\n".join(lines) + "\n\n" + get_text(lang, "admin_enter_user_id")

    keyboard = InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text=get_text(lang, "btn_back"), callback_data="admin:back")]
    ])
    await callback.message.edit_text(text, reply_markup=keyboard, parse_mode="HTML")
    await state.set_state(AdminStates.waiting_for_user_id_to_manage)


@router.message(AdminStates.waiting_for_user_id_to_manage)
async def process_user_id_for_manage(message: Message, state: FSMContext, session: AsyncSession):
    """Получен ID пользователя для управления."""
    if not await is_admin(message.from_user.id, session):
        await message.answer("Доступ запрещён.")
        await state.clear()
        return

    # Получаем язык администратора
    stmt = select(User).where(User.telegram_id == message.from_user.id)
    result = await session.execute(stmt)
    admin_user = result.scalar_one_or_none()
    lang = admin_user.language if admin_user else DEFAULT_LANGUAGE

    try:
        target_id = int(message.text.strip())
    except ValueError:
        await message.answer(get_text(lang, "admin_invalid_id"))
        return

    stmt = select(User).where(User.telegram_id == target_id)
    result = await session.execute(stmt)
    user = result.scalar_one_or_none()
    if not user:
        await message.answer(get_text(lang, "admin_user_not_found"))
        await state.clear()
        return

    await state.update_data(target_user_id=target_id)

    text = (
        f"<b>{get_text(lang, 'admin_user_manage')}</b>\n\n"
        f"{get_text(lang, 'profile_id', id=user.telegram_id)}\n"
        f"{get_text(lang, 'profile_username', username=user.username or 'нет')}\n"
        f"{get_text(lang, 'profile_name', name=user.full_name or 'нет')}\n"
        f"{get_text(lang, 'profile_role', role=user.role.value)}\n"
        f"{get_text(lang, 'profile_subscription', sub=user.subscription.value)}\n"
        f"{get_text(lang, 'admin_blocked_status')}: {'да' if user.is_blocked else 'нет'}"
    )
    keyboard = InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text=get_text(lang, "admin_block"), callback_data="admin_user:block")],
        [InlineKeyboardButton(text=get_text(lang, "admin_unblock"), callback_data="admin_user:unblock")],
        [InlineKeyboardButton(text=get_text(lang, "admin_change_sub"), callback_data="admin_user:change_sub")],
        [InlineKeyboardButton(text=get_text(lang, "admin_history"), callback_data="admin_user:history")],
        [InlineKeyboardButton(text=get_text(lang, "btn_back"), callback_data="admin:users")]
    ])
    await message.answer(text, reply_markup=keyboard, parse_mode="HTML")


@router.callback_query(F.data.startswith("admin_user:"))
async def admin_user_action(callback: CallbackQuery, state: FSMContext, session: AsyncSession):
    """Действия над выбранным пользователем."""
    if not await is_admin(callback.from_user.id, session):
        await callback.answer("Доступ запрещён.", show_alert=True)
        return

    stmt = select(User).where(User.telegram_id == callback.from_user.id)
    result = await session.execute(stmt)
    admin_user = result.scalar_one_or_none()
    lang = admin_user.language if admin_user else DEFAULT_LANGUAGE

    action = callback.data.split(":", 1)[1]
    data = await state.get_data()
    target_id = data.get("target_user_id")
    if not target_id:
        await callback.answer(get_text(lang, "admin_error_no_id"), show_alert=True)
        await state.clear()
        return

    stmt = select(User).where(User.telegram_id == target_id)
    result = await session.execute(stmt)
    user = result.scalar_one_or_none()
    if not user:
        await callback.answer(get_text(lang, "admin_user_not_found"), show_alert=True)
        await state.clear()
        return

    if action == "block":
        user.is_blocked = True
        user.blocked_until = None
        await session.commit()
        await callback.answer(get_text(lang, "admin_user_blocked"), show_alert=True)
    elif action == "unblock":
        user.is_blocked = False
        user.blocked_until = None
        await session.commit()
        await callback.answer(get_text(lang, "admin_user_unblocked"), show_alert=True)
    elif action == "change_sub":
        keyboard = InlineKeyboardMarkup(inline_keyboard=[
            [InlineKeyboardButton(text="Free", callback_data="set_sub:free")],
            [InlineKeyboardButton(text="Premium", callback_data="set_sub:premium")],
            [InlineKeyboardButton(text=get_text(lang, "btn_cancel"), callback_data="admin_user:cancel")]
        ])
        await callback.message.edit_text(
            get_text(lang, "admin_choose_sub"),
            reply_markup=keyboard
        )
        await AdminStates.waiting_for_subscription_type.set()
        await callback.answer()
        return
    elif action == "history":
        stmt = (
            select(RequestLog)
            .where(RequestLog.user_id == user.id)
            .order_by(RequestLog.created_at.desc())
            .limit(10)
        )
        result = await session.execute(stmt)
        logs = result.scalars().all()
        if not logs:
            text = get_text(lang, "admin_no_requests")
        else:
            lines = [f"<b>{get_text(lang, 'admin_last_requests')}</b>"]
            for log in logs:
                req_type = get_text(lang, "search_standard") if log.request_type == "standard" else get_text(lang, "search_favorite")
                lines.append(f"{log.created_at.strftime('%d.%m %H:%M')} | {req_type} | {log.sport} | {log.team1}-{log.team2}")
            text = "\n".join(lines)
        await callback.message.edit_text(text, parse_mode="HTML")
        await callback.answer()
        return
    elif action == "cancel":
        await state.clear()
        await admin_panel(callback.message, session)
        await callback.answer()
        return

    # Возвращаемся в карточку пользователя
    await show_user_card(callback.message, state, session, target_id, lang)
    await callback.answer()


async def show_user_card(message: Message, state: FSMContext, session: AsyncSession, target_id: int, lang: str):
    """Отображает карточку пользователя (повторно)."""
    stmt = select(User).where(User.telegram_id == target_id)
    result = await session.execute(stmt)
    user = result.scalar_one_or_none()
    if not user:
        await message.answer(get_text(lang, "admin_user_not_found"))
        return
    text = (
        f"<b>{get_text(lang, 'admin_user_manage')}</b>\n\n"
        f"{get_text(lang, 'profile_id', id=user.telegram_id)}\n"
        f"{get_text(lang, 'profile_username', username=user.username or 'нет')}\n"
        f"{get_text(lang, 'profile_name', name=user.full_name or 'нет')}\n"
        f"{get_text(lang, 'profile_role', role=user.role.value)}\n"
        f"{get_text(lang, 'profile_subscription', sub=user.subscription.value)}\n"
        f"{get_text(lang, 'admin_blocked_status')}: {'да' if user.is_blocked else 'нет'}"
    )
    keyboard = InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text=get_text(lang, "admin_block"), callback_data="admin_user:block")],
        [InlineKeyboardButton(text=get_text(lang, "admin_unblock"), callback_data="admin_user:unblock")],
        [InlineKeyboardButton(text=get_text(lang, "admin_change_sub"), callback_data="admin_user:change_sub")],
        [InlineKeyboardButton(text=get_text(lang, "admin_history"), callback_data="admin_user:history")],
        [InlineKeyboardButton(text=get_text(lang, "btn_back"), callback_data="admin:users")]
    ])
    await message.edit_text(text, reply_markup=keyboard, parse_mode="HTML")


@router.callback_query(AdminStates.waiting_for_subscription_type, F.data.startswith("set_sub:"))
async def set_subscription_type(callback: CallbackQuery, state: FSMContext, session: AsyncSession):
    """Выбрана подписка, запрашиваем срок."""
    if not await is_admin(callback.from_user.id, session):
        await callback.answer("Доступ запрещён.", show_alert=True)
        return

    stmt = select(User).where(User.telegram_id == callback.from_user.id)
    result = await session.execute(stmt)
    admin_user = result.scalar_one_or_none()
    lang = admin_user.language if admin_user else DEFAULT_LANGUAGE

    sub_type = callback.data.split(":", 1)[1]
    try:
        subscription = SubscriptionType(sub_type)
    except ValueError:
        await callback.answer(get_text(lang, "admin_invalid_sub"), show_alert=True)
        return

    await state.update_data(new_subscription=subscription.value)

    keyboard = InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text=get_text(lang, "admin_days_7"), callback_data="sub_days:7")],
        [InlineKeyboardButton(text=get_text(lang, "admin_days_30"), callback_data="sub_days:30")],
        [InlineKeyboardButton(text=get_text(lang, "admin_days_365"), callback_data="sub_days:365")],
        [InlineKeyboardButton(text=get_text(lang, "admin_forever"), callback_data="sub_days:0")],
        [InlineKeyboardButton(text=get_text(lang, "btn_cancel"), callback_data="admin_user:cancel")]
    ])
    await callback.message.edit_text(
        get_text(lang, "admin_choose_duration"),
        reply_markup=keyboard
    )
    await AdminStates.waiting_for_duration_days.set()
    await callback.answer()


@router.callback_query(AdminStates.waiting_for_duration_days, F.data.startswith("sub_days:"))
async def set_subscription_duration(callback: CallbackQuery, state: FSMContext, session: AsyncSession):
    """Установка срока подписки."""
    if not await is_admin(callback.from_user.id, session):
        await callback.answer("Доступ запрещён.", show_alert=True)
        return

    stmt = select(User).where(User.telegram_id == callback.from_user.id)
    result = await session.execute(stmt)
    admin_user = result.scalar_one_or_none()
    lang = admin_user.language if admin_user else DEFAULT_LANGUAGE

    days_str = callback.data.split(":", 1)[1]
    try:
        days = int(days_str)
    except ValueError:
        await callback.answer(get_text(lang, "admin_invalid_number"), show_alert=True)
        return

    data = await state.get_data()
    target_id = data.get("target_user_id")
    sub_type = data.get("new_subscription")
    if not target_id or not sub_type:
        await callback.answer(get_text(lang, "admin_error_data"), show_alert=True)
        await state.clear()
        return

    stmt = select(User).where(User.telegram_id == target_id)
    result = await session.execute(stmt)
    user = result.scalar_one_or_none()
    if not user:
        await callback.answer(get_text(lang, "admin_user_not_found"), show_alert=True)
        await state.clear()
        return

    user.subscription = SubscriptionType(sub_type)
    if days == 0:
        user.subscription_expiry = None
    else:
        user.subscription_expiry = datetime.utcnow() + timedelta(days=days)

    await session.commit()
    await callback.answer(
        get_text(lang, "admin_sub_granted", sub=sub_type, user=target_id, days=days if days else "∞"),
        show_alert=True
    )

    await state.clear()
    await admin_panel(callback.message, session)
    await callback.answer()


async def admin_statistics(callback: CallbackQuery, session: AsyncSession, lang: str):
    """Общая статистика по боту."""
    total_users = await session.scalar(select(func.count(User.id)))
    today_start = datetime.utcnow().replace(hour=0, minute=0, second=0)
    active_today = await session.scalar(
        select(func.count(User.id)).where(User.last_activity >= today_start)
    )
    five_min_ago = datetime.utcnow() - timedelta(minutes=5)
    active_now = await session.scalar(
        select(func.count(User.id)).where(User.last_activity >= five_min_ago)
    )

    subs_counts = {}
    for sub in [SubscriptionType.FREE, SubscriptionType.PREMIUM]:
        cnt = await session.scalar(
            select(func.count(User.id)).where(User.subscription == sub)
        )
        subs_counts[sub.value] = cnt or 0

    top_sports = await session.execute(
        select(RequestLog.sport, func.count(RequestLog.id).label("cnt"))
        .where(RequestLog.sport.isnot(None))
        .group_by(RequestLog.sport)
        .order_by(func.count(RequestLog.id).desc())
        .limit(5)
    )
    sports_stats = "\n".join([f"{sport}: {cnt}" for sport, cnt in top_sports]) or get_text(lang, "admin_no_data")

    top_users = await session.execute(
        select(User.telegram_id, User.username, func.count(RequestLog.id).label("req_cnt"))
        .join(RequestLog, RequestLog.user_id == User.id)
        .group_by(User.id)
        .order_by(func.count(RequestLog.id).desc())
        .limit(5)
    )
    top_users_list = []
    for uid, uname, rcnt in top_users:
        top_users_list.append(f"{uid} (@{uname or 'no username'}): {rcnt} {get_text(lang, 'admin_requests')}")

    text = (
        f"<b>{get_text(lang, 'admin_stats_title')}</b>\n\n"
        f"{get_text(lang, 'admin_total_users')}: {total_users}\n"
        f"{get_text(lang, 'admin_active_today')}: {active_today}\n"
        f"{get_text(lang, 'admin_active_now')}: {active_now}\n\n"
        f"<b>{get_text(lang, 'admin_subs')}:</b>\n" + "\n".join([f"  {k}: {v}" for k, v in subs_counts.items()]) +
        f"\n\n<b>{get_text(lang, 'admin_top_sports')}:</b>\n{sports_stats}\n"
        f"\n<b>{get_text(lang, 'admin_top_users')}:</b>\n" + "\n".join(top_users_list)
    )
    keyboard = InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text=get_text(lang, "btn_back"), callback_data="admin:back")]
    ])
    await callback.message.edit_text(text, reply_markup=keyboard, parse_mode="HTML")
    await callback.answer()


async def admin_block_list(callback: CallbackQuery, session: AsyncSession, lang: str):
    """Список заблокированных пользователей."""
    blocked_users = await session.execute(
        select(User).where(User.is_blocked == True).order_by(User.blocked_until.desc()).limit(20)
    )
    users = blocked_users.scalars().all()
    if not users:
        text = get_text(lang, "admin_no_blocked")
    else:
        lines = [f"<b>{get_text(lang, 'admin_blocked_users')}</b>"]
        for u in users:
            until = u.blocked_until.strftime("%d.%m.%Y %H:%M") if u.blocked_until else get_text(lang, "admin_forever")
            lines.append(f"• {u.telegram_id} @{u.username or 'no username'} {get_text(lang, 'admin_until')} {until}")
        text = "\n".join(lines)
    keyboard = InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text=get_text(lang, "btn_back"), callback_data="admin:back")]
    ])
    await callback.message.edit_text(text, reply_markup=keyboard, parse_mode="HTML")
    await callback.answer()


async def ask_user_id_for_subscription(callback: CallbackQuery, state: FSMContext, lang: str):
    """Запрос ID пользователя для выдачи подписки."""
    await callback.message.edit_text(
        get_text(lang, "admin_enter_user_id_for_sub"),
        reply_markup=InlineKeyboardMarkup(inline_keyboard=[
            [InlineKeyboardButton(text=get_text(lang, "btn_cancel"), callback_data="admin:back")]
        ])
    )
    await AdminStates.waiting_for_user_id_to_manage.set()
    await callback.answer()