import hashlib
import time
from unittest.mock import patch

from fastapi import HTTPException
from fastapi.testclient import TestClient
import pymupdf

from backend.config import Settings
from backend.main import app
from backend.services.gemini_service import gemini_service


def test_database_url_normalization_and_cors_sanitization():
    s1 = Settings(
        DATABASE_URL="postgres://user:pass@db.example.com:5432/documind",
        APP_URL="https://app.documind.example/",
        CORS_ORIGINS="https://app.documind.example/, https://admin.documind.example/ , *",
    )
    assert s1.resolved_database_url == "postgresql+psycopg2://user:pass@db.example.com:5432/documind"
    assert s1.database_backend == "postgresql"
    assert "*" not in s1.cors_origin_list
    assert s1.cors_origin_list == [
        "https://app.documind.example",
        "https://admin.documind.example",
    ]

    s2 = Settings(DATABASE_URL="postgresql://user:pass@db.example.com:5432/documind")
    assert s2.resolved_database_url == "postgresql+psycopg2://user:pass@db.example.com:5432/documind"

    s3 = Settings(DATABASE_URL="")
    assert s3.database_backend == "sqlite"
    assert s3.resolved_database_url.startswith("sqlite:///")


def test_health_endpoint_and_api_404_not_swallowed():
    with TestClient(app) as client:
        health = client.get("/api/health")
        assert health.status_code == 200
        body = health.json()
        assert body["status"] == "healthy"
        assert body["database"] == "connected"
        assert body["database_backend"] in ("sqlite", "postgresql")
        assert body["storage_backend"] == "local"
        assert body["ocr_available"] is True
        assert "GEMINI_API_KEY" not in str(body)

        head_health = client.head("/api/health")
        assert head_health.status_code == 200

        not_found = client.get("/api/does-not-exist-route")
        assert not_found.status_code == 404


def test_multistage_dockerfile_and_start_port_binding():
    from pathlib import Path

    root = Path(__file__).resolve().parent.parent.parent
    dockerfile = (root / "Dockerfile").read_text(encoding="utf-8")
    assert "FROM node:22-bookworm-slim" in dockerfile
    assert "FROM python:3.11-slim" in dockerfile
    assert "tesseract-ocr" in dockerfile
    assert "COPY --from=frontend-builder /app/dist ./dist" in dockerfile
    assert "0.0.0.0 --port ${PORT" in dockerfile

    pkg_raw = (root / "package.json").read_text(encoding="utf-8")
    assert "0.0.0.0 --port ${PORT" in pkg_raw
    assert ":-3000" not in pkg_raw

    import json

    pkg = json.loads(pkg_raw)
    esbuild_spec = pkg["devDependencies"]["esbuild"]
    assert esbuild_spec.startswith("^0.27.") or esbuild_spec.startswith("^0.28.")
    assert "RUN npm ci" in dockerfile
    assert "--force" not in dockerfile and "--legacy-peer-deps" not in dockerfile
    lock_path = root / "package-lock.json"
    assert lock_path.is_file()
    lock_packages = json.loads(lock_path.read_text(encoding="utf-8")).get("packages", {})
    for native_pkg in (
        "node_modules/@rolldown/binding-linux-x64-gnu",
        "node_modules/@rolldown/binding-linux-x64-musl",
        "node_modules/@rolldown/binding-linux-arm64-gnu",
    ):
        assert native_pkg in lock_packages, f"Missing {native_pkg} in package-lock.json"
        assert lock_packages[native_pkg].get("resolved"), f"Missing resolved URL for {native_pkg}"


def test_render_nginx_and_compose_hardening():
    from pathlib import Path

    root = Path(__file__).resolve().parent.parent.parent

    root_render = (root / "render.yaml").read_text(encoding="utf-8")
    infra_render = (root / "infrastructure" / "render.yaml").read_text(encoding="utf-8")
    assert root_render == infra_render
    assert "dockerfilePath: ./Dockerfile" in root_render
    assert "healthCheckPath: /api/health" in root_render
    assert "plan: free" in root_render
    assert "SERVE_FRONTEND" in root_render

    nginx_conf = (root / "infrastructure" / "nginx.conf").read_text(encoding="utf-8")
    assert "proxy_read_timeout 300s;" in nginx_conf
    assert "proxy_send_timeout 300s;" in nginx_conf
    assert "proxy_request_buffering off;" in nginx_conf
    assert "proxy_buffering off;" in nginx_conf
    assert 'Cache-Control "no-store"' in nginx_conf

    compose = (root / "infrastructure" / "docker-compose.yml").read_text(encoding="utf-8")
    assert "http://localhost," in compose
    assert compose.count("STORAGE_BACKEND: local") >= 2
    assert compose.count("LOCAL_STORAGE_DIR: /app/storage") >= 2
    assert "AUTH_SECRET: ${AUTH_SECRET:-}" in compose
    assert "backend:\n        condition: service_healthy" in compose

    df_back = (root / "infrastructure" / "Dockerfile.backend").read_text(encoding="utf-8")
    df_front = (root / "infrastructure" / "Dockerfile.frontend").read_text(encoding="utf-8")
    assert "HEALTHCHECK" in df_back and "/api/health" in df_back
    assert "STORAGE_BACKEND=local" in df_back
    assert "HEALTHCHECK" in df_front and "127.0.0.1:80/" in df_front
    assert "FROM node:22-bookworm-slim" in df_front
    assert "RUN npm ci" in df_front
    assert "--force" not in df_front and "--legacy-peer-deps" not in df_front


