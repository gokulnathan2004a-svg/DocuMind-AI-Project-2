import uuid
from datetime import datetime, timezone
from sqlalchemy import (
    Column,
    String,
    Integer,
    Float,
    Boolean,
    Text,
    DateTime,
    ForeignKey,
    JSON,
)
from sqlalchemy.orm import relationship
from backend.database.session import Base


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


def new_uuid() -> str:
    return str(uuid.uuid4())


class User(Base):
    __tablename__ = "users"

    id = Column(String(36), primary_key=True, default=new_uuid)
    email = Column(String(255), unique=True, index=True, nullable=False)
    full_name = Column(String(255), nullable=False)
    role = Column(String(50), default="user", nullable=False)
    password_hash = Column(String(255), nullable=False)
    salt = Column(String(128), nullable=False)
    preferences_json = Column(JSON, default=dict, nullable=False)
    created_at = Column(DateTime(timezone=True), default=utcnow, nullable=False)

    documents = relationship("Document", back_populates="owner", cascade="all, delete-orphan")


class UploadSession(Base):
    __tablename__ = "upload_sessions"

    id = Column(String(36), primary_key=True, default=new_uuid)
    user_id = Column(String(36), ForeignKey("users.id", ondelete="CASCADE"), index=True, nullable=False)
    batch_id = Column(String(64), index=True, nullable=True)
    filename = Column(String(512), nullable=False)
    mime_type = Column(String(255), nullable=False)
    file_size = Column(Integer, nullable=False)
    file_sha256 = Column(String(128), index=True, nullable=False)
    chunk_size = Column(Integer, nullable=False)
    total_chunks = Column(Integer, nullable=False)
    received_chunks_json = Column(JSON, default=list, nullable=False)
    status = Column(String(32), default="initiated", index=True, nullable=False)
    document_id = Column(String(36), nullable=True)
    error_message = Column(Text, nullable=True)
    created_at = Column(DateTime(timezone=True), default=utcnow, nullable=False)
    updated_at = Column(DateTime(timezone=True), default=utcnow, onupdate=utcnow, nullable=False)


class Document(Base):
    __tablename__ = "documents"

    id = Column(String(36), primary_key=True, default=new_uuid)
    user_id = Column(String(36), ForeignKey("users.id", ondelete="CASCADE"), index=True, nullable=False)
    batch_id = Column(String(64), index=True, nullable=True)
    filename = Column(String(512), nullable=False)
    stored_path = Column(String(1024), nullable=False)
    mime_type = Column(String(255), nullable=False)
    extension = Column(String(32), nullable=False)
    file_size = Column(Integer, nullable=False)
    file_sha256 = Column(String(128), index=True, nullable=False)
    category = Column(String(64), default="Other documents", index=True, nullable=False)
    status = Column(String(32), default="queued", index=True, nullable=False)
    ocr_used = Column(Boolean, default=False, nullable=False)
    page_count = Column(Integer, default=1, nullable=False)
    processing_time_ms = Column(Integer, default=0, nullable=False)

    raw_text = Column(Text, default="", nullable=False)
    pages_json = Column(JSON, default=list, nullable=False)
    extracted_data_json = Column(JSON, default=dict, nullable=False)
    confidence_score = Column(Float, default=0.0, nullable=False)
    missing_fields_json = Column(JSON, default=list, nullable=False)

    summary_json = Column(JSON, default=dict, nullable=False)
    risk_analysis_json = Column(JSON, default=dict, nullable=False)

    review_status = Column(String(32), default="pending", index=True, nullable=False)
    reviewed_by = Column(String(255), nullable=True)
    reviewed_at = Column(DateTime(timezone=True), nullable=True)
    review_comment = Column(Text, nullable=True)

    error_message = Column(Text, nullable=True)
    retry_count = Column(Integer, default=0, nullable=False)
    created_at = Column(DateTime(timezone=True), default=utcnow, nullable=False)
    updated_at = Column(DateTime(timezone=True), default=utcnow, onupdate=utcnow, nullable=False)

    owner = relationship("User", back_populates="documents")


