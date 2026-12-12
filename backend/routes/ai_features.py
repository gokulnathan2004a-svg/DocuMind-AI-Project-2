import logging
from datetime import datetime, timezone
from typing import List, Optional
from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from backend.database.session import get_db
from backend.models.db_models import (
    AuditLog,
    ChatMessage,
    ChatSession,
    ComparisonReport,
    Document,
    User,
)
from backend.schemas.api_schemas import ChatRequest, ComparisonRequest, SummaryRequest
from backend.services.comparison_service import compute_deterministic_comparison
from backend.services.fallback_qa_service import build_deterministic_qa_answer
from backend.services.gemini_service import gemini_service
from backend.services.retrieval_service import retrieve_relevant_chunks
from backend.services.risk_service import compute_document_risks
from backend.utils.security import get_current_user


logger = logging.getLogger("documind.qa")
router = APIRouter(prefix="/ai", tags=["AI Intelligence"])


def _classify_gemini_fallback_reason(exc: HTTPException) -> str:
    return (exc.headers or {}).get("X-Gemini-Error-Type") or (
        "quota_exhausted"
        if "quota" in str(exc.detail).lower()
        else "rate_limit"
        if exc.status_code == 429
        else "unavailable"
    )


def _build_deterministic_comparison_fallback(diff_data: dict) -> dict:
    docs = diff_data.get("documents") or []
    matches = diff_data.get("matching_fields") or []
    diffs = diff_data.get("different_fields") or []
    missing_some = diff_data.get("missing_fields") or []
    rows = diff_data.get("comparison_table") or []

    key_changes: List[str] = []
    for row in rows:
        status_val = row.get("status")
        if status_val in ("different", "missing_in_some"):
            vals = row.get("values") or {}
            doc_vals = ", ".join(
                f"{next((d['filename'] for d in docs if d['document_id'] == doc_id), doc_id)}: {v}"
                for doc_id, v in vals.items()
            )
            key_changes.append(f"{row.get('field_label')}: {doc_vals}")
            if len(key_changes) >= 6:
                break

    if not key_changes:
        key_changes.append("No structural differences were identified across extracted fields.")

    implications: List[str] = []
    if any(x in diffs for x in ("Primary Amount", "Subtotal", "Tax / GST")):
        implications.append("Monetary values differ across the selected documents; verify totals and currency alignment.")
    if any(x in diffs for x in ("Invoice Date", "Due Date", "Earliest Date", "Latest Date")):
        implications.append("Key dates differ between documents; verify billing or contractual timelines.")
    if missing_some:
        implications.append(f"Some fields are present in only a subset of documents: {', '.join(missing_some[:5])}.")
    if not implications:
        implications.append("Structured fields align across the selected documents; review full page text for clause nuances.")

    recommendations: List[str] = []
    if diffs:
        recommendations.append(f"Manually verify differing fields: {', '.join(diffs[:6])}.")
    if missing_some:
        recommendations.append(f"Confirm whether absent fields are expected: {', '.join(missing_some[:6])}.")
    if not recommendations:
        recommendations.append("Perform a standard side-by-side human review before approval.")

    return {
        "executive_summary": (
            f"Document-based fallback summary (Gemini AI unavailable): Compared {len(docs)} processed documents "
            f"deterministically. Matching fields: {len(matches)}; differing fields: {len(diffs)}; "
            f"partially missing fields: {len(missing_some)}."
        ),
        "key_changes": key_changes,
        "potential_implications": implications,
        "review_recommendations": recommendations,
    }


