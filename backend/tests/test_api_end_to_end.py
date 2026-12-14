import hashlib
import io
import time
from unittest.mock import patch
from docx import Document as DocxDocument
from fastapi.testclient import TestClient
from PIL import Image, ImageDraw
import pymupdf
import pytest

from backend.main import app
from backend.services.gemini_service import gemini_service


@pytest.fixture(autouse=True)
def _skip_live_gemini_enrichment():
    with patch.object(
        gemini_service,
        "enrich_extraction",
        side_effect=RuntimeError("Deterministic offline mode for E2E test"),
    ):
        yield


@pytest.fixture(scope="module")
def client():
    with TestClient(app) as c:
        yield c


def _make_pdf_bytes(text: str) -> bytes:
    doc = pymupdf.open()
    page = doc.new_page()
    page.insert_text((72, 72), text)
    buf = doc.tobytes()
    doc.close()
    return buf


def _make_docx_bytes(text: str) -> bytes:
    doc = DocxDocument()
    doc.add_heading("Service Agreement", level=1)
    for line in text.splitlines():
        doc.add_paragraph(line)
    buf = io.BytesIO()
    doc.save(buf)
    return buf.getvalue()


def _make_png_bytes(text: str) -> bytes:
    img = Image.new("RGB", (800, 200), color="white")
    draw = ImageDraw.Draw(img)
    draw.text((24, 60), text, fill="black")
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()


def _upload_via_chunks(client: TestClient, headers: dict, filename: str, mime: str, content: bytes, chunk_size: int = 65536):
    file_sha = hashlib.sha256(content).hexdigest()
    res = client.post(
        "/api/uploads/sessions",
        headers=headers,
        json={
            "filename": filename,
            "mime_type": mime,
            "file_size": len(content),
            "file_sha256": file_sha,
            "chunk_size": chunk_size,
            "batch_id": "test-batch",
        },
    )
    assert res.status_code == 200, res.text
    sess = res.json()
    session_id = sess["id"]

    for idx in range(sess["total_chunks"]):
        start = idx * chunk_size
        chunk = content[start : start + chunk_size]
        c_sha = hashlib.sha256(chunk).hexdigest()
        put_res = client.put(
            f"/api/uploads/sessions/{session_id}/chunks/{idx}",
            headers={**headers, "X-Chunk-SHA256": c_sha},
            content=chunk,
        )
        assert put_res.status_code == 200, put_res.text

    comp_res = client.post(f"/api/uploads/sessions/{session_id}/complete?allow_duplicate=true", headers=headers)
    assert comp_res.status_code == 200, comp_res.text
    return comp_res.json()["document_id"]


def _wait_for_completion(client: TestClient, headers: dict, doc_id: str, timeout_s: float = 20.0):
    deadline = time.time() + timeout_s
    while time.time() < deadline:
        r = client.get(f"/api/documents/{doc_id}", headers=headers)
        assert r.status_code == 200
        data = r.json()
        if data["status"] in ("completed", "failed"):
            return data
        time.sleep(0.25)
    raise AssertionError(f"Document {doc_id} did not finish processing in time")


def test_health_and_auth_isolation(client: TestClient):
    health = client.get("/api/health")
    assert health.status_code == 200
    assert health.json()["status"] == "healthy"

    email_a = f"alice_{int(time.time() * 1000)}@example.com"
    email_b = f"bob_{int(time.time() * 1000)}@example.com"

    reg_a = client.post("/api/auth/register", json={"email": email_a, "full_name": "Alice Test", "password": "Password123!"})
    assert reg_a.status_code == 201
    token_a = reg_a.json()["access_token"]
    headers_a = {"Authorization": f"Bearer {token_a}"}

    reg_b = client.post("/api/auth/register", json={"email": email_b, "full_name": "Bob Test", "password": "Password123!"})
    assert reg_b.status_code == 201
    token_b = reg_b.json()["access_token"]
    headers_b = {"Authorization": f"Bearer {token_b}"}

    invoice_pdf = _make_pdf_bytes(
        "INVOICE\nInvoice No: INV-9042\nBill To: Acme Corp\nDate: 2026-11-10\nTotal Due: $4,250.00\nContact: billing@acme.com"
    )
    doc_id = _upload_via_chunks(client, headers_a, "invoice_9042.pdf", "application/pdf", invoice_pdf)
    doc = _wait_for_completion(client, headers_a, doc_id)
    assert doc["status"] == "completed"
    assert doc["category"] == "Invoice"
    assert doc["extracted_data"]["important_fields"]["invoice_number"] == "INV-9042"

    # Bob must not access Alice's document
    forbidden = client.get(f"/api/documents/{doc_id}", headers=headers_b)
    assert forbidden.status_code == 404


