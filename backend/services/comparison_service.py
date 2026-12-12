from typing import Any, Dict, List
from backend.models.db_models import Document


def compute_deterministic_comparison(docs: List[Document]) -> Dict[str, Any]:
    """
    Produces strictly deterministic extracted comparison data across 2+ documents,
    kept separate from AI interpretation.
    """
    doc_summaries = []
    all_fields_keys = set()
    field_matrix: Dict[str, Dict[str, Any]] = {}

    standard_keys = [
        ("category", "Document Category"),
        ("page_count", "Page Count"),
        ("confidence_score", "Confidence Score"),
        ("invoice_number", "Invoice Number"),
        ("invoice_date", "Invoice Date"),
        ("due_date", "Due Date"),
        ("currency", "Currency"),
        ("subtotal", "Subtotal"),
        ("tax_gst", "Tax / GST"),
        ("primary_amount", "Primary Amount"),
        ("earliest_date", "Earliest Date"),
        ("latest_date", "Latest Date"),
        ("emails", "Emails"),
        ("phones", "Phones"),
        ("signature_indicator_detected", "Signature Marker"),
    ]

    for doc in docs:
        ext = doc.extracted_data_json or {}
        imp = ext.get("important_fields") or {}
        contact = ext.get("contact_info") or {}
        flat = {
            "category": doc.category,
            "page_count": doc.page_count,
            "confidence_score": doc.confidence_score,
            "invoice_number": imp.get("invoice_number", "—"),
            "invoice_date": imp.get("invoice_date", "—"),
            "due_date": imp.get("due_date", "—"),
            "currency": imp.get("currency", "—"),
            "subtotal": imp.get("subtotal", "—"),
            "tax_gst": imp.get("tax_gst", "—"),
            "primary_amount": imp.get("primary_amount", "—"),
            "earliest_date": imp.get("earliest_date", "—"),
            "latest_date": imp.get("latest_date", "—"),
            "emails": ", ".join(contact.get("emails") or []) or "—",
            "phones": ", ".join(contact.get("phones") or []) or "—",
            "signature_indicator_detected": "Yes" if imp.get("signature_indicator_detected") else "No",
            "dates_all": ext.get("dates") or [],
            "amounts_all": ext.get("amounts") or [],
        }
        for k, v in imp.items():
            if k not in flat and not k.endswith("_numeric") and k != "grand_total":
                flat[k] = v
                all_fields_keys.add(k)

        field_matrix[doc.id] = flat
        doc_summaries.append({
            "document_id": doc.id,
            "filename": doc.filename,
            "category": doc.category,
            "page_count": doc.page_count,
            "dates": ext.get("dates") or [],
            "amounts": ext.get("amounts") or [],
            "missing_fields": doc.missing_fields_json or [],
            "key_details": ext.get("key_details") or [],
        })

    comparison_rows = []
    matching_fields = []
    different_fields = []
    missing_fields_comparison = []

    ordered_keys = list(standard_keys) + [(k, k.replace("_", " ").title()) for k in sorted(all_fields_keys)]
    for key, label in ordered_keys:
        values_by_doc = {}
        unique_non_empty = set()
        has_missing = False
        for doc in docs:
            val = field_matrix[doc.id].get(key, "—")
            val_str = str(val) if val not in (None, "", []) else "—"
            values_by_doc[doc.id] = val_str
            if val_str == "—":
                has_missing = True
            else:
                unique_non_empty.add(val_str)

        if len(unique_non_empty) == 1 and not has_missing:
            status = "match"
            matching_fields.append(label)
        elif has_missing and len(unique_non_empty) >= 1:
            status = "missing_in_some"
            missing_fields_comparison.append(label)
        elif len(unique_non_empty) > 1:
            status = "different"
            different_fields.append(label)
        else:
            status = "absent"

        comparison_rows.append({
            "field_key": key,
            "field_label": label,
            "status": status,
            "values": values_by_doc,
        })

    # Changed dates & amounts explicitly highlighted
    date_sets = {d.id: set((d.extracted_data_json or {}).get("dates") or []) for d in docs}
    amount_sets = {d.id: set((d.extracted_data_json or {}).get("amounts") or []) for d in docs}
    all_dates = sorted(set().union(*date_sets.values()))
    all_amounts = sorted(set().union(*amount_sets.values()))

    return {
        "documents": doc_summaries,
        "comparison_table": comparison_rows,
        "matching_fields": matching_fields,
        "different_fields": different_fields,
        "missing_fields": missing_fields_comparison,
        "all_dates_observed": all_dates,
        "all_amounts_observed": all_amounts,
    }
