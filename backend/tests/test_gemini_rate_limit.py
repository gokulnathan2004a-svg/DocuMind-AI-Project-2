import hashlib
import json
import logging
import threading
import time
from types import SimpleNamespace
from unittest.mock import patch

from fastapi import HTTPException
from fastapi.testclient import TestClient
import pymupdf
import pytest

from backend.main import app
from backend.services.gemini_service import (
    GeminiService,
    _extract_retry_after_seconds,
    _is_quota_exhausted_error,
    _sanitize_for_log,
    gemini_service,
)


class Mock429Error(Exception):
    def __init__(self, message: str, headers: dict | None = None, status_code: int = 429):
        super().__init__(message)
        self.status_code = status_code
        self.response = SimpleNamespace(headers=headers or {})


@pytest.fixture(autouse=True)
def reset_gemini_singleton():
    gemini_service.reset_state()
    yield
    gemini_service.reset_state()


def test_retry_after_parsing_and_log_sanitization():
    err_hdr = Mock429Error("429 Too Many Requests", headers={"Retry-After": "14"})
    assert _extract_retry_after_seconds(err_hdr) == 14.0

    err_txt = Exception("RESOURCE_EXHAUSTED: Please retry in 23.4s. retryDelay: '23s'")
    assert _extract_retry_after_seconds(err_txt) == 23.4

    assert _is_quota_exhausted_error(Exception("429 You exceeded your current quota, please check your plan and billing details")) is True
    assert _is_quota_exhausted_error(Exception("429 Rate limit exceeded: requests per minute limit reached")) is False

    sanitized = _sanitize_for_log("Failed with key AIzaSyAbCdEfGhIjKlMnOpQrStUvWxYz123456 on upstream")
    assert "AIzaSyAbCd" not in sanitized
    assert "[REDACTED]" in sanitized


def test_temporary_rate_limit_retries_with_backoff_then_recovers():
    svc = GeminiService()
    calls = {"count": 0}
    sleeps: list[float] = []

    class FakeModels:
        def generate_content(self, **kwargs):
            calls["count"] += 1
            if calls["count"] < 3:
                raise Mock429Error("429 Rate limit exceeded: requests per minute", headers={"Retry-After": "1"})
            return SimpleNamespace(text='{"short_summary":"Recovered summary"}')

    fake_client = SimpleNamespace(models=FakeModels())

    with patch.object(svc, "_get_client", return_value=fake_client), patch(
        "backend.services.gemini_service.time.sleep", side_effect=lambda s: sleeps.append(s)
    ):
        raw = svc._call_with_retry("test prompt", max_retries=2, operation="summarize", dedup_key="sum:doc1")

    assert json.loads(raw)["short_summary"] == "Recovered summary"
    assert calls["count"] == 3
    assert len(sleeps) == 2
    assert sleeps[1] >= sleeps[0]


def test_long_retry_after_surfaces_429_without_blocking():
    svc = GeminiService()
    calls = {"count": 0}

    class FakeModels:
        def generate_content(self, **kwargs):
            calls["count"] += 1
            raise Mock429Error("429 Too many requests per minute", headers={"Retry-After": "25"})

    fake_client = SimpleNamespace(models=FakeModels())

    with patch.object(svc, "_get_client", return_value=fake_client), patch(
        "backend.services.gemini_service.time.sleep"
    ) as mock_sleep:
        with pytest.raises(HTTPException) as exc_info:
            svc._call_with_retry("prompt", max_retries=2, operation="summarize", dedup_key="sum:doc2")

    assert exc_info.value.status_code == 429
    assert exc_info.value.headers["Retry-After"] == "25"
    assert exc_info.value.headers["X-Gemini-Error-Type"] == "rate_limit"
    assert calls["count"] == 1
    mock_sleep.assert_not_called()


def test_quota_exhausted_does_not_retry_repeatedly_and_sets_cooldown(caplog):
    svc = GeminiService()
    calls = {"count": 0}

    class FakeModels:
        def generate_content(self, **kwargs):
            calls["count"] += 1
            raise Mock429Error(
                "429 RESOURCE_EXHAUSTED: You exceeded your current quota (limit: 0). Key AIzaSecretFakeKey1234567890",
                headers={"Retry-After": "45"},
            )

    fake_client = SimpleNamespace(models=FakeModels())

    with caplog.at_level(logging.WARNING, logger="documind.gemini"):
        with patch.object(svc, "_get_client", return_value=fake_client):
            with pytest.raises(HTTPException) as first_exc:
                svc._call_with_retry("prompt", max_retries=2, operation="summarize", dedup_key="sum:doc3")
            # Immediate second call should be rejected by active cooldown without touching SDK
            with pytest.raises(HTTPException) as second_exc:
                svc._call_with_retry("prompt", max_retries=2, operation="summarize", dedup_key="sum:doc3")

    assert calls["count"] == 1
    assert first_exc.value.status_code == 429
    assert first_exc.value.headers["X-Gemini-Error-Type"] == "quota_exhausted"
    assert first_exc.value.headers["Retry-After"] == "45"
    assert second_exc.value.status_code == 429
    assert second_exc.value.headers["X-Gemini-Error-Type"] == "quota_exhausted"
    assert "AIzaSecretFakeKey" not in caplog.text


