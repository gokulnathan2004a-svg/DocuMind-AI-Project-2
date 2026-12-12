import hashlib
import math
from typing import List, Optional
from fastapi import APIRouter, Depends, Header, HTTPException, Request, status
from sqlalchemy.orm import Session

from backend.config import settings
from backend.database.session import get_db
from backend.models.db_models import AuditLog, Document, UploadSession, User
from backend.schemas.api_schemas import UploadSessionCreate, UploadSessionOut
from backend.utils.security import PathSafeName, get_current_user, validate_upload_metadata
from backend.utils.storage import storage_manager
from backend.workers.task_queue import task_runner


router = APIRouter(prefix="/uploads", tags=["Resumable Uploads"])


def _serialize_session(s: UploadSession, duplicate_id: Optional[str] = None) -> UploadSessionOut:
    return UploadSessionOut(
        id=s.id,
        batch_id=s.batch_id,
        filename=s.filename,
        mime_type=s.mime_type,
        file_size=s.file_size,
        file_sha256=s.file_sha256,
        chunk_size=s.chunk_size,
        total_chunks=s.total_chunks,
        received_chunks=sorted(list(set(s.received_chunks_json or []))),
        status=s.status,
        document_id=s.document_id,
        duplicate_of_document_id=duplicate_id,
        error_message=s.error_message,
        created_at=s.created_at,
        updated_at=s.updated_at,
    )


