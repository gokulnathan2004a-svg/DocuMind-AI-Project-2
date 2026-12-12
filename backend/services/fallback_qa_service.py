import math
import re
from typing import Any, Dict, List, Optional, Set, Tuple

from backend.models.db_models import Document


FALLBACK_LABEL = "Document-based fallback answer"
FALLBACK_HEADER = f"{FALLBACK_LABEL} (Gemini AI unavailable):"
NOT_FOUND_MESSAGE = "This information was not found in the uploaded document."

STOPWORDS: Set[str] = {
    "a", "an", "and", "any", "are", "as", "at", "be", "been", "being", "by",
    "can", "could", "did", "do", "does", "done", "for", "from", "give", "had",
    "has", "have", "having", "he", "her", "here", "his", "how", "i", "if",
    "in", "into", "is", "it", "its", "just", "kind", "know", "let", "like",
    "many", "may", "me", "more", "most", "much", "must", "my", "no", "not",
    "now", "of", "on", "only", "or", "other", "our", "out", "please", "provide",
    "said", "say", "see", "she", "should", "show", "so", "some", "state",
    "such", "tell", "than", "that", "the", "their", "them", "then", "there",
    "these", "they", "this", "those", "through", "to", "too", "under", "up",
    "us", "use", "very", "was", "we", "were", "what", "when", "where", "which",
    "while", "who", "whom", "whose", "why", "will", "with", "would", "you",
    "your", "about", "across", "find", "get", "listed", "mentioned", "stated",
}

GENERIC_QUERY_WORDS: Set[str] = {
    "amount", "amounts", "clause", "clauses", "company", "contract", "agreement",
    "data", "date", "dates", "detail", "details", "doc", "document", "documents",
    "entry", "entries", "field", "fields", "file", "files", "id", "info",
    "information", "invoice", "item", "items", "list", "name", "names", "no",
    "number", "numbers", "page", "pages", "party", "parties", "person",
    "report", "resume", "section", "sections", "status", "summary", "text",
    "total", "type", "value", "values",
}


def _token_variants(word: str) -> Set[str]:
    w = word.lower().strip()
    variants = {w}
    if len(w) <= 3:
        return variants
    if w.endswith("ies") and len(w) > 4:
        variants.add(w[:-3] + "y")
    if w.endswith("es") and len(w) > 4:
        variants.add(w[:-2])
        variants.add(w[:-1])
    elif w.endswith("s") and not w.endswith("ss") and len(w) > 3:
        variants.add(w[:-1])

    for suffix in ("ations", "ation", "ating", "ated", "ates", "ate", "ments", "ment", "ings", "ing", "ed", "ly"):
        for base in list(variants):
            if base.endswith(suffix) and len(base) - len(suffix) >= 3:
                variants.add(base[: -len(suffix)])
    return variants


def _tokenize(text: str) -> List[str]:
    return re.findall(r"[a-z0-9]+", (text or "").lower())


def _extract_meaningful_tokens(question: str) -> List[str]:
    raw = _tokenize(question)
    tokens: List[str] = []
    for tok in raw:
        if tok in STOPWORDS:
            continue
        if len(tok) == 1 and not tok.isdigit():
            continue
        if tok not in tokens:
            tokens.append(tok)
    return tokens


def _strip_doc_context_phrases(question: str) -> str:
    cleaned = re.sub(
        r"\b(?:mentioned|stated|listed|found|shown|present|given|written)?\s*"
        r"(?:in|on|of|for|from)\s+(?:this|the|attached|uploaded)?\s*"
        r"(?:document|doc|file|pdf|invoice|agreement|contract|report|resume|cv)s?\b",
        " ",
        question,
        flags=re.IGNORECASE,
    )
    return re.sub(r"\s+", " ", cleaned).strip()


