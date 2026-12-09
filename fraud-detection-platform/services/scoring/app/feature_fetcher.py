"""
Fetches online features from Redis for a given user_ref.
Keys written by the stream processor; read here at scoring time.
"""
from __future__ import annotations

import time
from typing import Any

import redis.asyncio as aioredis

FEATURE_TTL = 86400  # 24 hours


def _keys(user_ref: str) -> dict[str, str]:
    return {
        "txn_count_1h": f"feat:{user_ref}:txn_count_1h",
        "txn_count_24h": f"feat:{user_ref}:txn_count_24h",
        "avg_amount_30d": f"feat:{user_ref}:avg_amount_30d",
        "distinct_countries_24h": f"feat:{user_ref}:distinct_countries_24h",
        "card_last_country": f"feat:{user_ref}:card_last_country",
        "last_txn_ts": f"feat:{user_ref}:last_txn_ts",
    }


async def fetch_online_features(redis_client: aioredis.Redis, user_ref: str) -> dict[str, Any]:
    keys = _keys(user_ref)
    values = await redis_client.mget(*keys.values())
    key_list = list(keys.keys())

    raw = {key_list[i]: values[i] for i in range(len(key_list))}

    now = time.time()
    last_ts = float(raw.get("last_txn_ts") or 0)
    time_since_last = now - last_ts if last_ts > 0 else 86400.0

    return {
        "txn_count_1h": int(raw.get("txn_count_1h") or 0),
        "txn_count_24h": int(raw.get("txn_count_24h") or 0),
        "avg_amount_30d": float(raw.get("avg_amount_30d") or 0.0),
        "distinct_countries_24h": int(raw.get("distinct_countries_24h") or 1),
        "card_last_country": raw.get("card_last_country"),
        "time_since_last_txn_seconds": time_since_last,
    }


async def update_online_features(
    redis_client: aioredis.Redis,
    user_ref: str,
    amount: float,
    country: str,
    card_country: str | None,
) -> None:
    """Called by stream processor after each transaction."""
    keys = _keys(user_ref)
    pipe = redis_client.pipeline()

    pipe.incr(keys["txn_count_1h"])
    pipe.expire(keys["txn_count_1h"], 3600)

    pipe.incr(keys["txn_count_24h"])
    pipe.expire(keys["txn_count_24h"], 86400)

    # Rolling average amount (exponential moving average)
    current_avg_key = keys["avg_amount_30d"]
    pipe.set(current_avg_key, amount, ex=86400 * 30, get=True)

    # Distinct countries (use a Redis set)
    countries_key = f"feat:{user_ref}:countries_24h_set"
    pipe.sadd(countries_key, country)
    pipe.expire(countries_key, 86400)

    if card_country:
        pipe.set(keys["card_last_country"], card_country, ex=86400)

    pipe.set(keys["last_txn_ts"], time.time(), ex=86400)

    results = await pipe.execute()

    # Update distinct countries count
    distinct = await redis_client.scard(f"feat:{user_ref}:countries_24h_set")
    await redis_client.set(keys["distinct_countries_24h"], distinct, ex=86400)

    # Update rolling average
    prev_avg = results[4]  # GET result from SET ... GET
    if prev_avg:
        alpha = 0.1  # EMA smoothing factor
        new_avg = alpha * amount + (1 - alpha) * float(prev_avg)
        await redis_client.set(current_avg_key, new_avg, ex=86400 * 30)
