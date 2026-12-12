import hashlib
import logging
import os
import time
from types import SimpleNamespace
from unittest.mock import patch

from fastapi import HTTPException
from fastapi.testclient import TestClient
import pymupdf
import pytest

from backend.main import app
from backend.services.fallback_qa_service import (
    FALLBACK_LABEL,
    NOT_FOUND_MESSAGE,
    build_deterministic_qa_answer,
)
from backend.services.gemini_service import gemini_service


def _make_sample_invoice_doc(include_due_date: bool = True, split_total_line: bool = False):
    important_fields = {
        "invoice_number": "NS-2026-1048",
        "invoice_date": "07 December 2026",
        "subtotal": "₹6,500.00",
        "tax_gst": "₹1,170.00",
        "grand_total": "₹7,670.00",
        "primary_amount": "₹7,670.00",
        "currency": "INR",
        "po_number": "PO-7741",
    }
    if include_due_date:
        important_fields["due_date"] = "21 December 2026"

    page1_lines = [
        "NORTHSTAR DIGITAL SOLUTIONS PVT. LTD.",
        "TAX INVOICE",
        "GSTIN: 29ABCDE1234F1Z5",
        "Invoice Number: NS-2026-1048",
        "Invoice Date: 07 December 2026",
    ]
    if include_due_date:
        page1_lines.append("Due Date: 21 December 2026")
    page1_lines.extend([
        "Email: accounts@example.com",
        "Enterprise Analytics License",
    ])
    if split_total_line:
        page1_lines.extend([
            "Subtotal",
            "6,500.00",
            "GST (18%)",
            "1,170.00",
            "Grand Total",
            "7,670.00 INR",
        ])
    else:
        page1_lines.extend([
            "Subtotal: 6,500.00 INR",
            "GST (18%): 1,170.00 INR",
            "Grand Total: 7,670.00 INR",
        ])
    raw_text = "\n".join(page1_lines)

    return SimpleNamespace(
        id="doc-inv-1",
        filename="Sample_Invoice_Northstar.pdf",
        category="Invoice",
        raw_text=raw_text,
        pages_json=[{"page": 1, "text": raw_text}],
        extracted_data_json={
            "title": "NORTHSTAR DIGITAL SOLUTIONS PVT. LTD.",
            "important_fields": important_fields,
            "dates": ["07 December 2026"] + (["21 December 2026"] if include_due_date else []),
            "amounts": ["₹6,500.00", "₹1,170.00", "₹7,670.00"],
            "contact_info": {
                "emails": ["accounts@example.com"],
                "phones": [],
                "addresses": [],
            },
            "tables": [],
            "key_details": page1_lines[:6],
        },
    )


def _make_invoice_with_bank_account():
    doc = _make_sample_invoice_doc(include_due_date=True)
    page2_text = (
        "REMITTANCE & PAYMENT INSTRUCTIONS\n"
        "Bank Name: HDFC Bank\n"
        "Bank Account Number: 004512349876\n"
        "IFSC Code: HDFC0000123\n"
    )
    doc.pages_json = [doc.pages_json[0], {"page": 2, "text": page2_text}]
    doc.raw_text = doc.raw_text + "\n\n" + page2_text
    return doc