def _find_evidence_line_for_value(
    doc: Document,
    value_text: str,
    label_hints: Optional[List[str]] = None,
) -> Tuple[int, str]:
    pages = doc.pages_json or ([{"page": 1, "text": doc.raw_text}] if doc.raw_text else [])
    val_norm = re.sub(r"\s+", " ", str(value_text)).strip().lower()
    # Strip currency symbols for matching numbers like ₹7,670.00 against 7,670.00 INR
    val_num = re.sub(r"^[₹$€£]\s*", "", val_norm)

    best_page = 1
    best_line = ""
    best_score = -1

    for p in pages:
        p_num = int(p.get("page", 1))
        lines = [ln.strip() for ln in str(p.get("text", "")).splitlines() if ln.strip()]
        for idx, ln in enumerate(lines):
            ln_lower = ln.lower()
            score = 0
            if val_norm and val_norm in ln_lower:
                score += 5
            elif val_num and len(val_num) >= 2 and val_num in ln_lower:
                score += 4
            if label_hints:
                for hint in label_hints:
                    if hint in ln_lower:
                        score += 2
            if score > best_score and score >= 4:
                best_score = score
                best_page = p_num
                best_line = ln

            # Check adjacent split-line label + value pair (e.g. "Grand Total" followed by "7,670.00 INR")
            if idx + 1 < len(lines) and label_hints:
                nxt = lines[idx + 1]
                nxt_lower = nxt.lower()
                has_hint = any(h in ln_lower for h in label_hints)
                has_val = (val_norm and val_norm in nxt_lower) or (val_num and len(val_num) >= 2 and val_num in nxt_lower)
                if has_hint and has_val:
                    pair_score = 8
                    if pair_score > best_score:
                        best_score = pair_score
                        best_page = p_num
                        best_line = f"{ln}: {nxt}"

    if best_line:
        return best_page, best_line[:240]

    # Fallback: check extracted tables for label + value row
    for tbl in (doc.extracted_data_json or {}).get("tables") or []:
        t_page = int(tbl.get("page", 1))
        for row in tbl.get("rows") or []:
            row_txt = " | ".join(str(c).strip() for c in row if str(c).strip())
            rl = row_txt.lower()
            if val_num and val_num in rl and (not label_hints or any(h in rl for h in label_hints)):
                return t_page, row_txt[:240]

    return 1, f"{value_text}"


def _value_has_document_evidence(doc: Document, value_text: str) -> Optional[Tuple[int, str]]:
    val_norm = re.sub(r"\s+", " ", str(value_text)).strip().lower()
    if not val_norm:
        return None
    pages = doc.pages_json or ([{"page": 1, "text": doc.raw_text}] if doc.raw_text else [])
    for p in pages:
        p_num = int(p.get("page", 1))
        lines = [ln.strip() for ln in str(p.get("text", "")).splitlines() if ln.strip()]
        for idx, ln in enumerate(lines):
            if val_norm in ln.lower():
                if idx > 0 and len(ln) <= 40 and ":" not in ln and ":" not in lines[idx - 1]:
                    return p_num, f"{lines[idx - 1]}: {ln}"[:240]
                return p_num, ln[:240]
    for tbl in (doc.extracted_data_json or {}).get("tables") or []:
        t_page = int(tbl.get("page", 1))
        for row in tbl.get("rows") or []:
            row_txt = " | ".join(str(c).strip() for c in row if str(c).strip())
            if val_norm in row_txt.lower():
                return t_page, row_txt[:240]
    return None


def _is_valid_bank_account_candidate(candidate: str, invoice_number: Optional[str] = None) -> bool:
    val = re.sub(r"\s+", " ", candidate).strip(" :.-|,\t")
    if not val or "@" in val:
        return False
    if len(val) < 5 or len(val) > 34:
        return False
    digits = sum(ch.isdigit() for ch in val)
    if digits < 4:
        return False
    if invoice_number and val.lower() == str(invoice_number).strip().lower():
        return False
    # Reject dates formatted as DD/MM/YYYY or YYYY-MM-DD
    if re.fullmatch(r"\d{2,4}[-/]\d{1,2}[-/]\d{2,4}", val):
        return False
    return True