def test_project_zip_includes_root_dockerfile_and_deployment_files():
    import io
    import zipfile

    with TestClient(app) as client:
        email = f"zipprod_{int(time.time() * 1000)}@example.com"
        reg = client.post(
            "/api/auth/register",
            json={"email": email, "full_name": "Zip Prod Tester", "password": "Password123!"},
        )
        assert reg.status_code == 201
        headers = {"Authorization": f"Bearer {reg.json()['access_token']}"}
        res = client.get("/api/exports/project-zip", headers=headers)
        assert res.status_code == 200
        zf = zipfile.ZipFile(io.BytesIO(res.content))
        names = set(zf.namelist())
        for expected in (
            "Dockerfile",
            ".dockerignore",
            "package.json",
            "package-lock.json",
            "bun.lock",
            "render.yaml",
            "DEPLOYMENT.md",
            "backend/main.py",
            "src/App.tsx",
            "infrastructure/Dockerfile.backend",
            "infrastructure/Dockerfile.frontend",
            "infrastructure/docker-compose.yml",
            "infrastructure/nginx.conf",
            "infrastructure/render.yaml",
        ):
            assert expected in names, f"Missing {expected} from root of downloadable project ZIP"
        assert ".env" not in names
        assert not any(n.startswith("DocuMind-AI-Project-2/") for n in names)

    import tempfile
    from pathlib import Path
    from backend.routes.exports import build_project_zip_bytes

    with tempfile.TemporaryDirectory() as tmpdir:
        tmp_root = Path(tmpdir)
        (tmp_root / "package.json").write_text("{}", encoding="utf-8")
        try:
            build_project_zip_bytes(tmp_root)
            raise AssertionError("Expected HTTPException when root Dockerfile is missing")
        except HTTPException as exc:
            assert exc.status_code == 500
            assert "Dockerfile" in exc.detail


def test_summarize_allow_fallback_returns_document_grounded_summary_on_429():
    doc = pymupdf.open()
    page = doc.new_page()
    page.insert_text(
        (72, 72),
        "INVOICE\nInvoice Number: NS-2026-9090\nInvoice Date: 08 December 2026\n"
        "Due Date: 22 December 2026\nGrand Total: 9,440.00 INR\nClient: Acme Corp",
    )
    pdf_bytes = doc.tobytes()
    doc.close()

    with TestClient(app) as client:
        email = f"prodready_{int(time.time() * 1000)}@example.com"
        reg = client.post(
            "/api/auth/register",
            json={"email": email, "full_name": "Prod Tester", "password": "Password123!"},
        )
        assert reg.status_code == 201
        headers = {"Authorization": f"Bearer {reg.json()['access_token']}"}

        sess = client.post(
            "/api/uploads/sessions",
            headers=headers,
            json={
                "filename": "prod_invoice.pdf",
                "mime_type": "application/pdf",
                "file_size": len(pdf_bytes),
                "file_sha256": hashlib.sha256(pdf_bytes).hexdigest(),
                "chunk_size": 65536,
                "batch_id": "prod-check",
            },
        ).json()
        client.put(
            f"/api/uploads/sessions/{sess['id']}/chunks/0",
            headers={**headers, "X-Chunk-SHA256": hashlib.sha256(pdf_bytes).hexdigest()},
            content=pdf_bytes,
        )
        with patch.object(
            gemini_service,
            "enrich_extraction",
            side_effect=HTTPException(status_code=429, detail="Quota exhausted", headers={"X-Gemini-Error-Type": "quota_exhausted"}),
        ):
            comp = client.post(f"/api/uploads/sessions/{sess['id']}/complete?allow_duplicate=true", headers=headers)
            assert comp.status_code == 200
            doc_id = comp.json()["document_id"]
            deadline = time.time() + 15.0
            while time.time() < deadline:
                d = client.get(f"/api/documents/{doc_id}", headers=headers).json()
                if d["status"] in ("completed", "failed"):
                    break
                time.sleep(0.2)

        with patch.object(
            gemini_service,
            "summarize_document",
            side_effect=HTTPException(
                status_code=429,
                detail="Gemini quota exhausted",
                headers={"Retry-After": "30", "X-Gemini-Error-Type": "quota_exhausted"},
            ),
        ):
            # Default behavior preserves 429
            default_res = client.post("/api/ai/summarize", headers=headers, json={"document_id": doc_id, "force_refresh": False})
            assert default_res.status_code == 429

            # Explicit fallback option produces grounded deterministic summary
            fb_res = client.post(
                "/api/ai/summarize",
                headers=headers,
                json={"document_id": doc_id, "force_refresh": True, "allow_fallback": True},
            )
            assert fb_res.status_code == 200
            fb_json = fb_res.json()
            assert fb_json["source"] == "fallback"
            assert fb_json["fallback_used"] is True
            assert "Document-based fallback summary" in fb_json["summary"]["short_summary"]
            assert "NS-2026-9090" in fb_json["summary"]["detailed_summary"]
