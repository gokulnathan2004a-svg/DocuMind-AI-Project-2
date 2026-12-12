from datetime import datetime, timezone
import csv
import io
import re
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple
import openpyxl
import pdfplumber
import pymupdf
import pytesseract
from docx import Document as DocxDocument
from PIL import Image, UnidentifiedImageError
from pptx import Presentation


CATEGORIES = [
    "Resume / CV",
    "Invoice",
    "Agreement",
    "Contract",
    "Business documents",
    "Reports",
    "Certificates",
    "Other documents",
]

EMAIL_RE = re.compile(r"[a-zA-Z0-9._%+-]+@[a-zA-Z0-9.-]+\.[a-zA-Z]{2,}")
PHONE_RE = re.compile(
    r"(?<![A-Za-z0-9])"
    r"(?:"
    r"(?:\(\s*\+\d{1,3}\s*\)|\+\d{1,3})(?:[\s.-]?(?:\(\s*0\s*\)|\(\d{1,4}\)|\d{1,5})){2,5}|"
    r"(?:\(\s*\+?91\s*\)|(?:\+|00)?91[\s.-]?|0)?[6-9]\d{2}[\s.-]?\d{2,3}[\s.-]?\d{4,5}|"
    r"(?:\+?91[\s.-]?)?0\d{2,4}[\s.-]?\d{3,4}[\s.-]?\d{3,4}|"
    r"(?:\(\d{3}\)[\s.-]?|\d{3}[\s.-])\d{3}[\s.-]?\d{4}"
    r")"
    r"(?![A-Za-z0-9])"
)
PHONE_LABEL_LINE_RE = re.compile(
    r"\b(?:phone(?:\s*(?:no\.?|number|#))?|mobile(?:\s*(?:no\.?|number|#))?|mob\.?|"
    r"tel(?:ephone)?(?:\s*(?:no\.?|number|#))?|contact(?:\s*(?:no\.?|number|#))?|"
    r"cell(?:\s*(?:no\.?|number|#))?|whatsapp(?:\s*(?:no\.?|number|#))?|ph\.?(?:\s*no\.?)?)\b"
    r"\s*[:#=-]?\s*([^\n\r;]{6,48})",
    re.IGNORECASE,
)
LABELED_PHONE_TOKEN_RE = re.compile(
    r"(?:\(\s*\+?\d{1,4}\s*\)|\+\d{1,3})?[\s.-]?(?:\(\s*0\s*\)|\(\d{2,4}\)|\d{1,5})(?:[\s.-]?\d{2,6}){1,5}"
)
NON_PHONE_CONTEXT_RE = re.compile(
    r"\b(?:invoice|inv|bill|gstin|tin|pan|cin|tan|ifsc|account|acct|iban|swift|order|po|"
    r"reference|ref|ticket|zip|pin(?:code)?|postal|ssn|passport|license|reg(?:istration)?|"
    r"tax\s*id|dob|birth|salary|ctc|amount|total|subtotal|gst)\b\s*[:#-]?\s*$",
    re.IGNORECASE,
)

MONTH_PATTERN = (
    r"(?:Jan(?:uary)?|Feb(?:ruary)?|Mar(?:ch)?|Apr(?:il)?|May|Jun(?:e)?|"
    r"Jul(?:y)?|Aug(?:ust)?|Sep(?:t|tember)?|Oct(?:ober)?|Nov(?:ember)?|Dec(?:ember)?)"
)
DATE_RE = re.compile(
    rf"\b(?:"
    rf"\d{{4}}[-/]\d{{1,2}}[-/]\d{{1,2}}|"
    rf"\d{{1,2}}[/-]\d{{1,2}}[/-]\d{{2,4}}|"
    rf"\d{{1,2}}(?:st|nd|rd|th)?[\s-]+{MONTH_PATTERN},?[\s-]+\d{{2,4}}|"
    rf"{MONTH_PATTERN}\s+\d{{1,2}}(?:st|nd|rd|th)?,?\s+\d{{2,4}}"
    rf")\b",
    re.IGNORECASE,
)

NUM_GROUP_PATTERN = r"(?:\d{1,3}(?:,\d{2,3})+|\d+)(?:\.\d{1,2})?"
CURRENCY_PREFIX_PATTERN = r"(?:INR|USD|EUR|GBP|Rs\.?|₹|\$|€|£)"
CURRENCY_SUFFIX_PATTERN = r"(?:INR|USD|EUR|GBP|Rs\.?|₹)"

AMOUNT_RE = re.compile(
    rf"(?:{CURRENCY_PREFIX_PATTERN}\s*{NUM_GROUP_PATTERN}(?![A-Za-z0-9%])|"
    rf"(?<![A-Za-z0-9.]){NUM_GROUP_PATTERN}\s*{CURRENCY_SUFFIX_PATTERN}(?![A-Za-z0-9]))",
    re.IGNORECASE,
)

INVOICE_NO_RE = re.compile(
    r"\b(?:tax\s+invoice\s*(?:no\.?|number|id|#)\s*:?\s*|"
    r"invoice\s*(?:no\.?|number|id|#|:)\s*:?\s*|"
    r"bill\s*(?:no\.?|number|#)\s*:?\s*|"
    r"inv(?:oice)?\s*[-#]\s*)"
    r"([A-Z0-9][A-Z0-9/-]{1,28})\b",
    re.IGNORECASE,
)

