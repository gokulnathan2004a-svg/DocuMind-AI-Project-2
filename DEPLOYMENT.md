# Deployment Guide — DocuMind AI (Project 2)

## Why AI Studio Built-in Publish Fails for Python + Node Apps

Google AI Studio's built-in **Publish** action deploys apps inside a **Node.js-only Cloud Run container** (`npm run build` + `npm start`) that does **not** include `python3`, `pip` dependencies (`fastapi`, `uvicorn`, `pymupdf`, `pytesseract`, `pandas`, `scikit-learn`), or `tesseract-ocr`, and does not build a custom user `Dockerfile`. Running `python3 -m uvicorn` inside that Node.js container produces `sh: 1: python3: not found (exit 127)`.

Because DocuMind AI uses a **Python FastAPI + OCR + Data Science** backend together with a **React + Vite** frontend, deploy using the unified multi-stage `./Dockerfile` on Render (`./render.yaml`), Google Cloud Run (`gcloud run deploy --source .`), or Docker Compose (`infrastructure/docker-compose.yml`).

## Package Lockfile Note

The repository uses `bun.lock` for local workspace package tracking. Both `./Dockerfile` and `infrastructure/Dockerfile.frontend` copy `package.json bun.lock* package-lock.json* ./` and install dependencies via `npm install`, so a separate `package-lock.json` is not required and is intentionally omitted to avoid conflicting lockfiles.

## Required Environment Variables

| Variable | Description |
| --- | --- |
| `GEMINI_API_KEY` | Server-side Google Gemini API key (never expose to frontend; deterministic fallbacks cover Q&A, Comparison, Risk, and optional Summary if omitted or quota-limited) |
| `PORT` | Injected automatically by Cloud Run / Render (`0.0.0.0:${PORT}`, never hardcoded) |
| `APP_URL` | Public HTTPS URL where the application is hosted |
| `DATABASE_URL` | PostgreSQL SQLAlchemy connection URI (`postgres://`, `postgresql://`, or `postgresql+psycopg2://` normalized automatically; falls back to SQLite `./storage/documind.db` when omitted) |
| `REDIS_URL` | Optional Redis broker/backend URL (`redis://...`) for Celery workers (`infrastructure/docker-compose.yml`); built-in durable asyncio runner runs when omitted |
| `AUTH_SECRET` | Random 32+ byte secret for JWT HS256 signing (set in `.env` or auto-generated consistently via shared `/app/storage/.jwt_secret`) |
| `CORS_ORIGINS` | Comma-separated allowed HTTPS/HTTP origins (`RENDER_EXTERNAL_URL`, `APP_URL`, `http://localhost`, `http://localhost:80`, `http://localhost:3000`) |
| `STORAGE_BACKEND` | `local` paired with persistent volume at `LOCAL_STORAGE_DIR` (S3 fields `S3_BUCKET`, `S3_ENDPOINT_URL`, `S3_ACCESS_KEY_ID`, `S3_SECRET_ACCESS_KEY` require an S3 adapter in `backend/utils/storage.py`) |
| `LOCAL_STORAGE_DIR` | Filesystem path for uploads, models, and exports (default `./storage`, `/app/storage` in Docker) |
| `SERVE_FRONTEND` | `true` in the unified container (`./Dockerfile`) so FastAPI serves `dist/` and `/api/*` on `0.0.0.0:${PORT}` |

## Option 1: Render Blueprint (`./render.yaml`, Free Tier Ready)

1. Push this repository (excluding `.env` and `storage/`) to GitHub.
2. In Render, choose **New + -> Blueprint**; Render auto-detects the root `/render.yaml` (`infrastructure/render.yaml` is kept synchronized).
3. Provide `GEMINI_API_KEY` in the Render dashboard. Render builds `./Dockerfile` on `plan: free` (`documind-ai`) and connects automatically to `documind-postgres` (`plan: free`).
4. **Tier Notes & Limitations:** Render Free PostgreSQL expires after 30 days (or set `DATABASE_URL` to a free external Neon/Supabase database). Free Render web services have ephemeral local storage across restarts; persistent disk mounts (`/app/storage`) require upgrading `documind-ai` to a paid Starter plan.
5. Verify `/api/health` returns `{"status": "healthy", "database": "connected", "ocr_available": true}`.

## Option 2: Google Cloud Run via Multi-Stage `./Dockerfile`

The root `./Dockerfile` builds React/Vite (`node:22-alpine`), installs `tesseract-ocr` + `backend/requirements.txt` (`python:3.11-slim`), copies `dist/`, and starts `python3 -m uvicorn backend.main:app --host 0.0.0.0 --port ${PORT:-8080}`.

```bash
gcloud run deploy documind-ai \
  --source . \
  --platform managed \
  --region asia-east1 \
  --allow-unauthenticated \
  --set-env-vars "SERVE_FRONTEND=true,STORAGE_BACKEND=local,LOCAL_STORAGE_DIR=/app/storage" \
  --set-secrets "GEMINI_API_KEY=GEMINI_API_KEY:latest,AUTH_SECRET=AUTH_SECRET:latest,DATABASE_URL=DATABASE_URL:latest"
```

Attach an external PostgreSQL database (`DATABASE_URL` via Neon, Supabase, or Cloud SQL) so users, documents, and audit logs persist across Cloud Run revisions.

## Option 3: Docker Compose (`infrastructure/docker-compose.yml`)

Full local/self-hosted stack with PostgreSQL, Redis, FastAPI backend (`infrastructure/Dockerfile.backend`), Celery worker, Nginx frontend (`infrastructure/Dockerfile.frontend` + `infrastructure/nginx.conf`), and shared `pgdata` / `doc_storage` volumes:

```bash
cp .env.example .env
# Recommended: populate GEMINI_API_KEY and AUTH_SECRET (e.g. openssl rand -hex 32) in .env
docker compose -f infrastructure/docker-compose.yml up --build -d
```

- `backend` starts and passes `/api/health` before `worker` and `frontend` start, guaranteeing shared `/app/storage/.jwt_secret` creation if `AUTH_SECRET` is omitted.
- `infrastructure/nginx.conf` sets `300s` proxy timeouts, disables request/response buffering on `/api/` for chunked uploads and exports, and serves `index.html` with `Cache-Control: no-store`.
- Note: Actual `docker build` / `docker compose build` verification requires a host with Docker installed.

## Database Schema Initialization

SQLAlchemy initializes tables automatically on FastAPI startup via `init_db()` in `backend/database/session.py` and recovers interrupted queued/processing jobs via `task_runner.recover_pending_jobs()`.
