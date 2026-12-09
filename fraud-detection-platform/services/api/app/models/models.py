import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import (
    CHAR, DECIMAL, JSON, TEXT, VARCHAR,
    DateTime, Enum, ForeignKey, Integer, SmallInteger, String, Text, func,
    UniqueConstraint,
)
from sqlalchemy.dialects.mysql import TINYINT
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.database import Base


def _uuid() -> str:
    return str(uuid.uuid4())


class Merchant(Base):
    __tablename__ = "merchants"

    id: Mapped[str] = mapped_column(CHAR(36), primary_key=True, default=_uuid)
    name: Mapped[str] = mapped_column(VARCHAR(255), nullable=False)
    email: Mapped[str] = mapped_column(VARCHAR(255), nullable=False, unique=True)
    status: Mapped[str] = mapped_column(
        Enum("active", "suspended", "pending"), nullable=False, default="pending"
    )
    webhook_url: Mapped[str | None] = mapped_column(VARCHAR(512))
    settings: Mapped[dict | None] = mapped_column(JSON)
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(
        DateTime, server_default=func.now(), onupdate=func.now()
    )

    users: Mapped[list["User"]] = relationship(back_populates="merchant")
    api_keys: Mapped[list["ApiKey"]] = relationship(back_populates="merchant")
    transactions: Mapped[list["Transaction"]] = relationship(back_populates="merchant")


class User(Base):
    __tablename__ = "users"

    id: Mapped[str] = mapped_column(CHAR(36), primary_key=True, default=_uuid)
    email: Mapped[str] = mapped_column(VARCHAR(255), nullable=False, unique=True)
    password_hash: Mapped[str] = mapped_column(VARCHAR(255), nullable=False)
    full_name: Mapped[str] = mapped_column(VARCHAR(255), nullable=False)
    role: Mapped[str] = mapped_column(
        Enum("merchant", "analyst", "admin", "ml_engineer"), nullable=False
    )
    merchant_id: Mapped[str | None] = mapped_column(
        CHAR(36), ForeignKey("merchants.id", ondelete="SET NULL")
    )
    is_active: Mapped[int] = mapped_column(TINYINT(1), nullable=False, default=1)
    last_login_at: Mapped[datetime | None] = mapped_column(DateTime)
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(
        DateTime, server_default=func.now(), onupdate=func.now()
    )

    merchant: Mapped["Merchant | None"] = relationship(back_populates="users")
    refresh_tokens: Mapped[list["RefreshToken"]] = relationship(back_populates="user")


class ApiKey(Base):
    __tablename__ = "api_keys"

    id: Mapped[str] = mapped_column(CHAR(36), primary_key=True, default=_uuid)
    merchant_id: Mapped[str] = mapped_column(
        CHAR(36), ForeignKey("merchants.id", ondelete="CASCADE"), nullable=False
    )
    key_prefix: Mapped[str] = mapped_column(VARCHAR(12), nullable=False)
    key_hash: Mapped[str] = mapped_column(CHAR(64), nullable=False, unique=True)
    name: Mapped[str] = mapped_column(VARCHAR(255), nullable=False)
    is_active: Mapped[int] = mapped_column(TINYINT(1), nullable=False, default=1)
    last_used_at: Mapped[datetime | None] = mapped_column(DateTime)
    expires_at: Mapped[datetime | None] = mapped_column(DateTime)
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())

    merchant: Mapped["Merchant"] = relationship(back_populates="api_keys")


class RefreshToken(Base):
    __tablename__ = "refresh_tokens"

    id: Mapped[str] = mapped_column(CHAR(36), primary_key=True, default=_uuid)
    user_id: Mapped[str] = mapped_column(
        CHAR(36), ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    token_hash: Mapped[str] = mapped_column(CHAR(64), nullable=False, unique=True)
    expires_at: Mapped[datetime] = mapped_column(DateTime, nullable=False)
    revoked: Mapped[int] = mapped_column(TINYINT(1), nullable=False, default=0)
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())

    user: Mapped["User"] = relationship(back_populates="refresh_tokens")


