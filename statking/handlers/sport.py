"""
Модуль для ввода данных матча (только футбол) с указанием тайма и времени матча.
"""

import logging
from datetime import datetime

from aiogram import Router, F
from aiogram.filters import StateFilter
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.types import Message, CallbackQuery, InlineKeyboardMarkup, InlineKeyboardButton
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select

from db.models import User, SubscriptionType
from handlers.search import SearchStates
from utils.i18n import get_text, get_user_language, DEFAULT_LANGUAGE

router = Router()


class MatchDataStates(StatesGroup):
    choosing_mode = State()
    entering_team1 = State()
    entering_team2 = State()
    entering_league = State()
    entering_score1 = State()
    entering_score2 = State()
    entering_possession1 = State()
    entering_possession2 = State()
    entering_half = State()
    entering_match_time = State()
    entering_date = State()
    confirm_data = State()


@router.callback_query(F.data == "menu:sport")
async def start_sport_selection(callback: CallbackQuery, state: FSMContext, session: AsyncSession):
    stmt = select(User).where(User.telegram_id == callback.from_user.id)
    result = await session.execute(stmt)
    user = result.scalar_one_or_none()
    if user and user.is_blocked:
        await callback.answer("Ваш аккаунт заблокирован. Обратитесь к администратору.", show_alert=True)
        return

    # Сохраняем язык пользователя в state
    await state.update_data(user_language=user.language if user else DEFAULT_LANGUAGE)
    await state.clear()  # сначала очистим, потом сохраним язык
    await state.update_data(user_language=user.language if user else DEFAULT_LANGUAGE)

    data = await state.get_data()
    lang = data.get("user_language", DEFAULT_LANGUAGE)

    keyboard = InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text=get_text(lang, "standard_analysis"), callback_data="mode:standard")],
        [InlineKeyboardButton(text=get_text(lang, "favorite_search"), callback_data="mode:favorite")],
        [InlineKeyboardButton(text=get_text(lang, "btn_back"), callback_data="menu:back")]
    ])
    await callback.message.edit_text(get_text(lang, "choose_analysis_type"), reply_markup=keyboard)
    await state.set_state(MatchDataStates.choosing_mode)
    await callback.answer()


@router.callback_query(MatchDataStates.choosing_mode, F.data.startswith("mode:"))
async def mode_chosen(callback: CallbackQuery, state: FSMContext, session: AsyncSession):
    mode = callback.data.split(":", 1)[1]
    if mode not in ("standard", "favorite"):
        await callback.answer("Неверный выбор.", show_alert=True)
        return

    data = await state.get_data()
    lang = data.get("user_language", DEFAULT_LANGUAGE)

    if mode == "favorite":
        stmt = select(User).where(User.telegram_id == callback.from_user.id)
        result = await session.execute(stmt)
        user = result.scalar_one_or_none()
        if not user or user.subscription != SubscriptionType.PREMIUM:
            await callback.answer(get_text(lang, "error_premium_only"), show_alert=True)
            return

    await state.update_data(mode=mode)

    if mode == "favorite":
        await callback.message.edit_text(
            get_text(lang, "enter_date"),
            reply_markup=InlineKeyboardMarkup(inline_keyboard=[
                [InlineKeyboardButton(text=get_text(lang, "btn_cancel"), callback_data="menu:back")]
            ])
        )
        await state.set_state(MatchDataStates.entering_date)
    else:
        await callback.message.edit_text(
            get_text(lang, "enter_team1"),
            reply_markup=InlineKeyboardMarkup(inline_keyboard=[
                [InlineKeyboardButton(text=get_text(lang, "btn_cancel"), callback_data="menu:back")]
            ])
        )
        await state.set_state(MatchDataStates.entering_team1)
    await callback.answer()


@router.callback_query(F.data == "sport:back")
async def back_to_mode_selection(callback: CallbackQuery, state: FSMContext):
    data = await state.get_data()
    lang = data.get("user_language", DEFAULT_LANGUAGE)
    keyboard = InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text=get_text(lang, "standard_analysis"), callback_data="mode:standard")],
        [InlineKeyboardButton(text=get_text(lang, "favorite_search"), callback_data="mode:favorite")],
        [InlineKeyboardButton(text=get_text(lang, "btn_back"), callback_data="menu:back")]
    ])
    await callback.message.edit_text(get_text(lang, "choose_analysis_type"), reply_markup=keyboard)
    await state.set_state(MatchDataStates.choosing_mode)
    await callback.answer()