def _make_multipage_agreement_doc():
    page1 = (
        "MASTER SERVICE AGREEMENT\n"
        "Effective Date: 01 November 2026\n"
        "Between Northstar Labs and Acme Enterprise.\n"
        "Scope: Enterprise document automation platform."
    )
    page2 = (
        "SECTION 8: TERMINATION AND SLA\n"
        "Either party may terminate this agreement with 30 days prior written notice.\n"
        "Confidentiality obligations survive for 5 years after expiration.\n"
        "Cloud Hosting Fee: 2,400.00 USD per month."
    )
    return SimpleNamespace(
        id="doc-agr-1",
        filename="Master_Service_Agreement.pdf",
        category="Agreement",
        raw_text=f"{page1}\n\n{page2}",
        pages_json=[{"page": 1, "text": page1}, {"page": 2, "text": page2}],
        extracted_data_json={
            "title": "Master Service Agreement",
            "important_fields": {"primary_amount": "2,400.00 USD", "currency": "USD"},
            "dates": ["01 November 2026"],
            "amounts": ["2,400.00 USD"],
            "contact_info": {"emails": [], "phones": [], "addresses": []},
            "tables": [
                {
                    "page": 2,
                    "headers": ["Service", "Monthly Fee"],
                    "rows": [["Cloud Hosting Fee", "2,400.00 USD"]],
                }
            ],
            "key_details": ["Effective Date: 01 November 2026"],
        },
    )


def test_regression_bank_account_number_absent_never_returns_invoice_number():
    doc = _make_sample_invoice_doc(include_due_date=True)

    bank_queries = [
        "What is the bank account number mentioned in this invoice?",
        "What is the bank account number?",
        "What is the account number in this document?",
        "Give me the IBAN or bank account no",
    ]
    for q in bank_queries:
        res = build_deterministic_qa_answer(q, [doc])
        assert res["supported"] is False, f"Expected unsupported for '{q}', got {res}"
        assert res["citations"] == []
        assert res["answer"] == NOT_FOUND_MESSAGE
        assert "NS-2026-1048" not in res["answer"]
        assert "accounts@example.com" not in res["answer"]


def test_bank_account_number_returned_only_when_explicitly_supported_by_evidence():
    # Even if important_fields had an unverified bank_account_number absent from text, reject it
    doc_unverified = _make_sample_invoice_doc(include_due_date=True)
    doc_unverified.extracted_data_json["important_fields"]["bank_account_number"] = "999988887777"
    unverified_res = build_deterministic_qa_answer("What is the bank account number?", [doc_unverified])
    assert unverified_res["supported"] is False
    assert unverified_res["answer"] == NOT_FOUND_MESSAGE

    # When explicitly present on Page 2, return exact bank account number + Page 2 evidence
    doc_verified = _make_invoice_with_bank_account()
    verified_res = build_deterministic_qa_answer("What is the bank account number mentioned in this invoice?", [doc_verified])
    assert verified_res["supported"] is True
    assert verified_res["answer"].startswith(FALLBACK_LABEL)
    assert "004512349876" in verified_res["answer"]
    assert "NS-2026-1048" not in verified_res["answer"]
    assert verified_res["citations"][0]["page"] == 2
    assert "004512349876" in verified_res["citations"][0]["snippet"]


def test_fallback_service_invoice_number_due_date_grand_total_and_edited_fields():
    doc = _make_sample_invoice_doc(include_due_date=True, split_total_line=True)

    inv_res = build_deterministic_qa_answer("What is the invoice number mentioned in this invoice?", [doc])
    assert inv_res["supported"] is True
    assert inv_res["answer"].startswith(FALLBACK_LABEL)
    assert "NS-2026-1048" in inv_res["answer"]
    assert inv_res["citations"][0]["page"] == 1
    assert "Invoice Number: NS-2026-1048" in inv_res["citations"][0]["snippet"]

    due_res = build_deterministic_qa_answer("What is the invoice due date?", [doc])
    assert due_res["supported"] is True
    assert "21 December 2026" in due_res["answer"]
    assert due_res["citations"][0]["page"] == 1
    assert "Due Date: 21 December 2026" in due_res["citations"][0]["snippet"]

    gt_res = build_deterministic_qa_answer("What is the grand total of this invoice?", [doc])
    assert gt_res["supported"] is True
    assert "₹7,670.00" in gt_res["answer"]
    assert gt_res["citations"][0]["page"] == 1
    assert "Grand Total" in gt_res["citations"][0]["snippet"]
    assert "7,670.00 INR" in gt_res["citations"][0]["snippet"]

    gst_res = build_deterministic_qa_answer("How much GST is charged?", [doc])
    assert gst_res["supported"] is True
    assert "₹1,170.00" in gst_res["answer"]

    custom_res = build_deterministic_qa_answer("What is the po number?", [doc])
    assert custom_res["supported"] is True
    assert "PO-7741" in custom_res["answer"]


