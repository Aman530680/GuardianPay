"""
Rules engine: evaluates fraud rules against a transaction.
Rules are loaded from MySQL and cached in Redis with a 30-second TTL.
"""
from __future__ import annotations

import json
import operator
from typing import Any

import pymysql
import redis.asyncio as aioredis
import structlog

logger = structlog.get_logger(__name__)

RULES_CACHE_KEY = "rules:active"
RULES_CACHE_TTL = 30  # seconds

OPS = {
    "gt": operator.gt,
    "gte": operator.ge,
    "lt": operator.lt,
    "lte": operator.le,
    "eq": operator.eq,
    "neq": operator.ne,
    "in": lambda a, b: a in b,
    "not_in": lambda a, b: a not in b,
}


def _db_config() -> dict:
    import os
    return {
        "host": os.getenv("MYSQL_HOST", "localhost"),
        "port": int(os.getenv("MYSQL_PORT", 3306)),
        "user": os.getenv("MYSQL_USER", "fraud_user"),
        "password": os.getenv("MYSQL_PASSWORD", "fraud_pass"),
        "database": os.getenv("MYSQL_DATABASE", "fraud_detection"),
        "charset": "utf8mb4",
    }


def _load_rules_from_db() -> list[dict]:
    conn = pymysql.connect(**_db_config())
    cur = conn.cursor(pymysql.cursors.DictCursor)
    cur.execute(
        "SELECT id, name, conditions, action, priority FROM fraud_rules "
        "WHERE is_active=1 ORDER BY priority ASC"
    )
    rows = cur.fetchall()
    conn.close()
    rules = []
    for row in rows:
        cond = row["conditions"]
        if isinstance(cond, str):
            cond = json.loads(cond)
        rules.append({
            "id": row["id"],
            "name": row["name"],
            "conditions": cond,
            "action": row["action"],
            "priority": row["priority"],
        })
    return rules


async def get_rules(redis_client: aioredis.Redis) -> list[dict]:
    cached = await redis_client.get(RULES_CACHE_KEY)
    if cached:
        return json.loads(cached)
    rules = _load_rules_from_db()
    await redis_client.set(RULES_CACHE_KEY, json.dumps(rules), ex=RULES_CACHE_TTL)
    return rules


def _evaluate_condition(condition: dict, txn: dict[str, Any]) -> bool:
    """
    Condition DSL:
      {"field": "amount", "op": "gt", "value": 1000}
      {"and": [...conditions...]}
      {"or": [...conditions...]}
    """
    if "and" in condition:
        return all(_evaluate_condition(c, txn) for c in condition["and"])
    if "or" in condition:
        return any(_evaluate_condition(c, txn) for c in condition["or"])

    field = condition.get("field")
    op_name = condition.get("op")
    threshold = condition.get("value")

    if not field or not op_name:
        return False

    txn_value = txn.get(field)
    if txn_value is None:
        return False

    op_fn = OPS.get(op_name)
    if not op_fn:
        return False

    try:
        return op_fn(float(txn_value) if isinstance(txn_value, (int, float, str)) else txn_value, threshold)
    except (TypeError, ValueError):
        return False


async def evaluate_rules(
    redis_client: aioredis.Redis,
    txn: dict[str, Any],
) -> tuple[str | None, list[str]]:
    """
    Returns (worst_action, triggered_rule_names).
    worst_action: 'block' > 'review' > 'flag' > None
    """
    rules = await get_rules(redis_client)
    triggered = []
    worst_action = None
    action_rank = {"flag": 1, "review": 2, "block": 3}

    for rule in rules:
        if _evaluate_condition(rule["conditions"], txn):
            triggered.append(rule["name"])
            rank = action_rank.get(rule["action"], 0)
            if worst_action is None or rank > action_rank.get(worst_action, 0):
                worst_action = rule["action"]

    return worst_action, triggered