@router.message(MatchDataStates.entering_date, F.text)
async def date_entered(message: Message, state: FSMContext):
    data = await state.get_data()
    lang = data.get("user_language", DEFAULT_LANGUAGE)

    date_str = message.text.strip()
    try:
        datetime.strptime(date_str, "%d.%m.%Y")
    except ValueError:
        await message.answer(
            get_text(lang, "enter_date"),
            reply_markup=InlineKeyboardMarkup(inline_keyboard=[
                [InlineKeyboardButton(text=get_text(lang, "btn_cancel"), callback_data="menu:back")]
            ])
        )
        return
    await state.update_data(date=date_str)
    await show_confirmation(message, state)


@router.message(MatchDataStates.entering_team1, F.text)
async def team1_entered(message: Message, state: FSMContext):
    data = await state.get_data()
    lang = data.get("user_language", DEFAULT_LANGUAGE)

    team1 = message.text.strip()
    if not team1 or len(team1) > 100:
        await message.answer("Название команды не может быть пустым или длиннее 100 символов. Попробуйте ещё раз:")
        return
    await state.update_data(team1=team1)
    await message.answer(
        get_text(lang, "enter_team2"),
        reply_markup=InlineKeyboardMarkup(inline_keyboard=[
            [InlineKeyboardButton(text=get_text(lang, "btn_cancel"), callback_data="menu:back")]
        ])
    )
    await state.set_state(MatchDataStates.entering_team2)


@router.message(MatchDataStates.entering_team2, F.text)
async def team2_entered(message: Message, state: FSMContext):
    data = await state.get_data()
    lang = data.get("user_language", DEFAULT_LANGUAGE)

    team2 = message.text.strip()
    if not team2 or len(team2) > 100:
        await message.answer("Название команды не может быть пустым или длиннее 100 символов. Попробуйте ещё раз:")
        return
    await state.update_data(team2=team2)
    keyboard = InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text=get_text(lang, "btn_skip"), callback_data="league:skip")],
        [InlineKeyboardButton(text=get_text(lang, "btn_cancel"), callback_data="menu:back")]
    ])
    await message.answer(get_text(lang, "enter_league"), reply_markup=keyboard)
    await state.set_state(MatchDataStates.entering_league)


@router.message(MatchDataStates.entering_league, F.text)
async def league_entered(message: Message, state: FSMContext):
    data = await state.get_data()
    lang = data.get("user_language", DEFAULT_LANGUAGE)

    league = message.text.strip()
    if len(league) > 200:
        await message.answer("Название слишком длинное (макс. 200 символов). Попробуйте ещё раз или нажмите 'Пропустить':")
        return
    await state.update_data(league=league)
    await ask_score(message, state)


@router.callback_query(MatchDataStates.entering_league, F.data == "league:skip")
async def league_skipped(callback: CallbackQuery, state: FSMContext):
    data = await state.get_data()
    lang = data.get("user_language", DEFAULT_LANGUAGE)

    await state.update_data(league=None)
    await callback.message.edit_text("Название лиги пропущено.")
    await ask_score(callback.message, state)
    await callback.answer()


async def ask_score(message: Message, state: FSMContext):
    data = await state.get_data()
    lang = data.get("user_language", DEFAULT_LANGUAGE)

    keyboard = InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text=get_text(lang, "btn_skip"), callback_data="score:skip")],
        [InlineKeyboardButton(text=get_text(lang, "btn_cancel"), callback_data="menu:back")]
    ])
    await message.answer(get_text(lang, "enter_score1"), reply_markup=keyboard)
    await state.set_state(MatchDataStates.entering_score1)


@router.message(MatchDataStates.entering_score1, F.text)
async def score1_entered(message: Message, state: FSMContext):
    data = await state.get_data()
    lang = data.get("user_language", DEFAULT_LANGUAGE)

    text = message.text.strip()
    if not text.isdigit():
        await message.answer("Пожалуйста, введите целое число (например, 2) или нажмите 'Пропустить':")
        return
    score1 = int(text)
    if score1 < 0:
        await message.answer("Счёт не может быть отрицательным. Введите ещё раз:")
        return
    await state.update_data(score1=score1)
    keyboard = InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text=get_text(lang, "btn_skip"), callback_data="score:skip")],
        [InlineKeyboardButton(text=get_text(lang, "btn_cancel"), callback_data="menu:back")]
    ])
    await message.answer(get_text(lang, "enter_score2"), reply_markup=keyboard)
    await state.set_state(MatchDataStates.entering_score2)


@router.message(MatchDataStates.entering_score2, F.text)
async def score2_entered(message: Message, state: FSMContext):
    data = await state.get_data()
    lang = data.get("user_language", DEFAULT_LANGUAGE)

    text = message.text.strip()
    if not text.isdigit():
        await message.answer("Пожалуйста, введите целое число (например, 1) или нажмите 'Пропустить':")
        return
    score2 = int(text)
    if score2 < 0:
        await message.answer("Счёт не может быть отрицательным. Введите ещё раз:")
        return
    await state.update_data(score2=score2)
    await after_score(message, state)


