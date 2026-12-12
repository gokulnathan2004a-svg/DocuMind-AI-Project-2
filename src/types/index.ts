export type ModuleId =
  | 'dashboard'
  | 'analytics'
  | 'upload'
  | 'ocr'
  | 'summarise'
  | 'qa'
  | 'multi_chat'
  | 'compare'
  | 'risk'
  | 'review'
  | 'export';

export interface UserProfile {
  id: string;
  email: string;
  full_name: string;
  role: string;
  preferences: {
    theme?: 'light' | 'dark';
    chunk_size_mb?: number;
    parallel_uploads?: number;
    [key: string]: unknown;
  };
  created_at: string;
}

export interface DocumentItem {
  id: string;
  batch_id: string | null;
  filename: string;
  mime_type: string;
  extension: string;
  file_size: number;
  file_sha256: string;
  category: string;
  status: 'queued' | 'processing' | 'completed' | 'failed';
  ocr_used: boolean;
  page_count: number;
  processing_time_ms: number;
  raw_text: string;
  pages: Array<{ page: number; text: string; ocr?: boolean }>;
  extracted_data: {
    title?: string;
    document_type?: string;
    names?: string[];
    dates?: string[];
    amounts?: string[];
    contact_info?: {
      emails?: string[];
      phones?: string[];
      addresses?: string[];
    };
    important_fields?: Record<string, unknown>;
    field_confidence?: Record<string, number>;
    tables?: Array<{ page: number; sheet?: string; rows: string[][] }>;
    key_details?: string[];
    page_references?: Array<{ page: number; char_count: number }>;
    optional_missing_fields?: string[];
    page_evidence?: {
      checked_pages?: number[];
      email_pages?: number[];
      phone_pages?: number[];
    };
  };
  confidence_score: number;
  missing_fields: string[];
  summary: {
    short_summary?: string;
    detailed_summary?: string;
    key_points?: Array<{ point: string; page_ref: string }>;
    important_dates?: Array<{ label: string; date: string; page_ref: string }>;
    important_entities?: string[];
    action_items?: Array<{ action: string; owner: string; page_ref: string }>;
    risks_and_obligations?: Array<{ item: string; page_ref: string }>;
  };
  risk_analysis: {
    overall_risk_level?: 'low' | 'medium' | 'high';
    finding_count?: number;
    findings?: Array<{
      risk_category: string;
      risk_level: 'low' | 'medium' | 'high';
      reason: string;
      source_reference: string;
      evidence?: string;
      recommended_action: string;
      source?: string;
    }>;
    disclaimer?: string;
  };
  review_status: 'pending' | 'approved' | 'rejected' | 'needs_changes';
  reviewed_by: string | null;
  reviewed_at: string | null;
  review_comment: string | null;
  error_message: string | null;
  retry_count: number;
  created_at: string;
  updated_at: string;
}

export interface UploadSession {
  id: string;
  batch_id: string | null;
  filename: string;
  mime_type: string;
  file_size: number;
  file_sha256: string;
  chunk_size: number;
  total_chunks: number;
  received_chunks: number[];
  status: string;
  document_id: string | null;
  duplicate_of_document_id: string | null;
  error_message: string | null;
  created_at: string;
  updated_at: string;
}

export interface LocalUploadTask {
  localId: string;
  batchId: string;
  file?: File;
  filename: string;
  mimeType: string;
  fileSize: number;
  fileSha256: string;
  sessionId?: string;
  documentId?: string;
  duplicateOfId?: string | null;
  chunkSize: number;
  totalChunks: number;
  uploadedChunks: number;
  status: 'hashing' | 'staged' | 'uploading' | 'completing' | 'queued' | 'completed' | 'failed' | 'cancelled' | 'paused_offline';
  attempts: number;
  errorMessage?: string;
  isRetryable?: boolean;
  createdAt: number;
}

export interface ChatCitation {
  document_id: string;
  filename: string;
  page: number;
  snippet: string;
}

export interface ChatMessageItem {
  id: string;
  role: 'user' | 'assistant';
  content: string;
  citations: ChatCitation[];
  created_at: string;
  source?: 'gemini' | 'fallback';
  fallback_used?: boolean;
}

export interface ChatSessionSummary {
  id: string;
  mode: 'single' | 'multi' | 'global';
  title: string;
  document_ids: string[];
  created_at: string;
  updated_at: string;
}

export interface NotificationItem {
  id: string;
  title: string;
  message: string;
  level: string;
  is_read: boolean;
  document_id: string | null;
  created_at: string;
}

export interface ProcessingJobItem {
  id: string;
  document_id: string;
  filename: string;
  job_type: string;
  status: string;
  attempts: number;
  max_attempts: number;
  last_error: string | null;
  created_at: string;
  updated_at: string;
}