def _extract_explicit_bank_account(doc: Document) -> Optional[Tuple[str, int, str]]:
    """
    Return (account_number, page, snippet) ONLY when an explicitly labeled bank account number
    is present and supported by document evidence. Never returns invoice numbers or emails.
    """
    imp = (doc.extracted_data_json or {}).get("important_fields") or {}
    inv_no = imp.get("invoice_number")

    # 1. Check explicit bank account fields in important_fields ONLY if supported by document text/tables
    for key in ("bank_account_number", "bank_account_no", "bank_account", "account_number", "iban"):
        raw_val = imp.get(key)
        if not raw_val:
            continue
        val_str = str(raw_val).strip()
        if not _is_valid_bank_account_candidate(val_str, inv_no):
            continue
        ev = _value_has_document_evidence(doc, val_str)
        if ev:
            return val_str, ev[0], ev[1]

    # 2. Strict explicit regex over document pages & tables
    bank_label_patterns = (
        re.compile(
            r"\b(?:bank\s+account(?:\s+(?:no\.?|number|num|#))?|iban|a\s*/\s*c\s*(?:no\.?|number|#)?)\s*[:\-]?\s*"
            r"([A-Z0-9][A-Z0-9\-\s]{3,32})",
            re.IGNORECASE,
        ),
        re.compile(
            r"\baccount\s*(?:no\.?|number|num|#)\s*[:\-]\s*([A-Z0-9][A-Z0-9\-\s]{3,32})",
            re.IGNORECASE,
        ),
        re.compile(
            r"\baccount\s+(?:no\.?|number|num|#)\s+(?:is\s+)?([A-Z0-9][A-Z0-9\-]{4,32})\b",
            re.IGNORECASE,
        ),
    )
    stop_words_re = re.compile(r"\b(?:ifsc|swift|bic|routing|branch|bank|holder|name|type|sort)\b", re.IGNORECASE)

    pages = doc.pages_json or ([{"page": 1, "text": doc.raw_text}] if doc.raw_text else [])
    for p in pages:
        p_num = int(p.get("page", 1))
        lines = [ln.strip() for ln in str(p.get("text", "")).splitlines() if ln.strip()]
        for idx, ln in enumerate(lines):
            # Never confuse an invoice number line with a bank account line
            if re.search(r"\binvoice\s*(?:no|number|id|#)\b", ln, re.IGNORECASE):
                continue
            for pat in bank_label_patterns:
                m = pat.search(ln)
                if m:
                    raw_cand = m.group(1)
                    cut = stop_words_re.search(raw_cand)
                    if cut:
                        raw_cand = raw_cand[: cut.start()]
                    cand = re.sub(r"\s+", " ", raw_cand).strip(" :.-|,\t")
                    if _is_valid_bank_account_candidate(cand, inv_no):
                        return cand, p_num, ln[:240]

            # Split-line bank account label followed by account number on next line
            if re.fullmatch(
                r"(?:bank\s+account(?:\s+(?:no\.?|number|num|#))?|account\s*(?:no\.?|number|num|#)|a\s*/\s*c\s*(?:no\.?|number|#)?|iban)\s*[:\-]?",
                ln,
                re.IGNORECASE,
            ) and idx + 1 < len(lines):
                nxt = lines[idx + 1].strip()
                if _is_valid_bank_account_candidate(nxt, inv_no):
                    return nxt, p_num, f"{ln}: {nxt}"[:240]

    # 3. Check extracted tables
    for tbl in (doc.extracted_data_json or {}).get("tables") or []:
        t_page = int(tbl.get("page", 1))
        for row in tbl.get("rows") or []:
            for c_idx, cell in enumerate(row):
                c_txt = str(cell or "").strip()
                if re.search(
                    r"\b(?:bank\s+account(?:\s+(?:no\.?|number|#))?|account\s*(?:no\.?|number|#)|a\s*/\s*c\s*(?:no\.?|number)?|iban)\b",
                    c_txt,
                    re.IGNORECASE,
                ):
                    for right_cell in row[c_idx + 1 :]:
                        rc = str(right_cell or "").strip()
                        if _is_valid_bank_account_candidate(rc, inv_no):
                            row_snip = " | ".join(str(x).strip() for x in row if str(x).strip())
                            return rc, t_page, row_snip[:240]

    return None


