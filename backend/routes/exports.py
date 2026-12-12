import io
import zipfile
from pathlib import Path
from typing import Optional
from fastapi import APIRouter, Depends, HTTPException, Response, status
from sqlalchemy.orm import Session

from backend.config import BASE_DIR
from backend.database.session import get_db
from backend.models.db_models import AuditLog, ComparisonReport, Document, ProcessingJob, User
from backend.schemas.api_schemas import ExportRequest
from backend.services.analytics_service import build_analytics_payload
from backend.services.export_service import build_export_rows, render_export_bytes
from backend.utils.security import get_current_user


router = APIRouter(prefix="/exports", tags=["Export Center"])


@router.post("/generate")
def generate_export(
    payload: ExportRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    q = db.query(Document).filter(Document.user_id == current_user.id)
    if payload.document_ids:
        q = q.filter(Document.id.in_(payload.document_ids))
    docs = q.order_by(Document.created_at.desc()).all()

    comparison = None
    if payload.export_type == "comparison":
        if payload.comparison_id:
            comparison = (
                db.query(ComparisonReport)
                .filter(ComparisonReport.id == payload.comparison_id, ComparisonReport.user_id == current_user.id)
                .first()
            )
        else:
            comparison = (
                db.query(ComparisonReport)
                .filter(ComparisonReport.user_id == current_user.id)
                .order_by(ComparisonReport.created_at.desc())
                .first()
            )
        if not comparison:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="No comparison report found to export.")

    analytics = build_analytics_payload(db, current_user.id) if payload.export_type == "analytics" else None
    jobs = (
        db.query(ProcessingJob)
        .filter(ProcessingJob.user_id == current_user.id)
        .order_by(ProcessingJob.created_at.desc())
        .all()
        if payload.export_type == "processing_history"
        else None
    )

    title, rows, meta = build_export_rows(payload.export_type, docs, comparison=comparison, analytics=analytics, jobs=jobs)
    content, media_type, filename = render_export_bytes(payload.export_type, payload.format, title, rows, meta)

    db.add(AuditLog(
        user_id=current_user.id,
        action="export_generated",
        details_json={"export_type": payload.export_type, "format": payload.format, "records": len(rows)},
    ))
    db.commit()

    return Response(
        content=content,
        media_type=media_type,
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


def build_project_zip_bytes(root_dir: Optional[Path] = None) -> bytes:
    base = (root_dir or BASE_DIR).resolve()
    dockerfile_path = base / "Dockerfile"
    if not dockerfile_path.is_file() or dockerfile_path.stat().st_size == 0:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Project ZIP export failed: root-level 'Dockerfile' is missing or empty.",
        )

    exclude_parts = {"node_modules", ".venv", "__pycache__", ".git", "storage", "dist", ".pytest_cache"}
    buf = io.BytesIO()
    written: set[str] = set()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
        for path in sorted(base.rglob("*")):
            if not path.is_file():
                continue
            rel = path.relative_to(base)
            if any(part in exclude_parts for part in rel.parts):
                continue
            if path.name == ".env" or (path.name.startswith(".env.") and path.name != ".env.example"):
                continue
            if path.name in {".jwt_secret"} or path.suffix in {".pyc", ".db", ".sqlite", ".sqlite3", ".zip", ".pem", ".key"}:
                continue
            arc = rel.as_posix()
            zf.write(path, arcname=arc)
            written.add(arc)

        if "Dockerfile" not in written:
            zf.write(dockerfile_path, arcname="Dockerfile")

    content = buf.getvalue()
    with zipfile.ZipFile(io.BytesIO(content), "r") as check_zf:
        names = set(check_zf.namelist())
        if "Dockerfile" not in names or check_zf.getinfo("Dockerfile").file_size <= 0:
            raise HTTPException(
                status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                detail="Project ZIP validation failed: archive is missing root entry 'Dockerfile'.",
            )
        if "infrastructure/Dockerfile.backend" not in names or "infrastructure/Dockerfile.frontend" not in names:
            raise HTTPException(
                status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                detail="Project ZIP validation failed: required infrastructure Dockerfiles are missing from archive.",
            )
        if ".env" in names:
            raise HTTPException(
                status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                detail="Project ZIP validation failed: secret .env file must not be included.",
            )
    return content


@router.get("/project-zip")
def download_project_zip(current_user: User = Depends(get_current_user)):
    content = build_project_zip_bytes()
    return Response(
        content=content,
        media_type="application/zip",
        headers={
            "Content-Disposition": 'attachment; filename="DocuMind-AI-Project-2.zip"',
            "Cache-Control": "no-store, no-cache, must-revalidate",
            "Pragma": "no-cache",
        },
    )
