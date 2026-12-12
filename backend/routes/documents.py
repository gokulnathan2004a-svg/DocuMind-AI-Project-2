from datetime import datetime, timezone
from typing import List, Optional
from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from backend.database.session import get_db
from backend.models.db_models import AuditLog, Document, Notification, ProcessingJob, User
from backend.schemas.api_schemas import DocumentOut, ExtractedUpdateRequest, ReviewDecisionRequest
from backend.services.extractor_service import compute_field_completeness, compute_missing_fields, parse_amount_string
from backend.services.risk_service import compute_document_risks
from backend.utils.security import get_current_user
from backend.utils.storage import storage_manager
from backend.workers.task_queue import task_runner


router = APIRouter(prefix="/documents", tags=["Documents & Review"])


def _serialize_doc(d: Document) -> DocumentOut:
    return DocumentOut(
        id=d.id,
        batch_id=d.batch_id,
        filename=d.filename,
        mime_type=d.mime_type,
        extension=d.extension,
        file_size=d.file_size,
        file_sha256=d.file_sha256,
        category=d.category,
        status=d.status,
        ocr_used=d.ocr_used,
        page_count=d.page_count,
        processing_time_ms=d.processing_time_ms,
        raw_text=d.raw_text or "",
        pages=d.pages_json or [],
        extracted_data=d.extracted_data_json or {},
        confidence_score=d.confidence_score or 0.0,
        missing_fields=d.missing_fields_json or [],
        summary=d.summary_json or {},
        risk_analysis=d.risk_analysis_json or {},
        review_status=d.review_status,
        reviewed_by=d.reviewed_by,
        reviewed_at=d.reviewed_at,
        review_comment=d.review_comment,
        error_message=d.error_message,
        retry_count=d.retry_count,
        created_at=d.created_at,
        updated_at=d.updated_at,
    )


def _get_user_doc(doc_id: str, user_id: str, db: Session) -> Document:
    doc = db.query(Document).filter(Document.id == doc_id, Document.user_id == user_id).first()
    if not doc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Document not found.")
    return doc