def _build_citation(doc: Document, page: int, snippet: str) -> Dict[str, Any]:
    return {
        "document_id": doc.id,
        "filename": doc.filename,
        "page": int(page or 1),
        "snippet": str(snippet or "")[:240],
    }


def _match_structured_fields(question: str, docs: List[Document]) -> Tuple[List[str], List[Dict[str, Any]], bool]:
    """
    Match specific structured field intents against extracted_data_json and verified document evidence.
    Returns (answer_lines, citations, intent_was_specific_structured_query).
    If intent_was_specific_structured_query is True and no lines were found,
    callers know the user asked for a concrete field that is absent and must NOT guess.
    """
    q_clean = _strip_doc_context_phrases(question)
    q_raw = f" {' '.join(_tokenize(question))} "
    q = f" {' '.join(_tokenize(q_clean))} "
    answers: List[str] = []
    citations: List[Dict[str, Any]] = []
    specific_intent_triggered = False

    def add_fact(doc: Document, label: str, val: Any, hints: List[str]) -> None:
        val_str = str(val).strip()
        if not val_str:
            return
        page, snippet = _find_evidence_line_for_value(doc, val_str, hints)
        answers.append(f"- {label}: {val_str} [{doc.filename}, Page {page}]")
        citations.append(_build_citation(doc, page, snippet))

    # 0. Bank Account Number / IBAN (must ONLY match verified bank account evidence, never invoice numbers)
    if re.search(r"\b(?:bank\s+account(?:\s+(?:no|number|num|id))?|account\s+(?:no|number|num|id)|a\s*c\s*(?:no|number)?|iban)\b", q_raw):
        specific_intent_triggered = True
        for doc in docs:
            acct = _extract_explicit_bank_account(doc)
            if acct:
                val, page, snippet = acct
                answers.append(f"- Bank Account Number: {val} [{doc.filename}, Page {page}]")
                citations.append(_build_citation(doc, page, snippet))

    # 1. Invoice / Bill Number
    if re.search(r"\b(?:invoice\s*(?:no|number|num|id)|bill\s*(?:no|number|num|id)|inv\s*(?:no|number))\b", q_raw):
        specific_intent_triggered = True
        for doc in docs:
            imp = (doc.extracted_data_json or {}).get("important_fields") or {}
            if imp.get("invoice_number"):
                add_fact(doc, "Invoice Number", imp["invoice_number"], ["invoice no", "invoice number", "inv", "bill no"])

    # 2. Due Date
    if re.search(r"\b(?:due\s*date|payment\s*due(?:\s*date)?|pay\s*by(?:\s*date)?|due\s*on)\b", q_raw):
        specific_intent_triggered = True
        for doc in docs:
            imp = (doc.extracted_data_json or {}).get("important_fields") or {}
            if imp.get("due_date"):
                add_fact(doc, "Due Date", imp["due_date"], ["due date", "due on", "pay by"])

    # 3. Invoice Date / Issue Date
    if re.search(r"\b(?:invoice\s*date|bill\s*date|issue\s*date|issued\s*(?:date|on)|date\s*of\s*invoice)\b", q_raw):
        specific_intent_triggered = True
        for doc in docs:
            imp = (doc.extracted_data_json or {}).get("important_fields") or {}
            if imp.get("invoice_date"):
                add_fact(doc, "Invoice Date", imp["invoice_date"], ["invoice date", "bill date", "issued", "date:"])

    # 4. Subtotal
    if re.search(r"\b(?:sub\s*total|subtotal|taxable\s*(?:value|amount)|net\s*amount)\b", q_raw):
        specific_intent_triggered = True
        for doc in docs:
            imp = (doc.extracted_data_json or {}).get("important_fields") or {}
            if imp.get("subtotal"):
                add_fact(doc, "Subtotal", imp["subtotal"], ["subtotal", "sub-total", "sub total", "taxable"])

    # 5. Tax / GST / VAT (exclude explicit tax ID / GSTIN queries)
    if re.search(r"\b(?:gst|vat|cgst|sgst|igst|sales\s*tax|tax\s*amount|total\s*tax|how\s*much\s*tax)\b", q_raw) and not re.search(
        r"\b(?:gstin|tax\s*id|tax\s*identification|tin|registration|vat\s*(?:no|number|id))\b", q_raw
    ):
        specific_intent_triggered = True
        for doc in docs:
            imp = (doc.extracted_data_json or {}).get("important_fields") or {}
            if imp.get("tax_gst"):
                add_fact(doc, "Tax / GST", imp["tax_gst"], ["gst", "tax", "vat", "cgst", "sgst", "igst"])

    # 6. Grand Total / Total Amount / Amount Due
    if re.search(
        r"\b(?:grand\s*total|total\s*amount|total\s*due|amount\s*due|net\s*payable|total\s*payable|balance\s*due|invoice\s*total|primary\s*amount)\b",
        q_raw,
    ) or (
        not specific_intent_triggered
        and re.search(
            r"\b(?:what\s+(?:is|was)\s+the\s+total|how\s+much\s+(?:is|was)\s+(?:the\s+)?(?:total|due|invoice|bill|payable))\s*$",
            q,
        )
    ):
        specific_intent_triggered = True
        for doc in docs:
            imp = (doc.extracted_data_json or {}).get("important_fields") or {}
            amt = imp.get("grand_total") or imp.get("primary_amount")
            if amt:
                add_fact(doc, "Grand Total", amt, ["grand total", "total due", "amount due", "payable", "total"])

    # 7. Currency
    if re.search(r"\bcurrency\b", q_raw):
        specific_intent_triggered = True
        for doc in docs:
            imp = (doc.extracted_data_json or {}).get("important_fields") or {}
            if imp.get("currency"):
                add_fact(doc, "Currency", imp["currency"], ["inr", "usd", "eur", "gbp", "currency"])

    # 8. Contact Email / Phone / Address
    if re.search(r"\b(?:email|e\s*mail)\b", q_raw):
        specific_intent_triggered = True
        for doc in docs:
            emails = ((doc.extracted_data_json or {}).get("contact_info") or {}).get("emails") or []
            if emails:
                add_fact(doc, "Email", ", ".join(emails), ["@", "email", "mail"])

    if re.search(r"\b(?:phone|telephone|mobile|contact\s*number)\b", q_raw):
        specific_intent_triggered = True
        for doc in docs:
            phones = ((doc.extracted_data_json or {}).get("contact_info") or {}).get("phones") or []
            if phones:
                add_fact(doc, "Phone", ", ".join(phones), ["phone", "tel", "mobile", "+"])

    if re.search(r"\b(?:contact\s*info|contact\s*details|how\s*to\s*contact)\b", q_raw) and not answers:
        specific_intent_triggered = True
        for doc in docs:
            ci = (doc.extracted_data_json or {}).get("contact_info") or {}
            parts = []
            if ci.get("emails"):
                parts.append(f"Emails: {', '.join(ci['emails'])}")
            if ci.get("phones"):
                parts.append(f"Phones: {', '.join(ci['phones'])}")
            if ci.get("addresses"):
                parts.append(f"Addresses: {', '.join(ci['addresses'])}")
            if parts:
                add_fact(doc, "Contact Info", "; ".join(parts), ["email", "phone", "@"])

    # 9. Document Category / Type / Title
    if re.search(r"\b(?:document\s*type|category|what\s*kind\s*of\s*document|type\s*of\s*document)\b", q_raw):
        specific_intent_triggered = True
        for doc in docs:
            if doc.category:
                answers.append(f"- Document Category: {doc.category} [{doc.filename}, Page 1]")
                citations.append(_build_citation(doc, 1, f"Category: {doc.category}"))

    if re.search(r"\b(?:document\s*title|title\s*of\s*(?:the\s*)?document)\b", q_raw):
        specific_intent_triggered = True
        for doc in docs:
            title = (doc.extracted_data_json or {}).get("title")
            if title:
                add_fact(doc, "Title", title, [str(title).lower()[:30]])

    # 10. Signature check
    if re.search(r"\b(?:signed|signature|authorized\s*signature)\b", q_raw):
        specific_intent_triggered = True
        for doc in docs:
            imp = (doc.extracted_data_json or {}).get("important_fields") or {}
            if imp.get("signature_indicator_detected"):
                page, snippet = _find_evidence_line_for_value(
                    doc, "", ["signed by", "authorized signature", "signature:", "/s/", "digitally signed"]
                )
                answers.append(f"- Signature indicator detected [{doc.filename}, Page {page}]")
                citations.append(_build_citation(doc, page, snippet))

    # 11. Explicit list of dates or amounts when not already answered above
    if not answers and re.search(r"\b(?:all\s*dates|what\s*dates|list\s*dates|dates\s*(?:in|found))\b", q_raw):
        specific_intent_triggered = True
        for doc in docs:
            dates = (doc.extracted_data_json or {}).get("dates") or []
            if dates:
                add_fact(doc, "Dates Found", ", ".join(str(d) for d in dates[:10]), [str(dates[0]).lower()])

    if not answers and re.search(r"\b(?:all\s*amounts|what\s*amounts|list\s*amounts|amounts\s*(?:in|found))\b", q_raw):
        specific_intent_triggered = True
        for doc in docs:
            amts = (doc.extracted_data_json or {}).get("amounts") or []
            if amts:
                add_fact(doc, "Amounts Found", ", ".join(str(a) for a in amts[:10]), [str(amts[0]).lower()])

    # 12. Match any user-edited or custom important_fields keys strictly by exact phrase (NEVER subset-of-tokens)
    if not answers and not specific_intent_triggered:
        handled_standard_keys = {
            "invoice_number", "invoice_date", "due_date", "subtotal", "tax_gst",
            "grand_total", "primary_amount", "currency", "earliest_date", "latest_date",
            "total_amount", "date", "amount", "signature_indicator_detected",
        }
        for doc in docs:
            imp = (doc.extracted_data_json or {}).get("important_fields") or {}
            for k, v in imp.items():
                if k in handled_standard_keys or k.endswith("_numeric") or v in (None, "", []):
                    continue
                phrase = re.sub(r"\s+", " ", k.replace("_", " ")).strip().lower()
                if phrase and re.search(rf"\b{re.escape(phrase)}\b", q):
                    nice_key = k.replace("_", " ").title()
                    add_fact(doc, nice_key, v, [str(v).lower(), phrase])
                    specific_intent_triggered = True

    # 13. Broad overview / key details request (only when explicitly asking for key details/overview)
    if not answers and not specific_intent_triggered and re.search(
        r"\b(?:key\s*details|extracted\s*fields|important\s*fields|overview|summarize\s*(?:this\s*)?document)\b", q_raw
    ):
        specific_intent_triggered = True
        for doc in docs:
            ext = doc.extracted_data_json or {}
            imp = ext.get("important_fields") or {}
            ci = ext.get("contact_info") or {}
            summary_bits: List[str] = []
            for key, label in (
                ("invoice_number", "Invoice Number"),
                ("invoice_date", "Invoice Date"),
                ("due_date", "Due Date"),
                ("subtotal", "Subtotal"),
                ("tax_gst", "Tax / GST"),
                ("grand_total", "Grand Total"),
                ("primary_amount", "Primary Amount"),
            ):
                if imp.get(key) and not (key == "primary_amount" and imp.get("grand_total")):
                    summary_bits.append(f"{label}: {imp[key]}")
            if ci.get("emails"):
                summary_bits.append(f"Emails: {', '.join(ci['emails'])}")
            if ext.get("dates") and not imp.get("invoice_date"):
                summary_bits.append(f"Dates: {', '.join(str(d) for d in ext['dates'][:5])}")
            if summary_bits:
                answers.append(f"- {doc.filename} ({doc.category}): " + "; ".join(summary_bits) + f" [{doc.filename}, Page 1]")
                citations.append(_build_citation(doc, 1, "; ".join(summary_bits)))
            elif ext.get("key_details"):
                snippet = " | ".join(str(k) for k in ext["key_details"][:4])
                answers.append(f"- {doc.filename} key lines: {snippet} [{doc.filename}, Page 1]")
                citations.append(_build_citation(doc, 1, snippet))

    # Deduplicate citations cleanly while preserving order
    dedup_cites: List[Dict[str, Any]] = []
    seen_cite_keys: Set[Tuple[str, int, str]] = set()
    for c in citations:
        ck = (c["document_id"], c["page"], c["snippet"])
        if ck not in seen_cite_keys:
            seen_cite_keys.add(ck)
            dedup_cites.append(c)

    return answers, dedup_cites, specific_intent_triggered


