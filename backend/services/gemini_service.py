from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
import json
import logging
import random
import re
import threading
import time
from typing import Any, Dict, List, Optional
from fastapi import HTTPException, status
from google import genai
from google.genai import types

from backend.config import settings


logger = logging.getLogger("documind.gemini")

RETRYABLE_KEYWORDS = (
    "429",
    "500",
    "502",
    "503",
    "504",
    "resource_exhausted",
    "too many requests",
    "rate limit",
    "unavailable",
    "timeout",
    "temporarily",
)

QUOTA_EXHAUSTED_MARKERS = (
    "exceeded your current quota",
    "quota exceeded",
    "quota has been exhausted",
    "quota_limit",
    "quota metric",
    "limit: 0",
    "check your plan",
    "billing details",
    "insufficient quota",
    "daily limit",
    "per_day",
    "perday",
    "free_tier",
    "free_tier_requests",
    "generate_content_free_tier",
)

TRANSIENT_RATE_MARKERS = (
    "requests per minute",
    "tokens per minute",
    "rate limit",
    "rate_limit",
    "too many requests",
    "per minute",
    "rpm",
    "tpm",
)

RETRY_AFTER_TEXT_RE = re.compile(
    r"(?:retry\s*(?:after|in)|retrydelay['\"]?\s*[:=]\s*['\"]?)\s*(\d+(?:\.\d+)?)\s*s?",
    re.IGNORECASE,
)


def _sanitize_for_log(text: str) -> str:
    api_key = (settings.GEMINI_API_KEY or "").strip()
    cleaned = str(text or "")
    if api_key and api_key in cleaned:
        cleaned = cleaned.replace(api_key, "[REDACTED]")
    cleaned = re.sub(r"AIza[0-9A-Za-z_-]{10,}", "[REDACTED]", cleaned)
    return cleaned[:400]


def _parse_retry_after_header(raw_value: Any) -> Optional[float]:
    if raw_value is None:
        return None
    val = str(raw_value).strip()
    if not val:
        return None
    try:
        secs = float(val)
        return max(1.0, secs)
    except ValueError:
        pass
    try:
        dt = parsedate_to_datetime(val)
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        delta = (dt - datetime.now(timezone.utc)).total_seconds()
        return max(1.0, delta)
    except Exception:
        return None


def _extract_retry_after_seconds(exc: Exception) -> Optional[float]:
    # 1. Inspect HTTP response headers attached by SDK / httpx / requests
    for attr in ("response", "http_response"):
        resp = getattr(exc, attr, None)
        headers = getattr(resp, "headers", None)
        if headers:
            for key in ("Retry-After", "retry-after"):
                parsed = _parse_retry_after_header(headers.get(key))
                if parsed is not None:
                    return parsed

    direct_headers = getattr(exc, "headers", None)
    if direct_headers:
        for key in ("Retry-After", "retry-after"):
            parsed = _parse_retry_after_header(direct_headers.get(key))
            if parsed is not None:
                return parsed

    # 2. Fallback: extract Google API retryDelay / "Please retry in Xs" hints
    m = RETRY_AFTER_TEXT_RE.search(str(exc))
    if m:
        try:
            return max(1.0, float(m.group(1)))
        except ValueError:
            pass
    return None


def _is_rate_limit_or_quota_error(exc: Exception) -> bool:
    code = getattr(exc, "status_code", None) or getattr(exc, "code", None)
    if code == 429:
        return True
    err_str = str(exc).lower()
    return "429" in err_str or "resource_exhausted" in err_str or "too many requests" in err_str or "quota" in err_str


def _is_quota_exhausted_error(exc: Exception) -> bool:
    err_str = str(exc).lower()
    hard_quota_hints = (
        "limit: 0",
        "billing",
        "exceeded your current quota",
        "daily limit",
        "per_day",
        "perday",
        "free_tier",
        "quota_limit",
        "quota metric",
    )
    if any(h in err_str for h in hard_quota_hints):
        return True
    if any(t in err_str for t in TRANSIENT_RATE_MARKERS):
        return False
    return any(marker in err_str for marker in QUOTA_EXHAUSTED_MARKERS)