def _build_deterministic_summary_fallback(doc: Document) -> dict:
    extracted = doc.extracted_data_json or {}
    fields = extracted.get("important_fields") or {}
    pages = doc.pages_json or [{"page": 1, "text": doc.raw_text or ""}]
    dates = extracted.get("dates") or []
    entities = (
        (extracted.get("entities", {}) or {}).get("organizations")
        or (extracted.get("entities", {}) or {}).get("people")
        or []
    )

    key_points = []
    for k, v in list(fields.items())[:8]:
        if v not in (None, "", []):
            key_points.append({"point": f"{k.replace('_', ' ').title()}: {v}", "page_ref": "Page 1"})

    if not key_points and pages:
        first_lines = [ln.strip() for ln in str(pages[0].get("text") or "").splitlines() if ln.strip()][:5]
        for ln in first_lines:
            key_points.append({"point": ln[:160], "page_ref": f"Page {pages[0].get('page', 1)}"})

    important_dates = [{"label": "Identified Date", "date": str(dt), "page_ref": "Page 1"} for dt in dates[:6]]

    page_snippets = []
    for p in pages[:3]:
        txt = " ".join(str(p.get("text") or "").split())
        if txt:
            page_snippets.append(f"[Page {p.get('page', 1)}] {txt[:320]}")

    short_summary = (
        f"Document-based fallback summary (Gemini AI unavailable): {doc.filename} classified as {doc.category} "
        f"({doc.page_count} page{'s' if doc.page_count != 1 else ''}, {len(fields)} extracted fields)."
    )
    if fields.get("primary_amount") or fields.get("grand_total"):
        amt = fields.get("grand_total") or fields.get("primary_amount")
        curr = fields.get("currency") or ""
        short_summary += f" Primary amount: {amt} {curr}.".strip()

    detailed_summary = "\n\n".join(page_snippets) if page_snippets else short_summary
    return {
        "short_summary": short_summary,
        "detailed_summary": f"Document-based fallback summary (Gemini AI unavailable):\n\n{detailed_summary}",
        "key_points": key_points,
        "important_dates": important_dates,
        "important_entities": [str(e) for e in entities[:8]],
        "action_items": [],
        "risks_and_obligations": [],
    }


