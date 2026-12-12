import os
import secrets
from pathlib import Path
from typing import List
from pydantic_settings import BaseSettings, SettingsConfigDict


BASE_DIR = Path(__file__).resolve().parent.parent


def _default_secret() -> str:
    env_val = os.getenv("AUTH_SECRET", "").strip()
    if env_val:
        return env_val
    storage_root = Path(os.getenv("LOCAL_STORAGE_DIR", str(BASE_DIR / "storage")))
    secret_file = storage_root / ".jwt_secret"
    secret_file.parent.mkdir(parents=True, exist_ok=True)
    if secret_file.exists():
        stored = secret_file.read_text(encoding="utf-8").strip()
        if stored:
            return stored
    generated = secrets.token_hex(32)
    secret_file.write_text(generated, encoding="utf-8")
    return generated


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=str(BASE_DIR / ".env"),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    APP_NAME: str = "DocuMind AI — Project 2"
    API_PREFIX: str = "/api"
    GEMINI_API_KEY: str = os.getenv("GEMINI_API_KEY", "")
    GEMINI_MODEL: str = "gemini-4-hydrogen"
    APP_URL: str = os.getenv("APP_URL", "http://localhost:3000")

    DATABASE_URL: str = os.getenv("DATABASE_URL", "")
    REDIS_URL: str = os.getenv("REDIS_URL", "")
    AUTH_SECRET: str = _default_secret()
    TOKEN_EXPIRY_HOURS: int = 24

    STORAGE_BACKEND: str = os.getenv("STORAGE_BACKEND", "local")
    LOCAL_STORAGE_DIR: str = os.getenv("LOCAL_STORAGE_DIR", str(BASE_DIR / "storage"))
    S3_BUCKET: str = os.getenv("S3_BUCKET", "")
    S3_ENDPOINT_URL: str = os.getenv("S3_ENDPOINT_URL", "")
    S3_ACCESS_KEY_ID: str = os.getenv("S3_ACCESS_KEY_ID", "")
    S3_SECRET_ACCESS_KEY: str = os.getenv("S3_SECRET_ACCESS_KEY", "")

    MAX_FILE_SIZE_MB: int = int(os.getenv("MAX_FILE_SIZE_MB", "50"))
    MAX_BATCH_FILES: int = int(os.getenv("MAX_BATCH_FILES", "100"))
    DEFAULT_CHUNK_SIZE_BYTES: int = int(os.getenv("DEFAULT_CHUNK_SIZE_BYTES", str(1024 * 1024)))
    WORKER_CONCURRENCY: int = int(os.getenv("WORKER_CONCURRENCY", "4"))

    CORS_ORIGINS: str = os.getenv(
        "CORS_ORIGINS",
        "http://localhost:3000,http://127.0.0.1:3000",
    )
    SERVE_FRONTEND: bool = os.getenv("SERVE_FRONTEND", "false").lower() == "true"

    @property
    def resolved_database_url(self) -> str:
        raw = self.DATABASE_URL.strip()
        if raw:
            if raw.startswith("postgres://"):
                return "postgresql+psycopg2://" + raw[len("postgres://"):]
            if raw.startswith("postgresql://"):
                return "postgresql+psycopg2://" + raw[len("postgresql://"):]
            return raw
        db_path = Path(self.LOCAL_STORAGE_DIR) / "documind.db"
        db_path.parent.mkdir(parents=True, exist_ok=True)
        return f"sqlite:///{db_path}"

    @property
    def database_backend(self) -> str:
        return "postgresql" if self.resolved_database_url.startswith("postgresql") else "sqlite"

    @property
    def cors_origin_list(self) -> List[str]:
        origins: List[str] = []
        for raw in self.CORS_ORIGINS.split(","):
            cleaned = raw.strip().rstrip("/")
            if cleaned and cleaned != "*" and cleaned not in origins:
                origins.append(cleaned)
        for candidate in (self.APP_URL, os.getenv("RENDER_EXTERNAL_URL", "")):
            origin = (candidate or "").strip().rstrip("/")
            if origin and origin != "*" and origin not in origins:
                origins.append(origin)
        return origins


settings = Settings()
Path(settings.LOCAL_STORAGE_DIR).mkdir(parents=True, exist_ok=True)
(Path(settings.LOCAL_STORAGE_DIR) / "uploads").mkdir(parents=True, exist_ok=True)
(Path(settings.LOCAL_STORAGE_DIR) / "chunks").mkdir(parents=True, exist_ok=True)
(Path(settings.LOCAL_STORAGE_DIR) / "models").mkdir(parents=True, exist_ok=True)
(Path(settings.LOCAL_STORAGE_DIR) / "exports").mkdir(parents=True, exist_ok=True)
