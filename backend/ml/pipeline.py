import csv
import io
import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple
import joblib
import numpy as np
import pandas as pd
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import accuracy_score, confusion_matrix, f1_score, precision_score, recall_score
from sklearn.model_selection import train_test_split
from sklearn.pipeline import Pipeline
from sqlalchemy.orm import Session

from backend.config import settings
from backend.models.db_models import Document, MLModelRecord


def inspect_data_quality(db: Session, user_id: str) -> Dict[str, Any]:
    docs = db.query(Document).filter(Document.user_id == user_id).all()
    if not docs:
        return {
            "total_documents": 0,
            "exact_duplicates": [],
            "near_duplicates": [],
            "missing_value_summary": {},
            "feature_summary": [],
        }

    # Exact duplicates by SHA-256
    sha_map: Dict[str, List[Document]] = {}
    for d in docs:
        sha_map.setdefault(d.file_sha256, []).append(d)
    exact_dups = [
        {"sha256": sha, "files": [{"id": x.id, "filename": x.filename} for x in grp]}
        for sha, grp in sha_map.items()
        if len(grp) > 1
    ]

    # Near duplicates via TF-IDF cosine similarity
    near_dups: List[Dict[str, Any]] = []
    non_empty = [d for d in docs if len((d.raw_text or "").strip()) > 30]
    if len(non_empty) >= 2:
        try:
            vec = TfidfVectorizer(stop_words="english", max_features=2000)
            mat = vec.fit_transform([d.raw_text for d in non_empty])
            sim_mat = (mat * mat.T).toarray()
            for i in range(len(non_empty)):
                for j in range(i + 1, len(non_empty)):
                    score = float(sim_mat[i, j])
                    if score >= 0.85 and non_empty[i].file_sha256 != non_empty[j].file_sha256:
                        near_dups.append({
                            "doc_a": non_empty[i].filename,
                            "doc_b": non_empty[j].filename,
                            "similarity": round(score, 3),
                        })
        except ValueError:
            pass

    # Missing-value analysis via Pandas
    rows = []
    for d in docs:
        ext = d.extracted_data_json or {}
        imp = ext.get("important_fields") or {}
        contact = ext.get("contact_info") or {}
        rows.append({
            "filename": d.filename,
            "category": d.category,
            "title": ext.get("title") or np.nan,
            "dates": ext.get("dates") or np.nan,
            "amounts": ext.get("amounts") or np.nan,
            "emails": contact.get("emails") or np.nan,
            "invoice_number": imp.get("invoice_number") or np.nan,
            "word_count": len((d.raw_text or "").split()),
            "page_count": d.page_count,
            "confidence_score": d.confidence_score,
        })
    df = pd.DataFrame(rows)
    missing_summary = {
        col: {"missing_count": int(df[col].isna().sum()), "missing_pct": round(float(df[col].isna().mean() * 100.0), 1)}
        for col in ["title", "dates", "amounts", "emails", "invoice_number"]
    }

    return {
        "total_documents": len(docs),
        "exact_duplicates": exact_dups,
        "near_duplicates": near_dups,
        "missing_value_summary": missing_summary,
        "numeric_profile": {
            "mean_word_count": round(float(df["word_count"].mean()), 1),
            "median_word_count": round(float(df["word_count"].median()), 1),
            "mean_confidence": round(float(df["confidence_score"].mean()), 3),
        },
    }


