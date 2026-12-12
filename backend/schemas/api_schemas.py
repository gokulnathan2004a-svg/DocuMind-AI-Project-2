from datetime import datetime
from typing import Any, Dict, List, Optional
from pydantic import BaseModel, EmailStr, Field


class RegisterRequest(BaseModel):
    email: EmailStr
    full_name: str = Field(..., min_length=2, max_length=120)
    password: str = Field(..., min_length=8, max_length=128)


class LoginRequest(BaseModel):
    email: EmailStr
    password: str = Field(..., min_length=1, max_length=128)


class UserProfileOut(BaseModel):
    id: str
    email: str
    full_name: str
    role: str
    preferences: Dict[str, Any] = Field(default_factory=dict)
    created_at: datetime


class AuthResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"
    user: UserProfileOut


class PreferencesUpdateRequest(BaseModel):
    full_name: Optional[str] = Field(default=None, min_length=2, max_length=120)
    preferences: Dict[str, Any] = Field(default_factory=dict)


class UploadSessionCreate(BaseModel):
    filename: str = Field(..., min_length=1, max_length=512)
    mime_type: str = Field(..., min_length=1, max_length=255)
    file_size: int = Field(..., gt=0)
    file_sha256: str = Field(..., min_length=16, max_length=128)
    chunk_size: int = Field(default=1048576, ge=65536, le=10485760)
    batch_id: Optional[str] = Field(default=None, max_length=64)


class UploadSessionOut(BaseModel):
    id: str
    batch_id: Optional[str]
    filename: str
    mime_type: str
    file_size: int
    file_sha256: str
    chunk_size: int
    total_chunks: int
    received_chunks: List[int]
    status: str
    document_id: Optional[str] = None
    duplicate_of_document_id: Optional[str] = None
    error_message: Optional[str] = None
    created_at: datetime
    updated_at: datetime


class DocumentOut(BaseModel):
    id: str
    batch_id: Optional[str]
    filename: str
    mime_type: str
    extension: str
    file_size: int
    file_sha256: str
    category: str
    status: str
    ocr_used: bool
    page_count: int
    processing_time_ms: int
    raw_text: str
    pages: List[Dict[str, Any]]
    extracted_data: Dict[str, Any]
    confidence_score: float
    missing_fields: List[str]
    summary: Dict[str, Any]
    risk_analysis: Dict[str, Any]
    review_status: str
    reviewed_by: Optional[str]
    reviewed_at: Optional[datetime]
    review_comment: Optional[str]
    error_message: Optional[str]
    retry_count: int
    created_at: datetime
    updated_at: datetime


class ExtractedUpdateRequest(BaseModel):
    category: Optional[str] = None
    extracted_data: Dict[str, Any]
    comment: Optional[str] = Field(default=None, max_length=1000)


class ReviewDecisionRequest(BaseModel):
    decision: str = Field(..., pattern="^(approved|rejected|needs_changes)$")
    comment: Optional[str] = Field(default=None, max_length=2000)
    updated_extracted_data: Optional[Dict[str, Any]] = None


class SummaryRequest(BaseModel):
    document_id: str
    force_refresh: bool = False
    allow_fallback: bool = False


class ChatRequest(BaseModel):
    session_id: Optional[str] = None
    mode: str = Field(default="single", pattern="^(single|multi|global)$")
    document_ids: List[str] = Field(default_factory=list)
    message: str = Field(..., min_length=1, max_length=4000)
    current_route: Optional[str] = None


class ComparisonRequest(BaseModel):
    document_ids: List[str] = Field(..., min_length=2, max_length=6)


class ExportRequest(BaseModel):
    export_type: str = Field(
        ...,
        pattern="^(extracted_data|invoice_details|comparison|summary|analytics|risk_report|processing_history)$",
    )
    format: str = Field(..., pattern="^(pdf|xlsx|csv|json|docx)$")
    document_ids: List[str] = Field(default_factory=list)
    comparison_id: Optional[str] = None


class MLTrainRequest(BaseModel):
    target_type: str = Field(default="category", pattern="^(category|risk_level)$")
    test_size: float = Field(default=0.25, ge=0.1, le=0.5)
