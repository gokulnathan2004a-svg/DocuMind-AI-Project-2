# DocuMind AI — Project 2

Production-oriented full-stack document intelligence platform built with a **React + TypeScript + Vite + Tailwind CSS** frontend and a **Python 3.11 FastAPI + SQLAlchemy + Pandas/Scikit-learn/Plotly + Celery/Redis + Google Gemini** backend.

## Architecture Overview

- **Frontend (`src/`)**: React 19, TypeScript, Vite, Tailwind CSS v4 (Light & Dark themes), `plotly.js-dist-min`, IndexedDB local upload staging, chunked SHA-256 resumable uploader with exponential backoff retry.
- **Backend (`backend/`)**:
  - `main.py` — FastAPI application, CORS, structured logging, health checks (`/api/health`), startup job recovery.
  - `routes/` — Modular REST endpoints for Auth, Resumable Uploads, Documents & Review, AI Features (Summarise, Q&A, Multi-Doc Chat, Comparison, Risk), Analytics & ML, and Exports.
  - `services/` — Multi-format parser & Tesseract OCR (`PyMuPDF`, `pdfplumber`, `python-docx`, `openpyxl`, `python-pptx`, `pytesseract`), Gemini AI client (`google-genai`), Pandas/NumPy/Plotly analytics, deterministic comparison, risk scoring, and ReportLab/OpenPyXL/DOCX export generator.
  - `ml/` — Scikit-learn TF-IDF + Logistic Regression classification, train/test split, confusion matrix, missing-value audit, and duplicate cosine detection.
  - `workers/` — Celery + Redis task queue with durable SQLite/PostgreSQL-backed asyncio fallback runner and startup recovery.

## Local Setup

1. Install frontend dependencies:
   ```bash
   npm install
   ```
2. Install Python dependencies (and ensure `tesseract-ocr` is installed on the system):
   ```bash
   pip install -r backend/requirements.txt
   ```
3. Configure environment variables by copying `.env.example` to `.env` and setting `GEMINI_API_KEY`.
4. Start both the FastAPI backend (port `8000`) and Vite frontend (port `3000`):
   ```bash
   npm run dev
   ```
5. Open `http://localhost:3000`. FastAPI OpenAPI docs are available at `http://localhost:8000/api/docs`.

## Running Automated Tests

```bash
pytest backend/tests -v
```
