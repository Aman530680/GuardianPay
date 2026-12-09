from datetime import datetime

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import func
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.security import generate_api_key
from app.middleware.dependencies import get_current_user, require_roles
from app.models.models import ApiKey, Transaction
from app.schemas.common import (
    ApiKeyCreate,
    ApiKeyCreated,
    ApiKeyOut,
    MerchantStats,
    MessageResponse,
)

router = APIRouter(prefix="/v1/merchant", tags=["merchant"])


@router.get("/stats", response_model=MerchantStats)
def get_merchant_stats(
    db: Session = Depends(get_db),
    current_user=Depends(require_roles("merchant", "admin")),
):
    merchant_id = current_user.merchant_id
    if not merchant_id:
        raise HTTPException(status_code=400, detail="No merchant associated with this user")

    rows = (
        db.query(Transaction.status, func.count(Transaction.id), func.sum(Transaction.amount))
        .filter(Transaction.merchant_id == merchant_id)
        .group_by(Transaction.status)
        .all()
    )

    stats = {"approved": 0, "review": 0, "blocked": 0, "pending": 0}
    total_volume = 0.0
    total = 0
    for row_status, count, volume in rows:
        stats[row_status] = count
        total += count
        total_volume += float(volume or 0)

    fraud_count = stats["blocked"] + stats["review"]
    fraud_rate = fraud_count / total if total > 0 else 0.0

    return MerchantStats(
        total_transactions=total,
        approved=stats["approved"],
        review=stats["review"],
        blocked=stats["blocked"],
        total_volume=total_volume,
        fraud_rate=round(fraud_rate, 4),
    )


@router.post("/api-keys", response_model=ApiKeyCreated, status_code=status.HTTP_201_CREATED)
def create_api_key(
    payload: ApiKeyCreate,
    db: Session = Depends(get_db),
    current_user=Depends(require_roles("merchant", "admin")),
):
    merchant_id = current_user.merchant_id
    if not merchant_id:
        raise HTTPException(status_code=400, detail="No merchant associated with this user")

    full_key, prefix, key_hash = generate_api_key()
    api_key = ApiKey(
        merchant_id=merchant_id,
        key_prefix=prefix,
        key_hash=key_hash,
        name=payload.name,
        expires_at=payload.expires_at,
    )
    db.add(api_key)
    db.commit()
    db.refresh(api_key)

    return ApiKeyCreated(
        id=api_key.id,
        key_prefix=api_key.key_prefix,
        name=api_key.name,
        is_active=bool(api_key.is_active),
        last_used_at=api_key.last_used_at,
        expires_at=api_key.expires_at,
        created_at=api_key.created_at,
        full_key=full_key,
    )


@router.get("/api-keys", response_model=list[ApiKeyOut])
def list_api_keys(
    db: Session = Depends(get_db),
    current_user=Depends(require_roles("merchant", "admin")),
):
    merchant_id = current_user.merchant_id
    if not merchant_id:
        raise HTTPException(status_code=400, detail="No merchant associated with this user")

    keys = db.query(ApiKey).filter(ApiKey.merchant_id == merchant_id).all()
    return [
        ApiKeyOut(
            id=k.id,
            key_prefix=k.key_prefix,
            name=k.name,
            is_active=bool(k.is_active),
            last_used_at=k.last_used_at,
            expires_at=k.expires_at,
            created_at=k.created_at,
        )
        for k in keys
    ]


@router.delete("/api-keys/{key_id}", response_model=MessageResponse)
def delete_api_key(
    key_id: str,
    db: Session = Depends(get_db),
    current_user=Depends(require_roles("merchant", "admin")),
):
    merchant_id = current_user.merchant_id
    key = db.query(ApiKey).filter(
        ApiKey.id == key_id,
        ApiKey.merchant_id == merchant_id,
    ).first()
    if not key:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="API key not found")

    key.is_active = 0
    db.commit()
    return MessageResponse(message="API key revoked")