def _search_supporting_passages(question: str, docs: List[Document]) -> List[Dict[str, Any]]:
    """
    Strict keyword + variant matching across page lines, sliding 2-line windows, and extracted tables.
    Returns only genuinely supported evidence snippets (never guesses).
    """
    q_clean = _strip_doc_context_phrases(question)
    q_tokens = _extract_meaningful_tokens(q_clean)
    if not q_tokens:
        return []

    specific_tokens = [t for t in q_tokens if t not in GENERIC_QUERY_WORDS]
    # If the question asks for a specific "<noun> number/code/id/date", keep both specific tokens and type word
    has_generic_type = any(t in GENERIC_QUERY_WORDS for t in q_tokens)
    if not specific_tokens:
        target_tokens = q_tokens
    elif len(specific_tokens) == 1 and len(q_tokens) >= 2:
        target_tokens = q_tokens
    else:
        target_tokens = specific_tokens

    target_variants = [(t, _token_variants(t)) for t in target_tokens]

    # Require substantial coverage of the question concepts
    if len(target_tokens) == 1:
        min_required = 1
    elif len(target_tokens) == 2:
        min_required = 2
    else:
        min_required = max(2, math.ceil(len(target_tokens) * 0.65))

    candidates: List[Dict[str, Any]] = []

    for doc in docs:
        pages = doc.pages_json or ([{"page": 1, "text": doc.raw_text}] if doc.raw_text else [])
        for p in pages:
            page_num = int(p.get("page", 1))
            lines = [ln.strip() for ln in str(p.get("text", "")).splitlines() if ln.strip()]

            # Evaluate single lines and adjacent 2-line pairs (captures label + next-line value)
            windows: List[str] = []
            for idx, ln in enumerate(lines):
                windows.append(ln)
                # Only pair 2 lines for non-generic prose OR short label+value split lines (avoid joining unrelated fields)
                if idx + 1 < len(lines) and len(ln) < 120 and (not has_generic_type or len(ln) <= 45):
                    windows.append(f"{ln} | {lines[idx + 1]}")

            for win in windows:
                win_tokens = _tokenize(win)
                if not win_tokens:
                    continue
                win_variant_set: Set[str] = set()
                for wt in win_tokens:
                    win_variant_set.update(_token_variants(wt))

                matched_count = 0
                exact_count = 0
                for raw_t, t_vars in target_variants:
                    if raw_t in win_tokens:
                        matched_count += 1
                        exact_count += 1
                    elif t_vars & win_variant_set:
                        matched_count += 1

                if matched_count < min_required:
                    continue

                is_single_line = " | " not in win
                score = matched_count * 10 + exact_count * 3 + (2 if is_single_line else 0)
                candidates.append({
                    "document_id": doc.id,
                    "filename": doc.filename,
                    "page": page_num,
                    "snippet": win[:280],
                    "score": score,
                })

        # Also check extracted tables if present
        tables = (doc.extracted_data_json or {}).get("tables") or []
        for tbl in tables:
            t_page = int(tbl.get("page", 1))
            for row in tbl.get("rows") or []:
                row_txt = " | ".join(str(cell).strip() for cell in row if str(cell).strip())
                if not row_txt:
                    continue
                row_tokens = _tokenize(row_txt)
                row_vars: Set[str] = set()
                for rt in row_tokens:
                    row_vars.update(_token_variants(rt))
                matched = sum(1 for raw_t, t_vars in target_variants if (raw_t in row_tokens) or (t_vars & row_vars))
                if matched >= min_required:
                    candidates.append({
                        "document_id": doc.id,
                        "filename": doc.filename,
                        "page": t_page,
                        "snippet": row_txt[:280],
                        "score": matched * 10 + 1,
                    })

    if not candidates:
        return []

    candidates.sort(key=lambda c: c["score"], reverse=True)

    # Deduplicate overlapping snippets on same page
    selected: List[Dict[str, Any]] = []
    seen_snippets: Set[Tuple[str, int, str]] = set()
    for cand in candidates:
        norm = re.sub(r"\s+", " ", cand["snippet"].lower())
        if any(cand["document_id"] == s[0] and cand["page"] == s[1] and (norm in s[2] or s[2] in norm) for s in seen_snippets):
            continue
        seen_snippets.add((cand["document_id"], cand["page"], norm))
        selected.append({
            "document_id": cand["document_id"],
            "filename": cand["filename"],
            "page": cand["page"],
            "snippet": cand["snippet"],
        })
        if len(selected) >= 3:
            break
    return selected


