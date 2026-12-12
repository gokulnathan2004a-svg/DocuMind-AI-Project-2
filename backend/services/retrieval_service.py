from typing import Any, Dict, List
import numpy as np
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.metrics.pairwise import cosine_similarity

from backend.models.db_models import Document


def retrieve_relevant_chunks(
    query: str,
    documents: List[Document],
    top_k: int = 8,
    chunk_chars: int = 900,
) -> List[Dict[str, Any]]:
    chunks: List[Dict[str, Any]] = []
    for doc in documents:
        pages = doc.pages_json or []
        if not pages and doc.raw_text:
            pages = [{"page": 1, "text": doc.raw_text}]
        for p in pages:
            page_num = int(p.get("page", 1))
            text = str(p.get("text", "")).strip()
            if not text:
                continue
            for start in range(0, len(text), chunk_chars):
                segment = text[start : start + chunk_chars + 120].strip()
                if segment:
                    chunks.append({
                        "document_id": doc.id,
                        "filename": doc.filename,
                        "category": doc.category,
                        "page": page_num,
                        "text": segment,
                    })

    if not chunks:
        return []

    if len(chunks) <= top_k:
        for ch in chunks:
            ch["score"] = 1.0
        return chunks

    corpus = [c["text"] for c in chunks]
    try:
        vectorizer = TfidfVectorizer(stop_words="english", max_features=4000)
        tfidf_matrix = vectorizer.fit_transform(corpus)
        q_vec = vectorizer.transform([query])
        sims = cosine_similarity(q_vec, tfidf_matrix).flatten()
    except ValueError:
        # Handle edge cases where vocabulary is empty (e.g. purely numeric text)
        q_terms = set(query.lower().split())
        sims = np.array([
            sum(1 for t in q_terms if t in c["text"].lower()) / max(1, len(q_terms))
            for c in chunks
        ])

    top_indices = np.argsort(sims)[::-1][:top_k]
    results = []
    for idx in top_indices:
        item = dict(chunks[int(idx)])
        item["score"] = round(float(sims[int(idx)]), 4)
        results.append(item)
    return results
