import hashlib
import io
import time
from fastapi.testclient import TestClient
import pymupdf
import pytest
from reportlab.lib import colors
from reportlab.lib.pagesizes import letter
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle
from reportlab.lib.styles import getSampleStyleSheet

from backend.main import app


@pytest.fixture(scope="module")
def client():
    with TestClient(app) as c:
        yield c


def _register_and_headers(client: TestClient, prefix: str) -> dict:
    email = f"{prefix}_{int(time.time() * 1000)}@example.com"
    res = client.post(
        "/api/auth/register",
        json={"email": email, "full_name": f"{prefix} User", "password": "Password123!"},
    )
    assert res.status_code == 201, res.text
    return {"Authorization": f"Bearer {res.json()['access_token']}"}


def _upload_and_wait(client: TestClient, headers: dict, filename: str, mime: str, content: bytes) -> dict:
    file_sha = hashlib.sha256(content).hexdigest()
    sess_res = client.post(
        "/api/uploads/sessions",
        headers=headers,
        json={
            "filename": filename,
            "mime_type": mime,
            "file_size": len(content),
            "file_sha256": file_sha,
            "chunk_size": 65536,
            "batch_id": "ocr-test-batch",
        },
    )
    assert sess_res.status_code == 200, sess_res.text
    sess = sess_res.json()
    for idx in range(sess["total_chunks"]):
        chunk = content[idx * 65536 : (idx + 1) * 65536]
        c_sha = hashlib.sha256(chunk).hexdigest()
        put_res = client.put(
            f"/api/uploads/sessions/{sess['id']}/chunks/{idx}",
            headers={**headers, "X-Chunk-SHA256": c_sha},
            content=chunk,
        )
        assert put_res.status_code == 200, put_res.text

    comp_res = client.post(f"/api/uploads/sessions/{sess['id']}/complete?allow_duplicate=true", headers=headers)
    assert comp_res.status_code == 200, comp_res.text
    doc_id = comp_res.json()["document_id"]

    deadline = time.time() + 20.0
    while time.time() < deadline:
        r = client.get(f"/api/documents/{doc_id}", headers=headers)
        assert r.status_code == 200
        doc = r.json()
        if doc["status"] in ("completed", "failed"):
            return doc
        time.sleep(0.25)
    raise AssertionError(f"Document {doc_id} timed out")


def _make_northstar_pdf_bytes() -> bytes:
    """Creates a realistic multi-table native PDF matching Sample_Invoice_Northstar.pdf."""
    buf = io.BytesIO()
    doc = SimpleDocTemplate(buf, pagesize=letter)
    styles = getSampleStyleSheet()
    story = [
        Paragraph("NORTHSTAR DIGITAL SOLUTIONS PVT. LTD.", styles["Title"]),
        Paragraph("TAX INVOICE", styles["Heading2"]),
        Paragraph("GSTIN: 29ABCDE1234F1Z5", styles["Normal"]),
        Paragraph("Invoice Number: NS-2026-1048", styles["Normal"]),
        Paragraph("Invoice Date: 07 December 2026", styles["Normal"]),
        Paragraph("Due Date: 21 December 2026", styles["Normal"]),
        Paragraph("Email: accounts@example.com", styles["Normal"]),
        Spacer(1, 12),
    ]
    tbl = Table([
        ["Item Description", "Qty", "Rate (INR)", "Line Total"],
        ["Enterprise Analytics License", "1", "4,000.00", "4,000.00"],
        ["Document OCR Processing Pack", "1", "2,500.00", "2,500.00"],
        ["Subtotal", "", "", "6,500.00"],
        ["GST (18%)", "", "", "1,170.00"],
        ["Grand Total", "", "", "7,670.00 INR"],
    ])
    tbl.setStyle(TableStyle([
        ("GRID", (0, 0), (-1, -1), 0.5, colors.grey),
        ("BACKGROUND", (0, 0), (-1, 0), colors.lightgrey),
    ]))
    story.append(tbl)
    doc.build(story)
    return buf.getvalue()


def _make_text_pdf_bytes(text: str) -> bytes:
    doc = pymupdf.open()
    page = doc.new_page()
    page.insert_text((72, 72), text)
    raw = doc.tobytes()
    doc.close()
    return raw


def test_sample_invoice_northstar_pdf_extraction(client: TestClient):
    headers = _register_and_headers(client, "northstar")
    pdf_bytes = _make_northstar_pdf_bytes()
    doc = _upload_and_wait(client, headers, "Sample_Invoice_Northstar.pdf", "application/pdf", pdf_bytes)

    assert doc["status"] == "completed"
    assert doc["category"] == "Invoice"
    assert doc["missing_fields"] == []

    imp = doc["extracted_data"]["important_fields"]
    assert imp["invoice_number"] == "NS-2026-1048"
    assert imp["invoice_date"] == "07 December 2026"
    assert imp["due_date"] == "21 December 2026"
    assert imp["currency"] == "INR"
    assert imp["subtotal"] == "₹6,500.00"
    assert imp["tax_gst"] == "₹1,170.00"
    assert imp["grand_total"] == "₹7,670.00"
    assert imp["primary_amount"] == "₹7,670.00"
    assert imp["primary_amount_numeric"] == 7670.0

    assert "accounts@example.com" in doc["extracted_data"]["contact_info"]["emails"]
    assert len(doc["extracted_data"]["tables"]) >= 1
    assert len(doc["pages"]) == 1 and "NS-2026-1048" in doc["pages"][0]["text"]

    # Field-specific confidence indicators exist and are realistic (never > 0.98)
    fc = doc["extracted_data"]["field_confidence"]
    assert 0.85 <= fc["invoice_number"] <= 0.98
    assert 0.85 <= fc["primary_amount"] <= 0.98
    assert 0.85 <= fc["subtotal"] <= 0.98
    assert 0.85 <= fc["tax_gst"] <= 0.98


