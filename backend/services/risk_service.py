import re
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional, Tuple
import numpy as np
from sqlalchemy.orm import Session

from backend.models.db_models import Document
from backend.services.extractor_service import (
    CATEGORIES,
    compute_field_completeness,
    detect_category_from_content,
    parse_date_to_datetime,
)


PROHIBITED_LEGAL_CERTAINTY_RE = re.compile(
    r"\b(?:legally\s+safe|legally\s+unsafe|legally\s+binding\s+certainty|"
    r"guaranteed\s+compliant|legal\s+certainty|100%\s+compliant)\b",
    re.IGNORECASE,
)
PAGE_NUM_RE = re.compile(r"\bpage\s+(\d+)\b", re.IGNORECASE)
OPTIONAL_FIELD_TERMS_RE = re.compile(
    r"\b(?:missing|absent|no)\s+(?:optional\s+)?(?:phone|telephone|mobile|due\s+date|subtotal|gst|tax)\b",
    re.IGNORECASE,
)


def _parse_date_fuzzy(date_str: str) -> datetime | None:
    return parse_date_to_datetime(date_str)


def _doc_pages(doc: Document) -> List[Dict[str, Any]]:
    pages = getattr(doc, "pages_json", None) or []
    if pages:
        return pages
    return [{"page": 1, "text": getattr(doc, "raw_text", None) or ""}]


def _all_pages_ref(page_count: int) -> str:
    n = max(1, int(page_count or 1))
    return "Page 1" if n == 1 else f"Pages 1-{n}"


def _find_needle_page_and_snippet(pages: List[Dict[str, Any]], needles: List[str]) -> Tuple[int, str]:
    for p in pages:
        page_num = int(p.get("page") or 1)
        text = str(p.get("text") or "")
        if not text:
            continue
        lines = [ln.strip() for ln in text.splitlines() if ln.strip()]
        for ln in lines:
            low = ln.lower()
            for needle in needles:
                if needle and needle.lower() in low:
                    return page_num, ln[:180]
    first_text = str((pages[0] if pages else {}).get("text") or "").strip()
    snippet = next((ln.strip()[:180] for ln in first_text.splitlines() if ln.strip()), "")
    return int((pages[0] if pages else {}).get("page") or 1), snippet


def _canonical_risk_key(risk_category: str) -> str:
    c = re.sub(r"[^a-z0-9]+", " ", (risk_category or "").lower()).strip()
    if "signature" in c:
        return "missing_signature"
    if "incomplete" in c or "missing required" in c or "missing field" in c:
        return "incomplete_information"
    if "duplicate" in c and "invoice" in c:
        return "duplicate_invoice"
    if "expir" in c:
        return "expired_date"
    if "uncertaint" in c or "confidence" in c:
        return "extraction_uncertainty"
    if "monetary" in c or ("missing" in c and "amount" in c):
        return "missing_monetary_values"
    return c


def _sanitize_ai_finding(
    af: Dict[str, Any],
    pages: List[Dict[str, Any]],
    page_count: int,
    optional_missing: List[str],
    verified_category: str,
) -> Optional[Dict[str, Any]]:
    if not isinstance(af, dict):
        return None

    reason = str(af.get("reason") or "").strip()
    if len(reason) < 8:
        return None

    risk_cat = str(af.get("risk_category") or "Content Clause Indicator").strip()
    level = str(af.get("risk_level") or "medium").strip().lower()
    if level not in ("low", "medium", "high"):
        level = "medium"

    source_ref = str(af.get("source_reference") or "").strip()
    if not source_ref:
        return None

    # Validate any cited Page N exists within the document bounds
    cited_pages = [int(m.group(1)) for m in PAGE_NUM_RE.finditer(source_ref)]
    if any(p < 1 or p > max(1, page_count) for p in cited_pages):
        return None

    # Do not accept AI findings complaining about optional missing fields (e.g. optional Resume phone)
    combined_txt = f"{risk_cat} {reason}".lower()
    if optional_missing and OPTIONAL_FIELD_TERMS_RE.search(combined_txt):
        if any(opt.replace("_", " ") in combined_txt for opt in optional_missing):
            return None
    if verified_category == "Resume / CV" and "phone" in combined_txt and "missing" in combined_txt and "phone" in optional_missing:
        return None

    # Strip prohibited legal-certainty claims
    reason = PROHIBITED_LEGAL_CERTAINTY_RE.sub("requires human legal/operational review", reason)
    recommended = str(af.get("recommended_action") or "Human review recommended.").strip()
    recommended = PROHIBITED_LEGAL_CERTAINTY_RE.sub("human review recommended", recommended)

    # Verify grounding: either a valid page reference with non-empty text OR direct token match on pages
    all_page_text = "\n".join(str(p.get("text") or "") for p in pages).lower()
    if cited_pages:
        valid_cited = any(
            int(p.get("page") or 1) in cited_pages and len(str(p.get("text") or "").strip()) > 0
            for p in pages
        )
        if not valid_cited:
            return None
        target_page = cited_pages[0]
        page_body = next((str(p.get("text") or "") for p in pages if int(p.get("page") or 1) == target_page), "")
        evidence = next((ln.strip()[:180] for ln in page_body.splitlines() if ln.strip()), "")
    else:
        content_tokens = [t for t in re.findall(r"[a-z0-9]{5,}", reason.lower()) if t not in {"missing", "detected", "document", "appears", "value", "clause"}]
        if content_tokens and not any(tok in all_page_text for tok in content_tokens):
            return None
        target_page, evidence = _find_needle_page_and_snippet(pages, content_tokens[:3])
        if not cited_pages and "page" not in source_ref.lower():
            source_ref = f"Page {target_page} · {source_ref}"

    return {
        "risk_category": risk_cat,
        "risk_level": level,
        "reason": reason,
        "source_reference": source_ref,
        "evidence": evidence,
        "recommended_action": recommended,
        "source": "gemini_ai",
    }