def test_duplicate_inflight_requests_prevented():
    svc = GeminiService()
    entered = threading.Event()
    release = threading.Event()

    class FakeModels:
        def generate_content(self, **kwargs):
            entered.set()
            release.wait(timeout=3.0)
            return SimpleNamespace(text='{"short_summary":"Done"}')

    fake_client = SimpleNamespace(models=FakeModels())
    results: list = []

    def worker_one():
        results.append(svc._call_with_retry("p", max_retries=0, operation="summarize", dedup_key="summarize:same-doc"))

    with patch.object(svc, "_get_client", return_value=fake_client):
        t = threading.Thread(target=worker_one)
        t.start()
        assert entered.wait(timeout=2.0)

        with pytest.raises(HTTPException) as dup_exc:
            svc._call_with_retry("p", max_retries=0, operation="summarize", dedup_key="summarize:same-doc")

        release.set()
        t.join(timeout=2.0)

    assert dup_exc.value.status_code == 429
    assert dup_exc.value.headers["X-Gemini-Error-Type"] == "duplicate_in_flight"
    assert len(results) == 1


def _make_invoice_pdf_bytes() -> bytes:
    doc = pymupdf.open()
    page = doc.new_page()
    page.insert_text(
        (72, 72),
        "INVOICE\nInvoice Number: NS-2026-8801\nInvoice Date: 07 December 2026\n"
        "Due Date: 21 December 2026\nGrand Total: 7,670.00 INR\nEmail: billing@northstar.test",
    )
    buf = doc.tobytes()
    doc.close()
    return buf


def test_summarize_route_429_and_deterministic_extraction_resilience():
    with TestClient(app) as client:
        email = f"ratelimit_{int(time.time() * 1000)}@example.com"
        reg = client.post(
            "/api/auth/register",
            json={"email": email, "full_name": "Rate Limit Tester", "password": "Password123!"},
        )
        assert reg.status_code == 201
        headers = {"Authorization": f"Bearer {reg.json()['access_token']}"}

        pdf_bytes = _make_invoice_pdf_bytes()
        sess = client.post(
            "/api/uploads/sessions",
            headers=headers,
            json={
                "filename": "northstar_rate_limit.pdf",
                "mime_type": "application/pdf",
                "file_size": len(pdf_bytes),
                "file_sha256": hashlib.sha256(pdf_bytes).hexdigest(),
                "chunk_size": 65536,
                "batch_id": "rl-test",
            },
        ).json()
        client.put(
            f"/api/uploads/sessions/{sess['id']}/chunks/0",
            headers={**headers, "X-Chunk-SHA256": hashlib.sha256(pdf_bytes).hexdigest()},
            content=pdf_bytes,
        )

        # Even if Gemini rate-limits during background enrichment, deterministic extraction MUST complete cleanly
        with patch.object(
            gemini_service,
            "enrich_extraction",
            side_effect=HTTPException(
                status_code=429,
                detail="Gemini rate limit",
                headers={"Retry-After": "12", "X-Gemini-Error-Type": "rate_limit"},
            ),
        ):
            comp = client.post(f"/api/uploads/sessions/{sess['id']}/complete?allow_duplicate=true", headers=headers)
            assert comp.status_code == 200
            doc_id = comp.json()["document_id"]

            doc = None
            deadline = time.time() + 15.0
            while time.time() < deadline:
                r = client.get(f"/api/documents/{doc_id}", headers=headers)
                assert r.status_code == 200
                doc = r.json()
                if doc["status"] in ("completed", "failed"):
                    break
                time.sleep(0.2)

        assert doc is not None
        assert doc["status"] == "completed"
        assert doc["category"] == "Invoice"
        assert doc["extracted_data"]["important_fields"]["invoice_number"] == "NS-2026-8801"

        # Now test /api/ai/summarize handling a real upstream quota/rate-limit error cleanly
        with patch.object(
            gemini_service,
            "summarize_document",
            side_effect=HTTPException(
                status_code=429,
                detail="Gemini API quota is currently exhausted (retry available in 30s).",
                headers={"Retry-After": "30", "X-Gemini-Error-Type": "quota_exhausted"},
            ),
        ):
            sum_err = client.post("/api/ai/summarize", headers=headers, json={"document_id": doc_id, "force_refresh": False})
        assert sum_err.status_code == 429
        assert sum_err.headers["Retry-After"] == "30"
        assert sum_err.headers["X-Gemini-Error-Type"] == "quota_exhausted"
        assert "quota" in sum_err.json()["detail"].lower()

        # And when Gemini succeeds, summary persists cleanly
        mock_summary = {
            "short_summary": "Invoice NS-2026-8801 totals 7,670.00 INR due 21 December 2026.",
            "detailed_summary": "Structured invoice issued on 07 December 2026 for 7,670.00 INR.",
            "key_points": [{"point": "Grand total 7,670.00 INR", "page_ref": "Page 1"}],
            "important_dates": [{"label": "Due Date", "date": "21 December 2026", "page_ref": "Page 1"}],
            "important_entities": ["Northstar"],
            "action_items": [],
            "risks_and_obligations": [],
        }
        with patch.object(gemini_service, "summarize_document", return_value=mock_summary):
            sum_ok = client.post("/api/ai/summarize", headers=headers, json={"document_id": doc_id, "force_refresh": False})
        assert sum_ok.status_code == 200
        assert sum_ok.json()["summary"]["short_summary"] == mock_summary["short_summary"]
