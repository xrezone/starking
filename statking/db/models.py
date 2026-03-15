"""
Модели базы данных.
"""

from datetime import datetime, timedelta
from typing import Optional
from sqlalchemy import (
    Column, Integer, String, BigInteger, Boolean, DateTime, ForeignKey,
    Text, Enum, Index, UniqueConstraint, CheckConstraint
)
from sqlalchemy.orm import relationship, Mapped, mapped_column
import enum

from db.base import Base


class UserRole(str, enum.Enum):
    USER = "user"
    ADMIN = "admin"


class SubscriptionType(str, enum.Enum):
    FREE = "free"
    PREMIUM = "premium"  # убрали STANDARD, GOLD


class User(Base):
    __tablename__ = "users"

    id: Mapped[int] = mapped_column(primary_key=True, index=True)
    telegram_id: Mapped[int] = mapped_column(BigInteger, unique=True, nullable=False, index=True)
    username: Mapped[Optional[str]] = mapped_column(String(128))
    full_name: Mapped[Optional[str]] = mapped_column(String(256))
    language: Mapped[str] = mapped_column(String(10), default="ru")
    role: Mapped[UserRole] = mapped_column(Enum(UserRole), default=UserRole.USER)
    is_blocked: Mapped[bool] = mapped_column(Boolean, default=False)
    blocked_until: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)

    subscription: Mapped[SubscriptionType] = mapped_column(Enum(SubscriptionType), default=SubscriptionType.FREE)
    subscription_expiry: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)

    requests_used: Mapped[int] = mapped_column(Integer, default=0)
    total_requests: Mapped[int] = mapped_column(Integer, default=0)

    referral_code: Mapped[str] = mapped_column(String(32), unique=True, nullable=False)
    referred_by: Mapped[Optional[int]] = mapped_column(BigInteger, nullable=True)
    bonus_requests: Mapped[int] = mapped_column(Integer, default=0)

    registered_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)
    last_activity: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)

    requests = relationship("RequestLog", back_populates="user", cascade="all, delete-orphan")
    referrals_given = relationship("Referral", foreign_keys="Referral.referrer_id", back_populates="referrer", cascade="all, delete-orphan")
    referrals_received = relationship("Referral", foreign_keys="Referral.referred_id", back_populates="referred", cascade="all, delete-orphan")
    transactions = relationship("Transaction", back_populates="user", cascade="all, delete-orphan")

    __table_args__ = (
        Index("ix_users_telegram_id", "telegram_id"),
        CheckConstraint("requests_used >= 0", name="check_requests_used_non_negative"),
    )


class RequestLog(Base):
    __tablename__ = "request_logs"

    id: Mapped[int] = mapped_column(primary_key=True, index=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    request_type: Mapped[str] = mapped_column(String(32))  # standard, favorite
    sport: Mapped[Optional[str]] = mapped_column(String(64))
    team1: Mapped[Optional[str]] = mapped_column(String(128))
    team2: Mapped[Optional[str]] = mapped_column(String(128))
    league: Mapped[Optional[str]] = mapped_column(String(200), nullable=True)
    score1: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    score2: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    possession1: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    possession2: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    half: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    match_time: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    prompt: Mapped[str] = mapped_column(Text)
    response: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)

    user = relationship("User", back_populates="requests")

    __table_args__ = (
        Index("ix_request_logs_user_id", "user_id"),
        Index("ix_request_logs_created_at", "created_at"),
    )


class Referral(Base):
    __tablename__ = "referrals"

    id: Mapped[int] = mapped_column(primary_key=True)
    referrer_id: Mapped[int] = mapped_column(ForeignKey("users.telegram_id", ondelete="CASCADE"))
    referred_id: Mapped[int] = mapped_column(ForeignKey("users.telegram_id", ondelete="CASCADE"), unique=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)

    referrer = relationship("User", foreign_keys=[referrer_id], back_populates="referrals_given")
    referred = relationship("User", foreign_keys=[referred_id], back_populates="referrals_received")

    __table_args__ = (
        UniqueConstraint("referrer_id", "referred_id", name="unique_referral"),
    )


class TransactionStatus(str, enum.Enum):
    PENDING = "pending"
    COMPLETED = "completed"
    FAILED = "failed"


class Transaction(Base):
    __tablename__ = "transactions"

    id: Mapped[int] = mapped_column(primary_key=True, index=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    amount_stars: Mapped[int] = mapped_column(Integer, nullable=False)
    subscription_type: Mapped[Optional[str]] = mapped_column(String(32))  # купленная подписка или "requests"
    telegram_payment_charge_id: Mapped[Optional[str]] = mapped_column(String(255), unique=True)
    provider_payment_charge_id: Mapped[Optional[str]] = mapped_column(String(255))
    status: Mapped[TransactionStatus] = mapped_column(Enum(TransactionStatus), default=TransactionStatus.PENDING)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)
    completed_at: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)

    user = relationship("User", back_populates="transactions")

    __table_args__ = (
        Index("ix_transactions_user_id", "user_id"),
        Index("ix_transactions_created_at", "created_at"),
    )


class Setting(Base):
    __tablename__ = "settings"

    id: Mapped[int] = mapped_column(primary_key=True)
    key: Mapped[str] = mapped_column(String(64), unique=True, nullable=False)
    value: Mapped[str] = mapped_column(String(256), nullable=False)
    description: Mapped[Optional[str]] = mapped_column(String(256))
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)