def test_fallback_service_multipage_text_and_tables():
    doc = _make_multipage_agreement_doc()

    term_res = build_deterministic_qa_answer("What is the termination notice period?", [doc])
    assert term_res["supported"] is True
    assert term_res["answer"].startswith(FALLBACK_LABEL)
    assert "30 days prior written notice" in term_res["answer"]
    assert any(c["page"] == 2 and "30 days" in c["snippet"] for c in term_res["citations"])

    tbl_res = build_deterministic_qa_answer("What is the cloud hosting fee?", [doc])
    assert tbl_res["supported"] is True
    assert "2,400.00 USD" in tbl_res["answer"]
    assert any(c["page"] == 2 for c in tbl_res["citations"])


def test_fallback_service_never_guesses_missing_information():
    doc = _make_sample_invoice_doc(include_due_date=False)

    missing_questions = [
        "What is the passport number?",
        "Who is the CEO of Northstar?",
        "What is the due date?",
        "What is the warranty period?",
        "What is the license number?",
        "What is the bank account number mentioned in this invoice?",
    ]
    for q in missing_questions:
        res = build_deterministic_qa_answer(q, [doc])
        assert res["supported"] is False, f"Expected unsupported for: {q}, got {res}"
        assert res["citations"] == []
        assert res["answer"] == NOT_FOUND_MESSAGE


def _make_two_page_invoice_pdf() -> bytes:
    doc = pymupdf.open()
    p1 = doc.new_page()
    p1.insert_text(
        (72, 72),
        "NORTHSTAR DIGITAL SOLUTIONS PVT. LTD.\n"
        "TAX INVOICE\n"
        "GSTIN: 29ABCDE1234F1Z5\n"
        "Invoice Number: NS-2026-1048\n"
        "Invoice Date: 07 December 2026\n"
        "Due Date: 21 December 2026\n"
        "Email: accounts@example.com\n"
        "Subtotal: 6,500.00 INR\n"
        "GST (18%): 1,170.00 INR\n"
        "Grand Total: 7,670.00 INR\n",
    )
    p2 = doc.new_page()
    p2.insert_text(
        (72, 72),
        "TERMS AND CONDITIONS\n"
        "Late payments incur a 2% monthly penalty after 30 days.\n"
        "Governing Law: Courts in Bengaluru, India.\n",
    )
    buf = doc.tobytes()
    doc.close()
    return buf


