"""
Shared feature engineering module.
Imported by both training pipeline and scoring service to guarantee
zero training-serving skew.
"""
from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Any

FEATURE_NAMES = [
    "amount",
    "amount_log",
    "hour_of_day",
    "day_of_week",
    "is_weekend",
    "txn_count_1h",
    "txn_count_24h",
    "avg_amount_30d",
    "amount_vs_avg_ratio",
    "distinct_countries_24h",
    "time_since_last_txn_seconds",
    "is_card",
    "is_crypto",
    "is_high_amount",
    "card_country_mismatch",
]


@dataclass
class RawTransaction:
    amount: float
    currency: str
    country: str
    payment_method: str
    card_country: str | None
    hour_of_day: int
    day_of_week: int
    # Online features from Redis (may be None if first transaction)
    txn_count_1h: int = 0
    txn_count_24h: int = 0
    avg_amount_30d: float = 0.0
    distinct_countries_24h: int = 1
    time_since_last_txn_seconds: float = 86400.0  # default 24h


def build_feature_vector(txn: RawTransaction) -> list[float]:
    """
    Deterministic feature vector. Order must match FEATURE_NAMES.
    Called identically during training (from DataFrame rows) and serving (from Redis features).
    """
    amount_log = math.log1p(txn.amount)
    avg = txn.avg_amount_30d if txn.avg_amount_30d > 0 else txn.amount
    amount_vs_avg = txn.amount / avg

    is_card = 1.0 if txn.payment_method == "card" else 0.0
    is_crypto = 1.0 if txn.payment_method == "crypto" else 0.0
    is_high_amount = 1.0 if txn.amount > 1000 else 0.0
    card_country_mismatch = (
        1.0
        if txn.card_country and txn.card_country != txn.country
        else 0.0
    )

    return [
        txn.amount,
        amount_log,
        float(txn.hour_of_day),
        float(txn.day_of_week),
        1.0 if txn.day_of_week >= 5 else 0.0,
        float(txn.txn_count_1h),
        float(txn.txn_count_24h),
        txn.avg_amount_30d,
        amount_vs_avg,
        float(txn.distinct_countries_24h),
        txn.time_since_last_txn_seconds,
        is_card,
        is_crypto,
        is_high_amount,
        card_country_mismatch,
    ]


def build_feature_vector_from_dict(d: dict[str, Any]) -> list[float]:
    """Convenience wrapper for dict-based inputs (scoring service)."""
    txn = RawTransaction(
        amount=float(d.get("amount", 0)),
        currency=d.get("currency", "USD"),
        country=d.get("country", "US"),
        payment_method=d.get("payment_method", "card"),
        card_country=d.get("card_country"),
        hour_of_day=int(d.get("hour_of_day", 12)),
        day_of_week=int(d.get("day_of_week", 0)),
        txn_count_1h=int(d.get("txn_count_1h", 0)),
        txn_count_24h=int(d.get("txn_count_24h", 0)),
        avg_amount_30d=float(d.get("avg_amount_30d", 0)),
        distinct_countries_24h=int(d.get("distinct_countries_24h", 1)),
        time_since_last_txn_seconds=float(d.get("time_since_last_txn_seconds", 86400)),
    )
    return build_feature_vector(txn)
