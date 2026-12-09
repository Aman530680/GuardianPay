from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.middleware.dependencies import require_roles
from app.models.models import DriftReport, ModelVersion
from app.schemas.common import DriftReportOut, MessageResponse, ModelVersionOut

router = APIRouter(prefix="/v1/ml", tags=["ml"])


@router.get("/models", response_model=list[ModelVersionOut])
def list_models(
    db: Session = Depends(get_db),
    _=Depends(require_roles("admin", "ml_engineer", "analyst")),
):
    return db.query(ModelVersion).order_by(ModelVersion.created_at.desc()).all()


@router.post("/models/{version}/promote", response_model=ModelVersionOut)
def promote_model(
    version: str,
    db: Session = Depends(get_db),
    current_user=Depends(require_roles("admin", "ml_engineer")),
):
    model = db.query(ModelVersion).filter(ModelVersion.version == version).first()
    if not model:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Model version not found")

    # Archive current production models
    db.query(ModelVersion).filter(
        ModelVersion.stage == "production"
    ).update({"stage": "archived", "traffic_pct": 0})

    model.stage = "production"
    model.traffic_pct = 100
    model.promoted_by = current_user.id
    db.commit()
    db.refresh(model)
    return model


@router.post("/models/{version}/rollback", response_model=ModelVersionOut)
def rollback_model(
    version: str,
    db: Session = Depends(get_db),
    current_user=Depends(require_roles("admin", "ml_engineer")),
):
    model = db.query(ModelVersion).filter(ModelVersion.version == version).first()
    if not model:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Model version not found")

    # Demote current production
    db.query(ModelVersion).filter(
        ModelVersion.stage == "production"
    ).update({"stage": "archived", "traffic_pct": 0})

    model.stage = "production"
    model.traffic_pct = 100
    model.promoted_by = current_user.id
    db.commit()
    db.refresh(model)
    return model


@router.get("/drift", response_model=list[DriftReportOut])
def list_drift_reports(
    db: Session = Depends(get_db),
    _=Depends(require_roles("admin", "ml_engineer", "analyst")),
):
    return db.query(DriftReport).order_by(DriftReport.report_date.desc()).limit(30).all()


@router.get("/performance", response_model=list[ModelVersionOut])
def get_model_performance(
    db: Session = Depends(get_db),
    _=Depends(require_roles("admin", "ml_engineer", "analyst")),
):
    return (
        db.query(ModelVersion)
        .filter(ModelVersion.stage.in_(["production", "staging"]))
        .order_by(ModelVersion.created_at.desc())
        .all()
    )
