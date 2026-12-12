from typing import Optional
import pandas as pd
from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile, status
from sqlalchemy.orm import Session

from backend.database.session import get_db
from backend.ml.pipeline import inspect_data_quality, parse_uploaded_dataset, train_classifier_from_dataframe
from backend.models.db_models import AuditLog, Document, MLModelRecord, User
from backend.schemas.api_schemas import MLTrainRequest
from backend.services.analytics_service import build_analytics_payload
from backend.utils.security import get_current_user


router = APIRouter(tags=["Analytics & Data Science"])


@router.get("/analytics/dashboard")
def get_dashboard_overview(current_user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    docs = db.query(Document).filter(Document.user_id == current_user.id).order_by(Document.created_at.desc()).all()
    total = len(docs)
    processed = sum(1 for d in docs if d.status == "completed")
    pending = sum(1 for d in docs if d.status in ("queued", "processing"))
    failed = sum(1 for d in docs if d.status == "failed")
    invoices = sum(1 for d in docs if d.category == "Invoice")
    agreements = sum(1 for d in docs if d.category in ("Agreement", "Contract"))
    pending_reviews = sum(1 for d in docs if d.status == "completed" and d.review_status == "pending")
    high_risk = sum(1 for d in docs if (d.risk_analysis_json or {}).get("overall_risk_level") == "high")

    processed_completed = 0
    pending_or_review = 0
    processing_count = 0
    failed_rejected = 0
    for d in docs:
        if d.status == "failed" or d.review_status == "rejected":
            failed_rejected += 1
        elif d.status == "processing":
            processing_count += 1
        elif d.status == "completed" and d.review_status == "approved":
            processed_completed += 1
        else:
            pending_or_review += 1

    success_rate = round((processed / total) * 100.0, 1) if total > 0 else 0.0
    avg_time_ms = round(sum(d.processing_time_ms or 0 for d in docs if d.status == "completed") / processed, 1) if processed > 0 else 0.0

    logs = (
        db.query(AuditLog)
        .filter(AuditLog.user_id == current_user.id)
        .order_by(AuditLog.created_at.desc())
        .limit(12)
        .all()
    )

    return {
        "metrics": {
            "total_uploaded": total,
            "total_processed": processed,
            "pending_documents": pending,
            "failed_documents": failed,
            "extraction_success_rate": success_rate,
            "total_invoices": invoices,
            "total_agreements": agreements,
            "pending_reviews": pending_reviews,
            "high_risk_documents": high_risk,
            "avg_processing_time_ms": avg_time_ms,
        },
        "pipeline_breakdown": {
            "processed_completed": processed_completed,
            "pending_or_review": pending_or_review,
            "processing": processing_count,
            "failed_rejected": failed_rejected,
            "total": total,
        },
        "recent_documents": [
            {
                "id": d.id,
                "filename": d.filename,
                "category": d.category,
                "status": d.status,
                "confidence_score": d.confidence_score,
                "review_status": d.review_status,
                "risk_level": (d.risk_analysis_json or {}).get("overall_risk_level", "low"),
                "created_at": d.created_at.isoformat(),
            }
            for d in docs[:8]
        ],
        "recent_activity": [
            {
                "id": log.id,
                "action": log.action,
                "document_id": log.document_id,
                "details": log.details_json,
                "created_at": log.created_at.isoformat(),
            }
            for log in logs
        ],
    }


@router.get("/analytics/science")
def get_analytics_science(
    category: Optional[str] = None,
    start_date: Optional[str] = None,
    end_date: Optional[str] = None,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    return build_analytics_payload(
        db=db,
        user_id=current_user.id,
        category=category,
        start_date=start_date,
        end_date=end_date,
    )


@router.get("/ml/quality")
def get_ml_data_quality(current_user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    return inspect_data_quality(db, current_user.id)


@router.get("/ml/models")
def list_ml_models(current_user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    models = (
        db.query(MLModelRecord)
        .filter(MLModelRecord.user_id == current_user.id)
        .order_by(MLModelRecord.trained_at.desc())
        .all()
    )
    if not models:
        return {
            "status": "untrained",
            "message": "No trained model yet. Train from processed workspace documents or upload a labelled CSV/JSON dataset.",
            "models": [],
        }
    return {
        "status": "trained",
        "models": [
            {
                "id": m.id,
                "model_name": m.model_name,
                "target_type": m.target_type,
                "status": m.status,
                "metrics": m.metrics_json,
                "confusion_matrix": m.confusion_matrix_json,
                "feature_count": m.feature_count,
                "sample_count": m.sample_count,
                "trained_at": m.trained_at.isoformat(),
            }
            for m in models
        ],
    }


@router.post("/ml/train")
def train_from_workspace(
    payload: MLTrainRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    docs = (
        db.query(Document)
        .filter(Document.user_id == current_user.id, Document.status == "completed")
        .all()
    )
    rows = []
    for d in docs:
        target = d.category if payload.target_type == "category" else (d.risk_analysis_json or {}).get("overall_risk_level", "low")
        rows.append({"text": d.raw_text or "", "label": target})

    if not rows:
        return {
            "status": "untrained",
            "reason": "No processed documents available. Upload documents or upload a labelled training dataset.",
            "sample_count": 0,
            "classes_found": [],
        }
    df = pd.DataFrame(rows)
    return train_classifier_from_dataframe(df, "text", "label", current_user.id, payload.target_type, payload.test_size, db)


@router.post("/ml/train-dataset")
async def train_from_uploaded_dataset(
    file: UploadFile = File(...),
    target_type: str = Form("category"),
    test_size: float = Form(0.25),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    fname = (file.filename or "").lower()
    if not (fname.endswith(".csv") or fname.endswith(".json")):
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Training dataset must be .csv or .json")
    raw = await file.read()
    try:
        df, text_col, label_col = parse_uploaded_dataset(raw, fname)
    except Exception as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=f"Failed to parse dataset: {exc}")
    return train_classifier_from_dataframe(df, text_col, label_col, current_user.id, target_type, test_size, db)