@router.post("/sessions", response_model=UploadSessionOut)
def create_or_resume_upload_session(
    payload: UploadSessionCreate,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    validate_upload_metadata(payload.filename, payload.mime_type, payload.file_size)
    safe_name = PathSafeName(payload.filename).sanitized

    # Check exact duplicate among already completed documents for this user
    existing_doc = (
        db.query(Document)
        .filter(Document.user_id == current_user.id, Document.file_sha256 == payload.file_sha256)
        .first()
    )

    # Resume existing incomplete session with matching SHA-256 + filename + size
    incomplete = (
        db.query(UploadSession)
        .filter(
            UploadSession.user_id == current_user.id,
            UploadSession.file_sha256 == payload.file_sha256,
            UploadSession.file_size == payload.file_size,
            UploadSession.status.in_(["initiated", "uploading"]),
        )
        .order_by(UploadSession.created_at.desc())
        .first()
    )
    if incomplete:
        return _serialize_session(incomplete, existing_doc.id if existing_doc else None)

    total_chunks = max(1, math.ceil(payload.file_size / payload.chunk_size))
    session = UploadSession(
        user_id=current_user.id,
        batch_id=payload.batch_id,
        filename=safe_name,
        mime_type=payload.mime_type,
        file_size=payload.file_size,
        file_sha256=payload.file_sha256,
        chunk_size=payload.chunk_size,
        total_chunks=total_chunks,
        received_chunks_json=[],
        status="initiated",
    )
    db.add(session)
    db.commit()
    db.refresh(session)
    return _serialize_session(session, existing_doc.id if existing_doc else None)


@router.get("/sessions", response_model=List[UploadSessionOut])
def list_upload_sessions(current_user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    sessions = (
        db.query(UploadSession)
        .filter(UploadSession.user_id == current_user.id)
        .order_by(UploadSession.created_at.desc())
        .limit(100)
        .all()
    )
    return [_serialize_session(s) for s in sessions]


@router.get("/sessions/{session_id}", response_model=UploadSessionOut)
def get_upload_session(
    session_id: str,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    session = (
        db.query(UploadSession)
        .filter(UploadSession.id == session_id, UploadSession.user_id == current_user.id)
        .first()
    )
    if not session:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Upload session not found.")
    return _serialize_session(session)


@router.put("/sessions/{session_id}/chunks/{chunk_index}", response_model=UploadSessionOut)
async def upload_chunk(
    session_id: str,
    chunk_index: int,
    request: Request,
    x_chunk_sha256: Optional[str] = Header(default=None),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    session = (
        db.query(UploadSession)
        .filter(UploadSession.id == session_id, UploadSession.user_id == current_user.id)
        .first()
    )
    if not session:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Upload session not found.")
    if session.status == "completed":
        return _serialize_session(session)
    if session.status == "cancelled":
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Upload session was cancelled.")
    if chunk_index < 0 or chunk_index >= session.total_chunks:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Chunk index out of bounds.")

    body = await request.body()
    if not body:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Empty chunk payload.")
    if len(body) > session.chunk_size + 1024:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Chunk exceeds configured chunk size.")

    if x_chunk_sha256:
        actual_sha = hashlib.sha256(body).hexdigest()
        if actual_sha.lower() != x_chunk_sha256.strip().lower():
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"Chunk {chunk_index} checksum mismatch. Retry chunk upload.",
            )

    storage_manager.write_chunk(session.id, chunk_index, body)

    received = set(session.received_chunks_json or [])
    received.add(chunk_index)
    session.received_chunks_json = sorted(received)
    session.status = "uploading"
    db.commit()
    db.refresh(session)
    return _serialize_session(session)


@router.post("/sessions/{session_id}/complete")
async def complete_upload_session(
    session_id: str,
    allow_duplicate: bool = False,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    session = (
        db.query(UploadSession)
        .filter(UploadSession.id == session_id, UploadSession.user_id == current_user.id)
        .first()
    )
    if not session:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Upload session not found.")

    # Idempotent completion if already finished
    if session.status == "completed" and session.document_id:
        existing = db.query(Document).filter(Document.id == session.document_id, Document.user_id == current_user.id).first()
        if existing:
            return {"status": "completed", "document_id": existing.id, "session": _serialize_session(session)}

    received = set(session.received_chunks_json or [])
    missing = [i for i in range(session.total_chunks) if i not in received]
    if missing:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Cannot complete upload; missing {len(missing)} chunk(s): {missing[:10]}",
        )

    if not allow_duplicate:
        dup = (
            db.query(Document)
            .filter(Document.user_id == current_user.id, Document.file_sha256 == session.file_sha256)
            .first()
        )
        if dup:
            storage_manager.cleanup_session_chunks(session.id)
            session.status = "completed"
            session.document_id = dup.id
            db.commit()
            return {
                "status": "duplicate_reused",
                "document_id": dup.id,
                "session": _serialize_session(session, dup.id),
            }

    ext = "." + session.filename.rsplit(".", 1)[-1].lower() if "." in session.filename else ".bin"
    doc = Document(
        user_id=current_user.id,
        batch_id=session.batch_id,
        filename=session.filename,
        stored_path="",
        mime_type=session.mime_type,
        extension=ext,
        file_size=session.file_size,
        file_sha256=session.file_sha256,
        status="queued",
    )
    db.add(doc)
    db.flush()

    dest_path, actual_sha = storage_manager.assemble_chunks(
        session_id=session.id,
        total_chunks=session.total_chunks,
        user_id=current_user.id,
        document_id=doc.id,
        ext=ext,
    )

    if actual_sha.lower() != session.file_sha256.lower():
        dest_path.unlink(missing_ok=True)
        db.rollback()
        session.status = "failed"
        session.error_message = "Assembled file SHA-256 verification failed."
        db.commit()
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="File integrity verification failed.")

    doc.stored_path = str(dest_path)
    session.status = "completed"
    session.document_id = doc.id

    db.add(AuditLog(
        user_id=current_user.id,
        document_id=doc.id,
        action="upload_completed",
        details_json={"filename": doc.filename, "file_size": doc.file_size, "sha256": doc.file_sha256},
    ))
    db.commit()
    db.refresh(doc)

    job = await task_runner.enqueue(doc.id, current_user.id)
    return {
        "status": "queued",
        "document_id": doc.id,
        "job_id": job.id,
        "session": _serialize_session(session),
    }


@router.post("/sessions/{session_id}/cancel", response_model=UploadSessionOut)
def cancel_upload_session(
    session_id: str,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    session = (
        db.query(UploadSession)
        .filter(UploadSession.id == session_id, UploadSession.user_id == current_user.id)
        .first()
    )
    if not session:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Upload session not found.")
    if session.status != "completed":
        storage_manager.cleanup_session_chunks(session.id)
        session.status = "cancelled"
        db.commit()
        db.refresh(session)
    return _serialize_session(session)


@router.get("/config")
def get_upload_config(current_user: User = Depends(get_current_user)):
    return {
        "max_file_size_mb": settings.MAX_FILE_SIZE_MB,
        "max_batch_files": settings.MAX_BATCH_FILES,
        "default_chunk_size_bytes": settings.DEFAULT_CHUNK_SIZE_BYTES,
        "worker_concurrency": settings.WORKER_CONCURRENCY,
    }