@router.callback_query(MatchDataStates.entering_score1, F.data == "score:skip")
@router.callback_query(MatchDataStates.entering_score2, F.data == "score:skip")
async def score_skipped(callback: CallbackQuery, state: FSMContext):
    data = await state.get_data()
    lang = data.get("user_language", DEFAULT_LANGUAGE)

    if "score1" not in data:
        await state.update_data(score1=None)
    if "score2" not in data:
        await state.update_data(score2=None)
    await callback.message.edit_text("Счёт пропущен.")
    await after_score(callback.message, state)
    await callback.answer()


async def after_score(message: Message, state: FSMContext):
    data = await state.get_data()
    lang = data.get("user_language", DEFAULT_LANGUAGE)

    keyboard = InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text=get_text(lang, "btn_skip"), callback_data="possession:skip")],
        [InlineKeyboardButton(text=get_text(lang, "btn_cancel"), callback_data="menu:back")]
    ])
    await message.answer(get_text(lang, "enter_possession1"), reply_markup=keyboard)
    await state.set_state(MatchDataStates.entering_possession1)


@router.message(MatchDataStates.entering_possession1, F.text)
async def possession1_entered(message: Message, state: FSMContext):
    data = await state.get_data()
    lang = data.get("user_language", DEFAULT_LANGUAGE)

    text = message.text.strip()
    if not text.isdigit():
        await message.answer("Пожалуйста, введите целое число (процент) от 0 до 100:")
        return
    poss1 = int(text)
    if poss1 < 0 or poss1 > 100:
        await message.answer("Процент должен быть от 0 до 100. Введите ещё раз:")
        return
    await state.update_data(possession1=poss1)
    keyboard = InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text=get_text(lang, "btn_skip"), callback_data="possession:skip")],
        [InlineKeyboardButton(text=get_text(lang, "btn_cancel"), callback_data="menu:back")]
    ])
    await message.answer(get_text(lang, "enter_possession2"), reply_markup=keyboard)
    await state.set_state(MatchDataStates.entering_possession2)


@router.message(MatchDataStates.entering_possession2, F.text)
async def possession2_entered(message: Message, state: FSMContext):
    data = await state.get_data()
    lang = data.get("user_language", DEFAULT_LANGUAGE)

    text = message.text.strip()
    if not text.isdigit():
        await message.answer("Пожалуйста, введите целое число (процент) от 0 до 100:")
        return
    poss2 = int(text)
    if poss2 < 0 or poss2 > 100:
        await message.answer("Процент должен быть от 0 до 100. Введите ещё раз:")
        return
    await state.update_data(possession2=poss2)
    await ask_half(message, state)


@router.callback_query(MatchDataStates.entering_possession1, F.data == "possession:skip")
@router.callback_query(MatchDataStates.entering_possession2, F.data == "possession:skip")
async def possession_skipped(callback: CallbackQuery, state: FSMContext):
    data = await state.get_data()
    lang = data.get("user_language", DEFAULT_LANGUAGE)

    if "possession1" not in data:
        await state.update_data(possession1=None)
    if "possession2" not in data:
        await state.update_data(possession2=None)
    await callback.message.edit_text("Владение пропущено.")
    await ask_half(callback.message, state)
    await callback.answer()


async def ask_half(message: Message, state: FSMContext):
    data = await state.get_data()
    lang = data.get("user_language", DEFAULT_LANGUAGE)

    keyboard = InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text=get_text(lang, "btn_skip"), callback_data="half:skip")],
        [InlineKeyboardButton(text=get_text(lang, "btn_cancel"), callback_data="menu:back")]
    ])
    await message.answer(get_text(lang, "enter_half"), reply_markup=keyboard)
    await state.set_state(MatchDataStates.entering_half)


@router.message(MatchDataStates.entering_half, F.text)
async def half_entered(message: Message, state: FSMContext):
    data = await state.get_data()
    lang = data.get("user_language", DEFAULT_LANGUAGE)

    text = message.text.strip()
    if text not in ("1", "2"):
        await message.answer("Пожалуйста, введите 1 или 2, или нажмите 'Пропустить':")
        return
    await state.update_data(half=int(text))
    await ask_match_time(message, state)


@router.callback_query(MatchDataStates.entering_half, F.data == "half:skip")
async def half_skipped(callback: CallbackQuery, state: FSMContext):
    data = await state.get_data()
    lang = data.get("user_language", DEFAULT_LANGUAGE)

    await state.update_data(half=None)
    await callback.message.edit_text("Тайм пропущен.")
    await ask_match_time(callback.message, state)
    await callback.answer()