def train_classifier_from_dataframe(
    df: pd.DataFrame,
    text_col: str,
    label_col: str,
    user_id: str,
    target_type: str,
    test_size: float,
    db: Session,
) -> Dict[str, Any]:
    df_clean = df[[text_col, label_col]].dropna().copy()
    df_clean[text_col] = df_clean[text_col].astype(str).str.strip()
    df_clean[label_col] = df_clean[label_col].astype(str).str.strip()
    df_clean = df_clean[(df_clean[text_col].str.len() > 5) & (df_clean[label_col].str.len() > 0)]

    class_counts = df_clean[label_col].value_counts()
    valid_classes = class_counts[class_counts >= 2].index.tolist()
    df_clean = df_clean[df_clean[label_col].isin(valid_classes)]

    if len(df_clean) < 8 or len(valid_classes) < 2:
        return {
            "status": "untrained",
            "reason": (
                "Insufficient labelled training data (need at least 8 samples across at least 2 distinct classes "
                "with >= 2 samples per class). Upload a labelled CSV/JSON dataset or process more documents first."
            ),
            "sample_count": int(len(df_clean)),
            "classes_found": valid_classes,
        }

    X = df_clean[text_col].tolist()
    y = df_clean[label_col].tolist()

    X_train, X_test, y_train, y_test = train_test_split(
        X, y, test_size=test_size, random_state=42, stratify=y if min(df_clean[label_col].value_counts()) >= 2 else None
    )

    pipeline = Pipeline([
        ("tfidf", TfidfVectorizer(max_features=1000, ngram_range=(1, 2), stop_words="english")),
        ("clf", LogisticRegression(max_iter=1000, class_weight="balanced")),
    ])
    pipeline.fit(X_train, y_train)
    y_pred = pipeline.predict(X_test)

    labels_sorted = sorted(list(set(y_test) | set(y_pred)))
    cm = confusion_matrix(y_test, y_pred, labels=labels_sorted)

    metrics = {
        "accuracy": round(float(accuracy_score(y_test, y_pred)), 4),
        "precision_weighted": round(float(precision_score(y_test, y_pred, average="weighted", zero_division=0)), 4),
        "recall_weighted": round(float(recall_score(y_test, y_pred, average="weighted", zero_division=0)), 4),
        "f1_weighted": round(float(f1_score(y_test, y_pred, average="weighted", zero_division=0)), 4),
        "train_samples": len(X_train),
        "test_samples": len(X_test),
    }

    models_dir = Path(settings.LOCAL_STORAGE_DIR) / "models"
    models_dir.mkdir(parents=True, exist_ok=True)
    model_path = models_dir / f"{user_id}_{target_type}_classifier.joblib"
    joblib.dump(pipeline, model_path)

    feature_count = len(pipeline.named_steps["tfidf"].get_feature_names_out())

    record = MLModelRecord(
        user_id=user_id,
        model_name=f"TFIDF_LogReg_{target_type}",
        target_type=target_type,
        status="trained",
        metrics_json=metrics,
        confusion_matrix_json={"labels": labels_sorted, "matrix": cm.tolist()},
        feature_count=int(feature_count),
        sample_count=int(len(df_clean)),
        artifact_path=str(model_path),
        trained_at=datetime.now(timezone.utc),
    )
    db.add(record)
    db.commit()
    db.refresh(record)

    return {
        "status": "trained",
        "model_id": record.id,
        "model_name": record.model_name,
        "target_type": target_type,
        "metrics": metrics,
        "confusion_matrix": record.confusion_matrix_json,
        "feature_count": int(feature_count),
        "sample_count": int(len(df_clean)),
        "trained_at": record.trained_at.isoformat(),
    }


def parse_uploaded_dataset(raw_bytes: bytes, filename: str) -> Tuple[pd.DataFrame, str, str]:
    lower = filename.lower()
    if lower.endswith(".json"):
        data = json.loads(raw_bytes.decode("utf-8"))
        df = pd.DataFrame(data)
    else:
        text = raw_bytes.decode("utf-8", errors="replace")
        df = pd.read_csv(io.StringIO(text))

    text_candidates = [c for c in df.columns if c.lower() in ("text", "content", "document_text", "body", "raw_text")]
    label_candidates = [c for c in df.columns if c.lower() in ("label", "category", "target", "class", "risk_level")]

    text_col = text_candidates[0] if text_candidates else df.columns[0]
    label_col = label_candidates[0] if label_candidates else df.columns[-1]
    return df, str(text_col), str(label_col)