CURRENCY_SYMBOL_MAP = {
    "INR": "₹",
    "RS": "₹",
    "RS.": "₹",
    "₹": "₹",
    "USD": "$",
    "$": "$",
    "EUR": "€",
    "€": "€",
    "GBP": "£",
    "£": "£",
}

CURRENCY_CODE_MAP = {
    "INR": "INR",
    "RS": "INR",
    "RS.": "INR",
    "₹": "INR",
    "USD": "USD",
    "$": "USD",
    "EUR": "EUR",
    "€": "EUR",
    "GBP": "GBP",
    "£": "GBP",
}


def parse_date_to_datetime(date_str: str) -> Optional[datetime]:
    cleaned = re.sub(r"(\d)(st|nd|rd|th)\b", r"\1", str(date_str).strip(), flags=re.IGNORECASE)
    cleaned = re.sub(r"\bSept\b", "Sep", cleaned, flags=re.IGNORECASE)
    cleaned = re.sub(r"\s+", " ", cleaned).strip(" ,")
    formats = (
        "%Y-%m-%d",
        "%Y/%m/%d",
        "%d %B %Y",
        "%d %b %Y",
        "%d-%B-%Y",
        "%d-%b-%Y",
        "%d %B, %Y",
        "%d %b, %Y",
        "%B %d %Y",
        "%b %d %Y",
        "%B %d, %Y",
        "%b %d, %Y",
        "%d-%m-%Y",
        "%d/%m/%Y",
        "%d-%m-%y",
        "%d/%m/%y",
        "%m-%d-%Y",
        "%m/%d/%Y",
        "%m-%d-%y",
        "%m/%d/%y",
    )
    for fmt in formats:
        try:
            return datetime.strptime(cleaned, fmt).replace(tzinfo=timezone.utc)
        except ValueError:
            continue
    return None


def _normalize_currency_token(raw_token: str) -> str:
    t = raw_token.strip().upper()
    if t.startswith("RS"):
        return "INR"
    return CURRENCY_CODE_MAP.get(t, "")


def detect_document_currency(text: str) -> str:
    if not text:
        return ""
    if "₹" in text or re.search(r"\b(?:INR|Rs\.?)\b", text, re.IGNORECASE):
        return "INR"
    if "$" in text or re.search(r"\bUSD\b", text, re.IGNORECASE):
        return "USD"
    if "€" in text or re.search(r"\bEUR\b", text, re.IGNORECASE):
        return "EUR"
    if "£" in text or re.search(r"\bGBP\b", text, re.IGNORECASE):
        return "GBP"
    return ""


def parse_amount_string(raw_amt: str, fallback_currency: str = "") -> Optional[Tuple[float, str, str]]:
    if not raw_amt:
        return None
    s = str(raw_amt).strip()
    currency = ""
    sym_match = re.search(r"(INR|USD|EUR|GBP|Rs\.?|₹|\$|€|£)", s, re.IGNORECASE)
    if sym_match:
        currency = _normalize_currency_token(sym_match.group(1))
    if not currency:
        currency = fallback_currency

    num_str = re.sub(r"[^\d.]", "", s)
    if not num_str or num_str.count(".") > 1:
        return None
    try:
        value = float(num_str)
    except ValueError:
        return None
    formatted = format_currency_amount(value, currency)
    return value, currency, formatted


def format_currency_amount(value: float, currency: str = "") -> str:
    symbol = CURRENCY_SYMBOL_MAP.get((currency or "").upper(), "")
    if symbol:
        return f"{symbol}{value:,.2f}"
    return f"{value:,.2f}"


def _strip_rtf(raw_rtf: str) -> str:
    text = re.sub(r"\\'[0-9a-fA-F]{2}", " ", raw_rtf)
    text = re.sub(r"\\[a-zA-Z]+\d*\s?", " ", text)
    text = re.sub(r"[{}]", " ", text)
    return re.sub(r"\s+", " ", text).strip()


def detect_category_from_content(text: str, filename: str) -> str:
    combined = f"{filename}\n{text[:6000]}".lower()
    scores: Dict[str, int] = {c: 0 for c in CATEGORIES}

    rules = {
        "Invoice": [
            "invoice", "bill to", "subtotal", "tax", "gst", "grand total",
            "amount due", "total due", "inv-", "remit to", "unit price", "due date",
        ],
        "Resume / CV": ["curriculum vitae", "resume", "work experience", "education", "skills", "linkedin.com", "bachelor", "master of"],
        "Agreement": ["agreement", "memorandum of understanding", "non-disclosure", "nda", "mutually agreed", "parties hereto"],
        "Contract": ["contract", "hereinafter", "governing law", "indemnification", "termination clause", "witnesseth", "breach"],
        "Reports": ["executive summary", "quarterly report", "annual report", "methodology", "findings", "chart", "kpi", "analysis"],
        "Certificates": ["certificate", "hereby certifies", "awarded to", "completion", "accredited", "license no", "iso "],
        "Business documents": ["purchase order", "proposal", "statement of work", "memo", "company policy", "quarterly", "budget"],
    }

    for cat, keywords in rules.items():
        for kw in keywords:
            if kw in combined:
                scores[cat] += 2 if kw in filename.lower() else 1

    best_cat = max(scores, key=lambda k: scores[k])
    if scores[best_cat] == 0:
        return "Other documents"
    return best_cat


