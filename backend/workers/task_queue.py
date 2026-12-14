import asyncio
import logging
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Optional
from celery import Celery

from backend.config import settings
from backend.database.session import SessionLocal
from backend.models.db_models import AuditLog, Document, Notification, ProcessingJob
from backend.services.extractor_service import (
    compute_extraction_confidence,
    compute_field_completeness,
    compute_missing_fields,
    detect_category_from_content,
    deterministic_field_extraction,
    extract_text_and_tables,
    filter_verified_phones,
    format_currency_amount,
    parse_amount_string,
)
from backend.services.gemini_service import _sanitize_for_log, gemini_service
from backend.services.risk_service import compute_document_risks


logger = logging.getLogger("documind.workers")

celery_app: Optional[Celery] = None
if settings.REDIS_URL:
    celery_app = Celery("documind", broker=settings.REDIS_URL, backend=settings.REDIS_URL)
    celery_app.conf.update(
        task_acks_late=True,
        worker_prefetch_multiplier=1,
        task_serializer="json",
        result_serializer="json",
    )


def process_document_sync(document_id: str, job_id: Optional[str] = None) -> None:
    """
    Idempotent, durable document processing pipeline executed by either Celery or
    the local bounded Asyncio worker pool.
    """
    db = SessionLocal()
    start_ts = time.perf_counter()
    try:
        doc = db.query(Document).filter(Document.id == document_id).first()
        if not doc:
            return
        if doc.status == "completed" and doc.raw_text:
            # Avoid reprocessing an already completed document unnecessarily
            if job_id:
                job = db.query(ProcessingJob).filter(ProcessingJob.id == job_id).first()
                if job:
                    job.status = "completed"
                    db.commit()
            return

        job = db.query(ProcessingJob).filter(ProcessingJob.id == job_id).first() if job_id else None
        if job:
            job.status = "running"
            job.attempts += 1
            db.commit()

        doc.status = "processing"
        doc.error_message = None
        db.commit()

        file_path = Path(doc.stored_path)
        pages, tables, ocr_used = extract_text_and_tables(file_path, doc.extension)
        full_text = "\n\n".join(p.get("text", "") for p in pages)
        category = detect_category_from_content(full_text, doc.filename)
        extracted, missing_fields, confidence = deterministic_field_extraction(pages, tables, doc.filename, category)

        # Enrich with Gemini AI when server key is available; preserve deterministic structured fields & tables
        if (settings.GEMINI_API_KEY or "").strip() and full_text.strip():
            try:
                ai_fields = gemini_service.enrich_extraction(full_text, doc.filename, category, document_id=doc.id)
                if ai_fields.get("category") in {
                    "Resume / CV", "Invoice", "Agreement", "Contract",
                    "Business documents", "Reports", "Certificates", "Other documents",
                }:
                    category = ai_fields["category"]
                extracted["title"] = ai_fields.get("title") or extracted["title"]
                extracted["document_type"] = category
                extracted["names"] = ai_fields.get("names") or extracted["names"]
                if ai_fields.get("dates"):
                    merged_dates = list(dict.fromkeys((extracted.get("dates") or []) + [str(d) for d in ai_fields["dates"] if d]))
                    extracted["dates"] = merged_dates[:20]
                if ai_fields.get("amounts"):
                    curr_hint = str((extracted.get("important_fields") or {}).get("currency") or "")
                    merged_amts = list(extracted.get("amounts") or [])
                    for raw_a in ai_fields["amounts"]:
                        parsed_a = parse_amount_string(str(raw_a), fallback_currency=curr_hint)
                        formatted_a = parsed_a[2] if parsed_a else str(raw_a)
                        if formatted_a and formatted_a not in merged_amts:
                            merged_amts.append(formatted_a)
                    extracted["amounts"] = merged_amts[:20]
                if ai_fields.get("contact_info"):
                    ci = extracted["contact_info"]
                    ai_ci = ai_fields["contact_info"]
                    ci["emails"] = sorted(set(ci["emails"] + [e for e in (ai_ci.get("emails") or []) if e]))
                    verified_ai_phones = filter_verified_phones(ai_ci.get("phones") or [], full_text)
                    for ph in verified_ai_phones:
                        if ph not in ci["phones"]:
                            ci["phones"].append(ph)
                    ci["addresses"] = ai_ci.get("addresses") or ci["addresses"]
                if ai_fields.get("important_fields") and isinstance(ai_fields["important_fields"], dict):
                    imp = extracted["important_fields"]
                    curr_hint = str(imp.get("currency") or "")
                    for k, v in ai_fields["important_fields"].items():
                        if v in (None, "", []):
                            continue
                        if k == "total_amount" and not imp.get("primary_amount"):
                            parsed_t = parse_amount_string(str(v), fallback_currency=curr_hint)
                            if parsed_t:
                                imp["grand_total"] = format_currency_amount(parsed_t[0], parsed_t[1] or curr_hint)
                                imp["primary_amount"] = imp["grand_total"]
                                imp["primary_amount_numeric"] = round(parsed_t[0], 2)
                        elif k in ("gst", "tax") and not imp.get("tax_gst"):
                            parsed_g = parse_amount_string(str(v), fallback_currency=curr_hint)
                            if parsed_g:
                                imp["tax_gst"] = format_currency_amount(parsed_g[0], parsed_g[1] or curr_hint)
                        elif not imp.get(k):
                            imp[k] = v
                if ai_fields.get("key_details"):
                    extracted["key_details"] = ai_fields["key_details"]

                # Recompute missing_fields and confidence strictly from resolved extracted data
                completeness = compute_field_completeness(category, extracted)
                missing_fields = completeness["required_missing"]
                extracted["optional_missing_fields"] = completeness["optional_missing"]
                extracted["field_requirements"] = completeness
                confidence = compute_extraction_confidence(pages, category, extracted, missing_fields)
            except Exception as ai_exc:
                logger.warning("Gemini enrichment skipped for %s: %s", doc.id, _sanitize_for_log(str(ai_exc)))

        doc.category = category
        doc.ocr_used = ocr_used
        doc.page_count = len(pages)
        doc.raw_text = full_text
        doc.pages_json = pages
        doc.extracted_data_json = extracted
        doc.missing_fields_json = missing_fields
        doc.confidence_score = confidence
        doc.processing_time_ms = int((time.perf_counter() - start_ts) * 1000)
        db.flush()
        doc.risk_analysis_json = compute_document_risks(doc, db)
        doc.status = "completed"
        doc.updated_at = datetime.now(timezone.utc)

        # Ensure concurrent batch uploads flag both invoices when duplicate invoice numbers are detected
        inv_no = (extracted.get("important_fields") or {}).get("invoice_number")
        if inv_no and any(
            f.get("risk_category") == "Duplicate Invoice Number"
            for f in (doc.risk_analysis_json or {}).get("findings", [])
        ):
            peer_docs = (
                db.query(Document)
                .filter(
                    Document.user_id == doc.user_id,
                    Document.id != doc.id,
                    Document.status == "completed",
                )
                .all()
            )
            norm_inv = str(inv_no).strip().lower()
            for peer in peer_docs:
                peer_inv = ((peer.extracted_data_json or {}).get("important_fields") or {}).get("invoice_number")
                if peer_inv and str(peer_inv).strip().lower() == norm_inv:
                    peer_findings = (peer.risk_analysis_json or {}).get("findings", [])
                    if not any(f.get("risk_category") == "Duplicate Invoice Number" for f in peer_findings):
                        peer.risk_analysis_json = compute_document_risks(peer, db)

        if job:
            job.status = "completed"
            job.last_error = None

        db.add(AuditLog(
            user_id=doc.user_id,
            document_id=doc.id,
            action="document_processed",
            details_json={"category": category, "ocr_used": ocr_used, "pages": len(pages)},
        ))
        db.add(Notification(
            user_id=doc.user_id,
            document_id=doc.id,
            title="Document processed",
            message=f"'{doc.filename}' classified as {category} ({len(pages)} pages).",
            level="success",
        ))
        db.commit()
    except Exception as exc:
        safe_err = _sanitize_for_log(str(exc)) or "Document processing error"
        logger.exception("Document processing failed for %s: %s", document_id, safe_err)
        doc = db.query(Document).filter(Document.id == document_id).first()
        if doc:
            doc.status = "failed"
            doc.error_message = safe_err
            doc.retry_count += 1
        if job_id:
            job = db.query(ProcessingJob).filter(ProcessingJob.id == job_id).first()
            if job:
                job.status = "failed"
                job.last_error = safe_err
        if doc:
            db.add(Notification(
                user_id=doc.user_id,
                document_id=doc.id,
                title="Processing failed",
                message=f"'{doc.filename}' encountered an error: {safe_err[:180]}",
                level="error",
            ))
        db.commit()
    finally:
        db.close()