def _upload_and_complete(client: TestClient, headers: dict, filename: str, content: bytes) -> dict:
    sess = client.post(
        "/api/uploads/sessions",
        headers=headers,
        json={
            "filename": filename,
            "mime_type": "application/pdf",
            "file_size": len(content),
            "file_sha256": hashlib.sha256(content).hexdigest(),
            "chunk_size": 65536,
            "batch_id": "qa-fallback-test",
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

    deadline = time.time() + 15.0
    while time.time() < deadline:
        r = client.get(f"/api/documents/{doc_id}", headers=headers)
        assert r.status_code == 200
        doc = r.json()
        if doc["status"] in ("completed", "failed"):
            return doc
        time.sleep(0.2)
    raise AssertionError("Document processing timed out")


def test_qa_endpoint_primary_gemini_and_automatic_429_quota_fallback(caplog):
    with TestClient(app) as client:
        email = f"qa_fallback_{int(time.time() * 1000)}@example.com"
        reg = client.post(
            "/api/auth/register",
            json={"email": email, "full_name": "QA Tester", "password": "Password123!"},
        )
        assert reg.status_code == 201
        headers = {"Authorization": f"Bearer {reg.json()['access_token']}"}

        pdf_bytes = _make_two_page_invoice_pdf()
        with patch.object(
            gemini_service,
            "enrich_extraction",
            side_effect=HTTPException(
                status_code=429,
                detail="Quota exhausted",
                headers={"Retry-After": "30", "X-Gemini-Error-Type": "quota_exhausted"},
            ),
        ):
            doc = _upload_and_complete(client, headers, "Sample_Invoice_Northstar_QA.pdf", pdf_bytes)

        assert doc["status"] == "completed"
        doc_id = doc["id"]

        # 1. Primary Gemini path succeeds when Gemini is available
        gemini_payload = {
            "answer": "The invoice number is NS-2026-1048 and the grand total is 7,670.00 INR [Sample_Invoice_Northstar_QA.pdf, Page 1].",
            "supported": True,
            "citations": [
                {
                    "document_id": doc_id,
                    "filename": "Sample_Invoice_Northstar_QA.pdf",
                    "page": 1,
                    "snippet": "Grand Total: 7,670.00 INR",
                }
            ],
        }
        with patch.object(gemini_service, "answer_qa", return_value=gemini_payload):
            primary_res = client.post(
                "/api/ai/qa",
                headers=headers,
                json={"mode": "single", "document_ids": [doc_id], "message": "What is the grand total?"},
            )
        assert primary_res.status_code == 200
        pj = primary_res.json()
        assert pj["source"] == "gemini"
        assert pj["fallback_used"] is False
        assert pj["fallback_reason"] is None
        assert "7,670.00 INR" in pj["answer"]
        session_id = pj["session_id"]

        # 2. Gemini 429 quota exhaustion -> exact invoice number, due date, and grand total answers with Page 1 citations
        with caplog.at_level(logging.WARNING, logger="documind.qa"):
            with patch.object(
                gemini_service,
                "answer_qa",
                side_effect=HTTPException(
                    status_code=429,
                    detail="Gemini API quota exhausted.",
                    headers={"Retry-After": "45", "X-Gemini-Error-Type": "quota_exhausted"},
                ),
            ):
                fb_inv_gt = client.post(
                    "/api/ai/qa",
                    headers=headers,
                    json={
                        "session_id": session_id,
                        "mode": "single",
                        "document_ids": [doc_id],
                        "message": "What is the invoice number and grand total?",
                    },
                )
                fb_due = client.post(
                    "/api/ai/qa",
                    headers=headers,
                    json={
                        "session_id": session_id,
                        "mode": "single",
                        "document_ids": [doc_id],
                        "message": "What is the invoice due date?",
                    },
                )
                fb_bank_missing = client.post(
                    "/api/ai/qa",
                    headers=headers,
                    json={
                        "session_id": session_id,
                        "mode": "single",
                        "document_ids": [doc_id],
                        "message": "What is the bank account number mentioned in this invoice?",
                    },
                )

        assert fb_inv_gt.status_code == 200
        fj = fb_inv_gt.json()
        assert fj["source"] == "fallback"
        assert fj["fallback_used"] is True
        assert fj["fallback_reason"] == "quota_exhausted"
        assert fj["supported"] is True
        assert FALLBACK_LABEL in fj["answer"]
        assert "NS-2026-1048" in fj["answer"]
        assert "7,670.00" in fj["answer"]
        assert len(fj["citations"]) >= 2
        assert all(c["page"] == 1 and c["snippet"] for c in fj["citations"])
        assert any("7,670.00 INR" in c["snippet"] for c in fj["citations"])

        assert fb_due.status_code == 200
        fdj = fb_due.json()
        assert fdj["fallback_used"] is True
        assert fdj["supported"] is True
        assert "21 December 2026" in fdj["answer"]
        assert fdj["citations"][0]["page"] == 1

        # Bank account number is absent in Northstar invoice -> MUST return exact NOT_FOUND_MESSAGE, NEVER NS-2026-1048
        assert fb_bank_missing.status_code == 200
        fbj = fb_bank_missing.json()
        assert fbj["source"] == "fallback"
        assert fbj["fallback_used"] is True
        assert fbj["supported"] is False
        assert fbj["citations"] == []
        assert fbj["answer"] == NOT_FOUND_MESSAGE
        assert "NS-2026-1048" not in fbj["answer"]

        # 3. Page 2 passage retrieval works on temporary unavailability (503)
        with patch.object(
            gemini_service,
            "answer_qa",
            side_effect=HTTPException(status_code=503, detail="Gemini temporarily unavailable"),
        ):
            p2_res = client.post(
                "/api/ai/qa",
                headers=headers,
                json={
                    "session_id": session_id,
                    "mode": "single",
                    "document_ids": [doc_id],
                    "message": "What is the penalty for late payments?",
                },
            )
        assert p2_res.status_code == 200
        p2j = p2_res.json()
        assert p2j["fallback_used"] is True
        assert p2j["supported"] is True
        assert "2% monthly penalty" in p2j["answer"]
        assert any(c["page"] == 2 for c in p2j["citations"])

        # 4. Missing information during quota exhaustion must return exact NOT_FOUND_MESSAGE
        with patch.object(
            gemini_service,
            "answer_qa",
            side_effect=HTTPException(
                status_code=429,
                detail="Gemini API quota exhausted.",
                headers={"X-Gemini-Error-Type": "quota_exhausted"},
            ),
        ):
            nf_res = client.post(
                "/api/ai/qa",
                headers=headers,
                json={
                    "session_id": session_id,
                    "mode": "single",
                    "document_ids": [doc_id],
                    "message": "What is the passport number?",
                },
            )
        assert nf_res.status_code == 200
        nfj = nf_res.json()
        assert nfj["fallback_used"] is True
        assert nfj["supported"] is False
        assert nfj["citations"] == []
        assert nfj["answer"] == NOT_FOUND_MESSAGE

        # 5. User-edited extracted fields are immediately used by deterministic fallback
        updated_ext = dict(doc["extracted_data"])
        updated_imp = dict(updated_ext["important_fields"])
        updated_imp["grand_total"] = "8,500.00 INR"
        updated_imp["po_number"] = "PO-9911"
        updated_ext["important_fields"] = updated_imp
        patch_res = client.patch(
            f"/api/documents/{doc_id}/extracted",
            headers=headers,
            json={"category": "Invoice", "extracted_data": updated_ext},
        )
        assert patch_res.status_code == 200

        with patch.object(
            gemini_service,
            "answer_qa",
            side_effect=HTTPException(
                status_code=429,
                detail="Gemini API quota exhausted.",
                headers={"X-Gemini-Error-Type": "quota_exhausted"},
            ),
        ):
            edit_res = client.post(
                "/api/ai/qa",
                headers=headers,
                json={
                    "session_id": session_id,
                    "mode": "single",
                    "document_ids": [doc_id],
                    "message": "What is the grand total?",
                },
            )
        assert edit_res.status_code == 200
        assert "8,500.00 INR" in edit_res.json()["answer"]

        # 6. Persisted chat session preserves fallback label & citations and exposes no API keys
        sess_res = client.get(f"/api/ai/chat/sessions/{session_id}", headers=headers)
        assert sess_res.status_code == 200
        msgs = sess_res.json()["messages"]
        assistant_msgs = [m for m in msgs if m["role"] == "assistant"]
        assert len(assistant_msgs) == 7
        assert any(FALLBACK_LABEL in m["content"] and len(m["citations"]) > 0 for m in assistant_msgs)

        secret_key = os.getenv("GEMINI_API_KEY", "")
        if secret_key:
            assert secret_key not in sess_res.text
            assert secret_key not in caplog.text
        assert "AIza" not in sess_res.text
        assert "AIza" not in caplog.text