class ProcessingJob(Base):
    __tablename__ = "processing_jobs"

    id = Column(String(36), primary_key=True, default=new_uuid)
    document_id = Column(String(36), ForeignKey("documents.id", ondelete="CASCADE"), index=True, nullable=False)
    user_id = Column(String(36), ForeignKey("users.id", ondelete="CASCADE"), index=True, nullable=False)
    job_type = Column(String(64), default="document_pipeline", nullable=False)
    status = Column(String(32), default="pending", index=True, nullable=False)
    attempts = Column(Integer, default=0, nullable=False)
    max_attempts = Column(Integer, default=3, nullable=False)
    last_error = Column(Text, nullable=True)
    celery_task_id = Column(String(128), nullable=True)
    created_at = Column(DateTime(timezone=True), default=utcnow, nullable=False)
    updated_at = Column(DateTime(timezone=True), default=utcnow, onupdate=utcnow, nullable=False)


class ChatSession(Base):
    __tablename__ = "chat_sessions"

    id = Column(String(36), primary_key=True, default=new_uuid)
    user_id = Column(String(36), ForeignKey("users.id", ondelete="CASCADE"), index=True, nullable=False)
    mode = Column(String(32), default="single", index=True, nullable=False)
    title = Column(String(255), default="New Conversation", nullable=False)
    document_ids_json = Column(JSON, default=list, nullable=False)
    created_at = Column(DateTime(timezone=True), default=utcnow, nullable=False)
    updated_at = Column(DateTime(timezone=True), default=utcnow, onupdate=utcnow, nullable=False)

    messages = relationship("ChatMessage", back_populates="session", cascade="all, delete-orphan")


class ChatMessage(Base):
    __tablename__ = "chat_messages"

    id = Column(String(36), primary_key=True, default=new_uuid)
    session_id = Column(String(36), ForeignKey("chat_sessions.id", ondelete="CASCADE"), index=True, nullable=False)
    role = Column(String(32), nullable=False)
    content = Column(Text, nullable=False)
    citations_json = Column(JSON, default=list, nullable=False)
    created_at = Column(DateTime(timezone=True), default=utcnow, nullable=False)

    session = relationship("ChatSession", back_populates="messages")


class ComparisonReport(Base):
    __tablename__ = "comparison_reports"

    id = Column(String(36), primary_key=True, default=new_uuid)
    user_id = Column(String(36), ForeignKey("users.id", ondelete="CASCADE"), index=True, nullable=False)
    document_ids_json = Column(JSON, default=list, nullable=False)
    diff_data_json = Column(JSON, default=dict, nullable=False)
    ai_interpretation_json = Column(JSON, default=dict, nullable=False)
    created_at = Column(DateTime(timezone=True), default=utcnow, nullable=False)


class AuditLog(Base):
    __tablename__ = "audit_logs"

    id = Column(String(36), primary_key=True, default=new_uuid)
    user_id = Column(String(36), ForeignKey("users.id", ondelete="CASCADE"), index=True, nullable=False)
    document_id = Column(String(36), index=True, nullable=True)
    action = Column(String(128), nullable=False)
    details_json = Column(JSON, default=dict, nullable=False)
    ip_address = Column(String(64), nullable=True)
    created_at = Column(DateTime(timezone=True), default=utcnow, nullable=False)


class Notification(Base):
    __tablename__ = "notifications"

    id = Column(String(36), primary_key=True, default=new_uuid)
    user_id = Column(String(36), ForeignKey("users.id", ondelete="CASCADE"), index=True, nullable=False)
    title = Column(String(255), nullable=False)
    message = Column(Text, nullable=False)
    level = Column(String(32), default="info", nullable=False)
    is_read = Column(Boolean, default=False, nullable=False)
    document_id = Column(String(36), nullable=True)
    created_at = Column(DateTime(timezone=True), default=utcnow, nullable=False)


class MLModelRecord(Base):
    __tablename__ = "ml_models"

    id = Column(String(36), primary_key=True, default=new_uuid)
    user_id = Column(String(36), ForeignKey("users.id", ondelete="CASCADE"), index=True, nullable=False)
    model_name = Column(String(128), nullable=False)
    target_type = Column(String(64), nullable=False)
    status = Column(String(32), default="untrained", nullable=False)
    metrics_json = Column(JSON, default=dict, nullable=False)
    confusion_matrix_json = Column(JSON, default=dict, nullable=False)
    feature_count = Column(Integer, default=0, nullable=False)
    sample_count = Column(Integer, default=0, nullable=False)
    artifact_path = Column(String(512), nullable=True)
    trained_at = Column(DateTime(timezone=True), default=utcnow, nullable=False)
