import asyncio
import hashlib
import time
from types import SimpleNamespace
from unittest.mock import patch

from fastapi import HTTPException
from fastapi.testclient import TestClient
import pymupdf
import pytest

from backend.main import app
from backend.services.extractor_service import deterministic_field_extraction
from backend.services.fallback_qa_service import FALLBACK_LABEL, NOT_FOUND_MESSAGE
from backend.services.gemini_service import (
    GeminiService,
    _is_quota_exhausted_error,
    gemini_service,
)
from backend.services.risk_service import compute_document_risks
from backend.workers.task_queue import task_runner


class FakeUpstreamError(Exception):
    def __init__(self, message: str, status_code: int = 429, headers: dict | None = None):
        super().__init__(message)
        self.status_code = status_code
        self.response = SimpleNamespace(headers=headers or {})


@pytest.fixture(autouse=True)
def reset_gemini_state():
    gemini_service.reset_state()
    yield
    gemini_service.reset_state()


def _make_pdf_from_pages(page_texts: list[str]) -> bytes:
    doc = pymupdf.open()
    for text in page_texts:
        p = doc.new_page()
        p.insert_text((72, 72), text)
    buf = doc.tobytes()
    doc.close()
    return buf


def _register(client: TestClient, prefix: str) -> dict:
    email = f"{prefix}_{int(time.time() * 1000)}@example.com"
    res = client.post(
        "/api/auth/register",
        json={"email": email, "full_name": f"{prefix} User", "password": "Password123!"},
    )
    assert res.status_code == 201, res.text
    return {"Authorization": f"Bearer {res.json()['access_token']}"}


def _upload_and_wait(client: TestClient, headers: dict, filename: str, mime: str, content: bytes) -> dict:
    sess = client.post(
        "/api/uploads/sessions",
        headers=headers,
        json={
            "filename": filename,
            "mime_type": mime,
            "file_size": len(content),
            "file_sha256": hashlib.sha256(content).hexdigest(),
            "chunk_size": 65536,
            "batch_id": "rel-test-batch",
        },
    ).json()
    put = client.put(
        f"/api/uploads/sessions/{sess['id']}/chunks/0",
        headers={**headers, "X-Chunk-SHA256": hashlib.sha256(content).hexdigest()},
        content=content,
    )
    assert put.status_code == 200
    comp = client.post(f"/api/uploads/sessions/{sess['id']}/complete?allow_duplicate=true", headers=headers)
    assert comp.status_code == 200
    doc_id = comp.json()["document_id"]

    deadline = time.time() + 20.0
    while time.time() < deadline:
        r = client.get(f"/api/documents/{doc_id}", headers=headers)
        assert r.status_code == 200
        doc = r.json()
        if doc["status"] in ("completed", "failed"):
            return doc
        time.sleep(0.2)
    raise AssertionError(f"Document {doc_id} timed out")


# ---------------------------------------------------------------------------
# Priority 1: Gemini Quota Exhaustion & Non-Leakage + Deterministic Fallback
# ---------------------------------------------------------------------------


def test_daily_quota_detection_stops_retries_and_sanitizes_raw_errors():
    assert _is_quota_exhausted_error(
        Exception("429 RESOURCE_EXHAUSTED: Quota exceeded for quota_metric generate_content_free_tier_requests per_day")
    ) is True

    svc = GeminiService()
    calls = {"count": 0}

    class FakeModels:
        def generate_content(self, **kwargs):
            calls["count"] += 1
            if calls["count"] == 1:
                raise FakeUpstreamError(
                    "429 RESOURCE_EXHAUSTED: daily limit reached on generativelanguage.googleapis.com with key AIzaLeakyKey999999999"
                )
            return SimpleNamespace(text="{}")

    with patch.object(svc, "_get_client", return_value=SimpleNamespace(models=FakeModels())):
        with pytest.raises(HTTPException) as exc1:
            svc._call_with_retry("hello", max_retries=3, operation="compare")
        # Second call during cooldown must short-circuit without calling SDK
        with pytest.raises(HTTPException) as exc2:
            svc._call_with_retry("hello", max_retries=3, operation="compare")

    assert calls["count"] == 1
    assert exc1.value.status_code == 429
    assert exc1.value.headers["X-Gemini-Error-Type"] == "quota_exhausted"
    assert exc2.value.status_code == 429
    assert "AIzaLeakyKey" not in exc1.value.detail
    assert "generativelanguage.googleapis.com" not in exc1.value.detail

    # Raw 502/503 upstream SDK errors must never leak raw SDK trace or keys to clients
    svc.reset_state()

    class Fake502Models:
        def generate_content(self, **kwargs):
            raise FakeUpstreamError(
                '{"error": {"code": 502, "message": "upstream generativelanguage.googleapis.com AIzaSecretKeyXYZ123"}}',
                status_code=502,
            )

    with patch.object(svc, "_get_client", return_value=SimpleNamespace(models=Fake502Models())):
        with pytest.raises(HTTPException) as exc502:
            svc._call_with_retry("hello", max_retries=0, operation="risk_analysis")

    assert exc502.value.status_code == 502
    assert "AIzaSecretKeyXYZ" not in exc502.value.detail
    assert "generativelanguage.googleapis.com" not in exc502.value.detail
    assert "RESOURCE_EXHAUSTED" not in exc502.value.detail


