"""
Scoring Service — receives scoring requests from the API or Kafka consumer,
runs ML model + rules engine, returns fraud decision.
"""
from __future__ import annotations

import sys
import time
from contextlib import asynccontextmanager
from datetime import datetime
from pathlib import Path
from typing import Any

import numpy as np
import redis.asyncio as aioredis
import structlog
from fastapi import FastAPI
from fastapi.responses import JSONResponse
from prometheus_client import (
    Counter, Histogram, generate_latest, CONTENT_TYPE_LATEST, CollectorRegistry
)
from pydantic import BaseModel
from starlette.responses import Response

# Allow importing shared ML code
sys.path.insert(0, "/app")
sys.path.insert(0, str(Path(__file__).resolve().parents[3]))

from app.circuit_breaker import get_circuit_breaker
from app.core.config import get_settings
from app.feature_fetcher import fetch_online_features
from app.model_loader import get_model_for_request, load_models
from app.rules_engine import evaluate_rules

try:
    from ml.src.features.feature_engineering import FEATURE_NAMES, build_feature_vector_from_dict
    from ml.src.explain.shap_explain import get_top5_reasons
    ML_AVAILABLE = True
except ImportError:
    ML_AVAILABLE = False

logger = structlog.get_logger(__name__)
settings = get_settings()

REGISTRY = CollectorRegistry(auto_describe=True)
scoring_latency = Histogram(
    "scoring_latency_seconds", "End-to-end scoring latency",
    buckets=[0.005, 0.01, 0.025, 0.05, 0.075, 0.1, 0.25],
    registry=REGISTRY,
)
scoring_decisions = Counter(
    "scoring_decisions_total", "Scoring decisions", ["decision"],
    registry=REGISTRY,
)
fallback_counter = Counter(
    "scoring_fallback_total", "Times fallback was used",
    registry=REGISTRY,
)

_redis: aioredis.Redis | None = None


@asynccontextmanager
async def lifespan(app: FastAPI):
    global _redis
    _redis = aioredis.from_url(settings.redis_url, decode_responses=True, max_connections=20)
    load_models()
    logger.info("scoring_service_started")
    yield
    if _redis:
        await _redis.aclose()


app = FastAPI(title="Fraud Scoring Service", lifespan=lifespan)


class ScoreRequest(BaseModel):
    transaction_id: str
    merchant_id: str
    user_ref: str
    amount: float
    currency: str = "USD"
    country: str
    payment_method: str
    card_bin: str | None = None
    card_country: str | None = None
    ip_address: str | None = None
    device_id: str | None = None
    created_at: str | None = None


class ScoreResponse(BaseModel):
    transaction_id: str
    fraud_score: float
    decision: str  # approve | review | block
    model_version: str | None
    rules_triggered: list[str]
    reasons: list[dict]
    used_fallback: bool
    latency_ms: float


def _make_decision(score: float, rules_action: str | None, settings_obj) -> str:
    """Combine model score with rules action."""
    if rules_action == "block":
        return "block"

    # Load thresholds (simplified: use defaults; production reads from MySQL/Redis)
    review_above = 0.5
    block_above = 0.8

    if score >= block_above:
        return "block"
    if score >= review_above or rules_action == "review":
        return "review"
    return "approve"


@app.post("/score", response_model=ScoreResponse)
async def score_transaction(req: ScoreRequest) -> ScoreResponse:
    start = time.perf_counter()
    used_fallback = False
    model_version = None
    reasons = []
    rules_triggered = []
    fraud_score = 0.0

    # Fetch online features from Redis
    online_features: dict[str, Any] = {}
    if _redis:
        try:
            online_features = await fetch_online_features(_redis, req.user_ref)
        except Exception as e:
            logger.warning("feature_fetch_failed", error=str(e))

    # Build feature dict for rules engine
    now = datetime.utcnow()
    txn_dict = {
        "amount": req.amount,
        "currency": req.currency,
        "country": req.country,
        "payment_method": req.payment_method,
        "card_country": req.card_country,
        "hour_of_day": now.hour,
        "day_of_week": now.weekday(),
        **online_features,
    }

    # Evaluate rules (always runs)
    rules_action = None
    if _redis:
        try:
            rules_action, rules_triggered = await evaluate_rules(_redis, txn_dict)
        except Exception as e:
            logger.warning("rules_eval_failed", error=str(e))

    # ML scoring with circuit breaker
    cb = get_circuit_breaker(settings.cb_failure_threshold, settings.cb_recovery_timeout)

    if not cb.is_open() and ML_AVAILABLE:
        try:
            model, meta = get_model_for_request()
            if model is not None:
                feature_vector = build_feature_vector_from_dict(txn_dict)
                X = np.array([feature_vector], dtype=np.float32)
                fraud_score = float(model.predict_proba(X)[0][1])
                model_version = meta["version"]
                cb.record_success()

                # SHAP top-5 reasons
                try:
                    reasons = get_top5_reasons(model, feature_vector)
                except Exception:
                    pass
            else:
                used_fallback = True
                fallback_counter.inc()
        except Exception as e:
            logger.error("model_scoring_failed", error=str(e))
            cb.record_failure()
            used_fallback = True
            fallback_counter.inc()
    else:
        used_fallback = True
        fallback_counter.inc()
        # Fallback: heuristic score from rules
        if rules_action == "block":
            fraud_score = 0.9
        elif rules_action == "review":
            fraud_score = 0.6
        else:
            fraud_score = 0.1

    decision = _make_decision(fraud_score, rules_action, settings)
    latency_ms = (time.perf_counter() - start) * 1000

    scoring_latency.observe(latency_ms / 1000)
    scoring_decisions.labels(decision=decision).inc()

    logger.info(
        "scored",
        transaction_id=req.transaction_id,
        score=round(fraud_score, 4),
        decision=decision,
        latency_ms=round(latency_ms, 2),
        fallback=used_fallback,
    )

    return ScoreResponse(
        transaction_id=req.transaction_id,
        fraud_score=round(fraud_score, 4),
        decision=decision,
        model_version=model_version,
        rules_triggered=rules_triggered,
        reasons=reasons,
        used_fallback=used_fallback,
        latency_ms=round(latency_ms, 2),
    )


@app.get("/health")
def health():
    return {"status": "ok", "service": "scoring"}


@app.get("/ready")
def ready():
    from app.model_loader import _models
    return {"status": "ready", "models_loaded": len(_models)}


@app.get("/metrics")
def metrics():
    return Response(generate_latest(REGISTRY), media_type=CONTENT_TYPE_LATEST)