class Transaction(Base):
    __tablename__ = "transactions"

    id: Mapped[str] = mapped_column(CHAR(36), primary_key=True, default=_uuid)
    merchant_id: Mapped[str] = mapped_column(
        CHAR(36), ForeignKey("merchants.id"), nullable=False
    )
    idempotency_key: Mapped[str] = mapped_column(VARCHAR(128), nullable=False)
    user_ref: Mapped[str] = mapped_column(VARCHAR(255), nullable=False)
    amount: Mapped[float] = mapped_column(DECIMAL(18, 4), nullable=False)
    currency: Mapped[str] = mapped_column(CHAR(3), nullable=False, default="USD")
    country: Mapped[str] = mapped_column(CHAR(2), nullable=False)
    payment_method: Mapped[str] = mapped_column(
        Enum("card", "bank_transfer", "wallet", "crypto"), nullable=False
    )
    card_bin: Mapped[str | None] = mapped_column(CHAR(6))
    card_last4: Mapped[str | None] = mapped_column(CHAR(4))
    card_country: Mapped[str | None] = mapped_column(CHAR(2))
    ip_address: Mapped[str | None] = mapped_column(VARCHAR(45))
    device_id: Mapped[str | None] = mapped_column(VARCHAR(255))
    metadata: Mapped[dict | None] = mapped_column(JSON)
    status: Mapped[str] = mapped_column(
        Enum("pending", "approved", "review", "blocked"), nullable=False, default="pending"
    )
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(
        DateTime, server_default=func.now(), onupdate=func.now()
    )

    __table_args__ = (
        UniqueConstraint("merchant_id", "idempotency_key", name="uq_idempotency"),
    )

    merchant: Mapped["Merchant"] = relationship(back_populates="transactions")
    fraud_decision: Mapped["FraudDecision | None"] = relationship(
        back_populates="transaction", uselist=False
    )
    review_case: Mapped["ReviewCase | None"] = relationship(
        back_populates="transaction", uselist=False
    )


class FraudDecision(Base):
    __tablename__ = "fraud_decisions"

    id: Mapped[str] = mapped_column(CHAR(36), primary_key=True, default=_uuid)
    transaction_id: Mapped[str] = mapped_column(
        CHAR(36), ForeignKey("transactions.id"), nullable=False, unique=True
    )
    fraud_score: Mapped[float] = mapped_column(DECIMAL(6, 4), nullable=False)
    decision: Mapped[str] = mapped_column(
        Enum("approve", "review", "block"), nullable=False
    )
    model_version: Mapped[str | None] = mapped_column(VARCHAR(64))
    rules_triggered: Mapped[list | None] = mapped_column(JSON)
    reasons: Mapped[list | None] = mapped_column(JSON)
    used_fallback: Mapped[int] = mapped_column(TINYINT(1), nullable=False, default=0)
    latency_ms: Mapped[float | None] = mapped_column(DECIMAL(8, 2))
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())

    transaction: Mapped["Transaction"] = relationship(back_populates="fraud_decision")


class ReviewCase(Base):
    __tablename__ = "review_cases"

    id: Mapped[str] = mapped_column(CHAR(36), primary_key=True, default=_uuid)
    transaction_id: Mapped[str] = mapped_column(
        CHAR(36), ForeignKey("transactions.id"), nullable=False, unique=True
    )
    assigned_to: Mapped[str | None] = mapped_column(
        CHAR(36), ForeignKey("users.id", ondelete="SET NULL")
    )
    status: Mapped[str] = mapped_column(
        Enum("open", "in_progress", "resolved"), nullable=False, default="open"
    )
    priority: Mapped[int] = mapped_column(SmallInteger, nullable=False, default=5)
    notes: Mapped[str | None] = mapped_column(TEXT)
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(
        DateTime, server_default=func.now(), onupdate=func.now()
    )

    transaction: Mapped["Transaction"] = relationship(back_populates="review_case")
    training_label: Mapped["TrainingLabel | None"] = relationship(
        back_populates="review_case", uselist=False
    )


class TrainingLabel(Base):
    __tablename__ = "training_labels"

    id: Mapped[str] = mapped_column(CHAR(36), primary_key=True, default=_uuid)
    transaction_id: Mapped[str] = mapped_column(
        CHAR(36), ForeignKey("transactions.id"), nullable=False, unique=True
    )
    review_case_id: Mapped[str | None] = mapped_column(CHAR(36), ForeignKey("review_cases.id"))
    label: Mapped[str] = mapped_column(Enum("fraud", "legit"), nullable=False)
    labeled_by: Mapped[str] = mapped_column(
        CHAR(36), ForeignKey("users.id"), nullable=False
    )
    notes: Mapped[str | None] = mapped_column(TEXT)
    source: Mapped[str] = mapped_column(
        Enum("analyst", "simulator", "auto"), nullable=False, default="analyst"
    )
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())

    review_case: Mapped["ReviewCase | None"] = relationship(back_populates="training_label")