def test_multi_format_batch_risk_review_analytics_ml_exports(client: TestClient):
    email = f"batch_{int(time.time() * 1000)}@example.com"
    reg = client.post("/api/auth/register", json={"email": email, "full_name": "Batch Tester", "password": "Password123!"})
    token = reg.json()["access_token"]
    headers = {"Authorization": f"Bearer {token}"}

    # 10-file multi-format batch (PDF, DOCX, TXT, PNG OCR, duplicate invoices, agreements)
    doc_ids = [
        _upload_via_chunks(
            client, headers, "vendor_invoice_1.pdf", "application/pdf",
            _make_pdf_bytes("INVOICE #INV-101\nDate: 2026-10-01\nSubtotal: $1,000.00\nTotal Due: $1,100.00"),
        ),
        _upload_via_chunks(
            client, headers, "master_agreement.docx",
            "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
            _make_docx_bytes("Master Service Agreement\nEffective Date: 2026-09-15\nParties hereto agree to terms.\nAmount: $2,500.00"),
        ),
        _upload_via_chunks(
            client, headers, "candidate_resume.txt", "text/plain",
            b"John Carter\nCurriculum Vitae\nEmail: john@example.com\nPhone: +1 555 234 5678\nWork Experience: Senior Python Engineer\nEducation: BS Computer Science",
        ),
        _upload_via_chunks(
            client, headers, "scanned_invoice.png", "image/png",
            _make_png_bytes("INVOICE NO INV-202 AMOUNT $950.00"),
        ),
        _upload_via_chunks(
            client, headers, "vendor_invoice_dup.pdf", "application/pdf",
            _make_pdf_bytes("INVOICE #INV-101\nDate: 2026-10-02\nTotal Due: $1,100.00"),
        ),
        _upload_via_chunks(
            client, headers, "vendor_invoice_3.txt", "text/plain",
            b"Invoice No: INV-103\nBill To: Northwind\nSubtotal: $2,200.00\nAmount Due: $2,200.00",
        ),
        _upload_via_chunks(
            client, headers, "vendor_invoice_4.txt", "text/plain",
            b"Invoice No: INV-104\nBill To: Globex\nSubtotal: $3,400.00\nAmount Due: $3,400.00",
        ),
        _upload_via_chunks(
            client, headers, "nda_agreement_2.txt", "text/plain",
            b"Non-Disclosure Agreement\nParties hereto agree to confidentiality.\nEffective 2026-08-01\nAuthorized Signature: /s/ Jane Doe",
        ),
        _upload_via_chunks(
            client, headers, "nda_agreement_3.txt", "text/plain",
            b"Mutual Agreement\nMemorandum of Understanding\nParties hereto agree to terms.\nEffective 2026-08-12",
        ),
        _upload_via_chunks(
            client, headers, "candidate_resume_2.txt", "text/plain",
            b"Elena Rostova\nResume\nEmail: elena@example.com\nPhone: +1 555 987 6543\nWork Experience: Data Scientist\nSkills: Python, Scikit-learn",
        ),
    ]

    completed_docs = [_wait_for_completion(client, headers, did) for did in doc_ids]
    assert all(d["status"] == "completed" for d in completed_docs)
    assert completed_docs[3]["ocr_used"] is True

    # Verify duplicate invoice risk detected on d5
    dup_findings = completed_docs[4]["risk_analysis"]["findings"]
    assert any(f["risk_category"] == "Duplicate Invoice Number" for f in dup_findings)

    # Edit extracted fields & submit review decision
    patch_res = client.patch(
        f"/api/documents/{doc_ids[0]}/extracted",
        headers=headers,
        json={"category": "Invoice", "extracted_data": {**completed_docs[0]["extracted_data"], "title": "Updated Invoice 101"}},
    )
    assert patch_res.status_code == 200
    assert patch_res.json()["extracted_data"]["title"] == "Updated Invoice 101"

    rev_res = client.post(
        f"/api/documents/{doc_ids[0]}/review",
        headers=headers,
        json={"decision": "approved", "comment": "Verified against PO"},
    )
    assert rev_res.status_code == 200
    assert rev_res.json()["review_status"] == "approved"

    audit_res = client.get(f"/api/documents/{doc_ids[0]}/audit", headers=headers)
    assert audit_res.status_code == 200
    assert len(audit_res.json()) >= 2

    # Analytics & ML checks
    dash = client.get("/api/analytics/dashboard", headers=headers)
    assert dash.status_code == 200
    dash_json = dash.json()
    assert dash_json["metrics"]["total_uploaded"] == 10
    pb = dash_json["pipeline_breakdown"]
    assert pb["total"] == 10
    assert pb["processed_completed"] == 1  # doc_ids[0] was approved above
    assert pb["pending_or_review"] == 9
    assert pb["processing"] == 0
    assert pb["failed_rejected"] == 0
    assert (
        pb["processed_completed"] + pb["pending_or_review"] + pb["processing"] + pb["failed_rejected"]
        == pb["total"]
    )

    sci = client.get("/api/analytics/science", headers=headers)
    assert sci.status_code == 200
    assert sci.json()["has_data"] is True
    assert "category_distribution" in sci.json()["charts"]

    qual = client.get("/api/ml/quality", headers=headers)
    assert qual.status_code == 200
    assert qual.json()["total_documents"] == 10

    # Untrained ML check does not fabricate metrics
    ml_models = client.get("/api/ml/models", headers=headers)
    assert ml_models.status_code == 200
    assert ml_models.json()["status"] == "untrained"

    # Train real Scikit-learn TF-IDF classifier on the 10-document corpus
    train_res = client.post("/api/ml/train", headers=headers, json={"target_type": "category", "test_size": 0.3})
    assert train_res.status_code == 200
    assert train_res.json()["status"] == "trained"
    assert "accuracy" in train_res.json()["metrics"]

    # Deep risk endpoint without AI fallback flag
    risk_res = client.post(f"/api/ai/risk/{doc_ids[1]}?include_ai=false", headers=headers)
    assert risk_res.status_code == 200
    assert "disclaimer" in risk_res.json()["risk_analysis"]

    # Exports (PDF, XLSX, CSV, JSON, DOCX, ZIP)
    for fmt in ("pdf", "xlsx", "csv", "json", "docx"):
        exp = client.post(
            "/api/exports/generate",
            headers=headers,
            json={"export_type": "extracted_data", "format": fmt},
        )
        assert exp.status_code == 200
        assert len(exp.content) > 50

    zip_res = client.get("/api/exports/project-zip", headers=headers)
    assert zip_res.status_code == 200
    assert zip_res.headers["content-type"] == "application/zip"
    assert len(zip_res.content) > 10000