async def ask_match_time(message: Message, state: FSMContext):
    data = await state.get_data()
    lang = data.get("user_language", DEFAULT_LANGUAGE)

    keyboard = InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text=get_text(lang, "btn_skip"), callback_data="match_time:skip")],
        [InlineKeyboardButton(text=get_text(lang, "btn_cancel"), callback_data="menu:back")]
    ])
    await message.answer(get_text(lang, "enter_match_time"), reply_markup=keyboard)
    await state.set_state(MatchDataStates.entering_match_time)


@router.message(MatchDataStates.entering_match_time, F.text)
async def match_time_entered(message: Message, state: FSMContext):
    data = await state.get_data()
    lang = data.get("user_language", DEFAULT_LANGUAGE)

    text = message.text.strip()
    if not text.isdigit():
        await message.answer("Пожалуйста, введите целое число (минуты) или нажмите 'Пропустить':")
        return
    minutes = int(text)
    if minutes < 0 or minutes > 120:
        await message.answer("Введите значение от 0 до 120:")
        return
    await state.update_data(match_time=minutes)
    await show_confirmation(message, state)


@router.callback_query(MatchDataStates.entering_match_time, F.data == "match_time:skip")
async def match_time_skipped(callback: CallbackQuery, state: FSMContext):
    data = await state.get_data()
    lang = data.get("user_language", DEFAULT_LANGUAGE)

    await state.update_data(match_time=None)
    await callback.message.edit_text("Время матча пропущено.")
    await show_confirmation(callback.message, state)
    await callback.answer()


async def show_confirmation(message: Message, state: FSMContext):
    data = await state.get_data()
    lang = data.get("user_language", DEFAULT_LANGUAGE)
    mode = data.get("mode", "standard")

    lines = [f"⚽ Спорт: футбол"]
    if mode == "favorite":
        lines.append(f"📅 Дата: {data.get('date', 'не указана')}")
    else:
        lines.extend([
            f"🏆 Команда 1: {data.get('team1', '?')}",
            f"🏆 Команда 2: {data.get('team2', '?')}",
        ])
        if data.get('league'):
            lines.append(f"🏅 Лига: {data['league']}")
        if data.get('score1') is not None and data.get('score2') is not None:
            lines.append(f"📊 Счёт: {data['score1']} : {data['score2']}")
        if data.get('possession1') is not None and data.get('possession2') is not None:
            lines.append(f"⚡ Владение: {data['possession1']}% / {data['possession2']}%")
        else:
            lines.append("⚡ Владение не указано")
        if data.get('half') is not None:
            lines.append(f"⏱ Тайм: {data['half']}")
        else:
            lines.append("⏱ Тайм не указан")
        if data.get('match_time') is not None:
            lines.append(f"⌛ Время матча: {data['match_time']} мин")
        else:
            lines.append("⌛ Время матча не указано")

    text = get_text(lang, "confirm_data", data="\n".join(lines))

    keyboard = InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text=get_text(lang, "btn_confirm"), callback_data="match:confirm")],
        [InlineKeyboardButton(text=get_text(lang, "btn_skip"), callback_data="sport:back")],  # Заполнить заново
        [InlineKeyboardButton(text=get_text(lang, "btn_back"), callback_data="menu:back")]
    ])
    await message.answer(text, reply_markup=keyboard)
    await state.set_state(MatchDataStates.confirm_data)


@router.callback_query(MatchDataStates.confirm_data, F.data == "match:confirm")
async def match_confirmed(callback: CallbackQuery, state: FSMContext):
    data = await state.get_data()
    lang = data.get("user_language", DEFAULT_LANGUAGE)
    mode = data.get("mode", "standard")
    logging.info(f"User {callback.from_user.id} confirmed match data: {data}")

    if mode == "favorite":
        await callback.message.edit_text(
            get_text(lang, "choose_format"),
            reply_markup=InlineKeyboardMarkup(inline_keyboard=[
                [InlineKeyboardButton(text=get_text(lang, "btn_html_report"), callback_data="format:html_fav")],
                [InlineKeyboardButton(text=get_text(lang, "btn_text_report"), callback_data="format:text_fav")],
                [InlineKeyboardButton(text=get_text(lang, "btn_back"), callback_data="menu:back")]
            ])
        )
    else:
        await callback.message.edit_text(
            get_text(lang, "choose_format"),
            reply_markup=InlineKeyboardMarkup(inline_keyboard=[
                [InlineKeyboardButton(text=get_text(lang, "btn_html_report"), callback_data="format:html_std")],
                [InlineKeyboardButton(text=get_text(lang, "btn_text_report"), callback_data="format:text_std")],
                [InlineKeyboardButton(text=get_text(lang, "btn_back"), callback_data="menu:back")]
            ])
        )
    await state.set_state(SearchStates.waiting_for_format)
    await callback.answer()