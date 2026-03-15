"""
Веб-интерфейс администратора на FastAPI.
"""

import os
import logging
import traceback
import glob
from pathlib import Path
from contextlib import asynccontextmanager
from typing import List, Optional, Dict, Any  # добавлены Dict и Any

import httpx
from fastapi import FastAPI, Request, Depends, HTTPException, status, Form
from fastapi.responses import HTMLResponse, RedirectResponse
from fastapi.templating import Jinja2Templates
from fastapi.security import HTTPBasic, HTTPBasicCredentials
from fastapi.staticfiles import StaticFiles
import secrets
from datetime import datetime, timedelta

from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select, func, desc

import sys
sys.path.append(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from db.models import User, RequestLog, SubscriptionType, UserRole, Transaction, TransactionStatus, Setting
from db.base import async_session
from config import settings
from utils.cache import cache
from services.settings import get_setting, set_setting

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

security = HTTPBasic()

def verify_admin(credentials: HTTPBasicCredentials = Depends(security)):
    correct_username = secrets.compare_digest(credentials.username, settings.ADMIN_USERNAME)
    correct_password = secrets.compare_digest(credentials.password, settings.ADMIN_PASSWORD)
    if not (correct_username and correct_password):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Incorrect username or password",
            headers={"WWW-Authenticate": "Basic"},
        )
    return credentials.username

templates = Jinja2Templates(directory="web/templates")

@asynccontextmanager
async def lifespan(app: FastAPI):
    logger.info("Web admin interface starting...")
    yield
    logger.info("Web admin interface stopped.")

app = FastAPI(title="Sport Bot Admin", lifespan=lifespan)
app.mount("/static", StaticFiles(directory="web/static"), name="static")


def get_available_requests(user: User) -> int:
    base_limits = {
        SubscriptionType.FREE: 5,
        SubscriptionType.PREMIUM: 50,
    }
    limit = base_limits.get(user.subscription, 0)
    if user.subscription != SubscriptionType.FREE and user.subscription_expiry:
        if user.subscription_expiry < datetime.utcnow():
            user.subscription = SubscriptionType.FREE
            user.subscription_expiry = None
            limit = base_limits[SubscriptionType.FREE]
    used = user.requests_used
    bonus = user.bonus_requests
    available = limit + bonus - used
    return max(0, available)


async def get_stars_balance(bot_token: str) -> Dict[str, Any]:
    """
    Получает реальный баланс звёзд бота через Telegram API.
    Использует методы getChat (для баланса) и getStarTransactions (для истории).
    """
    async with httpx.AsyncClient(timeout=10.0) as client:
        # 1. Получаем информацию о боте (нужен ID)
        me_url = f"https://api.telegram.org/bot{bot_token}/getMe"
        me_resp = await client.get(me_url)
        if me_resp.status_code != 200:
            return {"error": f"HTTP {me_resp.status_code} при запросе getMe"}
        me_data = me_resp.json()
        if not me_data.get("ok"):
            return {"error": me_data.get("description", "Unknown error from getMe")}
        bot_id = me_data["result"]["id"]

        # 2. Запрашиваем баланс звёзд через getChat с полем star_balance
        chat_url = f"https://api.telegram.org/bot{bot_token}/getChat?chat_id={bot_id}&fields=star_balance"
        chat_resp = await client.get(chat_url)
        if chat_resp.status_code != 200:
            return {"error": f"HTTP {chat_resp.status_code} при запросе getChat"}
        chat_data = chat_resp.json()
        if not chat_data.get("ok"):
            return {"error": chat_data.get("description", "Unknown error from getChat")}

        star_balance = chat_data["result"].get("star_balance", 0)

        # 3. Получаем историю транзакций (последние 5)
        tx_url = f"https://api.telegram.org/bot{bot_token}/getStarTransactions"
        tx_payload = {"offset": 0, "limit": 5}
        tx_resp = await client.post(tx_url, json=tx_payload)
        history = []
        if tx_resp.status_code == 200:
            tx_data = tx_resp.json()
            if tx_data.get("ok"):
                history = tx_data.get("result", {}).get("transactions", [])

        return {
            "balance": star_balance,
            "history": history,
            "bot_id": bot_id,
        }


# ---------------------------------------------
# Эндпоинты
# ---------------------------------------------

