"""
Модуль для обработки двух режимов анализа: стандартный и поиск фаворитов (Premium).
"""

import logging
import re
import tempfile
import os
from datetime import datetime, timedelta
from typing import Optional

from aiogram import Router, F
from aiogram.filters import StateFilter
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.types import Message, CallbackQuery, InlineKeyboardMarkup, InlineKeyboardButton, FSInputFile
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select, func

from db.models import User, RequestLog, SubscriptionType
from services.deepseek import deepseek_client
from services.prompts import (
    get_standard_prompt,
    get_favorite_prompt,
)
from utils.helpers import split_text
from utils.html_generator import create_html_report
from utils.cache import cache
from utils.i18n import get_text, get_user_language, DEFAULT_LANGUAGE
from middlewares.throttling import check_anti_prompt_attempts

router = Router()


class SearchStates(StatesGroup):
    waiting_for_format = State()


@router.callback_query(SearchStates.waiting_for_format, F.data.startswith("format:"))
async def format_chosen(callback: CallbackQuery, state: FSMContext, session: AsyncSession):
    """
    Обработчик выбора формата ответа.
    Ожидает callback_data вида: format:html_std, format:text_std, format:html_fav, format:text_fav
    """
    logging.info(f"format_chosen вызван с callback_data: {callback.data}")
    format_type = callback.data.split(":", 1)[1]  # html_std, text_std, html_fav, text_fav

    data = await state.get_data()
    search_type = data.get("mode")  # standard или favorite

    if not search_type:
        await callback.answer("Ошибка сессии. Начните заново.", show_alert=True)
        await state.clear()
        return

    # Поиск пользователя
    stmt = select(User).where(User.telegram_id == callback.from_user.id)
    result = await session.execute(stmt)
    user = result.scalar_one_or_none()
    if not user:
        await callback.answer("Пользователь не найден.", show_alert=True)
        return

    lang = user.language or DEFAULT_LANGUAGE

    # Проверка лимитов
    available = _get_available_requests(user)
    if available <= 0:
        await callback.message.edit_text(
            get_text(lang, "error_limits_exceeded"),
            reply_markup=InlineKeyboardMarkup(inline_keyboard=[
                [InlineKeyboardButton(text=get_text(lang, "btn_subscription"), callback_data="menu:subscription")],
                [InlineKeyboardButton(text=get_text(lang, "btn_buy_requests"), callback_data="menu:buy_requests")],
                [InlineKeyboardButton(text=get_text(lang, "btn_back"), callback_data="menu:back")]
            ])
        )
        await callback.answer()
        return

    if search_type == "favorite":
        date = data.get("date")
        if not date:
            await callback.answer(get_text(lang, "error_date_missing"), show_alert=True)
            return
        prompt = get_favorite_prompt(date=date, language=lang)
        system_prompt = "Ты — высокоточный спортивный аналитик-прогнозист."
        last_search_data = {
            "search_type": search_type,
            "date": date,
            "format_type": format_type,
            "language": lang
        }
    else:  # standard
        prompt_data = {
            "team1": data.get("team1"),
            "team2": data.get("team2"),
            "league": data.get("league"),
            "score1": data.get("score1"),
            "score2": data.get("score2"),
            "possession1": data.get("possession1"),
            "possession2": data.get("possession2"),
            "half": data.get("half"),
            "match_time": data.get("match_time"),
        }
        prompt = get_standard_prompt(**prompt_data, language=lang)
        system_prompt = "Ты — спортивный аналитик. Отвечай точно и по делу."
        last_search_data = {
            "search_type": search_type,
            "prompt_data": prompt_data,
            "format_type": format_type,
            "language": lang
        }

    # Добавляем инструкцию по форматированию
    if format_type in ("html_std", "html_fav"):
        format_instruction = (
            "\n\nОформи ответ в виде структурированного отчёта с использованием эмодзи для выделения вероятностей: "
            "🔴🟡🟢🟣. Используй простые теги <b>, <i>, <p>. Не используй сложный HTML, только текст с эмодзи."
        )
    else:
        format_instruction = (
            "\n\nОформи ответ в виде текстового сообщения с эмодзи. Чётко раздели части анализа."
        )
    prompt += format_instruction

    await callback.message.edit_text(get_text(lang, "generating"))

    try:
        logging.info(f"Отправка запроса к DeepSeek, тип: {search_type}, язык: {lang}")
        response = await deepseek_client.generate(
            prompt=prompt,
            system_prompt=system_prompt,
            temperature=0.7,
            max_tokens=4000,
            enable_search=(search_type == "favorite")
        )

        if response is None:
            logging.error(f"DeepSeek вернул None для пользователя {user.telegram_id}")
            await callback.message.edit_text(
                get_text(lang, "error_no_response"),
                reply_markup=InlineKeyboardMarkup(inline_keyboard=[
                    [InlineKeyboardButton(text=get_text(lang, "btn_repeat"), callback_data="repeat:search")],
                    [InlineKeyboardButton(text=get_text(lang, "btn_new_analysis"), callback_data="menu:sport")],
                    [InlineKeyboardButton(text=get_text(lang, "btn_back"), callback_data="menu:back")]
                ])
            )
            return

        # Очистка ответа от нежелательных тегов
        response = re.sub(r'<span[^>]*>(.*?)</span>', r'\1', response, flags=re.DOTALL)
        response = re.sub(r'<(\w+)(\s+style="[^"]*")?', r'<\1', response)

        # Сохраняем в историю БД
        log_entry = RequestLog(
            user_id=user.id,
            request_type=search_type,
            sport="футбол" if search_type == "standard" else None,
            team1=data.get("team1") if search_type == "standard" else None,
            team2=data.get("team2") if search_type == "standard" else None,
            league=data.get("league") if search_type == "standard" else None,
            score1=data.get("score1") if search_type == "standard" else None,
            score2=data.get("score2") if search_type == "standard" else None,
            possession1=data.get("possession1") if search_type == "standard" else None,
            possession2=data.get("possession2") if search_type == "standard" else None,
            half=data.get("half") if search_type == "standard" else None,
            match_time=data.get("match_time") if search_type == "standard" else None,
            prompt=prompt,
            response=response,
            created_at=datetime.utcnow()
        )
        session.add(log_entry)

        user.requests_used += 1
        user.last_activity = datetime.utcnow()
        await session.commit()

        # Сохраняем данные последнего поиска в кэш (для повтора)
        await cache.set_last_search(user.telegram_id, last_search_data)

        # Отправка ответа в зависимости от формата
        if format_type in ("html_std", "html_fav"):
            # Генерируем HTML-отчёт
            match_data = {
                "team1": data.get("team1") if search_type == "standard" else "Фаворит 1",
                "team2": data.get("team2") if search_type == "standard" else "Фаворит 2",
                "league": data.get("league") if search_type == "standard" else "",
                "score1": data.get("score1") if search_type == "standard" else None,
                "score2": data.get("score2") if search_type == "standard" else None,
                "half": data.get("half") if search_type == "standard" else None,
                "match_time": data.get("match_time") if search_type == "standard" else None,
                "mode": search_type,
                "date": data.get("date") if search_type == "favorite" else None,
            }
            html_content = create_html_report(response, match_data)

            with tempfile.NamedTemporaryFile(mode='w', suffix='.html', encoding='utf-8', delete=False) as f:
                f.write(html_content)
                temp_path = f.name

            document = FSInputFile(temp_path, filename=f"analysis_{match_data['team1']}_vs_{match_data['team2']}.html")
            await callback.message.answer_document(
                document,
                caption=get_text(lang, "html_caption"),
                reply_markup=InlineKeyboardMarkup(inline_keyboard=[
                    [InlineKeyboardButton(text=get_text(lang, "btn_repeat"), callback_data="repeat:search")],
                    [InlineKeyboardButton(text=get_text(lang, "btn_new_analysis"), callback_data="menu:sport")],
                    [InlineKeyboardButton(text=get_text(lang, "btn_back"), callback_data="menu:back")]
                ])
            )
            os.unlink(temp_path)
            await callback.message.delete()

        else:
            # Текстовый формат: разбиваем на части
            parts = split_text(response, 4096)
            for i, part in enumerate(parts):
                await callback.message.answer(
                    part,
                    parse_mode=None,
                    reply_markup=InlineKeyboardMarkup(inline_keyboard=[
                        [InlineKeyboardButton(text=get_text(lang, "btn_repeat"), callback_data="repeat:search")],
                        [InlineKeyboardButton(text=get_text(lang, "btn_new_analysis"), callback_data="menu:sport")],
                        [InlineKeyboardButton(text=get_text(lang, "btn_back"), callback_data="menu:back")]
                    ]) if i == len(parts)-1 else None
                )

    except Exception as e:
        logging.error(f"Ошибка в search.py для пользователя {user.telegram_id}: {e}", exc_info=True)
        await callback.message.edit_text(
            get_text(lang, "error_processing"),
            reply_markup=InlineKeyboardMarkup(inline_keyboard=[
                [InlineKeyboardButton(text=get_text(lang, "btn_repeat"), callback_data="repeat:search")],
                [InlineKeyboardButton(text=get_text(lang, "btn_back"), callback_data="menu:back")]
            ])
        )
    finally:
        await state.clear()