if celery_app is not None:
    @celery_app.task(bind=True, max_retries=3)
    def celery_process_document(self, document_id: str, job_id: str):
        try:
            process_document_sync(document_id, job_id)
        except Exception as exc:
            raise self.retry(exc=exc, countdown=2 ** self.request.retries)


class DurableTaskRunner:
    def __init__(self) -> None:
        self._loop_semaphores: dict[int, asyncio.Semaphore] = {}
        self._active_tasks: set[asyncio.Task] = set()
        self._enqueue_locks: dict[tuple[int, str], asyncio.Lock] = {}

    def _get_loop_semaphore(self) -> asyncio.Semaphore:
        loop_id = id(asyncio.get_running_loop())
        sem = self._loop_semaphores.get(loop_id)
        if sem is None:
            sem = asyncio.Semaphore(settings.WORKER_CONCURRENCY)
            self._loop_semaphores[loop_id] = sem
        return sem

    def _get_doc_lock(self, document_id: str) -> asyncio.Lock:
        loop_id = id(asyncio.get_running_loop())
        key = (loop_id, document_id)
        lock = self._enqueue_locks.get(key)
        if lock is None:
            lock = asyncio.Lock()
            self._enqueue_locks[key] = lock
        return lock

    async def enqueue(self, document_id: str, user_id: str, job_type: str = "document_pipeline") -> ProcessingJob:
        async with self._get_doc_lock(document_id):
            db = SessionLocal()
            try:
                # 1. Deduplicate if an active job is already pending or running for this document
                active_job = (
                    db.query(ProcessingJob)
                    .filter(
                        ProcessingJob.document_id == document_id,
                        ProcessingJob.status.in_(["pending", "running"]),
                    )
                    .order_by(ProcessingJob.created_at.desc())
                    .first()
                )
                if active_job:
                    return active_job

                # 2. If document is already completed and this is not a retry, return existing completed job
                doc = db.query(Document).filter(Document.id == document_id).first()
                existing_job = (
                    db.query(ProcessingJob)
                    .filter(ProcessingJob.document_id == document_id)
                    .order_by(ProcessingJob.created_at.desc())
                    .first()
                )
                if doc and doc.status == "completed" and doc.raw_text and job_type != "retry_pipeline" and existing_job:
                    return existing_job

                # 3. On retry / Re-run OCR, reuse existing ProcessingJob record rather than creating duplicate jobs
                if existing_job and job_type == "retry_pipeline":
                    existing_job.job_type = job_type
                    existing_job.status = "pending"
                    existing_job.last_error = None
                    existing_job.updated_at = datetime.now(timezone.utc)
                    db.commit()
                    db.refresh(existing_job)
                    job = existing_job
                    job_id = job.id
                else:
                    job = ProcessingJob(
                        document_id=document_id,
                        user_id=user_id,
                        job_type=job_type,
                        status="pending",
                    )
                    db.add(job)
                    db.commit()
                    db.refresh(job)
                    job_id = job.id
            finally:
                db.close()

            if celery_app is not None:
                try:
                    task = celery_process_document.delay(document_id, job_id)
                    db2 = SessionLocal()
                    try:
                        j = db2.query(ProcessingJob).filter(ProcessingJob.id == job_id).first()
                        if j:
                            j.celery_task_id = task.id
                            db2.commit()
                    finally:
                        db2.close()
                    return job
                except Exception as exc:
                    logger.warning("Celery broker unavailable, falling back to durable asyncio runner: %s", exc)

            t = asyncio.create_task(self._run_bounded(document_id, job_id))
            self._active_tasks.add(t)
            t.add_done_callback(self._active_tasks.discard)
            return job

    async def _run_bounded(self, document_id: str, job_id: str) -> None:
        async with self._get_loop_semaphore():
            try:
                await asyncio.to_thread(process_document_sync, document_id, job_id)
            except Exception as exc:
                logger.exception("Isolated worker failure for document %s: %s", document_id, _sanitize_for_log(str(exc)))

    async def recover_pending_jobs(self) -> int:
        """
        Recovers interrupted 'pending' or 'running' jobs after server/worker restarts
        without reprocessing already completed documents.
        """
        db = SessionLocal()
        recovered = 0
        try:
            stale_docs = (
                db.query(Document)
                .filter(Document.status.in_(["queued", "processing"]))
                .all()
            )
            for doc in stale_docs:
                job = (
                    db.query(ProcessingJob)
                    .filter(ProcessingJob.document_id == doc.id)
                    .order_by(ProcessingJob.created_at.desc())
                    .first()
                )
                job_id = job.id if job else None
                t = asyncio.create_task(self._run_bounded(doc.id, job_id or ""))
                self._active_tasks.add(t)
                t.add_done_callback(self._active_tasks.discard)
                recovered += 1
        finally:
            db.close()
        if recovered:
            logger.info("Recovered %d pending document jobs on startup.", recovered)
        return recovered


task_runner = DurableTaskRunner()
