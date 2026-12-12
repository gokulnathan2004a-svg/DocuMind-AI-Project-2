import logging
import shutil
from contextlib import asynccontextmanager
from pathlib import Path
from fastapi import FastAPI, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from backend.config import BASE_DIR, settings
from backend.database.session import engine, init_db
from backend.routes import ai_features, analytics_ml, auth, documents, exports, uploads
from backend.workers.task_queue import task_runner


logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s | %(levelname)s | %(name)s | %(message)s",
)
logger = logging.getLogger("documind.api")


@asynccontextmanager
async def lifespan(app: FastAPI):
    init_db()
    recovered = await task_runner.recover_pending_jobs()
    logger.info("DocuMind AI FastAPI backend started (recovered_jobs=%d)", recovered)
    yield
    logger.info("DocuMind AI FastAPI backend shutting down")


app = FastAPI(
    title=settings.APP_NAME,
    version="2.0.0",
    docs_url="/api/docs",
    redoc_url="/api/redoc",
    openapi_url="/api/openapi.json",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origin_list,
    allow_credentials=True,
    allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
    allow_headers=["Authorization", "Content-Type", "X-Chunk-SHA256"],
)


@app.exception_handler(HTTPException)
async def http_exception_handler(request: Request, exc: HTTPException):
    return JSONResponse(
        status_code=exc.status_code,
        content={"error": True, "detail": exc.detail, "path": request.url.path},
        headers=exc.headers,
    )


@app.exception_handler(Exception)
async def unhandled_exception_handler(request: Request, exc: Exception):
    logger.exception("Unhandled error on %s", request.url.path)
    return JSONResponse(
        status_code=500,
        content={"error": True, "detail": "Internal server error occurred.", "path": request.url.path},
    )


@app.api_route("/api/health", methods=["GET", "HEAD"])
def health_check():
    db_ok = True
    try:
        with engine.connect() as conn:
            conn.exec_driver_sql("SELECT 1")
    except Exception:
        db_ok = False
    return {
        "status": "healthy" if db_ok else "degraded",
        "service": "documind-fastapi",
        "database": "connected" if db_ok else "error",
        "database_backend": settings.database_backend,
        "storage_backend": settings.STORAGE_BACKEND,
        "ocr_available": shutil.which("tesseract") is not None,
        "gemini_configured": bool((settings.GEMINI_API_KEY or "").strip()),
        "celery_enabled": bool((settings.REDIS_URL or "").strip()),
    }


app.include_router(auth.router, prefix=settings.API_PREFIX)
app.include_router(uploads.router, prefix=settings.API_PREFIX)
app.include_router(documents.router, prefix=settings.API_PREFIX)
app.include_router(ai_features.router, prefix=settings.API_PREFIX)
app.include_router(analytics_ml.router, prefix=settings.API_PREFIX)
app.include_router(exports.router, prefix=settings.API_PREFIX)


dist_dir = BASE_DIR / "dist"
if settings.SERVE_FRONTEND and dist_dir.exists():
    assets_dir = dist_dir / "assets"
    if assets_dir.exists():
        app.mount("/assets", StaticFiles(directory=str(assets_dir)), name="assets")

    dist_resolved = dist_dir.resolve()

    @app.api_route("/{full_path:path}", methods=["GET", "HEAD"])
    async def serve_spa(full_path: str):
        clean_path = full_path.lstrip("/")
        if clean_path == "api" or clean_path.startswith("api/"):
            raise HTTPException(status_code=404, detail="API endpoint not found.")
        candidate = (dist_dir / clean_path).resolve()
        if clean_path and candidate.exists() and candidate.is_file() and candidate.is_relative_to(dist_resolved):
            return FileResponse(str(candidate))
        return FileResponse(str(dist_dir / "index.html"), headers={"Cache-Control": "no-store"})