def test_compare_and_risk_available_and_quota_exhausted_fallback():
    with TestClient(app) as client:
        headers = _register(client, "p1_fallback")
        pdf1 = _make_pdf_from_pages([
            "TAX INVOICE\nInvoice Number: NS-1001\nInvoice Date: 01 December 2026\n"
            "Subtotal: 5,000.00 INR\nGST (18%): 900.00 INR\nGrand Total: 5,900.00 INR\nEmail: a@northstar.test"
        ])
        pdf2 = _make_pdf_from_pages([
            "TAX INVOICE\nInvoice Number: NS-1002\nInvoice Date: 05 December 2026\n"
            "Subtotal: 8,000.00 INR\nGST (18%): 1,440.00 INR\nGrand Total: 9,440.00 INR\nEmail: b@northstar.test"
        ])

        # Simulate active Gemini quota exhaustion during upload/enrichment, risk, compare, and Q&A
        with patch.object(
            gemini_service,
            "enrich_extraction",
            side_effect=HTTPException(
                status_code=429,
                detail="Quota exhausted",
                headers={"Retry-After": "120", "X-Gemini-Error-Type": "quota_exhausted"},
            ),
        ):
            d1 = _upload_and_wait(client, headers, "inv1.pdf", "application/pdf", pdf1)
            d2 = _upload_and_wait(client, headers, "inv2.pdf", "application/pdf", pdf2)

        assert d1["status"] == "completed"
        assert d2["status"] == "completed"

        # Compare works when Gemini is available
        mock_interp = {
            "executive_summary": "NS-1002 is higher than NS-1001 by 3,540.00 INR.",
            "key_changes": ["Grand Total increased from ₹5,900.00 to ₹9,440.00."],
            "potential_implications": ["Higher billing value on NS-1002."],
            "review_recommendations": ["Verify PO approval for NS-1002."],
        }
        with patch.object(gemini_service, "interpret_comparison", return_value=mock_interp):
            cmp_ok = client.post("/api/ai/compare", headers=headers, json={"document_ids": [d1["id"], d2["id"]]})
        assert cmp_ok.status_code == 200
        assert cmp_ok.json()["fallback_used"] is False
        assert cmp_ok.json()["source"] == "gemini"

        # Compare automatically activates deterministic fallback on 429 quota exhaustion
        with patch.object(
            gemini_service,
            "interpret_comparison",
            side_effect=HTTPException(
                status_code=429,
                detail="Gemini quota exhausted",
                headers={"Retry-After": "300", "X-Gemini-Error-Type": "quota_exhausted"},
            ),
        ):
            cmp_fb = client.post("/api/ai/compare", headers=headers, json={"document_ids": [d1["id"], d2["id"]]})
        assert cmp_fb.status_code == 200
        cj = cmp_fb.json()
        assert cj["fallback_used"] is True
        assert cj["source"] == "fallback"
        assert cj["fallback_reason"] == "quota_exhausted"
        assert "Document-based fallback summary" in cj["ai_interpretation"]["executive_summary"]
        assert "Primary Amount" in cj["deterministic_diff"]["different_fields"]

        # Risk analysis works when Gemini is available
        mock_risks = [
            {
                "risk_category": "Payment Term Review",
                "risk_level": "low",
                "reason": "Invoice NS-1001 specifies standard INR GST tax breakdown on Page 1.",
                "source_reference": "Page 1",
                "recommended_action": "Verify tax registration with finance.",
            }
        ]
        with patch.object(gemini_service, "analyze_risks", return_value=mock_risks):
            risk_ok = client.post(f"/api/ai/risk/{d1['id']}?include_ai=true", headers=headers)
        assert risk_ok.status_code == 200
        assert risk_ok.json()["fallback_used"] is False
        assert risk_ok.json()["source"] == "gemini"

        # Risk analysis automatically activates deterministic fallback on 429 quota exhaustion
        with patch.object(
            gemini_service,
            "analyze_risks",
            side_effect=HTTPException(
                status_code=429,
                detail="Gemini quota exhausted",
                headers={"Retry-After": "300", "X-Gemini-Error-Type": "quota_exhausted"},
            ),
        ):
            risk_fb = client.post(f"/api/ai/risk/{d1['id']}?include_ai=true", headers=headers)
        assert risk_fb.status_code == 200
        rj = risk_fb.json()
        assert rj["fallback_used"] is True
        assert rj["source"] == "fallback"
        assert rj["fallback_reason"] == "quota_exhausted"
        assert "disclaimer" in rj["risk_analysis"]

        # Document Q&A fallback continues working untouched
        with patch.object(
            gemini_service,
            "answer_qa",
            side_effect=HTTPException(
                status_code=429,
                detail="Quota exhausted",
                headers={"X-Gemini-Error-Type": "quota_exhausted"},
            ),
        ):
            qa_ok = client.post(
                "/api/ai/qa",
                headers=headers,
                json={"mode": "single", "document_ids": [d1["id"]], "message": "What is the invoice number?"},
            )
            qa_nf = client.post(
                "/api/ai/qa",
                headers=headers,
                json={"mode": "single", "document_ids": [d1["id"]], "message": "What is the bank account number?"},
            )
        assert qa_ok.status_code == 200 and FALLBACK_LABEL in qa_ok.json()["answer"] and "NS-1001" in qa_ok.json()["answer"]
        assert qa_nf.status_code == 200 and qa_nf.json()["answer"] == NOT_FOUND_MESSAGE

        # Analytics and Exports continue working regardless of Gemini quota
        dash = client.get("/api/analytics/dashboard", headers=headers)
        assert dash.status_code == 200 and dash.json()["metrics"]["total_processed"] == 2
        exp = client.post("/api/exports/generate", headers=headers, json={"export_type": "extracted_data", "format": "csv"})
        assert exp.status_code == 200 and b"NS-1001" in exp.content


