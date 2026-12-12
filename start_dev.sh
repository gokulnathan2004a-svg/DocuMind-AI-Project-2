#!/usr/bin/env sh
set -e

# Ensure OS OCR and Python packaging tools exist after container restarts
if ! command -v tesseract >/dev/null 2>&1 || ! python3 -m venv --help >/dev/null 2>&1; then
  if command -v apt-get >/dev/null 2>&1; then
    apt-get update -qq && apt-get install -y -qq --no-install-recommends python3-pip python3-venv tesseract-ocr tesseract-ocr-eng libpq-dev >/dev/null 2>&1 || true
  fi
fi

# Prefer persistent project virtualenv so backend dependencies survive base image resets
PY_BIN="python3"
if [ -x ".venv/bin/python" ]; then
  PY_BIN=".venv/bin/python"
fi

if ! "$PY_BIN" -c "import fastapi, uvicorn, pymupdf, pytesseract, sklearn, pandas, sqlalchemy" >/dev/null 2>&1; then
  if [ ! -x ".venv/bin/python" ]; then
    python3 -m venv .venv 2>/dev/null || true
    if [ -x ".venv/bin/python" ]; then
      PY_BIN=".venv/bin/python"
    fi
  fi
  if [ "$PY_BIN" = ".venv/bin/python" ]; then
    "$PY_BIN" -m pip install -q -r backend/requirements.txt
  else
    "$PY_BIN" -m pip install --break-system-packages -q -r backend/requirements.txt
  fi
fi

# Stop any prior uvicorn process cleanly
pkill -f "uvicorn backend.main:app" 2>/dev/null || true
sleep 0.2

# Start Python FastAPI backend on port 8001
"$PY_BIN" -m uvicorn backend.main:app --host 127.0.0.1 --port 8001 --log-level info &
BACKEND_PID=$!

cleanup() {
  kill "$BACKEND_PID" 2>/dev/null || true
}
trap cleanup EXIT INT TERM

# Wait for FastAPI to become healthy before starting Vite proxy
i=1
while [ "$i" -le 30 ]; do
  if curl -sf http://127.0.0.1:8001/api/health >/dev/null 2>&1; then
    break
  fi
  if ! kill -0 "$BACKEND_PID" 2>/dev/null; then
    echo "ERROR: FastAPI backend exited unexpectedly on port 8001." >&2
    exit 1
  fi
  sleep 0.4
  i=$((i + 1))
done

# Start Vite dev server on port 3000 (frontend build & dev tooling only)
exec npx vite --port=3000 --host=0.0.0.0
