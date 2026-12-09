from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.security import hash_password
from app.middleware.dependencies import require_roles
from app.models.models import FraudRule, Merchant, ScoreThreshold, User
from app.schemas.common import (
    MerchantCreate,
    MerchantOut,
    MerchantUpdate,
    MessageResponse,
    RuleCreate,
    RuleOut,
    RuleUpdate,
    ThresholdOut,
    ThresholdUpdate,
    UserCreate,
    UserOut,
    UserUpdate,
)

router = APIRouter(prefix="/v1/admin", tags=["admin"])


# ── Users ─────────────────────────────────────────────────────────────────────

@router.get("/users", response_model=list[UserOut])
def list_users(
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    db: Session = Depends(get_db),
    _=Depends(require_roles("admin")),
):
    return db.query(User).offset((page - 1) * page_size).limit(page_size).all()


@router.post("/users", response_model=UserOut, status_code=status.HTTP_201_CREATED)
def create_user(
    payload: UserCreate,
    db: Session = Depends(get_db),
    _=Depends(require_roles("admin")),
):
    if db.query(User).filter(User.email == payload.email).first():
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Email already registered")
    user = User(
        email=payload.email,
        password_hash=hash_password(payload.password),
        full_name=payload.full_name,
        role=payload.role,
        merchant_id=payload.merchant_id,
    )
    db.add(user)
    db.commit()
    db.refresh(user)
    return user


@router.put("/users/{user_id}", response_model=UserOut)
def update_user(
    user_id: str,
    payload: UserUpdate,
    db: Session = Depends(get_db),
    _=Depends(require_roles("admin")),
):
    user = db.get(User, user_id)
    if not user:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="User not found")
    for field, value in payload.model_dump(exclude_none=True).items():
        setattr(user, field, int(value) if field == "is_active" else value)
    db.commit()
    db.refresh(user)
    return user


@router.delete("/users/{user_id}", response_model=MessageResponse)
def delete_user(
    user_id: str,
    db: Session = Depends(get_db),
    _=Depends(require_roles("admin")),
):
    user = db.get(User, user_id)
    if not user:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="User not found")
    user.is_active = 0
    db.commit()
    return MessageResponse(message="User deactivated")


# ── Merchants ─────────────────────────────────────────────────────────────────

@router.get("/merchants", response_model=list[MerchantOut])
def list_merchants(
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    db: Session = Depends(get_db),
    _=Depends(require_roles("admin")),
):
    return db.query(Merchant).offset((page - 1) * page_size).limit(page_size).all()


@router.post("/merchants", response_model=MerchantOut, status_code=status.HTTP_201_CREATED)
def create_merchant(
    payload: MerchantCreate,
    db: Session = Depends(get_db),
    _=Depends(require_roles("admin")),
):
    if db.query(Merchant).filter(Merchant.email == payload.email).first():
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Merchant email already exists")
    merchant = Merchant(**payload.model_dump())
    db.add(merchant)
    db.commit()
    db.refresh(merchant)
    return merchant


@router.put("/merchants/{merchant_id}", response_model=MerchantOut)
def update_merchant(
    merchant_id: str,
    payload: MerchantUpdate,
    db: Session = Depends(get_db),
    _=Depends(require_roles("admin")),
):
    merchant = db.get(Merchant, merchant_id)
    if not merchant:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Merchant not found")
    for field, value in payload.model_dump(exclude_none=True).items():
        setattr(merchant, field, value)
    db.commit()
    db.refresh(merchant)
    return merchant


@router.delete("/merchants/{merchant_id}", response_model=MessageResponse)
def delete_merchant(
    merchant_id: str,
    db: Session = Depends(get_db),
    _=Depends(require_roles("admin")),
):
    merchant = db.get(Merchant, merchant_id)
    if not merchant:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Merchant not found")
    merchant.status = "suspended"
    db.commit()
    return MessageResponse(message="Merchant suspended")


# ── Rules ─────────────────────────────────────────────────────────────────────

@router.get("/rules", response_model=list[RuleOut])
def list_rules(
    db: Session = Depends(get_db),
    _=Depends(require_roles("admin", "analyst")),
):
    return db.query(FraudRule).order_by(FraudRule.priority.asc()).all()


@router.post("/rules", response_model=RuleOut, status_code=status.HTTP_201_CREATED)
def create_rule(
    payload: RuleCreate,
    db: Session = Depends(get_db),
    current_user=Depends(require_roles("admin")),
):
    rule = FraudRule(**payload.model_dump(), created_by=current_user.id)
    db.add(rule)
    db.commit()
    db.refresh(rule)
    return rule


@router.put("/rules/{rule_id}", response_model=RuleOut)
def update_rule(
    rule_id: str,
    payload: RuleUpdate,
    db: Session = Depends(get_db),
    _=Depends(require_roles("admin")),
):
    rule = db.get(FraudRule, rule_id)
    if not rule:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Rule not found")
    for field, value in payload.model_dump(exclude_none=True).items():
        setattr(rule, field, int(value) if field == "is_active" else value)
    db.commit()
    db.refresh(rule)
    return rule


@router.delete("/rules/{rule_id}", response_model=MessageResponse)
def delete_rule(
    rule_id: str,
    db: Session = Depends(get_db),
    _=Depends(require_roles("admin")),
):
    rule = db.get(FraudRule, rule_id)
    if not rule:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Rule not found")
    db.delete(rule)
    db.commit()
    return MessageResponse(message="Rule deleted")


# ── Thresholds ────────────────────────────────────────────────────────────────

@router.get("/thresholds", response_model=list[ThresholdOut])
def list_thresholds(
    db: Session = Depends(get_db),
    _=Depends(require_roles("admin")),
):
    return db.query(ScoreThreshold).all()


@router.put("/thresholds/{threshold_id}", response_model=ThresholdOut)
def update_threshold(
    threshold_id: str,
    payload: ThresholdUpdate,
    db: Session = Depends(get_db),
    current_user=Depends(require_roles("admin")),
):
    if payload.block_above <= payload.review_above:
        raise HTTPException(status_code=400, detail="block_above must be greater than review_above")
    threshold = db.get(ScoreThreshold, threshold_id)
    if not threshold:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Threshold not found")
    threshold.review_above = payload.review_above
    threshold.block_above = payload.block_above
    threshold.updated_by = current_user.id
    db.commit()
    db.refresh(threshold)
    return threshold