# ---------------------------------------------------------------------------
# Priority 2: Resume OCR & Multi-page Phone Extraction + Optional/Required
# ---------------------------------------------------------------------------


def test_resume_multipage_indian_international_and_ocr_phones():
    pages = [
        {
            "page": 1,
            "text": (
                "AARAV SHARMA\nCURRICULUM VITAE\n"
                "Email: aarav.sharma@example.com\n"
                "PIN Code: 560001\n"
                "Experience: 2020-2026 Senior Engineer\n"
                "Reference ID: 20261207\n"
            ),
            "ocr": False,
        },
        {
            "page": 2,
            "text": (
                "WORK HISTORY & REFERENCES\n"
                "Primary Mobile: +91 98765 43210\n"
                "Office Landline: 080-23456789\n"
            ),
            "ocr": False,
        },
        {
            "page": 3,
            "text": (
                "INTERNATIONAL CONTACTS\n"
                "UK Direct: +44 20 7946 0958\n"
                "US Contact: +1 (415) 555-0192\n"
                "OCR Alternate Phone: +9l 98765 432lO\n"
            ),
            "ocr": True,
        },
    ]
    extracted, missing, _ = deterministic_field_extraction(pages, [], "aarav_resume.pdf", "Resume / CV")
    phones = extracted["contact_info"]["phones"]

    assert any("98765" in p and "43210" in p for p in phones), phones
    assert any("080-23456789" in p for p in phones), phones
    assert any("+44 20 7946 0958" in p for p in phones), phones
    assert any("+1 (415) 555-0192" in p for p in phones), phones
    # False positives rejected
    assert not any("560001" in p for p in phones)
    assert not any("2020-2026" in p for p in phones)
    assert not any("20261207" in p for p in phones)

    assert missing == []
    assert extracted["optional_missing_fields"] == []
    assert extracted["page_evidence"]["checked_pages"] == [1, 2, 3]
    assert extracted["page_evidence"]["phone_pages"] == [2, 3]