def compute_document_risks(doc: Document, db: Session, ai_findings: List[Dict[str, Any]] | None = None) -> Dict[str, Any]:
    findings: List[Dict[str, Any]] = []
    extracted = doc.extracted_data_json or {}
    important = extracted.get("important_fields") or {}
    pages = _doc_pages(doc)
    page_count = max(len(pages), int(getattr(doc, "page_count", 0) or 1))
    now = datetime.now(timezone.utc)

    verified_category = doc.category if doc.category in CATEGORIES else detect_category_from_content(doc.raw_text or "", doc.filename)
    completeness = compute_field_completeness(verified_category, extracted)
    required_missing = completeness["required_missing"]
    optional_missing = completeness["optional_missing"]
    all_pages_label = _all_pages_ref(page_count)

    # 1. Missing REQUIRED fields only (never emit medium-severity findings for optional missing fields)
    if required_missing:
        findings.append({
            "risk_category": "Incomplete Information",
            "risk_level": "medium",
            "reason": (
                f"Required fields for {verified_category} were not detected across {all_pages_label}: "
                f"{', '.join(required_missing)}."
            ),
            "source_reference": all_pages_label,
            "evidence": (
                f"Checked {all_pages_label}; missing required: {', '.join(required_missing)}"
                + (f"; optional omitted: {', '.join(optional_missing)}" if optional_missing else "")
            ),
            "recommended_action": "Verify source pages and fill missing required values in OCR & Extraction.",
            "source": "rule_engine",
        })

    # 2. Low extraction confidence / OCR uncertainty
    if (doc.confidence_score or 0.0) < 0.7:
        ocr_pages = [int(p.get("page") or 1) for p in pages if p.get("ocr")]
        conf_ref = (
            f"Page {ocr_pages[0]}"
            if len(ocr_pages) == 1
            else (f"Pages {', '.join(str(x) for x in ocr_pages[:4])}" if ocr_pages else all_pages_label)
        )
        findings.append({
            "risk_category": "Extraction Uncertainty",
            "risk_level": "medium",
            "reason": f"Extraction confidence is {int((doc.confidence_score or 0) * 100)}%, likely due to scan quality or sparse text.",
            "source_reference": conf_ref,
            "evidence": f"Confidence={int((doc.confidence_score or 0) * 100)}% across {all_pages_label} (OCR pages: {ocr_pages or 'none'}).",
            "recommended_action": "Perform manual side-by-side verification against original file.",
            "source": "rule_engine",
        })

    # 3. Missing signature indicator for Agreements / Contracts
    if verified_category in ("Agreement", "Contract") and not important.get("signature_indicator_detected"):
        last_page = max(1, page_count)
        _, last_snippet = _find_needle_page_and_snippet([pages[-1]], ["party", "parties", "agreement", "contract"])
        findings.append({
            "risk_category": "Missing Signature Indicator",
            "risk_level": "high",
            "reason": "No signature block or execution marker detected in this contract/agreement.",
            "source_reference": all_pages_label,
            "evidence": f"Checked {all_pages_label} (final page: Page {last_page}) — no execution marker detected. Excerpt: '{last_snippet[:120]}'",
            "recommended_action": "Human reviewer should confirm whether executed signature pages are attached.",
            "source": "rule_engine",
        })

    # 4. Expired or conflicting dates
    parsed_dates = []
    for d_str in extracted.get("dates") or []:
        dt = _parse_date_fuzzy(str(d_str))
        if dt:
            parsed_dates.append((d_str, dt))

    if parsed_dates and verified_category in ("Agreement", "Contract", "Certificates"):
        latest_str, latest_dt = max(parsed_dates, key=lambda x: x[1])
        if latest_dt < now and ("expir" in (doc.raw_text or "").lower() or "valid until" in (doc.raw_text or "").lower()):
            exp_page, exp_snippet = _find_needle_page_and_snippet(pages, [latest_str, "expir", "valid until"])
            findings.append({
                "risk_category": "Potentially Expired Date",
                "risk_level": "high",
                "reason": f"Detected date ({latest_str}) appears to be in the past alongside expiration language.",
                "source_reference": f"Page {exp_page}",
                "evidence": exp_snippet or f"Found date '{latest_str}' on Page {exp_page}.",
                "recommended_action": "Confirm current validity or renewal addendum with human reviewer.",
                "source": "rule_engine",
            })

    # 5. Duplicate invoice numbers & statistical invoice outliers (NumPy Z-score)
    inv_no = important.get("invoice_number")
    if inv_no:
        other_docs = (
            db.query(Document)
            .filter(Document.user_id == doc.user_id, Document.id != doc.id)
            .all()
        )
        for od in other_docs:
            od_inv = ((od.extracted_data_json or {}).get("important_fields") or {}).get("invoice_number")
            if od_inv and str(od_inv).strip().lower() == str(inv_no).strip().lower():
                inv_page, inv_snippet = _find_needle_page_and_snippet(pages, [str(inv_no)])
                findings.append({
                    "risk_category": "Duplicate Invoice Number",
                    "risk_level": "high",
                    "reason": f"Invoice number '{inv_no}' also appears in '{od.filename}'.",
                    "source_reference": f"Page {inv_page} · Comparison with {od.filename}",
                    "evidence": inv_snippet or f"Invoice number '{inv_no}' found on Page {inv_page} and in '{od.filename}'.",
                    "recommended_action": "Verify whether this is a duplicate billing submission before approval.",
                    "source": "rule_engine",
                })
                break

    amount_num = important.get("primary_amount_numeric")
    if isinstance(amount_num, (int, float)) and verified_category == "Invoice":
        peer_amounts = []
        peer_invoices = db.query(Document).filter(Document.user_id == doc.user_id, Document.category == "Invoice").all()
        for p in peer_invoices:
            val = ((p.extracted_data_json or {}).get("important_fields") or {}).get("primary_amount_numeric")
            if isinstance(val, (int, float)) and val > 0:
                peer_amounts.append(float(val))
        if len(peer_amounts) >= 3:
            arr = np.array(peer_amounts, dtype=float)
            std = float(np.std(arr))
            mean = float(np.mean(arr))
            if std > 0:
                z = (float(amount_num) - mean) / std
                if abs(z) >= 2.0:
                    amt_page, amt_snippet = _find_needle_page_and_snippet(
                        pages,
                        [str(important.get("primary_amount") or ""), str(important.get("grand_total") or "")],
                    )
                    findings.append({
                        "risk_category": "Unusual Invoice Value",
                        "risk_level": "medium",
                        "reason": f"Invoice amount ({amount_num:,.2f}) deviates significantly (z-score {z:.2f}) from your invoice baseline mean ({mean:,.2f}).",
                        "source_reference": f"Page {amt_page} · Statistical Baseline Check",
                        "evidence": amt_snippet or f"Amount {amount_num:,.2f} on Page {amt_page} vs cohort mean {mean:,.2f}.",
                        "recommended_action": "Verify line-item quantities and pricing with finance team.",
                        "source": "statistical_ml",
                    })

    # 6. Missing monetary values check for Invoice
    amounts_list = extracted.get("amounts") or []
    if verified_category == "Invoice" and len(amounts_list) == 0 and not important.get("primary_amount"):
        findings.append({
            "risk_category": "Missing Monetary Values",
            "risk_level": "high",
            "reason": "Document categorized as Invoice has no detected monetary amounts.",
            "source_reference": all_pages_label,
            "evidence": f"Checked {all_pages_label}; 0 monetary tokens or totals detected.",
            "recommended_action": "Inspect invoice totals manually and update extracted fields.",
            "source": "rule_engine",
        })

    if ai_findings:
        for af in ai_findings:
            sanitized = _sanitize_ai_finding(af, pages, page_count, optional_missing, verified_category)
            if sanitized:
                findings.append(sanitized)

    # Deduplicate overlapping findings while preserving first/highest-authority entry
    deduped: List[Dict[str, Any]] = []
    seen_pairs: set[Tuple[str, str]] = set()
    seen_rule_cats: set[str] = set()
    for f in findings:
        canon_cat = _canonical_risk_key(f.get("risk_category", ""))
        norm_ref = re.sub(r"\s+", " ", str(f.get("source_reference") or "").lower()).strip()
        pair = (canon_cat, norm_ref)
        if pair in seen_pairs:
            continue
        if f.get("source") == "gemini_ai" and canon_cat in seen_rule_cats:
            continue
        seen_pairs.add(pair)
        if f.get("source") in ("rule_engine", "statistical_ml"):
            seen_rule_cats.add(canon_cat)
        deduped.append(f)

    levels = [f.get("risk_level", "low") for f in deduped]
    overall = "low"
    if "high" in levels:
        overall = "high"
    elif "medium" in levels:
        overall = "medium"

    return {
        "overall_risk_level": overall,
        "finding_count": len(deduped),
        "findings": deduped,
        "disclaimer": (
            "Automated risk indicators are decision-support signals only. They do not constitute legal advice or "
            "legal certainty. Human review is required for all approval and compliance decisions."
        ),
    }