class FraudRule(Base):
    __tablename__ = "fraud_rules"

    id: Mapped[str] = mapped_column(CHAR(36), primary_key=True, default=_uuid)
    name: Mapped[str] = mapped_column(VARCHAR(255), nullable=False, unique=True)
    description: Mapped[str | None] = mapped_column(TEXT)
    rule_type: Mapped[str] = mapped_column(
        Enum("velocity", "amount", "geo", "device", "custom"), nullable=False
    )
    conditions: Mapped[dict] = mapped_column(JSON, nullable=False)
    action: Mapped[str] = mapped_column(Enum("block", "review", "flag"), nullable=False)
    priority: Mapped[int] = mapped_column(Integer, nullable=False, default=100)
    is_active: Mapped[int] = mapped_column(TINYINT(1), nullable=False, default=1)
    created_by: Mapped[str | None] = mapped_column(
        CHAR(36), ForeignKey("users.id", ondelete="SET NULL")
    )
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(
        DateTime, server_default=func.now(), onupdate=func.now()
    )


class ScoreThreshold(Base):
    __tablename__ = "score_thresholds"

    id: Mapped[str] = mapped_column(CHAR(36), primary_key=True, default=_uuid)
    merchant_id: Mapped[str | None] = mapped_column(
        CHAR(36), ForeignKey("merchants.id", ondelete="CASCADE"), unique=True
    )
    review_above: Mapped[float] = mapped_column(DECIMAL(6, 4), nullable=False, default=0.5)
    block_above: Mapped[float] = mapped_column(DECIMAL(6, 4), nullable=False, default=0.8)
    updated_by: Mapped[str | None] = mapped_column(
        CHAR(36), ForeignKey("users.id", ondelete="SET NULL")
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime, server_default=func.now(), onupdate=func.now()
    )


class ModelVersion(Base):
    __tablename__ = "model_versions"

    id: Mapped[str] = mapped_column(CHAR(36), primary_key=True, default=_uuid)
    version: Mapped[str] = mapped_column(VARCHAR(64), nullable=False, unique=True)
    mlflow_run_id: Mapped[str | None] = mapped_column(VARCHAR(64))
    artifact_path: Mapped[str | None] = mapped_column(VARCHAR(512))
    stage: Mapped[str] = mapped_column(
        Enum("staging", "production", "archived", "shadow"), nullable=False, default="staging"
    )
    traffic_pct: Mapped[int] = mapped_column(SmallInteger, nullable=False, default=0)
    pr_auc: Mapped[float | None] = mapped_column(DECIMAL(6, 4))
    recall_at_1fpr: Mapped[float | None] = mapped_column(DECIMAL(6, 4))
    threshold: Mapped[float | None] = mapped_column(DECIMAL(6, 4))
    metrics: Mapped[dict | None] = mapped_column(JSON)
    promoted_by: Mapped[str | None] = mapped_column(
        CHAR(36), ForeignKey("users.id", ondelete="SET NULL")
    )
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(
        DateTime, server_default=func.now(), onupdate=func.now()
    )


class DriftReport(Base):
    __tablename__ = "drift_reports"

    id: Mapped[str] = mapped_column(CHAR(36), primary_key=True, default=_uuid)
    model_version: Mapped[str] = mapped_column(VARCHAR(64), nullable=False)
    report_date: Mapped[datetime] = mapped_column(DateTime, nullable=False)
    dataset_drift: Mapped[int] = mapped_column(TINYINT(1), nullable=False, default=0)
    drift_score: Mapped[float | None] = mapped_column(DECIMAL(6, 4))
    feature_drift: Mapped[dict | None] = mapped_column(JSON)
    n_samples: Mapped[int | None] = mapped_column(Integer)
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())


class DeadLetterEvent(Base):
    __tablename__ = "dead_letter_events"

    id: Mapped[str] = mapped_column(CHAR(36), primary_key=True, default=_uuid)
    topic: Mapped[str] = mapped_column(VARCHAR(255), nullable=False)
    partition_key: Mapped[str | None] = mapped_column(VARCHAR(255))
    payload: Mapped[dict] = mapped_column(JSON, nullable=False)
    error_message: Mapped[str | None] = mapped_column(TEXT)
    retry_count: Mapped[int] = mapped_column(SmallInteger, nullable=False, default=0)
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())