class GeminiService:
    def __init__(self) -> None:
        self._client: Optional[genai.Client] = None
        self._rate_limited_until: float = 0.0
        self._quota_exhausted_until: float = 0.0
        self._lock = threading.Lock()
        self._inflight_ops: set[str] = set()

    def reset_state(self) -> None:
        with self._lock:
            self._rate_limited_until = 0.0
            self._quota_exhausted_until = 0.0
            self._inflight_ops.clear()

    def _get_client(self) -> genai.Client:
        api_key = (settings.GEMINI_API_KEY or "").strip()
        if not api_key:
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail="GEMINI_API_KEY is not configured on the server. Set GEMINI_API_KEY in Settings > Secrets.",
            )
        if self._client is None:
            self._client = genai.Client(
                api_key=api_key,
                http_options=types.HttpOptions(headers={"User-Agent": "aistudio-build"}),
            )
        return self._client

    def _raise_429(self, error_type: str, retry_after_s: int, operation: str) -> None:
        cooldown = max(1, int(round(retry_after_s)))
        if error_type == "quota_exhausted":
            detail = (
                f"Gemini API quota is currently exhausted (retry available in {cooldown}s). "
                "Please verify your API plan or billing quota in Google AI Studio. "
                "Document upload, OCR, and deterministic extraction remain available."
            )
        else:
            detail = (
                f"Gemini API temporary rate limit reached. Please retry in {cooldown} seconds. "
                "Deterministic extraction and non-AI workspace tools remain available."
            )
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail=detail,
            headers={
                "Retry-After": str(cooldown),
                "X-Gemini-Error-Type": error_type,
                "X-Gemini-Operation": operation,
            },
        )

    def _call_with_retry(
        self,
        contents: Any,
        system_instruction: Optional[str] = None,
        response_mime_type: Optional[str] = None,
        max_retries: int = 2,
        operation: str = "generate",
        dedup_key: Optional[str] = None,
    ) -> str:
        now = time.time()
        with self._lock:
            if now < self._quota_exhausted_until:
                rem = int(max(1, round(self._quota_exhausted_until - now)))
                logger.warning("Gemini call skipped (%s): quota cooldown active (%ds remaining)", operation, rem)
                self._raise_429("quota_exhausted", rem, operation)
            if now < self._rate_limited_until:
                rem = int(max(1, round(self._rate_limited_until - now)))
                logger.warning("Gemini call skipped (%s): rate-limit cooldown active (%ds remaining)", operation, rem)
                self._raise_429("rate_limit", rem, operation)
            if dedup_key:
                if dedup_key in self._inflight_ops:
                    logger.info("Duplicate Gemini request prevented for %s (%s)", operation, dedup_key)
                    raise HTTPException(
                        status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                        detail=f"A Gemini {operation} request for this document is already in progress. Please wait.",
                        headers={
                            "Retry-After": "5",
                            "X-Gemini-Error-Type": "duplicate_in_flight",
                            "X-Gemini-Operation": operation,
                        },
                    )
                self._inflight_ops.add(dedup_key)

        try:
            client = self._get_client()
            config_kwargs: Dict[str, Any] = {}
            if system_instruction:
                config_kwargs["system_instruction"] = system_instruction
            if response_mime_type:
                config_kwargs["response_mime_type"] = response_mime_type

            config = types.GenerateContentConfig(**config_kwargs) if config_kwargs else None

            last_exc: Optional[Exception] = None
            for attempt in range(max_retries + 1):
                try:
                    response = client.models.generate_content(
                        model=settings.GEMINI_MODEL,
                        contents=contents,
                        config=config,
                    )
                    text = getattr(response, "text", None)
                    if not text:
                        raise RuntimeError("Empty response returned by Gemini API.")
                    return text.strip()
                except HTTPException:
                    raise
                except Exception as exc:
                    last_exc = exc
                    err_str = str(exc).lower()
                    is_429 = _is_rate_limit_or_quota_error(exc)
                    is_quota_exhausted = is_429 and _is_quota_exhausted_error(exc)
                    retry_after = _extract_retry_after_seconds(exc)

                    logger.warning(
                        "Gemini API error op=%s model=%s attempt=%d/%d is_429=%s quota_exhausted=%s retry_after=%s msg=%s",
                        operation,
                        settings.GEMINI_MODEL,
                        attempt + 1,
                        max_retries + 1,
                        is_429,
                        is_quota_exhausted,
                        retry_after,
                        _sanitize_for_log(str(exc)),
                    )

                    if "permission_denied" in err_str or "api_key_invalid" in err_str or "403" in err_str:
                        raise HTTPException(
                            status_code=status.HTTP_403_FORBIDDEN,
                            detail="Gemini API key was rejected or lacks permission. Please verify GEMINI_API_KEY in Settings > Secrets.",
                        )

                    # Do NOT repeatedly retry when API quota is exhausted
                    if is_quota_exhausted:
                        cooldown = int(max(30, round(retry_after))) if retry_after is not None else 300
                        with self._lock:
                            self._quota_exhausted_until = time.time() + cooldown
                        self._raise_429("quota_exhausted", cooldown, operation)

                    if is_429:
                        # Respect Retry-After header; if server asks for > 8s, surface cooldown cleanly without blocking worker
                        if retry_after is not None and retry_after > 8.0:
                            cooldown = int(round(retry_after))
                            with self._lock:
                                self._rate_limited_until = time.time() + cooldown
                            self._raise_429("rate_limit", cooldown, operation)

                        if attempt < max_retries:
                            backoff = (1.0 * (2 ** attempt)) + random.uniform(0.1, 0.4)
                            delay = max(retry_after or 0.0, backoff)
                            time.sleep(min(delay, 8.0))
                            continue

                        cooldown = int(max(10, round(retry_after or 15)))
                        with self._lock:
                            self._rate_limited_until = time.time() + cooldown
                        self._raise_429("rate_limit", cooldown, operation)

                    is_retryable = any(k in err_str for k in RETRYABLE_KEYWORDS)
                    if is_retryable and attempt < max_retries:
                        delay = (0.8 * (2 ** attempt)) + random.uniform(0.1, 0.4)
                        time.sleep(delay)
                        continue

                    if "503" in err_str or "unavailable" in err_str:
                        raise HTTPException(
                            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                            detail="Gemini AI service is temporarily unavailable. Deterministic extraction and fallback tools remain available.",
                        )
                    raise HTTPException(
                        status_code=status.HTTP_502_BAD_GATEWAY,
                        detail="Gemini AI service encountered an upstream error. Deterministic extraction and fallback tools remain available.",
                    )
            logger.error("Gemini API failed after retries op=%s err=%s", operation, _sanitize_for_log(str(last_exc)))
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail="Gemini AI service is temporarily unavailable after retries. Deterministic extraction and fallback tools remain available.",
            )
        finally:
            if dedup_key:
                with self._lock:
                    self._inflight_ops.discard(dedup_key)

    @staticmethod
    def _parse_json_safe(raw: str) -> Dict[str, Any]:
        cleaned = raw.strip()
        if cleaned.startswith("```"):
            lines = cleaned.splitlines()
            if lines and lines[0].startswith("```"):
                lines = lines[1:]
            if lines and lines[-1].startswith("```"):
                lines = lines[:-1]
            cleaned = "\n".join(lines).strip()
        return json.loads(cleaned)

    def enrich_extraction(
        self,
        text: str,
        filename: str,
        category_hint: str,
        document_id: Optional[str] = None,
    ) -> Dict[str, Any]:
        excerpt = text[:16000]
        prompt = f"""Analyze the following document and extract structured JSON metadata.
Only extract values explicitly present in the text. Do not invent missing information.

Filename: {filename}
Initial Category Guess: {category_hint}

Return strict JSON with these keys:
- "title": string (document title or heading if present, else filename)
- "category": one of ["Resume / CV", "Invoice", "Agreement", "Contract", "Business documents", "Reports", "Certificates", "Other documents"]
- "names": array of person/organization names found
- "dates": array of dates found (strings)
- "amounts": array of monetary amounts found (e.g. "$1,250.00")
- "contact_info": object with "emails" (array), "phones" (array), "addresses" (array)
- "important_fields": object of key-value pairs specific to this document type (e.g. invoice_number, vendor, due_date, total_amount, effective_date, expiration_date, party_a, party_b, candidate_name, skills)
- "key_details": array of concise factual bullet points present in the document
- "missing_fields": array of expected fields for this category that appear absent

Document text:
{excerpt}
"""
        raw = self._call_with_retry(
            prompt,
            system_instruction="You are a precise enterprise document extraction engine. Return only valid JSON grounded strictly in the provided text.",
            response_mime_type="application/json",
            max_retries=1,
            operation="enrich_extraction",
            dedup_key=f"enrich:{document_id}" if document_id else None,
        )
        return self._parse_json_safe(raw)

    def summarize_document(
        self,
        pages: List[Dict[str, Any]],
        filename: str,
        category: str,
        document_id: Optional[str] = None,
    ) -> Dict[str, Any]:
        formatted_pages = "\n\n".join(
            f"[Page {p.get('page', idx + 1)}]\n{str(p.get('text', ''))[:3500]}"
            for idx, p in enumerate(pages[:15])
        )
        prompt = f"""Summarize the following document strictly from its content. Preserve page references like "Page 1" in your points. Do NOT invent facts, dates, or action items not supported by the text.

Filename: {filename}
Category: {category}

Return strict JSON with keys:
- "short_summary": string (2-3 sentences)
- "detailed_summary": string (comprehensive multi-paragraph overview)
- "key_points": array of objects {{ "point": string, "page_ref": string }}
- "important_dates": array of objects {{ "label": string, "date": string, "page_ref": string }}
- "important_entities": array of strings
- "action_items": array of objects {{ "action": string, "owner": string, "page_ref": string }}
- "risks_and_obligations": array of objects {{ "item": string, "page_ref": string }}

Document content:
{formatted_pages}
"""
        raw = self._call_with_retry(
            prompt,
            system_instruction="You are an analytical document summarizer. Never hallucinate information outside the source pages.",
            response_mime_type="application/json",
            max_retries=2,
            operation="summarize",
            dedup_key=f"summarize:{document_id}" if document_id else None,
        )
        return self._parse_json_safe(raw)

    def answer_qa(
        self,
        question: str,
        retrieved_contexts: List[Dict[str, Any]],
        history: List[Dict[str, str]],
        mode: str = "single",
        dedup_key: Optional[str] = None,
    ) -> Dict[str, Any]:
        context_block = "\n\n".join(
            f"[Doc: {c['filename']} | ID: {c['document_id']} | Page {c['page']}]\n{c['text']}"
            for c in retrieved_contexts
        )
        history_block = "\n".join(
            f"{m['role'].upper()}: {m['content']}" for m in history[-8:]
        )

        if mode == "global":
            sys_inst = (
                "You are the DocuMind AI platform assistant. Answer questions about the user's uploaded documents "
                "using only the provided retrieved excerpts, cite document names and page numbers, explain extracted results, "
                "or help the user navigate platform modules (Dashboard, Analytics Dashboard, Upload & Process, OCR & Extraction, "
                "AI Summarise, Document Q&A, Multi-Document Chat, Documents Comparison, AI Risk Detection, Review & Approval, Export Center). "
                "If a factual document claim is not supported by the excerpts, state that clearly."
            )
        else:
            sys_inst = (
                "You are a grounded document Q&A assistant. Answer ONLY using the provided document excerpts. "
                "Always include source citations (Document name and Page number). "
                "If the answer is not supported by the document excerpts, explicitly state: "
                "'The provided document(s) do not contain enough information to answer this question.'"
            )

        prompt = f"""Conversation History:
{history_block or '(none)'}

Retrieved Document Contexts:
{context_block or '(no matching document excerpts available)'}

User Question:
{question}

Return strict JSON with keys:
- "answer": string (well-structured answer with inline citations like [filename, Page N])
- "supported": boolean (true if supported by document excerpts or platform navigation help)
- "citations": array of objects {{ "document_id": string, "filename": string, "page": integer, "snippet": string }}
"""
        raw = self._call_with_retry(
            prompt,
            system_instruction=sys_inst,
            response_mime_type="application/json",
            max_retries=2,
            operation=f"qa_{mode}",
            dedup_key=dedup_key,
        )
        return self._parse_json_safe(raw)

    def interpret_comparison(
        self,
        docs_summary: List[Dict[str, Any]],
        deterministic_diff: Dict[str, Any],
        dedup_key: Optional[str] = None,
    ) -> Dict[str, Any]:
        prompt = f"""You are comparing multiple documents. Below is the deterministic field-by-field diff extracted by the parser.
Provide an AI interpretation summary that clearly explains the business significance of the differences, changed dates, changed amounts, and missing fields without claiming legal certainty.

Documents:
{json.dumps(docs_summary, indent=2)[:6000]}

Deterministic Diff:
{json.dumps(deterministic_diff, indent=2)[:8000]}

Return strict JSON with keys:
- "executive_summary": string
- "key_changes": array of string
- "potential_implications": array of string
- "review_recommendations": array of string
"""
        raw = self._call_with_retry(
            prompt,
            system_instruction="You distinguish deterministic extracted diffs from AI interpretation. Do not make legal certainty claims.",
            response_mime_type="application/json",
            max_retries=2,
            operation="compare",
            dedup_key=dedup_key,
        )
        return self._parse_json_safe(raw)

    def analyze_risks(
        self,
        pages: List[Dict[str, Any]],
        extracted_data: Dict[str, Any],
        category: str,
        document_id: Optional[str] = None,
    ) -> List[Dict[str, Any]]:
        excerpt = "\n\n".join(
            f"[Page {p.get('page', idx + 1)}]\n{str(p.get('text', ''))[:2500]}"
            for idx, p in enumerate(pages[:10])
        )
        prompt = f"""Review this {category} document for operational, financial, compliance, or completeness risk indicators (e.g., unusual clauses, conflicting dates, ambiguous obligations, missing signatures, inconsistent totals).
IMPORTANT: Never claim legal certainty. Never label a document legally safe or unsafe. Always recommend human review.

Extracted Data:
{json.dumps(extracted_data, indent=2)[:4000]}

Document Text:
{excerpt}

Return strict JSON with key "findings": array of objects with:
- "risk_category": string
- "risk_level": one of ["low", "medium", "high"]
- "reason": string
- "source_reference": string (e.g. "Page 2")
- "recommended_action": string
"""
        raw = self._call_with_retry(
            prompt,
            system_instruction="You are a cautious document risk analyst. Identify concrete indicators requiring human review without claiming legal certainty.",
            response_mime_type="application/json",
            max_retries=2,
            operation="risk_analysis",
            dedup_key=f"risk:{document_id}" if document_id else None,
        )
        parsed = self._parse_json_safe(raw)
        return parsed.get("findings", [])


gemini_service = GeminiService()
