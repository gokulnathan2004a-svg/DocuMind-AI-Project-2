import io
import json
from datetime import datetime, timezone
from typing import Any, Dict, List
import pandas as pd
from docx import Document as DocxDocument
from reportlab.lib.pagesizes import letter
from reportlab.lib.styles import getSampleStyleSheet
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer


def build_export_rows(
    export_type: str,
    docs: List[Any],
    comparison: Any = None,
    analytics: Dict[str, Any] | None = None,
    jobs: List[Any] | None = None,
) -> tuple[str, List[Dict[str, Any]], Dict[str, Any]]:
    rows: List[Dict[str, Any]] = []
    title = f"DocuMind AI — {export_type.replace('_', ' ').title()} Report"

    if export_type == "extracted_data":
        for d in docs:
            ext = d.extracted_data_json or {}
            imp = ext.get("important_fields") or {}
            rows.append({
                "document_id": d.id,
                "filename": d.filename,
                "category": d.category,
                "status": d.status,
                "pages": d.page_count,
                "confidence": d.confidence_score,
                "title": ext.get("title", ""),
                "dates": ", ".join(ext.get("dates") or []),
                "amounts": ", ".join(ext.get("amounts") or []),
                "invoice_number": imp.get("invoice_number", ""),
                "missing_fields": ", ".join(d.missing_fields_json or []),
                "review_status": d.review_status,
            })
    elif export_type == "invoice_details":
        for d in docs:
            if d.category != "Invoice":
                continue
            ext = d.extracted_data_json or {}
            imp = ext.get("important_fields") or {}
            rows.append({
                "document_id": d.id,
                "filename": d.filename,
                "invoice_number": imp.get("invoice_number", "—"),
                "invoice_date": imp.get("invoice_date", imp.get("earliest_date", "—")),
                "due_date": imp.get("due_date", "—"),
                "currency": imp.get("currency", "—"),
                "subtotal": imp.get("subtotal", "—"),
                "tax_gst": imp.get("tax_gst", "—"),
                "grand_total": imp.get("grand_total", imp.get("primary_amount", "—")),
                "primary_amount": imp.get("primary_amount", "—"),
                "earliest_date": imp.get("earliest_date", "—"),
                "latest_date": imp.get("latest_date", "—"),
                "confidence": d.confidence_score,
                "review_status": d.review_status,
            })
    elif export_type == "summary":
        for d in docs:
            s = d.summary_json or {}
            rows.append({
                "document_id": d.id,
                "filename": d.filename,
                "category": d.category,
                "short_summary": s.get("short_summary", "Not generated yet"),
                "detailed_summary": s.get("detailed_summary", ""),
                "entities": ", ".join(s.get("important_entities") or []),
            })
    elif export_type == "risk_report":
        for d in docs:
            r = d.risk_analysis_json or {}
            findings = r.get("findings") or []
            if not findings:
                rows.append({
                    "filename": d.filename,
                    "overall_risk": r.get("overall_risk_level", "low"),
                    "risk_category": "None Detected",
                    "risk_level": "low",
                    "reason": "No automated risk indicators triggered.",
                    "recommended_action": "Standard review.",
                })
            else:
                for f in findings:
                    rows.append({
                        "filename": d.filename,
                        "overall_risk": r.get("overall_risk_level", "low"),
                        "risk_category": f.get("risk_category", ""),
                        "risk_level": f.get("risk_level", ""),
                        "reason": f.get("reason", ""),
                        "source_reference": f.get("source_reference", ""),
                        "recommended_action": f.get("recommended_action", ""),
                    })
    elif export_type == "comparison" and comparison:
        diff = comparison.diff_data_json or {}
        for row in diff.get("comparison_table", []):
            flat = {"field": row.get("field_label"), "status": row.get("status")}
            for doc_id, val in (row.get("values") or {}).items():
                flat[f"doc_{doc_id[:8]}"] = val
            rows.append(flat)
    elif export_type == "analytics" and analytics:
        summary = analytics.get("summary") or {}
        for k, v in summary.items():
            rows.append({"metric": k, "value": v})
        for mv in analytics.get("missing_value_stats") or []:
            rows.append({"metric": f"missing_field:{mv['field']}", "value": f"{mv['missing_count']} ({mv['missing_pct']}%)"})
    elif export_type == "processing_history" and jobs is not None:
        for j in jobs:
            rows.append({
                "job_id": j.id,
                "document_id": j.document_id,
                "job_type": j.job_type,
                "status": j.status,
                "attempts": j.attempts,
                "last_error": j.last_error or "",
                "created_at": j.created_at.isoformat() if j.created_at else "",
                "updated_at": j.updated_at.isoformat() if j.updated_at else "",
            })

    meta = {
        "title": title,
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "record_count": len(rows),
    }
    return title, rows, meta


def render_export_bytes(export_type: str, fmt: str, title: str, rows: List[Dict[str, Any]], meta: Dict[str, Any]) -> tuple[bytes, str, str]:
    df = pd.DataFrame(rows) if rows else pd.DataFrame([{"message": "No matching records available"}])

    if fmt == "json":
        payload = json.dumps({"meta": meta, "records": rows}, indent=2, default=str).encode("utf-8")
        return payload, "application/json", f"documind_{export_type}.json"

    if fmt == "csv":
        buf = io.StringIO()
        df.to_csv(buf, index=False)
        return buf.getvalue().encode("utf-8"), "text/csv", f"documind_{export_type}.csv"

    if fmt == "xlsx":
        buf = io.BytesIO()
        with pd.ExcelWriter(buf, engine="openpyxl") as writer:
            df.to_excel(writer, index=False, sheet_name="Report")
        return buf.getvalue(), "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet", f"documind_{export_type}.xlsx"

    if fmt == "docx":
        doc = DocxDocument()
        doc.add_heading(title, level=1)
        doc.add_paragraph(f"Generated: {meta['generated_at']} | Records: {meta['record_count']}")
        if rows:
            cols = list(df.columns)
            table = doc.add_table(rows=1, cols=len(cols))
            table.style = "Table Grid"
            for idx, col in enumerate(cols):
                table.rows[0].cells[idx].text = str(col)
            for row in rows[:150]:
                cells = table.add_row().cells
                for idx, col in enumerate(cols):
                    cells[idx].text = str(row.get(col, ""))[:500]
        else:
            doc.add_paragraph("No records found for the selected export scope.")
        buf = io.BytesIO()
        doc.save(buf)
        return buf.getvalue(), "application/vnd.openxmlformats-officedocument.wordprocessingml.document", f"documind_{export_type}.docx"

    # PDF via ReportLab
    buf = io.BytesIO()
    pdf = SimpleDocTemplate(buf, pagesize=letter)
    styles = getSampleStyleSheet()
    story = [
        Paragraph(title, styles["Title"]),
        Paragraph(f"Generated at {meta['generated_at']} | Total records: {meta['record_count']}", styles["Normal"]),
        Spacer(1, 12),
    ]
    if not rows:
        story.append(Paragraph("No records found for this export.", styles["Normal"]))
    else:
        for idx, r in enumerate(rows[:100], start=1):
            story.append(Paragraph(f"<b>Record {idx}</b>", styles["Heading3"]))
            for k, v in r.items():
                safe_v = str(v).replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
                story.append(Paragraph(f"<b>{k}:</b> {safe_v[:1000]}", styles["Normal"]))
            story.append(Spacer(1, 8))
    pdf.build(story)
    return buf.getvalue(), "application/pdf", f"documind_{export_type}.pdf"