def build_deterministic_qa_answer(
    question: str,
    documents: List[Document],
    retrieved_chunks: Optional[List[Dict[str, Any]]] = None,
    mode: str = "single",
) -> Dict[str, Any]:
    """
    Generate a strictly grounded fallback answer using extracted structured fields and
    page-level document text when Gemini is quota-exhausted or temporarily unavailable.
    Never invents or guesses answers, and never substitutes an unrelated field.
    """
    if not documents:
        return {
            "answer": NOT_FOUND_MESSAGE,
            "supported": False,
            "citations": [],
            "source": "fallback",
        }

    struct_lines, struct_citations, specific_intent_triggered = _match_structured_fields(question, documents)
    if struct_lines:
        body = "\n".join(struct_lines)
        return {
            "answer": f"{FALLBACK_HEADER}\n\n{body}",
            "supported": True,
            "citations": struct_citations[:4],
            "source": "fallback",
        }

    # If a concrete structured field (e.g. bank account number, due date, passport number) was requested
    # and NOT found, never fall back to unrelated snippets or fields.
    if specific_intent_triggered:
        return {
            "answer": NOT_FOUND_MESSAGE,
            "supported": False,
            "citations": [],
            "source": "fallback",
        }

    passage_citations = _search_supporting_passages(question, documents)
    if passage_citations:
        evidence_lines = [
            f"- {c['snippet']} [{c['filename']}, Page {c['page']}]"
            for c in passage_citations
        ]
        return {
            "answer": f"{FALLBACK_HEADER}\n\nRelevant evidence from the document:\n" + "\n".join(evidence_lines),
            "supported": True,
            "citations": passage_citations,
            "source": "fallback",
        }

    return {
        "answer": NOT_FOUND_MESSAGE,
        "supported": False,
        "citations": [],
        "source": "fallback",
    }