@router.get("", response_model=List[DocumentOut])
def list_documents(
    category: Optional[str] = None,
    status_filter: Optional[str] = None,
    review_status: Optional[str] = None,
    search: Optional[str] = None,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    q = db.query(Document).filter(Document.user_id == current_user.id)
    if category and category != "All":
        q = q.filter(Document.category == category)
    if status_filter and status_filter != "All":
        q = q.filter(Document.status == status_filter)
    if review_status and review_status != "All":
        q = q.filter(Document.review_status == review_status)
    docs = q.order_by(Document.created_at.desc()).all()
    if search:
        s = search.lower().strip()
        docs = [d for d in docs if s in d.filename.lower() or s in (d.raw_text or "").lower()]
    return [_serialize_doc(d) for d in docs]


@router.get("/history/jobs")
def list_processing_history(current_user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    jobs = (
        db.query(ProcessingJob)
        .filter(ProcessingJob.user_id == current_user.id)
        .order_by(ProcessingJob.created_at.desc())
        .limit(100)
        .all()
    )
    docs_map = {
        d.id: d.filename
        for d in db.query(Document).filter(Document.user_id == current_user.id).all()
    }
    return [
        {
            "id": j.id,
            "document_id": j.document_id,
            "filename": docs_map.get(j.document_id, "Deleted document"),
            "job_type": j.job_type,
            "status": j.status,
            "attempts": j.attempts,
            "max_attempts": j.max_attempts,
            "last_error": j.last_error,
            "created_at": j.created_at.isoformat(),
            "updated_at": j.updated_at.isoformat(),
        }
        for j in jobs
    ]


@router.get("/{doc_id}", response_model=DocumentOut)
def get_document(doc_id: str, current_user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    return _serialize_doc(_get_user_doc(doc_id, current_user.id, db))


@router.delete("/{doc_id}")
def delete_document(doc_id: str, current_user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    doc = _get_user_doc(doc_id, current_user.id, db)
    try:
        p = storage_manager.resolve_document_path(doc.stored_path)
        p.unlink(missing_ok=True)
    except Exception:
        pass
    db.add(AuditLog(user_id=current_user.id, document_id=doc.id, action="document_deleted", details_json={"filename": doc.filename}))
    db.delete(doc)
    db.commit()
    return {"status": "deleted", "document_id": doc_id}


@router.post("/{doc_id}/retry")
async def retry_document_processing(
    doc_id: str,
    force: bool = False,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    doc = _get_user_doc(doc_id, current_user.id, db)
    if doc.status == "completed" and not force:
        return {"status": "already_completed", "document_id": doc.id}

    active_job = (
        db.query(ProcessingJob)
        .filter(
            ProcessingJob.document_id == doc.id,
            ProcessingJob.status.in_(["pending", "running"]),
        )
        .order_by(ProcessingJob.created_at.desc())
        .first()
    )
    if active_job:
        return {"status": doc.status, "document_id": doc.id, "job_id": active_job.id}

    if force:
        doc.raw_text = ""
    doc.status = "queued"
    doc.error_message = None
    db.commit()
    job = await task_runner.enqueue(doc.id, current_user.id, job_type="retry_pipeline")
    return {"status": "queued", "document_id": doc.id, "job_id": job.id}


@router.patch("/{doc_id}/extracted", response_model=DocumentOut)
def update_extracted_fields(
    doc_id: str,
    payload: ExtractedUpdateRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    doc = _get_user_doc(doc_id, current_user.id, db)
    previous_snapshot = dict(doc.extracted_data_json or {})
    if payload.category:
        doc.category = payload.category

    updated_data = dict(payload.extracted_data or {})
    # Preserve tables, page_references, page_evidence, and field_confidence if omitted in edit payload
    for preserved_key in ("tables", "page_references", "page_evidence", "field_confidence"):
        if preserved_key not in updated_data and preserved_key in previous_snapshot:
            updated_data[preserved_key] = previous_snapshot[preserved_key]

    imp = dict(updated_data.get("important_fields") or {})
    curr_hint = str(imp.get("currency") or "")
    for amt_key, num_key in (
        ("primary_amount", "primary_amount_numeric"),
        ("grand_total", "grand_total_numeric"),
        ("subtotal", "subtotal_numeric"),
        ("tax_gst", "tax_gst_numeric"),
    ):
        val = imp.get(amt_key)
        if val:
            parsed = parse_amount_string(str(val), fallback_currency=curr_hint)
            if parsed:
                imp[num_key] = round(parsed[0], 2)
        else:
            imp.pop(num_key, None)

    if imp.get("primary_amount") and not imp.get("grand_total"):
        imp["grand_total"] = imp["primary_amount"]
        if "primary_amount_numeric" in imp:
            imp["grand_total_numeric"] = imp["primary_amount_numeric"]
    elif imp.get("grand_total") and not imp.get("primary_amount"):
        imp["primary_amount"] = imp["grand_total"]
        if "grand_total_numeric" in imp:
            imp["primary_amount_numeric"] = imp["grand_total_numeric"]

    updated_data["important_fields"] = imp
    completeness = compute_field_completeness(doc.category, updated_data)
    updated_data["optional_missing_fields"] = completeness["optional_missing"]
    updated_data["field_requirements"] = completeness
    doc.extracted_data_json = updated_data
    doc.missing_fields_json = completeness["required_missing"]
    doc.risk_analysis_json = compute_document_risks(doc, db)
    doc.updated_at = datetime.now(timezone.utc)

    db.add(AuditLog(
        user_id=current_user.id,
        document_id=doc.id,
        action="extracted_fields_edited",
        details_json={
            "comment": payload.comment or "Edited via OCR & Extraction",
            "previous": previous_snapshot,
            "updated": updated_data,
        },
    ))
    db.commit()
    db.refresh(doc)
    return _serialize_doc(doc)


@router.post("/{doc_id}/review", response_model=DocumentOut)
def submit_review_decision(
    doc_id: str,
    payload: ReviewDecisionRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    doc = _get_user_doc(doc_id, current_user.id, db)
    previous_status = doc.review_status
    previous_data = dict(doc.extracted_data_json or {})

    if payload.updated_extracted_data is not None:
        doc.extracted_data_json = payload.updated_extracted_data

    doc.review_status = payload.decision
    doc.reviewed_by = current_user.email
    doc.reviewed_at = datetime.now(timezone.utc)
    doc.review_comment = payload.comment

    db.add(AuditLog(
        user_id=current_user.id,
        document_id=doc.id,
        action=f"review_{payload.decision}",
        details_json={
            "previous_review_status": previous_status,
            "new_review_status": payload.decision,
            "comment": payload.comment,
            "fields_modified": payload.updated_extracted_data is not None,
            "previous_extracted_snapshot": previous_data if payload.updated_extracted_data is not None else None,
        },
    ))
    db.add(Notification(
        user_id=current_user.id,
        document_id=doc.id,
        title=f"Review {payload.decision}",
        message=f"'{doc.filename}' marked as {payload.decision.replace('_', ' ')} by {current_user.full_name}.",
        level="success" if payload.decision == "approved" else "warning",
    ))
    db.commit()
    db.refresh(doc)
    return _serialize_doc(doc)


@router.get("/{doc_id}/audit")
def get_document_audit(doc_id: str, current_user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    _get_user_doc(doc_id, current_user.id, db)
    logs = (
        db.query(AuditLog)
        .filter(AuditLog.user_id == current_user.id, AuditLog.document_id == doc_id)
        .order_by(AuditLog.created_at.desc())
        .all()
    )
    return [
        {
            "id": log.id,
            "action": log.action,
            "details": log.details_json,
            "created_at": log.created_at.isoformat(),
        }
        for log in logs
    ]