@app.get("/", response_class=HTMLResponse)
async def admin_dashboard(request: Request, username: str = Depends(verify_admin)):
    async with async_session() as session:
        total_users = await session.scalar(select(func.count(User.id)))
        active_today = await session.scalar(
            select(func.count(User.id))
            .where(User.last_activity >= datetime.utcnow().replace(hour=0, minute=0, second=0))
        )
        active_now = await session.scalar(
            select(func.count(User.id))
            .where(User.last_activity >= datetime.utcnow() - timedelta(minutes=5))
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
        sports_stats = [(sport, cnt) for sport, cnt in top_sports]

        top_users = await session.execute(
            select(User.telegram_id, User.username, func.count(RequestLog.id).label("req_cnt"))
            .join(RequestLog, RequestLog.user_id == User.id)
            .group_by(User.id)
            .order_by(func.count(RequestLog.id).desc())
            .limit(10)
        )
        top_users_list = [(uid, uname, rcnt) for uid, uname, rcnt in top_users]

    return templates.TemplateResponse("dashboard.html", {
        "request": request,
        "username": username,
        "total_users": total_users,
        "active_today": active_today,
        "active_now": active_now,
        "subs_counts": subs_counts,
        "top_sports": sports_stats,
        "top_users": top_users_list,
    })


@app.get("/users", response_class=HTMLResponse)
async def users_list(
    request: Request,
    page: int = 1,
    per_page: int = 20,
    username: str = Depends(verify_admin)
):
    async with async_session() as session:
        offset = (page - 1) * per_page
        stmt = select(User).order_by(User.registered_at.desc()).offset(offset).limit(per_page)
        result = await session.execute(stmt)
        users = result.scalars().all()
        total = await session.scalar(select(func.count(User.id)))
        total_pages = (total + per_page - 1) // per_page

    return templates.TemplateResponse("users.html", {
        "request": request,
        "users": users,
        "page": page,
        "total_pages": total_pages,
        "per_page": per_page,
        "username": username,
    })


@app.get("/user/{telegram_id}", response_class=HTMLResponse)
async def user_detail(
    request: Request,
    telegram_id: int,
    username: str = Depends(verify_admin)
):
    async with async_session() as session:
        stmt = select(User).where(User.telegram_id == telegram_id)
        result = await session.execute(stmt)
        user = result.scalar_one_or_none()
        if not user:
            raise HTTPException(status_code=404, detail="User not found")

        available = get_available_requests(user)

        stmt = (
            select(RequestLog)
            .where(RequestLog.user_id == user.id)
            .order_by(RequestLog.created_at.desc())
            .limit(20)
        )
        result = await session.execute(stmt)
        requests = result.scalars().all()

    return templates.TemplateResponse("user_detail.html", {
        "request": request,
        "user": user,
        "requests": requests,
        "username": username,
        "available_requests": available,
    })


@app.post("/user/{telegram_id}/update_requests")
async def update_user_requests(
    telegram_id: int,
    requests_used: int = Form(...),
    bonus_requests: int = Form(...),
    username: str = Depends(verify_admin)
):
    async with async_session() as session:
        stmt = select(User).where(User.telegram_id == telegram_id)
        result = await session.execute(stmt)
        user = result.scalar_one_or_none()
        if not user:
            raise HTTPException(status_code=404, detail="User not found")
        if requests_used < 0 or bonus_requests < 0:
            raise HTTPException(status_code=400, detail="Values cannot be negative")
        user.requests_used = requests_used
        user.bonus_requests = bonus_requests
        await session.commit()
    return RedirectResponse(url=f"/user/{telegram_id}", status_code=303)


@app.post("/user/{telegram_id}/block")
async def block_user(
    telegram_id: int,
    username: str = Depends(verify_admin)
):
    async with async_session() as session:
        stmt = select(User).where(User.telegram_id == telegram_id)
        result = await session.execute(stmt)
        user = result.scalar_one_or_none()
        if user:
            user.is_blocked = True
            user.blocked_until = None
            await session.commit()
    return RedirectResponse(url=f"/user/{telegram_id}", status_code=303)


@app.post("/user/{telegram_id}/unblock")
async def unblock_user(
    telegram_id: int,
    username: str = Depends(verify_admin)
):
    async with async_session() as session:
        stmt = select(User).where(User.telegram_id == telegram_id)
        result = await session.execute(stmt)
        user = result.scalar_one_or_none()
        if user:
            user.is_blocked = False
            user.blocked_until = None
            await session.commit()
    return RedirectResponse(url=f"/user/{telegram_id}", status_code=303)


@app.post("/user/{telegram_id}/subscription")
async def change_subscription(
    telegram_id: int,
    sub_type: str = Form(...),
    days: int = Form(30),
    username: str = Depends(verify_admin)
):
    try:
        subscription = SubscriptionType(sub_type)
    except ValueError:
        raise HTTPException(status_code=400, detail="Invalid subscription type")

    async with async_session() as session:
        stmt = select(User).where(User.telegram_id == telegram_id)
        result = await session.execute(stmt)
        user = result.scalar_one_or_none()
        if user:
            user.subscription = subscription
            if days <= 0:
                user.subscription_expiry = None
            else:
                user.subscription_expiry = datetime.utcnow() + timedelta(days=days)
            await session.commit()
    return RedirectResponse(url=f"/user/{telegram_id}", status_code=303)


@app.get("/logs", response_class=HTMLResponse)
async def view_logs(
    request: Request,
    lines: int = 100,
    username: str = Depends(verify_admin)
):
    log_dir = Path("logs")
    if not log_dir.exists():
        log_content = "Папка logs не найдена. Запустите бота хотя бы один раз."
    else:
        log_files = list(log_dir.glob("bot_*.log"))
        if not log_files:
            log_content = "Лог-файлы не найдены. Запустите бота."
        else:
            latest_log = max(log_files, key=os.path.getmtime)
            try:
                with open(latest_log, "r", encoding="utf-8") as f:
                    all_lines = f.readlines()
                    log_content = "".join(all_lines[-lines:])
            except Exception as e:
                log_content = f"Ошибка чтения лог-файла: {e}"

    return templates.TemplateResponse("logs.html", {
        "request": request,
        "log_content": log_content,
        "lines": lines,
        "username": username,
    })


@app.get("/maintenance", response_class=HTMLResponse)
async def maintenance_page(
    request: Request,
    username: str = Depends(verify_admin)
):
    status = await cache.get_maintenance()
    return templates.TemplateResponse("maintenance.html", {
        "request": request,
        "username": username,
        "maintenance_on": status
    })


@app.post("/maintenance/toggle")
async def toggle_maintenance(
    request: Request,
    username: str = Depends(verify_admin)
):
    current = await cache.get_maintenance()
    await cache.set_maintenance(not current)
    return RedirectResponse(url="/maintenance", status_code=303)


@app.get("/finance", response_class=HTMLResponse)
async def finance_page(request: Request, username: str = Depends(verify_admin)):
    """Страница финансовой статистики с реальным балансом Telegram."""
    # Статистика из БД
    async with async_session() as session:
        total_stars = await session.scalar(
            select(func.sum(Transaction.amount_stars)).where(Transaction.status == TransactionStatus.COMPLETED)
        ) or 0
        total_transactions = await session.scalar(
            select(func.count(Transaction.id)).where(Transaction.status == TransactionStatus.COMPLETED)
        ) or 0

        sub_stats = await session.execute(
            select(Transaction.subscription_type, func.count(Transaction.id), func.sum(Transaction.amount_stars))
            .where(Transaction.status == TransactionStatus.COMPLETED)
            .group_by(Transaction.subscription_type)
        )
        sub_data = [(st or "unknown", cnt, amt) for st, cnt, amt in sub_stats]

        stmt = (
            select(Transaction, User.telegram_id, User.username)
            .join(User, Transaction.user_id == User.id)
            .order_by(desc(Transaction.created_at))
            .limit(20)
        )
        result = await session.execute(stmt)
        transactions = []
        for trans, tg_id, uname in result:
            transactions.append({
                "id": trans.id,
                "user": f"@{uname}" if uname else str(tg_id),
                "amount": trans.amount_stars,
                "subscription": trans.subscription_type or "—",
                "date": trans.created_at.strftime("%d.%m.%Y %H:%M"),
                "status": trans.status.value,
            })

    # Реальный баланс от Telegram
    real_balance = await get_stars_balance(settings.BOT_TOKEN)

    return templates.TemplateResponse("finance.html", {
        "request": request,
        "username": username,
        "total_stars": total_stars,
        "total_transactions": total_transactions,
        "sub_data": sub_data,
        "transactions": transactions,
        "real_balance": real_balance,
    })


@app.get("/settings", response_class=HTMLResponse)
async def settings_page(request: Request, username: str = Depends(verify_admin)):
    async with async_session() as session:
        price = await get_setting(session, "price_per_request", "5")
    return templates.TemplateResponse("settings.html", {
        "request": request,
        "username": username,
        "price_per_request": price,
    })


@app.post("/settings/update")
async def update_settings(
    request: Request,
    price_per_request: int = Form(...),
    username: str = Depends(verify_admin)
):
    async with async_session() as session:
        await set_setting(session, "price_per_request", str(price_per_request), "Цена одного запроса в звёздах")
    return RedirectResponse(url="/settings", status_code=303)