def test_resume_without_phone_does_not_fabricate_and_marks_phone_optional():
    pages = [
        {
            "page": 1,
            "text": "PRIYA NAIR\nResume\nEmail: priya.nair@example.com\nEducation: B.Tech 2018-2022\nBangalore 560034",
            "ocr": False,
        },
        {
            "page": 2,
            "text": "Skills: Python, FastAPI, SQL, Machine Learning\nPublished: 14-05-2025",
            "ocr": False,
        },
    ]
    extracted, missing, _ = deterministic_field_extraction(pages, [], "priya_cv.pdf", "Resume / CV")
    assert extracted["contact_info"]["phones"] == []
    assert missing == []
    assert extracted["optional_missing_fields"] == ["phone"]

    # If neither email nor phone exists, only required field ('email') is in missing_fields
    pages_no_contact = [{"page": 1, "text": "Resume\nSkills: Python\nEducation: B.Sc", "ocr": False}]
    ext2, missing2, _ = deterministic_field_extraction(pages_no_contact, [], "no_contact_cv.pdf", "Resume / CV")
    assert missing2 == ["email"]
    assert ext2["optional_missing_fields"] == ["phone"]


# ---------------------------------------------------------------------------
# Priority 3: AI Risk Detection Precision, Evidence, & Deduplication
# ---------------------------------------------------------------------------


def test_risk_detection_skips_optional_missing_fields_and_deduplicates_unsupported_ai(client=None):
    with TestClient(app) as c:
        headers = _register(c, "p3_risk")
        resume_pdf = _make_pdf_from_pages([
            "PRIYA NAIR\nCurriculum Vitae\nEmail: priya.nair@example.com\nEducation: B.Tech Computer Science\nWork Experience: Backend Engineer",
            "Projects: Enterprise Document Pipeline and Analytics Platform.",
        ])
        with patch.object(gemini_service, "enrich_extraction", side_effect=HTTPException(status_code=429, detail="quota")):
            resume_doc = _upload_and_wait(c, headers, "priya_cv.pdf", "application/pdf", resume_pdf)

        assert resume_doc["status"] == "completed"
        assert resume_doc["category"] == "Resume / CV"
        assert resume_doc["missing_fields"] == []
        # Must NOT emit medium-severity Incomplete Information for optional missing phone
        assert not any(
            f["risk_category"] == "Incomplete Information" and f["risk_level"] == "medium"
            for f in (resume_doc["risk_analysis"].get("findings") or [])
        )

        # Agreement missing signature + unsupported/duplicate AI findings test via risk_service
        agreement_doc = SimpleNamespace(
            id="agr-1",
            user_id="user-1",
            filename="Service_Agreement.pdf",
            category="Agreement",
            page_count=2,
            confidence_score=0.92,
            raw_text="SERVICE AGREEMENT\nEffective Date: 01 January 2027\nParties agree to terms.",
            pages_json=[
                {"page": 1, "text": "SERVICE AGREEMENT\nEffective Date: 01 January 2027"},
                {"page": 2, "text": "Governing Law: Bengaluru, India. End of document."},
            ],
            extracted_data_json={
                "dates": ["01 January 2027"],
                "amounts": [],
                "contact_info": {"emails": [], "phones": []},
                "important_fields": {"signature_indicator_detected": False},
            },
            missing_fields_json=["signature", "phone"],  # even if legacy phone present, optional must not trigger
        )
        fake_ai_findings = [
            # Duplicate signature indicator -> should be deduplicated
            {
                "risk_category": "Missing Signature",
                "risk_level": "high",
                "reason": "Contract lacks a signature block on Page 2.",
                "source_reference": "Pages 1-2",
                "recommended_action": "Obtain signature.",
            },
            # Hallucinated page 99 -> unsupported -> must be dropped
            {
                "risk_category": "Hidden Liability",
                "risk_level": "high",
                "reason": "Unlimited liability clause on Page 99.",
                "source_reference": "Page 99",
                "recommended_action": "Review clause.",
            },
            # Empty reason -> unsupported -> must be dropped
            {
                "risk_category": "Vague Risk",
                "risk_level": "medium",
                "reason": "No",
                "source_reference": "Page 1",
                "recommended_action": "Review.",
            },
            # Valid grounded AI finding with legal-certainty phrase -> phrase sanitized & kept with evidence
            {
                "risk_category": "Governing Law Clause",
                "risk_level": "low",
                "reason": "Clause notes Bengaluru jurisdiction; confirms legally safe terms on Page 2.",
                "source_reference": "Page 2",
                "recommended_action": "Confirm jurisdiction with legal team.",
            },
        ]

        class EmptyQueryDb:
            def query(self, *args, **kwargs):
                return self

            def filter(self, *args, **kwargs):
                return self

            def all(self):
                return []

        risk_out = compute_document_risks(agreement_doc, EmptyQueryDb(), ai_findings=fake_ai_findings)
        cats = [f["risk_category"] for f in risk_out["findings"]]
        assert cats.count("Missing Signature Indicator") == 1
        assert "Missing Signature" not in cats
        assert "Hidden Liability" not in cats
        assert "Vague Risk" not in cats
        assert "Governing Law Clause" in cats

        sig_finding = next(f for f in risk_out["findings"] if f["risk_category"] == "Missing Signature Indicator")
        assert sig_finding["source_reference"] == "Pages 1-2"
        assert sig_finding.get("evidence")

        gov_finding = next(f for f in risk_out["findings"] if f["risk_category"] == "Governing Law Clause")
        assert "legally safe" not in gov_finding["reason"].lower()