@router.callback_query(F.data == "repeat:search")
async def repeat_search(callback: CallbackQuery, session: AsyncSession, state: FSMContext):
    last_search = await cache.get_last_search(callback.from_user.id)
    if not last_search:
        await callback.answer("Нет данных для повторения. Начните новый поиск.", show_alert=True)
        return

    search_type = last_search.get("search_type")
    format_type = last_search.get("format_type")
    lang = last_search.get("language", DEFAULT_LANGUAGE)  # язык из кэша

    if not search_type or not format_type:
        await callback.answer("Данные поиска повреждены. Начните заново.", show_alert=True)
        return

    # Проверяем пользователя и лимиты
    stmt = select(User).where(User.telegram_id == callback.from_user.id)
    result = await session.execute(stmt)
    user = result.scalar_one_or_none()
    if not user:
        await callback.answer("Пользователь не найден.", show_alert=True)
        return

    if user.is_blocked:
        await callback.answer("Ваш аккаунт заблокирован.", show_alert=True)
        return

    if search_type == "favorite" and user.subscription != SubscriptionType.PREMIUM:
        await callback.answer(get_text(lang, "error_premium_only"), show_alert=True)
        return

    available = _get_available_requests(user)
    if available <= 0:
        await callback.answer(get_text(lang, "error_limits_exceeded"), show_alert=True)
        return

    if search_type == "favorite":
        date = last_search.get("date")
        if not date:
            await callback.answer("Дата не указана.", show_alert=True)
            return
        prompt = get_favorite_prompt(date=date, language=lang)
        system_prompt = "Ты — высокоточный спортивный аналитик-прогнозист."
        prompt_data = {"date": date}
    else:
        prompt_data = last_search.get("prompt_data", {})
        prompt = get_standard_prompt(**prompt_data, language=lang)
        system_prompt = "Ты — спортивный аналитик. Отвечай точно и по делу."

    if format_type in ("html_std", "html_fav"):
        format_instruction = (
            "\n\nОформи ответ в виде структурированного отчёта с использованием эмодзи для выделения вероятностей: "
            "🔴🟡🟢🟣. Используй простые теги <b>, <i>, <p>. Не используй сложный HTML, только текст с эмодзи."
        )
    else:
        format_instruction = (
            "\n\nОформи ответ в виде текстового сообщения с эмодзи. Чётко раздели части анализа."
        )
    prompt += format_instruction

    await callback.message.edit_text(get_text(lang, "generating"))

    try:
        response = await deepseek_client.generate(
            prompt=prompt,
            system_prompt=system_prompt,
            temperature=0.7,
            max_tokens=4000,
            enable_search=(search_type == "favorite")
        )

        if response is None:
            await callback.message.edit_text(
                get_text(lang, "error_no_response"),
                reply_markup=InlineKeyboardMarkup(inline_keyboard=[
                    [InlineKeyboardButton(text=get_text(lang, "btn_repeat"), callback_data="repeat:search")],
                    [InlineKeyboardButton(text=get_text(lang, "btn_back"), callback_data="menu:back")]
                ])
            )
            return

        response = re.sub(r'<span[^>]*>(.*?)</span>', r'\1', response, flags=re.DOTALL)
        response = re.sub(r'<(\w+)(\s+style="[^"]*")?', r'<\1', response)

        log_entry = RequestLog(
            user_id=user.id,
            request_type=search_type,
            sport="футбол" if search_type == "standard" else None,
            team1=prompt_data.get("team1") if search_type == "standard" else None,
            team2=prompt_data.get("team2") if search_type == "standard" else None,
            league=prompt_data.get("league") if search_type == "standard" else None,
            score1=prompt_data.get("score1") if search_type == "standard" else None,
            score2=prompt_data.get("score2") if search_type == "standard" else None,
            possession1=prompt_data.get("possession1") if search_type == "standard" else None,
            possession2=prompt_data.get("possession2") if search_type == "standard" else None,
            half=prompt_data.get("half") if search_type == "standard" else None,
            match_time=prompt_data.get("match_time") if search_type == "standard" else None,
            prompt=prompt,
            response=response,
            created_at=datetime.utcnow()
        )
        session.add(log_entry)

        user.requests_used += 1
        user.last_activity = datetime.utcnow()
        await session.commit()

        if format_type in ("html_std", "html_fav"):
            match_data = {
                "team1": prompt_data.get("team1") if search_type == "standard" else "Фаворит 1",
                "team2": prompt_data.get("team2") if search_type == "standard" else "Фаворит 2",
                "league": prompt_data.get("league") if search_type == "standard" else "",
                "score1": prompt_data.get("score1") if search_type == "standard" else None,
                "score2": prompt_data.get("score2") if search_type == "standard" else None,
                "half": prompt_data.get("half") if search_type == "standard" else None,
                "match_time": prompt_data.get("match_time") if search_type == "standard" else None,
                "mode": search_type,
                "date": prompt_data.get("date") if search_type == "favorite" else None,
            }
            html_content = create_html_report(response, match_data)
            with tempfile.NamedTemporaryFile(mode='w', suffix='.html', encoding='utf-8', delete=False) as f:
                f.write(html_content)
                temp_path = f.name
            document = FSInputFile(temp_path, filename=f"analysis_{match_data['team1']}_vs_{match_data['team2']}.html")
            await callback.message.answer_document(
                document,
                caption=get_text(lang, "html_caption"),
                reply_markup=InlineKeyboardMarkup(inline_keyboard=[
                    [InlineKeyboardButton(text=get_text(lang, "btn_repeat"), callback_data="repeat:search")],
                    [InlineKeyboardButton(text=get_text(lang, "btn_new_analysis"), callback_data="menu:sport")],
                    [InlineKeyboardButton(text=get_text(lang, "btn_back"), callback_data="menu:back")]
                ])
            )
            os.unlink(temp_path)
            await callback.message.delete()
        else:
            parts = split_text(response, 4096)
            for i, part in enumerate(parts):
                await callback.message.answer(
                    part,
                    parse_mode=None,
                    reply_markup=InlineKeyboardMarkup(inline_keyboard=[
                        [InlineKeyboardButton(text=get_text(lang, "btn_repeat"), callback_data="repeat:search")],
                        [InlineKeyboardButton(text=get_text(lang, "btn_new_analysis"), callback_data="menu:sport")],
                        [InlineKeyboardButton(text=get_text(lang, "btn_back"), callback_data="menu:back")]
                    ]) if i == len(parts)-1 else None
                )

    except Exception as e:
        logging.error(f"Ошибка при повторе поиска: {e}", exc_info=True)
        await callback.message.edit_text(
            get_text(lang, "error_processing"),
            reply_markup=InlineKeyboardMarkup(inline_keyboard=[
                [InlineKeyboardButton(text=get_text(lang, "btn_repeat"), callback_data="repeat:search")],
                [InlineKeyboardButton(text=get_text(lang, "btn_back"), callback_data="menu:back")]
            ])
        )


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