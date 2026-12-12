# Stage 1: Build React + Vite production assets
FROM node:22-alpine AS frontend-builder
WORKDIR /app

COPY package.json bun.lock* package-lock.json* ./
RUN npm install

ARG VITE_API_BASE_URL=""
ENV VITE_API_BASE_URL=${VITE_API_BASE_URL}

COPY index.html tsconfig.json vite.config.ts ./
COPY src ./src
RUN npm run build

# Stage 2: Python FastAPI + OCR + Data Science runtime serving dist/ and /api/*
FROM python:3.11-slim AS runtime
WORKDIR /app

RUN apt-get update && apt-get install -y --no-install-recommends \
    tesseract-ocr \
    tesseract-ocr-eng \
    libpq-dev \
    curl \
    && rm -rf /var/lib/apt/lists/*

COPY backend/requirements.txt ./backend/requirements.txt
RUN pip install --no-cache-dir -r backend/requirements.txt

COPY backend ./backend
COPY --from=frontend-builder /app/dist ./dist

RUN mkdir -p /app/storage /app/storage/uploads /app/storage/chunks /app/storage/models /app/storage/exports

ENV PYTHONUNBUFFERED=1 \
    SERVE_FRONTEND=true \
    STORAGE_BACKEND=local \
    LOCAL_STORAGE_DIR=/app/storage \
    PORT=8080

EXPOSE 8080

HEALTHCHECK --interval=30s --timeout=5s --start-period=20s --retries=3 \
  CMD sh -c "curl -sf http://127.0.0.1:${PORT:-8080}/api/health || exit 1"

CMD ["sh", "-c", "exec python3 -m uvicorn backend.main:app --host 0.0.0.0 --port ${PORT:-8080}"]