@router.post("/summarize")
def summarize_document(
    payload: SummaryRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    doc = db.query(Document).filter(Document.id == payload.document_id, Document.user_id == current_user.id).first()
    if not doc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Document not found.")
    if doc.status != "completed":
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Document is still processing or failed.")

    if doc.summary_json and not payload.force_refresh:
        return {"document_id": doc.id, "filename": doc.filename, "summary": doc.summary_json, "source": "cached", "fallback_used": False}

    pages = doc.pages_json or [{"page": 1, "text": doc.raw_text or ""}]
    source = "gemini"
    fallback_used = False
    fallback_reason: Optional[str] = None
    try:
        summary = gemini_service.summarize_document(pages, doc.filename, doc.category, document_id=doc.id)
    except HTTPException as exc:
        if payload.allow_fallback and exc.status_code in (429, 502, 503, 504):
            fallback_reason = _classify_gemini_fallback_reason(exc)
            logger.warning("Summarize using deterministic fallback (doc=%s reason=%s)", doc.id, fallback_reason)
            summary = _build_deterministic_summary_fallback(doc)
            source = "fallback"
            fallback_used = True
        else:
            raise

    doc.summary_json = summary
    doc.updated_at = datetime.now(timezone.utc)
    db.add(AuditLog(user_id=current_user.id, document_id=doc.id, action="ai_summarized", details_json={"filename": doc.filename, "source": source}))
    db.commit()
    return {
        "document_id": doc.id,
        "filename": doc.filename,
        "summary": summary,
        "source": source,
        "fallback_used": fallback_used,
        "fallback_reason": fallback_reason,
    }


@router.post("/qa")
def chat_qa(
    payload: ChatRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    if payload.mode in ("single", "multi") and not payload.document_ids:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Select at least one document.")

    if payload.document_ids:
        docs = (
            db.query(Document)
            .filter(Document.user_id == current_user.id, Document.id.in_(payload.document_ids), Document.status == "completed")
            .all()
        )
    else:
        # Global chat searches across all user's completed documents
        docs = (
            db.query(Document)
            .filter(Document.user_id == current_user.id, Document.status == "completed")
            .all()
        )

    if payload.mode != "global" and not docs:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="No processed documents found for selection.")

    session: Optional[ChatSession] = None
    if payload.session_id:
        session = (
            db.query(ChatSession)
            .filter(ChatSession.id == payload.session_id, ChatSession.user_id == current_user.id)
            .first()
        )
    if not session:
        title = payload.message[:60] + ("..." if len(payload.message) > 60 else "")
        session = ChatSession(
            user_id=current_user.id,
            mode=payload.mode,
            title=title,
            document_ids_json=[d.id for d in docs] if payload.mode != "global" else [],
        )
        db.add(session)
        db.commit()
        db.refresh(session)

    prior_msgs = (
        db.query(ChatMessage)
        .filter(ChatMessage.session_id == session.id)
        .order_by(ChatMessage.created_at.asc())
        .all()
    )
    history = [{"role": m.role, "content": m.content} for m in prior_msgs]

    chunks = retrieve_relevant_chunks(payload.message, docs, top_k=8)
    qa_key = f"qa:{session.id}:{hash(payload.message.strip().lower())}"
    source = "gemini"
    fallback_used = False
    fallback_reason: Optional[str] = None
    try:
        result = gemini_service.answer_qa(payload.message, chunks, history, mode=payload.mode, dedup_key=qa_key)
    except HTTPException as exc:
        if exc.status_code in (429, 502, 503, 504):
            err_type = (exc.headers or {}).get("X-Gemini-Error-Type") or (
                "quota_exhausted"
                if "quota" in str(exc.detail).lower()
                else "rate_limit"
                if exc.status_code == 429
                else "unavailable"
            )
            logger.warning(
                "Document Q&A using deterministic fallback (status=%s reason=%s session=%s)",
                exc.status_code,
                err_type,
                session.id,
            )
            result = build_deterministic_qa_answer(
                question=payload.message,
                documents=docs,
                retrieved_chunks=chunks,
                mode=payload.mode,
            )
            source = "fallback"
            fallback_used = True
            fallback_reason = err_type
        else:
            raise

    user_msg = ChatMessage(session_id=session.id, role="user", content=payload.message, citations_json=[])
    ai_msg = ChatMessage(
        session_id=session.id,
        role="assistant",
        content=result.get("answer", ""),
        citations_json=result.get("citations", []),
    )
    db.add(user_msg)
    db.add(ai_msg)
    session.updated_at = datetime.now(timezone.utc)
    db.commit()

    return {
        "session_id": session.id,
        "mode": session.mode,
        "answer": ai_msg.content,
        "supported": result.get("supported", True),
        "citations": ai_msg.citations_json,
        "source": source,
        "fallback_used": fallback_used,
        "fallback_reason": fallback_reason,
    }


@router.get("/chat/sessions")
def list_chat_sessions(
    mode: Optional[str] = None,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    q = db.query(ChatSession).filter(ChatSession.user_id == current_user.id)
    if mode:
        q = q.filter(ChatSession.mode == mode)
    sessions = q.order_by(ChatSession.updated_at.desc()).limit(50).all()
    return [
        {
            "id": s.id,
            "mode": s.mode,
            "title": s.title,
            "document_ids": s.document_ids_json,
            "created_at": s.created_at.isoformat(),
            "updated_at": s.updated_at.isoformat(),
        }
        for s in sessions
    ]


@router.get("/chat/sessions/{session_id}")
def get_chat_session(
    session_id: str,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    session = db.query(ChatSession).filter(ChatSession.id == session_id, ChatSession.user_id == current_user.id).first()
    if not session:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Chat session not found.")
    msgs = (
        db.query(ChatMessage)
        .filter(ChatMessage.session_id == session.id)
        .order_by(ChatMessage.created_at.asc())
        .all()
    )
    return {
        "id": session.id,
        "mode": session.mode,
        "title": session.title,
        "document_ids": session.document_ids_json,
        "messages": [
            {
                "id": m.id,
                "role": m.role,
                "content": m.content,
                "citations": m.citations_json,
                "created_at": m.created_at.isoformat(),
            }
            for m in msgs
        ],
    }


@router.delete("/chat/sessions/{session_id}")
def delete_chat_session(
    session_id: str,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    session = db.query(ChatSession).filter(ChatSession.id == session_id, ChatSession.user_id == current_user.id).first()
    if not session:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Chat session not found.")
    db.delete(session)
    db.commit()
    return {"status": "deleted", "session_id": session_id}


@router.post("/compare")
def compare_documents(
    payload: ComparisonRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    docs = (
        db.query(Document)
        .filter(Document.user_id == current_user.id, Document.id.in_(payload.document_ids), Document.status == "completed")
        .all()
    )
    if len(docs) < 2:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Select at least 2 processed documents to compare.")

    diff_data = compute_deterministic_comparison(docs)
    comp_key = "compare:" + ",".join(sorted(d.id for d in docs))
    source = "gemini"
    fallback_used = False
    fallback_reason: Optional[str] = None
    try:
        ai_interp = gemini_service.interpret_comparison(diff_data["documents"], diff_data, dedup_key=comp_key)
    except HTTPException as exc:
        if exc.status_code in (429, 502, 503, 504):
            fallback_reason = _classify_gemini_fallback_reason(exc)
            logger.warning(
                "Document comparison using deterministic fallback (status=%s reason=%s)",
                exc.status_code,
                fallback_reason,
            )
            ai_interp = _build_deterministic_comparison_fallback(diff_data)
            source = "fallback"
            fallback_used = True
        else:
            raise

    report = ComparisonReport(
        user_id=current_user.id,
        document_ids_json=[d.id for d in docs],
        diff_data_json=diff_data,
        ai_interpretation_json=ai_interp,
    )
    db.add(report)
    db.add(AuditLog(user_id=current_user.id, action="documents_compared", details_json={"document_ids": [d.id for d in docs], "source": source}))
    db.commit()
    db.refresh(report)

    return {
        "comparison_id": report.id,
        "deterministic_diff": diff_data,
        "ai_interpretation": ai_interp,
        "source": source,
        "fallback_used": fallback_used,
        "fallback_reason": fallback_reason,
        "created_at": report.created_at.isoformat(),
    }


@router.get("/comparisons")
def list_comparisons(current_user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    reports = (
        db.query(ComparisonReport)
        .filter(ComparisonReport.user_id == current_user.id)
        .order_by(ComparisonReport.created_at.desc())
        .limit(20)
        .all()
    )
    return [
        {
            "id": r.id,
            "document_ids": r.document_ids_json,
            "deterministic_diff": r.diff_data_json,
            "ai_interpretation": r.ai_interpretation_json,
            "created_at": r.created_at.isoformat(),
        }
        for r in reports
    ]


@router.post("/risk/{document_id}")
def run_deep_risk_analysis(
    document_id: str,
    include_ai: bool = True,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    doc = db.query(Document).filter(Document.id == document_id, Document.user_id == current_user.id).first()
    if not doc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Document not found.")
    if doc.status != "completed":
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Document must be processed before risk analysis.")

    ai_findings: List[dict] = []
    source = "rule_engine"
    fallback_used = False
    fallback_reason: Optional[str] = None
    if include_ai:
        pages = doc.pages_json or [{"page": 1, "text": doc.raw_text or ""}]
        try:
            ai_findings = gemini_service.analyze_risks(pages, doc.extracted_data_json or {}, doc.category, document_id=doc.id)
            source = "gemini"
        except HTTPException as exc:
            if exc.status_code in (429, 502, 503, 504):
                fallback_reason = _classify_gemini_fallback_reason(exc)
                logger.warning(
                    "Risk analysis using deterministic fallback (doc=%s status=%s reason=%s)",
                    doc.id,
                    exc.status_code,
                    fallback_reason,
                )
                ai_findings = []
                source = "fallback"
                fallback_used = True
            else:
                raise

    risk_result = compute_document_risks(doc, db, ai_findings=ai_findings)
    doc.risk_analysis_json = risk_result
    doc.updated_at = datetime.now(timezone.utc)
    db.add(AuditLog(user_id=current_user.id, document_id=doc.id, action="risk_analysis_run", details_json={"finding_count": risk_result["finding_count"], "source": source}))
    db.commit()
    return {
        "document_id": doc.id,
        "filename": doc.filename,
        "risk_analysis": risk_result,
        "source": source,
        "fallback_used": fallback_used,
        "fallback_reason": fallback_reason,
    }
