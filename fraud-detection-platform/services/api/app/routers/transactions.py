import json
import uuid

from fastapi import APIRouter, Depends, Header, HTTPException, Query, Request, status
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, joinedload

from app.core.logging import get_logger
from app.core.metrics import kafka_publish_total, transactions_submitted_total
from app.core.database import get_db
from app.middleware.dependencies import get_current_user, rate_limit_api_key
from app.models.models import Transaction
from app.schemas.transactions import (
    TransactionCreate,
    TransactionListResponse,
    TransactionOut,
)

router = APIRouter(prefix="/v1/transactions", tags=["transactions"])
logger = get_logger(__name__)


@router.post("", response_model=TransactionOut, status_code=status.HTTP_201_CREATED)
async def create_transaction(
    request: Request,
    payload: TransactionCreate,
    idempotency_key: str = Header(..., alias="Idempotency-Key", min_length=1, max_length=128),
    merchant_info: tuple = Depends(rate_limit_api_key),
    db: Session = Depends(get_db),
):
    merchant_id, _ = merchant_info

    # Idempotency check
    existing = (
        db.query(Transaction)
        .filter(
            Transaction.merchant_id == merchant_id,
            Transaction.idempotency_key == idempotency_key,
        )
        .options(joinedload(Transaction.fraud_decision))
        .first()
    )
    if existing:
        logger.info("idempotent_hit", transaction_id=existing.id)
        return existing

    txn = Transaction(
        id=str(uuid.uuid4()),
        merchant_id=merchant_id,
        idempotency_key=idempotency_key,
        user_ref=payload.user_ref,
        amount=payload.amount,
        currency=payload.currency,
        country=payload.country,
        payment_method=payload.payment_method,
        card_bin=payload.card_bin,
        card_last4=payload.card_last4,
        card_country=payload.card_country,
        ip_address=payload.ip_address,
        device_id=payload.device_id,
        metadata=payload.metadata,
        status="pending",
    )

    try:
        db.add(txn)
        db.commit()
        db.refresh(txn)
    except IntegrityError:
        db.rollback()
        # Race condition: another request committed first
        existing = (
            db.query(Transaction)
            .filter(
                Transaction.merchant_id == merchant_id,
                Transaction.idempotency_key == idempotency_key,
            )
            .options(joinedload(Transaction.fraud_decision))
            .first()
        )
        if existing:
            return existing
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Duplicate transaction")

    # Publish to Kafka (fire-and-forget)
    producer = getattr(request.app.state, "kafka_producer", None)
    if producer:
        event = {
            "transaction_id": txn.id,
            "merchant_id": txn.merchant_id,
            "user_ref": txn.user_ref,
            "amount": str(txn.amount),
            "currency": txn.currency,
            "country": txn.country,
            "payment_method": txn.payment_method,
            "card_bin": txn.card_bin,
            "card_country": txn.card_country,
            "ip_address": txn.ip_address,
            "device_id": txn.device_id,
            "created_at": txn.created_at.isoformat(),
        }
        try:
            await producer.send_and_wait(
                "transactions.raw",
                key=txn.user_ref.encode(),
                value=json.dumps(event).encode(),
            )
            kafka_publish_total.labels(topic="transactions.raw", status="success").inc()
        except Exception as e:
            logger.warning("kafka_publish_failed", error=str(e), transaction_id=txn.id)
            kafka_publish_total.labels(topic="transactions.raw", status="error").inc()

    transactions_submitted_total.labels(merchant_id=merchant_id, status="pending").inc()
    logger.info("transaction_created", transaction_id=txn.id, merchant_id=merchant_id)
    return txn


@router.get("/{transaction_id}", response_model=TransactionOut)
def get_transaction(
    transaction_id: str,
    db: Session = Depends(get_db),
    current_user=Depends(get_current_user),
):
    txn = (
        db.query(Transaction)
        .options(joinedload(Transaction.fraud_decision))
        .filter(Transaction.id == transaction_id)
        .first()
    )
    if not txn:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Transaction not found")

    if current_user.role == "merchant" and txn.merchant_id != current_user.merchant_id:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Access denied")

    return txn


@router.get("", response_model=TransactionListResponse)
def list_transactions(
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    status_filter: str | None = Query(default=None, alias="status"),
    merchant_id_filter: str | None = Query(default=None, alias="merchant_id"),
    db: Session = Depends(get_db),
    current_user=Depends(get_current_user),
):
    query = db.query(Transaction).options(joinedload(Transaction.fraud_decision))

    if current_user.role == "merchant":
        query = query.filter(Transaction.merchant_id == current_user.merchant_id)
    elif merchant_id_filter:
        query = query.filter(Transaction.merchant_id == merchant_id_filter)

    if status_filter:
        query = query.filter(Transaction.status == status_filter)

    total = query.count()
    items = (
        query.order_by(Transaction.created_at.desc())
        .offset((page - 1) * page_size)
        .limit(page_size)
        .all()
    )
    return TransactionListResponse(items=items, total=total, page=page, page_size=page_size)