def extract_text_and_tables(file_path: Path, extension: str) -> Tuple[List[Dict[str, Any]], List[Dict[str, Any]], bool]:
    ext = extension.lower()
    if not file_path.exists():
        raise ValueError(f"Stored document file not found at {file_path.name}.")
    if file_path.stat().st_size == 0:
        raise ValueError(f"Document '{file_path.name}' is empty (0 bytes).")

    pages: List[Dict[str, Any]] = []
    tables: List[Dict[str, Any]] = []
    ocr_used = False

    if ext == ".pdf":
        try:
            doc = pymupdf.open(str(file_path))
        except Exception as exc:
            raise ValueError(f"Unable to open PDF document (file may be corrupted or invalid): {exc}") from exc

        try:
            if getattr(doc, "needs_pass", False):
                raise ValueError("PDF document is encrypted or password-protected and cannot be processed.")
            if doc.page_count == 0:
                raise ValueError("PDF document contains 0 readable pages.")

            for i, page in enumerate(doc):
                page_num = i + 1
                page_ocr = False
                txt = (page.get_text("text") or "").strip()
                if len(txt) < 40:
                    # Scanned or image-heavy page -> render & run Tesseract OCR
                    try:
                        pix = page.get_pixmap(dpi=200)
                        img = Image.open(io.BytesIO(pix.tobytes("png")))
                        ocr_txt = pytesseract.image_to_string(img).strip()
                        if ocr_txt:
                            txt = ocr_txt
                            page_ocr = True
                            ocr_used = True
                    except Exception:
                        # Keep any native text on the page even if OCR fallback fails for a single page
                        pass
                pages.append({"page": page_num, "text": txt, "ocr": page_ocr})
        finally:
            doc.close()

        try:
            with pdfplumber.open(str(file_path)) as pdf:
                for p_idx, p in enumerate(pdf.pages[:20]):
                    extracted_tables = p.extract_tables() or []
                    for t in extracted_tables[:5]:
                        cleaned_rows = [[(cell or "").strip() for cell in row] for row in t if row]
                        if cleaned_rows:
                            tables.append({"page": p_idx + 1, "rows": cleaned_rows[:50]})
        except Exception:
            pass

    elif ext in {".png", ".jpg", ".jpeg"}:
        try:
            with Image.open(str(file_path)) as img:
                img.verify()
            with Image.open(str(file_path)) as img:
                ocr_txt = pytesseract.image_to_string(img).strip()
        except (UnidentifiedImageError, OSError) as exc:
            raise ValueError(f"Unreadable or corrupted image file ({ext}): {exc}") from exc
        ocr_used = True
        pages.append({"page": 1, "text": ocr_txt, "ocr": True})

    elif ext == ".docx":
        try:
            docx_doc = DocxDocument(str(file_path))
        except Exception as exc:
            raise ValueError(f"Unable to open DOCX document (file may be corrupted): {exc}") from exc
        paras = [p.text.strip() for p in docx_doc.paragraphs if p.text.strip()]
        for t_idx, tbl in enumerate(docx_doc.tables[:15]):
            rows = [[cell.text.strip() for cell in row.cells] for row in tbl.rows]
            if rows:
                tables.append({"page": 1, "table_index": t_idx + 1, "rows": rows[:50]})
        chunk_size = 25
        if not paras and tables:
            paras = ["\n".join(" | ".join(r) for r in t["rows"]) for t in tables]
        for idx in range(0, max(1, len(paras)), chunk_size):
            slice_txt = "\n".join(paras[idx : idx + chunk_size])
            pages.append({"page": (idx // chunk_size) + 1, "text": slice_txt, "ocr": False})

    elif ext == ".doc":
        raw_bytes = file_path.read_bytes()
        decoded = raw_bytes.decode("utf-8", errors="ignore")
        printable = re.sub(r"[^\x20-\x7E\n\r\t]", " ", decoded)
        printable = re.sub(r"\s{3,}", "\n", printable).strip()
        pages.append({"page": 1, "text": printable, "ocr": False})

    elif ext in {".txt", ".rtf"}:
        raw_txt = file_path.read_text(encoding="utf-8", errors="replace")
        if ext == ".rtf":
            raw_txt = _strip_rtf(raw_txt)
        lines = raw_txt.splitlines()
        for idx in range(0, max(1, len(lines)), 60):
            pages.append({"page": (idx // 60) + 1, "text": "\n".join(lines[idx : idx + 60]), "ocr": False})

    elif ext in {".xlsx", ".xls"}:
        try:
            wb = openpyxl.load_workbook(str(file_path), data_only=True, read_only=True)
        except Exception as exc:
            raise ValueError(f"Unable to open spreadsheet ({ext}): {exc}") from exc
        try:
            for s_idx, sheet_name in enumerate(wb.sheetnames[:15]):
                ws = wb[sheet_name]
                rows = []
                for row in ws.iter_rows(max_row=200, values_only=True):
                    row_vals = [str(v) if v is not None else "" for v in row]
                    if any(row_vals):
                        rows.append(row_vals)
                if rows:
                    tables.append({"page": s_idx + 1, "sheet": sheet_name, "rows": rows[:100]})
                sheet_text = f"Sheet: {sheet_name}\n" + "\n".join(" | ".join(r) for r in rows[:100])
                pages.append({"page": s_idx + 1, "text": sheet_text, "ocr": False})
        finally:
            wb.close()

    elif ext == ".csv":
        raw_csv = file_path.read_text(encoding="utf-8", errors="replace")
        reader = csv.reader(io.StringIO(raw_csv))
        rows = [r for _, r in zip(range(200), reader)]
        if rows:
            tables.append({"page": 1, "rows": rows[:100]})
        pages.append({"page": 1, "text": "\n".join(" | ".join(r) for r in rows), "ocr": False})

    elif ext == ".pptx":
        try:
            prs = Presentation(str(file_path))
        except Exception as exc:
            raise ValueError(f"Unable to open presentation (.pptx): {exc}") from exc
        for s_idx, slide in enumerate(prs.slides):
            texts = []
            for shape in slide.shapes:
                if hasattr(shape, "text") and shape.text.strip():
                    texts.append(shape.text.strip())
                if shape.has_table:
                    t_rows = [[c.text.strip() for c in r.cells] for r in shape.table.rows]
                    tables.append({"page": s_idx + 1, "rows": t_rows[:50]})
            pages.append({"page": s_idx + 1, "text": "\n".join(texts), "ocr": False})

    if not pages:
        pages.append({"page": 1, "text": "", "ocr": ocr_used})

    return pages, tables, ocr_used


def _extract_amount_from_fragment(fragment: str, fallback_currency: str) -> Optional[Tuple[float, str, str]]:
    if not fragment:
        return None
    # Remove percentage expressions such as "(18%)" or "@ 18%" so tax rates are never mistaken for monetary amounts
    cleaned = re.sub(r"\(?\s*@?\s*\d+(?:\.\d+)?\s*%\s*\)?", " ", fragment)

    explicit = AMOUNT_RE.findall(cleaned)
    if explicit:
        parsed = parse_amount_string(explicit[-1], fallback_currency=fallback_currency)
        if parsed:
            return parsed

    # Fall back to bare number in a labeled monetary fragment (e.g. "Subtotal: 6,500.00")
    bare_matches = list(re.finditer(rf"(?<![A-Za-z0-9.]){NUM_GROUP_PATTERN}(?![A-Za-z0-9%])", cleaned))
    if bare_matches:
        # Prefer values with decimals if present, otherwise take the rightmost numeric token
        decimal_matches = [m for m in bare_matches if "." in m.group(0)]
        chosen = decimal_matches[-1] if decimal_matches else bare_matches[-1]
        parsed = parse_amount_string(chosen.group(0), fallback_currency=fallback_currency)
        if parsed:
            return parsed
    return None


def _extract_labeled_amount(
    lines: List[str],
    tables: List[Dict[str, Any]],
    label_patterns: List[re.Pattern],
    fallback_currency: str,
    exclude_line_re: Optional[re.Pattern] = None,
) -> Optional[Tuple[float, str, str]]:
    stop_label_re = re.compile(
        r"\b(?:grand\s+total|total\s+payable|net\s+payable|total\s+due|amount\s+due|"
        r"sub[\s-]*total|gst|cgst|sgst|igst|vat|tax\s+amount|sales\s+tax)\b",
        re.IGNORECASE,
    )

    for pattern in label_patterns:
        # 1. Check text lines (same line or immediate next line)
        for idx, line in enumerate(lines):
            if exclude_line_re and exclude_line_re.search(line):
                continue
            m = pattern.search(line)
            if not m:
                continue
            tail = line[m.end():].strip(" :-\t|")
            next_lbl = stop_label_re.search(tail)
            if next_lbl and next_lbl.start() > 0:
                tail = tail[: next_lbl.start()].strip(" :-\t|")

            parsed = _extract_amount_from_fragment(tail, fallback_currency)
            if parsed:
                return parsed

            # If label was alone on its line (e.g. PDF table split across two lines), inspect next non-empty line
            if not tail and idx + 1 < len(lines):
                nxt = lines[idx + 1].strip()
                if nxt and not stop_label_re.search(nxt) and not (exclude_line_re and exclude_line_re.search(nxt)):
                    parsed_next = _extract_amount_from_fragment(nxt, fallback_currency)
                    if parsed_next:
                        return parsed_next

        # 2. Check extracted tables (matching label cell -> rightmost monetary cell in the row)
        for tbl in tables:
            for row in tbl.get("rows") or []:
                for c_idx, cell in enumerate(row):
                    cell_txt = (cell or "").strip()
                    if not cell_txt:
                        continue
                    if exclude_line_re and exclude_line_re.search(cell_txt):
                        continue
                    if pattern.search(cell_txt):
                        for right_cell in reversed(row[c_idx + 1 :]):
                            parsed_cell = _extract_amount_from_fragment(right_cell, fallback_currency)
                            if parsed_cell:
                                return parsed_cell
    return None


def _extract_labeled_date(
    lines: List[str],
    tables: List[Dict[str, Any]],
    label_patterns: List[re.Pattern],
) -> Optional[str]:
    for pattern in label_patterns:
        for idx, line in enumerate(lines):
            m = pattern.search(line)
            if not m:
                continue
            tail = line[m.end():].strip(" :-\t|")
            dm = DATE_RE.search(tail)
            if dm:
                return dm.group(0).strip()
            if not tail and idx + 1 < len(lines):
                nxt = lines[idx + 1].strip()
                dm_next = DATE_RE.search(nxt)
                if dm_next:
                    return dm_next.group(0).strip()

        for tbl in tables:
            for row in tbl.get("rows") or []:
                for c_idx, cell in enumerate(row):
                    cell_txt = (cell or "").strip()
                    if cell_txt and pattern.search(cell_txt):
                        for right_cell in row[c_idx + 1 :]:
                            dm_cell = DATE_RE.search(right_cell or "")
                            if dm_cell:
                                return dm_cell.group(0).strip()
    return None


def _normalize_ocr_phone_span(span: str) -> str:
    """Fix common OCR glyph slips (O/o->0, I/l->1) only inside explicit phone-labeled spans."""
    chars = list(span)
    for idx, ch in enumerate(chars):
        prev_c = chars[idx - 1] if idx > 0 else ""
        next_c = chars[idx + 1] if idx + 1 < len(chars) else ""
        if ch in ("O", "o") and (prev_c.isdigit() or next_c.isdigit() or prev_c in "+- ()" or next_c in "- ()"):
            chars[idx] = "0"
        elif ch in ("I", "l") and (prev_c.isdigit() or next_c.isdigit() or prev_c in "+- ()" or next_c in "- ()"):
            chars[idx] = "1"
    return "".join(chars)


def _is_valid_phone_candidate(candidate: str, left_context: str = "", right_context: str = "", labeled: bool = False) -> bool:
    cand = (candidate or "").strip(" \t.,;|")
    if not cand:
        return False

    # Reject email/URL/currency/percentage adjacency
    if "@" in cand or left_context.endswith(("@", "://", "/")) or right_context.startswith(("@", "%")):
        return False
    if re.match(r"^\s*(?:INR|USD|EUR|GBP|Rs\.?|₹|\$|€|£)\b", right_context, re.IGNORECASE):
        return False
    if re.search(r"(?:INR|USD|EUR|GBP|Rs\.?|₹|\$|€|£)\s*$", left_context, re.IGNORECASE):
        return False

    # Reject non-phone identifier contexts unless explicitly labeled on the same span
    if not labeled and NON_PHONE_CONTEXT_RE.search(left_context[-40:]):
        return False

    # Reject dates, year ranges, decimal amounts, slash-separated fractions
    if DATE_RE.fullmatch(cand):
        return False
    if re.fullmatch(r"(?:19|20)\d{2}[\s\-–—]+(?:19|20)\d{2}", cand):
        return False
    if re.fullmatch(r"\d{1,2}[/-]\d{1,2}[/-]\d{2,4}", cand) or re.fullmatch(r"\d{4}[/-]\d{1,2}[/-]\d{1,2}", cand):
        return False
    if re.search(r"\.\d{2}$", cand) and "," in cand:
        return False
    if "/" in cand and not labeled:
        return False

    digits = re.sub(r"\D", "", cand)
    has_country_prefix = cand.lstrip().startswith("+") or cand.lstrip().startswith("(+")
    if has_country_prefix:
        if not (8 <= len(digits) <= 15):
            return False
    elif labeled:
        if not (7 <= len(digits) <= 15):
            return False
        # Avoid 8-digit YYYYMMDD dates like 20261207
        if len(digits) == 8 and digits.startswith(("19", "20")):
            return False
    else:
        if not (10 <= len(digits) <= 13):
            return False

    # Reject dummy repeating digit sequences such as 0000000000
    if len(set(digits)) <= 2:
        return False
    return True


def _normalize_phone_digits_key(phone: str) -> str:
    digits = re.sub(r"\D", "", phone)
    if len(digits) == 12 and digits.startswith("91") and digits[2] in "6789":
        return digits[2:]
    if len(digits) == 11 and digits.startswith("0") and digits[1] in "6789":
        return digits[1:]
    return digits


def extract_phone_numbers_with_pages(pages: List[Dict[str, Any]]) -> Tuple[List[str], List[int]]:
    """
    Scan every page with multiple international, Indian, and OCR-aware patterns.
    Never fabricates phone numbers; filters out dates, IDs, amounts, and PIN codes.
    """
    selected_by_key: Dict[str, str] = {}
    pages_with_phones: List[int] = []

    def _register(cand: str, page_num: int) -> None:
        cleaned = re.sub(r"\s+", " ", cand).strip(" \t.,;|")
        key = _normalize_phone_digits_key(cleaned)
        if not key:
            return
        existing = selected_by_key.get(key)
        # Prefer explicit country-code representation (+91..., +44...) over bare local form
        if existing is None or (cleaned.startswith("+") and not existing.startswith("+")):
            selected_by_key[key] = cleaned
        if page_num not in pages_with_phones:
            pages_with_phones.append(page_num)

    for page in pages:
        page_num = int(page.get("page") or 1)
        page_text = str(page.get("text") or "")
        if not page_text:
            continue

        # Pass 1: Explicit phone-labeled lines (supports OCR glyph normalization)
        for lm in PHONE_LABEL_LINE_RE.finditer(page_text):
            raw_span = lm.group(1)
            norm_span = _normalize_ocr_phone_span(raw_span)
            for pm in PHONE_RE.finditer(norm_span):
                cand = pm.group(0)
                if _is_valid_phone_candidate(cand, norm_span[:pm.start()], norm_span[pm.end():], labeled=True):
                    _register(cand, page_num)
            for tm in LABELED_PHONE_TOKEN_RE.finditer(norm_span):
                cand = tm.group(0).strip()
                if _is_valid_phone_candidate(cand, norm_span[:tm.start()], norm_span[tm.end():], labeled=True):
                    _register(cand, page_num)

        # Pass 2: General multi-pattern matching across entire page text
        for pm in PHONE_RE.finditer(page_text):
            cand = pm.group(0)
            left_ctx = page_text[max(0, pm.start() - 50):pm.start()]
            right_ctx = page_text[pm.end():min(len(page_text), pm.end() + 20)]
            if _is_valid_phone_candidate(cand, left_ctx, right_ctx, labeled=False):
                _register(cand, page_num)

    return list(selected_by_key.values())[:10], sorted(pages_with_phones)


def filter_verified_phones(candidates: List[str], full_text: str) -> List[str]:
    """Only retain phone candidates that pass strict validation and appear in document text."""
    text_digits = re.sub(r"\D", "", full_text or "")
    kept: List[str] = []
    for raw in candidates or []:
        cand = str(raw or "").strip()
        if not cand:
            continue
        digits = re.sub(r"\D", "", cand)
        if not _is_valid_phone_candidate(cand, labeled=True):
            continue
        if digits and digits in text_digits and cand not in kept:
            kept.append(cand)
    return kept


def compute_field_completeness(category: str, extracted: Dict[str, Any]) -> Dict[str, List[str]]:
    """
    Distinguish required vs optional missing fields by document category.
    Optional missing fields (e.g., phone on an email-bearing Resume / CV, or due_date on an Invoice)
    must not be escalated into required missing fields or medium-severity risks.
    """
    important = extracted.get("important_fields") or {}
    contact = extracted.get("contact_info") or {}
    dates = extracted.get("dates") or []
    amounts = extracted.get("amounts") or []
    emails = contact.get("emails") or []
    phones = contact.get("phones") or []

    has_any_date = bool(
        dates
        or important.get("invoice_date")
        or important.get("due_date")
        or important.get("earliest_date")
        or important.get("latest_date")
    )
    has_any_amount = bool(
        important.get("primary_amount")
        or important.get("grand_total")
        or amounts
    )

    spec_by_cat: Dict[str, Dict[str, List[str]]] = {
        "Invoice": {
            "required": ["invoice_number", "primary_amount", "dates"],
            "optional": ["due_date", "subtotal", "tax_gst", "emails", "phones"],
        },
        "Agreement": {
            "required": ["dates", "signature_indicator_detected"],
            "optional": ["primary_amount", "emails", "phones"],
        },
        "Contract": {
            "required": ["dates", "primary_amount", "signature_indicator_detected"],
            "optional": ["emails", "phones"],
        },
        "Resume / CV": {
            "required": ["emails"],
            "optional": ["phones"],
        },
    }

    def _is_missing(key: str) -> Optional[str]:
        if key == "dates" and not has_any_date:
            return "dates"
        if key == "emails" and not emails:
            return "email"
        if key == "phones" and not phones:
            return "phone"
        if key == "invoice_number" and not important.get("invoice_number"):
            return "invoice_number"
        if key == "primary_amount" and not has_any_amount:
            return "amount"
        if key == "signature_indicator_detected" and not important.get("signature_indicator_detected"):
            return "signature"
        if key == "due_date" and not important.get("due_date"):
            return "due_date"
        if key == "subtotal" and not important.get("subtotal"):
            return "subtotal"
        if key == "tax_gst" and not important.get("tax_gst"):
            return "tax_gst"
        return None

    cat_spec = spec_by_cat.get(category, {"required": [], "optional": ["dates", "emails", "phones"]})
    required_missing: List[str] = []
    optional_missing: List[str] = []

    for req in cat_spec["required"]:
        label = _is_missing(req)
        if label:
            required_missing.append(label)

    for opt in cat_spec["optional"]:
        label = _is_missing(opt)
        if label and label not in required_missing:
            optional_missing.append(label)

    return {
        "required_missing": required_missing,
        "optional_missing": optional_missing,
    }


def compute_missing_fields(category: str, extracted: Dict[str, Any]) -> List[str]:
    return compute_field_completeness(category, extracted)["required_missing"]


def compute_extraction_confidence(
    pages: List[Dict[str, Any]],
    category: str,
    extracted: Dict[str, Any],
    missing_fields: List[str],
) -> float:
    full_text = "\n".join(p.get("text", "") for p in pages)
    char_count = len(full_text.strip())
    if char_count == 0:
        return 0.15

    any_ocr = any(p.get("ocr") for p in pages)
    field_conf: Dict[str, float] = extracted.get("field_confidence") or {}

    if category == "Invoice":
        key_conf_values = [
            field_conf.get("invoice_number", 0.0),
            field_conf.get("invoice_date", 0.0) or (0.72 if extracted.get("dates") else 0.0),
            field_conf.get("primary_amount", 0.0),
        ]
        optional_conf = [
            field_conf.get(k, 0.0)
            for k in ("due_date", "subtotal", "tax_gst", "currency")
            if field_conf.get(k, 0.0) > 0
        ]
        weighted = (sum(key_conf_values) / len(key_conf_values)) * 0.8 + (
            (sum(optional_conf) / len(optional_conf)) * 0.2 if optional_conf else 0.0
        )
        if any_ocr:
            weighted = min(weighted, 0.84)
        penalty = 0.08 * len(missing_fields)
        return round(max(0.25, min(0.97, weighted - penalty)), 2)

    base_conf = 0.88 if not any_ocr else 0.74
    if char_count < 80:
        base_conf -= 0.12
    penalty = 0.07 * len(missing_fields)
    return round(max(0.25, min(0.97, base_conf - penalty)), 2)


def deterministic_field_extraction(
    pages: List[Dict[str, Any]],
    tables: List[Dict[str, Any]],
    filename: str,
    category: str,
) -> Tuple[Dict[str, Any], List[str], float]:
    full_text = "\n".join(p.get("text", "") for p in pages)
    lines = [ln.strip() for ln in full_text.splitlines() if ln.strip()]
    title = lines[0][:140] if lines else filename
    any_ocr = any(p.get("ocr") for p in pages)

    emails = sorted(set(EMAIL_RE.findall(full_text)))[:10]
    email_pages = sorted(
        int(p.get("page") or 1)
        for p in pages
        if EMAIL_RE.search(str(p.get("text") or ""))
    )
    phones, phone_pages = extract_phone_numbers_with_pages(pages)

    # Deduplicate dates and sort chronologically when parseable
    raw_dates = list(dict.fromkeys(m.strip() for m in DATE_RE.findall(full_text)))
    dates = sorted(
        raw_dates,
        key=lambda d: (parse_date_to_datetime(d) is None, parse_date_to_datetime(d) or datetime.max.replace(tzinfo=timezone.utc), d),
    )[:20]

    doc_currency = detect_document_currency(full_text)

    # Extract invoice number from text lines and tables
    inv_matches = INVOICE_NO_RE.findall(full_text)
    invoice_number = inv_matches[0].strip() if inv_matches else ""
    inv_labeled = bool(invoice_number)
    if not invoice_number:
        inv_label_only = re.compile(r"\b(?:tax\s+)?invoice\s*(?:no\.?|number|id|#)\s*:?\s*$", re.IGNORECASE)
        for idx, line in enumerate(lines):
            if inv_label_only.search(line) and idx + 1 < len(lines):
                cand = lines[idx + 1].strip()
                if re.match(r"^[A-Z0-9][A-Z0-9/-]{1,28}$", cand, re.IGNORECASE) and any(ch.isdigit() for ch in cand):
                    invoice_number = cand
                    inv_labeled = True
                    break

    # Label-aware Invoice Date and Due Date
    invoice_date = _extract_labeled_date(
        lines,
        tables,
        [
            re.compile(r"\b(?:invoice\s+date|date\s+of\s+invoice|bill\s+date|issued?\s+(?:date|on))\b", re.IGNORECASE),
            re.compile(r"(?<!due\s)(?<!expiry\s)(?<!birth\s)\bdate\b\s*:", re.IGNORECASE),
        ],
    )
    due_date = _extract_labeled_date(
        lines,
        tables,
        [
            re.compile(r"\b(?:payment\s+due\s+date|due\s+date|due\s+on|pay\s+by)\b", re.IGNORECASE),
        ],
    )
    if invoice_date and invoice_date not in dates:
        dates.append(invoice_date)
    if due_date and due_date not in dates:
        dates.append(due_date)
    dates = sorted(
        list(dict.fromkeys(dates)),
        key=lambda d: (parse_date_to_datetime(d) is None, parse_date_to_datetime(d) or datetime.max.replace(tzinfo=timezone.utc), d),
    )[:20]

    # Label-aware Grand Total, Subtotal, Tax/GST
    grand_total_parsed = _extract_labeled_amount(
        lines,
        tables,
        [
            re.compile(r"\b(?:grand\s+total|total\s+payable|net\s+payable|total\s+amount\s+due|amount\s+payable|balance\s+due|invoice\s+total)\b", re.IGNORECASE),
            re.compile(r"\b(?:total\s+due|amount\s+due|net\s+total|final\s+total|total\s+amount)\b", re.IGNORECASE),
            re.compile(r"(?<!sub)(?<!sub-)(?<!line\s)(?<!item\s)(?<!unit\s)\btotal\b(?!\s*(?:tax|gst|vat|qty|quantity|items?|pages?|hours?|discount))", re.IGNORECASE),
        ],
        fallback_currency=doc_currency,
    )

    # Prefer Grand Total's explicit currency if present
    effective_currency = (grand_total_parsed[1] if grand_total_parsed and grand_total_parsed[1] else "") or doc_currency

    subtotal_parsed = _extract_labeled_amount(
        lines,
        tables,
        [
            re.compile(r"\b(?:sub[\s-]*total|taxable\s+(?:value|amount)|net\s+amount)\b", re.IGNORECASE),
        ],
        fallback_currency=effective_currency,
        exclude_line_re=re.compile(r"\b(?:net\s+payable|grand\s+total)\b", re.IGNORECASE),
    )

    tax_exclude = re.compile(r"\b(?:gstin|gst\s*no|gst\s*reg|tax\s*id|tax\s+invoice|taxable)\b", re.IGNORECASE)
    tax_parsed = _extract_labeled_amount(
        lines,
        tables,
        [
            re.compile(r"\b(?:total\s+gst|total\s+tax|tax\s*/\s*gst|gst\s+amount|tax\s+amount|sales\s+tax|igst|gst|vat|tax)\b", re.IGNORECASE),
        ],
        fallback_currency=effective_currency,
        exclude_line_re=tax_exclude,
    )
    if tax_parsed is None:
        cgst = _extract_labeled_amount(lines, tables, [re.compile(r"\bcgst\b", re.IGNORECASE)], fallback_currency=effective_currency, exclude_line_re=tax_exclude)
        sgst = _extract_labeled_amount(lines, tables, [re.compile(r"\bsgst\b", re.IGNORECASE)], fallback_currency=effective_currency, exclude_line_re=tax_exclude)
        if cgst or sgst:
            tax_val = (cgst[0] if cgst else 0.0) + (sgst[0] if sgst else 0.0)
            tax_curr = (cgst[1] if cgst else "") or (sgst[1] if sgst else "") or effective_currency
            tax_parsed = (tax_val, tax_curr, format_currency_amount(tax_val, tax_curr))

    # Extract all currency-tagged amounts from document body
    raw_amounts = list(dict.fromkeys(m.strip() for m in AMOUNT_RE.findall(full_text)))
    normalized_amounts: List[str] = []
    parsed_body_amounts: List[Tuple[float, str, str]] = []
    for raw_a in raw_amounts:
        p = parse_amount_string(raw_a, fallback_currency=effective_currency)
        if p:
            parsed_body_amounts.append(p)
            if p[2] not in normalized_amounts:
                normalized_amounts.append(p[2])

    for labeled in (subtotal_parsed, tax_parsed, grand_total_parsed):
        if labeled:
            formatted_val = format_currency_amount(labeled[0], labeled[1] or effective_currency)
            if formatted_val not in normalized_amounts:
                normalized_amounts.append(formatted_val)

    important_fields: Dict[str, Any] = {}
    field_confidence: Dict[str, float] = {}

    if invoice_number:
        important_fields["invoice_number"] = invoice_number
        field_confidence["invoice_number"] = 0.80 if any_ocr else (0.95 if inv_labeled else 0.78)
    else:
        field_confidence["invoice_number"] = 0.0

    if invoice_date:
        important_fields["invoice_date"] = invoice_date
        field_confidence["invoice_date"] = 0.80 if any_ocr else 0.95
    else:
        field_confidence["invoice_date"] = 0.0

    if due_date:
        important_fields["due_date"] = due_date
        field_confidence["due_date"] = 0.80 if any_ocr else 0.95
    else:
        field_confidence["due_date"] = 0.0

    if effective_currency:
        important_fields["currency"] = effective_currency
        field_confidence["currency"] = 0.82 if any_ocr else 0.95

    if subtotal_parsed:
        sub_fmt = format_currency_amount(subtotal_parsed[0], subtotal_parsed[1] or effective_currency)
        important_fields["subtotal"] = sub_fmt
        important_fields["subtotal_numeric"] = round(subtotal_parsed[0], 2)
        field_confidence["subtotal"] = 0.79 if any_ocr else 0.94
    else:
        field_confidence["subtotal"] = 0.0

    if tax_parsed:
        tax_fmt = format_currency_amount(tax_parsed[0], tax_parsed[1] or effective_currency)
        important_fields["tax_gst"] = tax_fmt
        important_fields["tax_gst_numeric"] = round(tax_parsed[0], 2)
        field_confidence["tax_gst"] = 0.79 if any_ocr else 0.94
    else:
        field_confidence["tax_gst"] = 0.0

    if grand_total_parsed:
        gt_fmt = format_currency_amount(grand_total_parsed[0], grand_total_parsed[1] or effective_currency)
        important_fields["grand_total"] = gt_fmt
        important_fields["grand_total_numeric"] = round(grand_total_parsed[0], 2)
        important_fields["primary_amount"] = gt_fmt
        important_fields["primary_amount_numeric"] = round(grand_total_parsed[0], 2)
        field_confidence["grand_total"] = 0.82 if any_ocr else 0.96
        field_confidence["primary_amount"] = 0.82 if any_ocr else 0.96
    elif parsed_body_amounts:
        # Unlabeled fallback only when no Grand Total / Total Due label was found
        parsed_body_amounts.sort(key=lambda x: x[0], reverse=True)
        top_val, top_curr, top_fmt = parsed_body_amounts[0]
        important_fields["primary_amount"] = top_fmt
        important_fields["primary_amount_numeric"] = round(top_val, 2)
        if top_curr and "currency" not in important_fields:
            important_fields["currency"] = top_curr
            field_confidence["currency"] = 0.78 if any_ocr else 0.88
        field_confidence["primary_amount"] = 0.68 if any_ocr else 0.76
    else:
        field_confidence["primary_amount"] = 0.0

    if dates:
        important_fields["earliest_date"] = dates[0]
        important_fields["latest_date"] = dates[-1]

    if emails:
        field_confidence["emails"] = 0.85 if any_ocr else 0.96
    else:
        field_confidence["emails"] = 0.0

    if phones:
        field_confidence["phones"] = 0.84 if any_ocr else 0.95
    else:
        field_confidence["phones"] = 0.0

    # Signature detection heuristic
    lower_txt = full_text.lower()
    has_signature_marker = any(k in lower_txt for k in ("signed by", "authorized signature", "signature:", "/s/", "digitally signed"))
    important_fields["signature_indicator_detected"] = has_signature_marker

    extracted = {
        "title": title,
        "document_type": category,
        "names": [],
        "dates": dates,
        "amounts": normalized_amounts[:20],
        "contact_info": {
            "emails": emails,
            "phones": phones,
            "addresses": [],
        },
        "important_fields": important_fields,
        "field_confidence": field_confidence,
        "tables": tables[:10],
        "key_details": lines[:6],
        "page_references": [{"page": p["page"], "char_count": len(p["text"])} for p in pages],
        "page_evidence": {
            "checked_pages": [int(p.get("page") or idx + 1) for idx, p in enumerate(pages)],
            "email_pages": email_pages,
            "phone_pages": phone_pages,
        },
    }

    completeness = compute_field_completeness(category, extracted)
    missing_fields = completeness["required_missing"]
    extracted["optional_missing_fields"] = completeness["optional_missing"]
    extracted["field_requirements"] = completeness
    confidence = compute_extraction_confidence(pages, category, extracted, missing_fields)

    return extracted, missing_fields, confidence

