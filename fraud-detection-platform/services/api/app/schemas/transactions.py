from datetime import datetime
from decimal import Decimal
from typing import Any

from pydantic import BaseModel, Field, field_validator


class TransactionCreate(BaseModel):
    user_ref: str = Field(..., min_length=1, max_length=255)
    amount: Decimal = Field(..., gt=0, decimal_places=4)
    currency: str = Field(default="USD", min_length=3, max_length=3)
    country: str = Field(..., min_length=2, max_length=2)
    payment_method: str = Field(..., pattern="^(card|bank_transfer|wallet|crypto)$")
    card_bin: str | None = Field(default=None, min_length=6, max_length=6)
    card_last4: str | None = Field(default=None, min_length=4, max_length=4)
    card_country: str | None = Field(default=None, min_length=2, max_length=2)
    ip_address: str | None = None
    device_id: str | None = None
    metadata: dict[str, Any] | None = None

    @field_validator("currency")
    @classmethod
    def currency_upper(cls, v: str) -> str:
        return v.upper()

    @field_validator("country", "card_country")
    @classmethod
    def country_upper(cls, v: str | None) -> str | None:
        return v.upper() if v else v


class FraudDecisionOut(BaseModel):
    fraud_score: float
    decision: str
    model_version: str | None
    rules_triggered: list[str] | None
    reasons: list[dict] | None
    used_fallback: bool
    latency_ms: float | None

    model_config = {"from_attributes": True}


class TransactionOut(BaseModel):
    id: str
    merchant_id: str
    idempotency_key: str
    user_ref: str
    amount: Decimal
    currency: str
    country: str
    payment_method: str
    card_bin: str | None
    card_last4: str | None
    card_country: str | None
    ip_address: str | None
    device_id: str | None
    metadata: dict | None
    status: str
    created_at: datetime
    fraud_decision: FraudDecisionOut | None = None

    model_config = {"from_attributes": True}


class TransactionListResponse(BaseModel):
    items: list[TransactionOut]
    total: int
    page: int
    page_size: int