# ---------------------------------------------------------------------------
# Priority 4: Multi-file Partial Failure Isolation & Job Deduplication
# ---------------------------------------------------------------------------


def test_multifile_partial_failure_does_not_stop_siblings_and_deduplicates_jobs():
    with TestClient(app) as client:
        headers = _register(client, "p4_batch")

        corrupt_bytes = b"%PDF-1.4\nnot-a-valid-pdf-stream"
        resume_pdf = _make_pdf_from_pages([
            "ROHAN VERMA\nResume\nEmail: rohan@example.com\nWork Experience: ML Engineer",
            "Contact Phone: +91 98201 11223\nLocation: Mumbai",
        ])
        invoice_pdf = _make_pdf_from_pages([
            "TAX INVOICE\nInvoice Number: INV-P4-200\nInvoice Date: 10 December 2026\n"
            "Subtotal: 2,000.00 INR\nGST: 360.00 INR\nGrand Total: 2,360.00 INR"
        ])

        with patch.object(gemini_service, "enrich_extraction", side_effect=HTTPException(status_code=429, detail="quota")):
            # Queue all 3 rapidly before polling
            def _start_upload(name: str, data: bytes) -> str:
                s = client.post(
                    "/api/uploads/sessions",
                    headers=headers,
                    json={
                        "filename": name,
                        "mime_type": "application/pdf",
                        "file_size": len(data),
                        "file_sha256": hashlib.sha256(data).hexdigest(),
                        "chunk_size": 65536,
                        "batch_id": "mixed-batch-1",
                    },
                ).json()
                client.put(
                    f"/api/uploads/sessions/{s['id']}/chunks/0",
                    headers={**headers, "X-Chunk-SHA256": hashlib.sha256(data).hexdigest()},
                    content=data,
                )
                c = client.post(f"/api/uploads/sessions/{s['id']}/complete?allow_duplicate=true", headers=headers)
                assert c.status_code == 200
                return c.json()["document_id"]

            id_corrupt = _start_upload("broken_file.pdf", corrupt_bytes)
            id_resume = _start_upload("rohan_resume.pdf", resume_pdf)
            id_invoice = _start_upload("valid_invoice.pdf", invoice_pdf)

            results = {}
            deadline = time.time() + 20.0
            while len(results) < 3 and time.time() < deadline:
                for did in (id_corrupt, id_resume, id_invoice):
                    if did in results:
                        continue
                    r = client.get(f"/api/documents/{did}", headers=headers)
                    if r.json()["status"] in ("completed", "failed"):
                        results[did] = r.json()
                time.sleep(0.2)

        assert len(results) == 3
        assert results[id_corrupt]["status"] == "failed"
        assert "Unable to open PDF" in results[id_corrupt]["error_message"]

        assert results[id_resume]["status"] == "completed"
        assert results[id_resume]["category"] == "Resume / CV"
        assert any("98201" in p for p in results[id_resume]["extracted_data"]["contact_info"]["phones"])

        assert results[id_invoice]["status"] == "completed"
        assert results[id_invoice]["extracted_data"]["important_fields"]["invoice_number"] == "INV-P4-200"

        # Concurrent retry calls must never create duplicate ProcessingJob records
        r1 = client.post(f"/api/documents/{id_corrupt}/retry", headers=headers)
        r2 = client.post(f"/api/documents/{id_corrupt}/retry", headers=headers)
        assert r1.status_code == 200 and r2.status_code == 200

        jobs = client.get("/api/documents/history/jobs", headers=headers).json()
        corrupt_jobs = [j for j in jobs if j["document_id"] == id_corrupt]
        assert len(corrupt_jobs) == 1
