"""
Loads XGBoost models from disk. Supports canary routing:
- production model gets (100 - canary_pct)% of traffic
- staging/shadow model gets canary_pct% of traffic
"""
from __future__ import annotations

import json
import os
import random
from pathlib import Path
from typing import Any

import joblib
import pymysql
import structlog

logger = structlog.get_logger(__name__)

_models: dict[str, Any] = {}
_model_meta: dict[str, dict] = {}


def _db_config() -> dict:
    return {
        "host": os.getenv("MYSQL_HOST", "localhost"),
        "port": int(os.getenv("MYSQL_PORT", 3306)),
        "user": os.getenv("MYSQL_USER", "fraud_user"),
        "password": os.getenv("MYSQL_PASSWORD", "fraud_pass"),
        "database": os.getenv("MYSQL_DATABASE", "fraud_detection"),
        "charset": "utf8mb4",
    }


def load_models() -> None:
    """Load all production + staging models from MySQL model_versions."""
    conn = pymysql.connect(**_db_config())
    cur = conn.cursor(pymysql.cursors.DictCursor)
    cur.execute(
        "SELECT * FROM model_versions WHERE stage IN ('production','staging','shadow') ORDER BY created_at DESC"
    )
    rows = cur.fetchall()
    conn.close()

    for row in rows:
        version = row["version"]
        artifact_path = row.get("artifact_path")
        if not artifact_path or not Path(artifact_path).exists():
            logger.warning("model_file_not_found", version=version, path=artifact_path)
            continue
        try:
            model = joblib.load(artifact_path)
            _models[version] = model
            _model_meta[version] = {
                "version": version,
                "stage": row["stage"],
                "traffic_pct": int(row["traffic_pct"] or 0),
                "threshold": float(row["threshold"] or 0.5),
                "mlflow_run_id": row.get("mlflow_run_id"),
            }
            logger.info("model_loaded", version=version, stage=row["stage"])
        except Exception as e:
            logger.error("model_load_failed", version=version, error=str(e))


def get_model_for_request() -> tuple[Any, dict] | tuple[None, None]:
    """
    Canary routing: pick model based on traffic_pct weights.
    Returns (model, meta) or (None, None) if no models loaded.
    """
    if not _models:
        return None, None

    production = [(v, m) for v, m in _model_meta.items() if m["stage"] == "production"]
    canary = [(v, m) for v, m in _model_meta.items() if m["stage"] in ("staging", "shadow")]

    if not production:
        if canary:
            v, m = canary[0]
            return _models[v], m
        return None, None

    prod_version, prod_meta = production[0]

    if canary:
        canary_version, canary_meta = canary[0]
        canary_pct = canary_meta["traffic_pct"]
        if random.randint(1, 100) <= canary_pct:
            return _models[canary_version], canary_meta

    return _models[prod_version], prod_meta


def get_production_model() -> tuple[Any, dict] | tuple[None, None]:
    """Always returns the production model (for fallback)."""
    for version, meta in _model_meta.items():
        if meta["stage"] == "production":
            return _models.get(version), meta
    if _models:
        v = next(iter(_models))
        return _models[v], _model_meta[v]
    return None, None
