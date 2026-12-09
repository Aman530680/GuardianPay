from datetime import datetime
from decimal import Decimal
from typing import Any

from pydantic import BaseModel, EmailStr, Field


# ── Merchant ──────────────────────────────────────────────────────────────────

class MerchantCreate(BaseModel):
    name: str = Field(..., min_length=1, max_length=255)
    email: EmailStr
    webhook_url: str | None = None
    settings: dict[str, Any] | None = None


class MerchantUpdate(BaseModel):
    name: str | None = None
    webhook_url: str | None = None
    status: str | None = None
    settings: dict[str, Any] | None = None


class MerchantOut(BaseModel):
    id: str
    name: str
    email: str
    status: str
    webhook_url: str | None
    created_at: datetime

    model_config = {"from_attributes": True}


class MerchantStats(BaseModel):
    total_transactions: int
    approved: int
    review: int
    blocked: int
    total_volume: Decimal
    fraud_rate: float


# ── API Keys ──────────────────────────────────────────────────────────────────

class ApiKeyCreate(BaseModel):
    name: str = Field(..., min_length=1, max_length=255)
    expires_at: datetime | None = None


class ApiKeyOut(BaseModel):
    id: str
    key_prefix: str
    name: str
    is_active: bool
    last_used_at: datetime | None
    expires_at: datetime | None
    created_at: datetime

    model_config = {"from_attributes": True}


class ApiKeyCreated(ApiKeyOut):
    full_key: str  # only returned once at creation


# ── User ──────────────────────────────────────────────────────────────────────

class UserCreate(BaseModel):
    email: EmailStr
    password: str = Field(..., min_length=8)
    full_name: str = Field(..., min_length=1, max_length=255)
    role: str = Field(..., pattern="^(merchant|analyst|admin|ml_engineer)$")
    merchant_id: str | None = None


class UserUpdate(BaseModel):
    full_name: str | None = None
    is_active: bool | None = None
    role: str | None = None


class UserOut(BaseModel):
    id: str
    email: str
    full_name: str
    role: str
    merchant_id: str | None
    is_active: bool
    last_login_at: datetime | None
    created_at: datetime

    model_config = {"from_attributes": True}


# ── Review ────────────────────────────────────────────────────────────────────

class ReviewCaseOut(BaseModel):
    id: str
    transaction_id: str
    assigned_to: str | None
    status: str
    priority: int
    notes: str | None
    created_at: datetime
    updated_at: datetime

    model_config = {"from_attributes": True}


class ReviewDecision(BaseModel):
    label: str = Field(..., pattern="^(fraud|legit)$")
    notes: str | None = None


# ── Rules ─────────────────────────────────────────────────────────────────────

class RuleCreate(BaseModel):
    name: str = Field(..., min_length=1, max_length=255)
    description: str | None = None
    rule_type: str = Field(..., pattern="^(velocity|amount|geo|device|custom)$")
    conditions: dict[str, Any]
    action: str = Field(..., pattern="^(block|review|flag)$")
    priority: int = Field(default=100, ge=1, le=1000)
    is_active: bool = True


class RuleUpdate(BaseModel):
    description: str | None = None
    conditions: dict[str, Any] | None = None
    action: str | None = None
    priority: int | None = None
    is_active: bool | None = None


class RuleOut(BaseModel):
    id: str
    name: str
    description: str | None
    rule_type: str
    conditions: dict
    action: str
    priority: int
    is_active: bool
    created_at: datetime

    model_config = {"from_attributes": True}


# ── Thresholds ────────────────────────────────────────────────────────────────

class ThresholdUpdate(BaseModel):
    review_above: float = Field(..., ge=0.0, le=1.0)
    block_above: float = Field(..., ge=0.0, le=1.0)


class ThresholdOut(BaseModel):
    id: str
    merchant_id: str | None
    review_above: float
    block_above: float
    updated_at: datetime

    model_config = {"from_attributes": True}


# ── ML ────────────────────────────────────────────────────────────────────────

class ModelVersionOut(BaseModel):
    id: str
    version: str
    stage: str
    traffic_pct: int
    pr_auc: float | None
    recall_at_1fpr: float | None
    threshold: float | None
    metrics: dict | None
    created_at: datetime

    model_config = {"from_attributes": True}


class DriftReportOut(BaseModel):
    id: str
    model_version: str
    report_date: datetime
    dataset_drift: bool
    drift_score: float | None
    feature_drift: dict | None
    n_samples: int | None
    created_at: datetime

    model_config = {"from_attributes": True}


# ── Common ────────────────────────────────────────────────────────────────────

class PaginatedResponse(BaseModel):
    items: list[Any]
    total: int
    page: int
    page_size: int


class MessageResponse(BaseModel):
    message: str
