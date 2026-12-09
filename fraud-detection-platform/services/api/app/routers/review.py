from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.orm import Session, joinedload

from app.core.database import get_db
from app.middleware.dependencies import require_roles
from app.models.models import ReviewCase, TrainingLabel, Transaction
from app.schemas.common import MessageResponse, ReviewCaseOut, ReviewDecision

router = APIRouter(prefix="/v1/review", tags=["review"])


@router.get("/queue", response_model=list[ReviewCaseOut])
def get_review_queue(
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    db: Session = Depends(get_db),
    current_user=Depends(require_roles("analyst", "admin")),
):
    cases = (
        db.query(ReviewCase)
        .filter(ReviewCase.status.in_(["open", "in_progress"]))
        .order_by(ReviewCase.priority.asc(), ReviewCase.created_at.asc())
        .offset((page - 1) * page_size)
        .limit(page_size)
        .all()
    )
    return cases


@router.get("/{case_id}", response_model=ReviewCaseOut)
def get_review_case(
    case_id: str,
    db: Session = Depends(get_db),
    current_user=Depends(require_roles("analyst", "admin")),
):
    case = db.query(ReviewCase).options(
        joinedload(ReviewCase.transaction).joinedload(Transaction.fraud_decision)
    ).filter(ReviewCase.id == case_id).first()

    if not case:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Review case not found")
    return case


@router.post("/{case_id}/decision", response_model=MessageResponse)
def submit_decision(
    case_id: str,
    payload: ReviewDecision,
    db: Session = Depends(get_db),
    current_user=Depends(require_roles("analyst", "admin")),
):
    case = db.query(ReviewCase).filter(ReviewCase.id == case_id).first()
    if not case:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Review case not found")
    if case.status == "resolved":
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Case already resolved")

    # Check for existing label (idempotent)
    existing_label = db.query(TrainingLabel).filter(
        TrainingLabel.transaction_id == case.transaction_id
    ).first()
    if not existing_label:
        label = TrainingLabel(
            transaction_id=case.transaction_id,
            review_case_id=case_id,
            label=payload.label,
            labeled_by=current_user.id,
            notes=payload.notes,
            source="analyst",
        )
        db.add(label)

    case.status = "resolved"
    case.notes = payload.notes
    case.assigned_to = current_user.id

    # Update transaction status based on label
    txn = db.get(Transaction, case.transaction_id)
    if txn:
        txn.status = "blocked" if payload.label == "fraud" else "approved"

    db.commit()
    return MessageResponse(message=f"Case resolved as {payload.label}")