def test_indian_formats_dates_and_grand_total_priority(client: TestClient):
    headers = _register_and_headers(client, "indian_fmt")

    # Invoice where first line item (12,500.00) is larger than Grand Total (11,210.00) after discount,
    # uses dd-mm-yyyy & dd/mm/yyyy dates, Rs. & ₹ symbols, and split CGST + SGST.
    inv_text = "\n".join([
        "TAX INVOICE",
        "GSTIN: 29AABCU9603R1ZM",
        "Invoice No: INV-IND-778",
        "Invoice Date: 07-12-2026",
        "Due Date: 21/12/2026",
        "Item 1: Annual Platform Fee - ₹12,500.00",
        "Discount: -₹3,000.00",
        "Subtotal: Rs. 9,500.00",
        "CGST (9%): Rs. 855.00",
        "SGST (9%): Rs. 855.00",
        "Grand Total: ₹11,210.00",
    ])
    doc = _upload_and_wait(
        client,
        headers,
        "indian_invoice_cgst_sgst.pdf",
        "application/pdf",
        _make_text_pdf_bytes(inv_text),
    )
    assert doc["status"] == "completed"
    assert doc["category"] == "Invoice"
    assert doc["missing_fields"] == []

    imp = doc["extracted_data"]["important_fields"]
    assert imp["invoice_number"] == "INV-IND-778"
    assert imp["invoice_date"] == "07-12-2026"
    assert imp["due_date"] == "21/12/2026"
    assert imp["currency"] == "INR"
    assert imp["subtotal"] == "₹9,500.00"
    assert imp["tax_gst"] == "₹1,710.00"
    assert imp["grand_total"] == "₹11,210.00"
    assert imp["primary_amount"] == "₹11,210.00"


def test_edit_extracted_fields_and_rerun_ocr_no_duplicates(client: TestClient):
    headers = _register_and_headers(client, "edit_rerun")
    pdf_bytes = _make_northstar_pdf_bytes()
    doc = _upload_and_wait(client, headers, "Sample_Invoice_Northstar.pdf", "application/pdf", pdf_bytes)
    doc_id = doc["id"]
    orig_conf = doc["confidence_score"]

    # 1. Edit structured fields & save
    edited_extracted = {
        **doc["extracted_data"],
        "important_fields": {
            **doc["extracted_data"]["important_fields"],
            "subtotal": "₹7,000.00",
            "tax_gst": "₹1,260.00",
            "primary_amount": "₹8,260.00",
            "grand_total": "₹8,260.00",
        },
    }
    patch_res = client.patch(
        f"/api/documents/{doc_id}/extracted",
        headers=headers,
        json={"category": "Invoice", "extracted_data": edited_extracted, "comment": "Manual adjustment"},
    )
    assert patch_res.status_code == 200, patch_res.text
    patched = patch_res.json()
    assert patched["extracted_data"]["important_fields"]["primary_amount"] == "₹8,260.00"
    assert patched["extracted_data"]["important_fields"]["primary_amount_numeric"] == 8260.0
    assert patched["confidence_score"] == orig_conf  # Never artificially inflated
    assert len(patched["extracted_data"]["tables"]) >= 1
    assert len(patched["pages"]) == 1

    # 2. Re-run OCR and confirm no duplicate document or duplicate processing job is created
    r1 = client.post(f"/api/documents/{doc_id}/retry?force=true", headers=headers)
    assert r1.status_code == 200, r1.text
    r2 = client.post(f"/api/documents/{doc_id}/retry?force=true", headers=headers)
    assert r2.status_code == 200, r2.text

    deadline = time.time() + 20.0
    refreshed = None
    while time.time() < deadline:
        g = client.get(f"/api/documents/{doc_id}", headers=headers)
        assert g.status_code == 200
        if g.json()["status"] == "completed":
            refreshed = g.json()
            break
        time.sleep(0.25)
    assert refreshed is not None
    assert refreshed["extracted_data"]["important_fields"]["primary_amount"] == "₹7,670.00"
    assert len(refreshed["extracted_data"]["tables"]) >= 1
    assert len(refreshed["pages"]) == 1

    docs_list = client.get("/api/documents", headers=headers).json()
    assert len(docs_list) == 1

    jobs_list = client.get("/api/documents/history/jobs", headers=headers).json()
    jobs_for_doc = [j for j in jobs_list if j["document_id"] == doc_id]
    assert len(jobs_for_doc) == 1
    assert jobs_for_doc[0]["attempts"] >= 2


def test_corrupted_and_incomplete_documents_handled_gracefully(client: TestClient):
    headers = _register_and_headers(client, "err_handling")

    # 1. Corrupted PDF fails cleanly with clear error_message
    corrupt = _upload_and_wait(client, headers, "corrupted_invoice.pdf", "application/pdf", b"%PDF-1.4\ncorrupted-bytes")
    assert corrupt["status"] == "failed"
    assert corrupt["error_message"]
    assert "Unable to open PDF" in corrupt["error_message"]

    # 2. Incomplete invoice (missing invoice number, dates, amount) reports accurate low confidence and missing_fields
    incomplete = _upload_and_wait(
        client,
        headers,
        "incomplete_invoice.pdf",
        "application/pdf",
        _make_text_pdf_bytes("INVOICE\nBill To: Demo Client\nThank you for your business."),
    )
    assert incomplete["status"] == "completed"
    assert incomplete["category"] == "Invoice"
    assert set(incomplete["missing_fields"]) == {"invoice_number", "amount", "dates"}
    assert incomplete["confidence_score"] < 0.5
