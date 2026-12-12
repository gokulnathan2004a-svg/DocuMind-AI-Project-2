import json
from datetime import datetime
from typing import Any, Dict, List, Optional
import numpy as np
import pandas as pd
import plotly.graph_objects as go
import plotly.io as pio
from sqlalchemy.orm import Session

from backend.models.db_models import Document


def _fig_to_dict(fig: go.Figure) -> Dict[str, Any]:
    fig.update_layout(
        paper_bgcolor="rgba(0,0,0,0)",
        plot_bgcolor="rgba(0,0,0,0)",
        margin=dict(l=36, r=20, t=44, b=36),
        font=dict(family="DM Sans, sans-serif", size=12),
    )
    return json.loads(pio.to_json(fig))


def build_analytics_payload(
    db: Session,
    user_id: str,
    category: Optional[str] = None,
    start_date: Optional[str] = None,
    end_date: Optional[str] = None,
) -> Dict[str, Any]:
    query = db.query(Document).filter(Document.user_id == user_id)
    if category and category != "All":
        query = query.filter(Document.category == category)

    docs = query.order_by(Document.created_at.asc()).all()

    if start_date:
        try:
            sd = datetime.fromisoformat(start_date).date()
            docs = [d for d in docs if d.created_at.date() >= sd]
        except ValueError:
            pass
    if end_date:
        try:
            ed = datetime.fromisoformat(end_date).date()
            docs = [d for d in docs if d.created_at.date() <= ed]
        except ValueError:
            pass

    if not docs:
        return {
            "has_data": False,
            "summary": {
                "total_documents": 0,
                "completed_documents": 0,
                "failed_documents": 0,
                "avg_processing_time_ms": 0,
                "avg_confidence_score": 0,
                "total_invoice_value": 0.0,
                "ocr_usage_rate": 0.0,
            },
            "missing_value_stats": [],
            "charts": {},
        }

    records: List[Dict[str, Any]] = []
    missing_counter: Dict[str, int] = {}

    for d in docs:
        ext = d.extracted_data_json or {}
        imp = ext.get("important_fields") or {}
        risk = d.risk_analysis_json or {}
        amount_num = imp.get("primary_amount_numeric")
        try:
            amount_val = float(amount_num) if amount_num is not None else np.nan
        except (ValueError, TypeError):
            amount_val = np.nan

        for mf in (d.missing_fields_json or []):
            missing_counter[mf] = missing_counter.get(mf, 0) + 1

        records.append({
            "id": d.id,
            "filename": d.filename,
            "category": d.category,
            "status": d.status,
            "file_size_kb": round((d.file_size or 0) / 1024.0, 2),
            "page_count": int(d.page_count or 1),
            "processing_time_ms": int(d.processing_time_ms or 0),
            "confidence_score": float(d.confidence_score or 0.0),
            "text_length": len(d.raw_text or ""),
            "ocr_used": 1 if d.ocr_used else 0,
            "invoice_amount": amount_val if d.category == "Invoice" else np.nan,
            "risk_level": risk.get("overall_risk_level", "low"),
            "finding_count": int(risk.get("finding_count", 0)),
            "upload_date": d.created_at.strftime("%Y-%m-%d"),
        })

    df = pd.DataFrame(records)

    total_docs = int(len(df))
    completed_docs = int((df["status"] == "completed").sum())
    failed_docs = int((df["status"] == "failed").sum())
    avg_time = float(np.round(df["processing_time_ms"].mean(), 1))
    avg_conf = float(np.round(df["confidence_score"].mean(), 3))
    inv_series = df["invoice_amount"].dropna()
    total_inv = float(np.round(inv_series.sum(), 2)) if len(inv_series) > 0 else 0.0
    ocr_rate = float(np.round(df["ocr_used"].mean() * 100.0, 1))

    charts: Dict[str, Any] = {}

    # 1. Document Type Distribution (Pie)
    cat_counts = df["category"].value_counts()
    fig_pie = go.Figure(data=[
        go.Pie(
            labels=cat_counts.index.tolist(),
            values=cat_counts.values.tolist(),
            hole=0.45,
            marker=dict(colors=["#1D4ED8", "#0F766E", "#D97706", "#4F46E5", "#0284C7", "#475569", "#7C3AED", "#64748B"]),
        )
    ])
    fig_pie.update_layout(title="Document Category Distribution")
    charts["category_distribution"] = _fig_to_dict(fig_pie)

    # 2. Upload Trends Over Time (Line/Trend)
    trend_df = df.groupby("upload_date").agg(uploads=("id", "count"), completed=("status", lambda s: (s == "completed").sum())).reset_index()
    fig_trend = go.Figure()
    fig_trend.add_trace(go.Scatter(x=trend_df["upload_date"].tolist(), y=trend_df["uploads"].tolist(), mode="lines+markers", name="Total Uploads", line=dict(color="#1D4ED8", width=2.5)))
    fig_trend.add_trace(go.Scatter(x=trend_df["upload_date"].tolist(), y=trend_df["completed"].tolist(), mode="lines+markers", name="Completed", line=dict(color="#16A34A", width=2)))
    fig_trend.update_layout(title="Daily Upload & Completion Trend", xaxis_title="Date", yaxis_title="Documents")
    charts["upload_trends"] = _fig_to_dict(fig_trend)

    # 3. Processing Success / Failure (Bar)
    status_counts = df["status"].value_counts()
    status_colors = {"completed": "#16A34A", "failed": "#DC2626", "processing": "#D97706", "queued": "#64748B"}
    fig_status = go.Figure(data=[
        go.Bar(
            x=status_counts.index.tolist(),
            y=status_counts.values.tolist(),
            marker_color=[status_colors.get(s, "#475569") for s in status_counts.index.tolist()],
        )
    ])
    fig_status.update_layout(title="Processing Status Breakdown", xaxis_title="Status", yaxis_title="Count")
    charts["processing_status"] = _fig_to_dict(fig_status)

    # 4. Extraction Confidence Histogram
    fig_hist = go.Figure(data=[
        go.Histogram(x=df["confidence_score"].tolist(), nbinsx=10, marker_color="#0284C7")
    ])
    fig_hist.update_layout(title="Extraction Confidence Distribution", xaxis_title="Confidence Score", yaxis_title="Documents")
    charts["confidence_histogram"] = _fig_to_dict(fig_hist)

    # 5. Processing Time Analysis by Category (Bar)
    time_by_cat = df.groupby("category")["processing_time_ms"].mean().round(1)
    fig_time = go.Figure(data=[
        go.Bar(x=time_by_cat.index.tolist(), y=time_by_cat.values.tolist(), marker_color="#4F46E5")
    ])
    fig_time.update_layout(title="Average Processing Time by Category (ms)", xaxis_title="Category", yaxis_title="Milliseconds")
    charts["processing_time"] = _fig_to_dict(fig_time)

    # 6. Risk Category / Level Distribution (Bar)
    risk_counts = df["risk_level"].value_counts()
    risk_colors = {"high": "#DC2626", "medium": "#D97706", "low": "#16A34A"}
    fig_risk = go.Figure(data=[
        go.Bar(
            x=risk_counts.index.tolist(),
            y=risk_counts.values.tolist(),
            marker_color=[risk_colors.get(r, "#64748B") for r in risk_counts.index.tolist()],
        )
    ])
    fig_risk.update_layout(title="Document Risk Level Distribution", xaxis_title="Risk Level", yaxis_title="Documents")
    charts["risk_distribution"] = _fig_to_dict(fig_risk)

    # 7. Invoice Analytics (Bar / Scatter)
    inv_df = df.dropna(subset=["invoice_amount"])
    if len(inv_df) > 0:
        fig_inv = go.Figure(data=[
            go.Bar(x=inv_df["filename"].tolist(), y=inv_df["invoice_amount"].tolist(), marker_color="#0F766E")
        ])
        fig_inv.update_layout(title="Invoice Amounts by Document", xaxis_title="Invoice", yaxis_title="Amount")
    else:
        fig_inv = go.Figure()
        fig_inv.update_layout(title="Invoice Amounts (No numeric invoice amounts recorded yet)")
    charts["invoice_analytics"] = _fig_to_dict(fig_inv)

    # 8. Correlation Heatmap (NumPy / Pandas)
    corr_cols = ["file_size_kb", "page_count", "processing_time_ms", "confidence_score", "text_length", "finding_count"]
    corr_df = df[corr_cols].corr().fillna(0.0).round(2)
    fig_corr = go.Figure(data=go.Heatmap(
        z=corr_df.values.tolist(),
        x=corr_cols,
        y=corr_cols,
        colorscale="RdBu",
        zmin=-1,
        zmax=1,
        text=corr_df.values.tolist(),
        texttemplate="%{text}",
    ))
    fig_corr.update_layout(title="Feature Correlation Matrix (Pandas / NumPy)")
    charts["correlation_heatmap"] = _fig_to_dict(fig_corr)

    # Missing-value statistics
    missing_stats = [
        {"field": k, "missing_count": v, "missing_pct": round((v / total_docs) * 100.0, 1)}
        for k, v in sorted(missing_counter.items(), key=lambda x: x[1], reverse=True)
    ]

    if missing_stats:
        fig_missing = go.Figure(data=[
            go.Bar(
                x=[m["field"] for m in missing_stats],
                y=[m["missing_count"] for m in missing_stats],
                marker_color="#D97706",
            )
        ])
        fig_missing.update_layout(title="Missing Extracted Fields Frequency", xaxis_title="Field", yaxis_title="Missing Count")
        charts["missing_values"] = _fig_to_dict(fig_missing)

    return {
        "has_data": True,
        "summary": {
            "total_documents": total_docs,
            "completed_documents": completed_docs,
            "failed_documents": failed_docs,
            "avg_processing_time_ms": avg_time,
            "avg_confidence_score": avg_conf,
            "total_invoice_value": total_inv,
            "ocr_usage_rate": ocr_rate,
        },
        "missing_value_stats": missing_stats,
        "charts": charts,
    }
