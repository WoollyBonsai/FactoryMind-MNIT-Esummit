"""Hybrid SOP Knowledge Store (BM25 lexical + TF-IDF dense cosine + Reciprocal Rank Fusion)."""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any, Dict, List, Optional

import numpy as np
from rank_bm25 import BM25Okapi
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.metrics.pairwise import cosine_similarity


def _tokenize(text: str) -> List[str]:
    return re.findall(r"[a-z0-9_-]+", text.lower())


def resolve_sops_path(custom_path: Optional[str] = None) -> Path:
    if custom_path:
        p = Path(custom_path)
        if p.exists():
            return p.resolve()
    repo_root = Path(__file__).resolve().parents[4]
    candidate = repo_root / "data" / "sops" / "sop_manuals.json"
    if candidate.exists():
        return candidate.resolve()
    raise FileNotFoundError(f"Could not find sop_manuals.json at {candidate}")


class HybridSOPStore:
    """Combines BM25 (exact SKU/fault codes) and dense TF-IDF cosine via Reciprocal Rank Fusion."""

    def __init__(self, sop_path: Optional[str] = None) -> None:
        path = resolve_sops_path(sop_path)
        with path.open("r", encoding="utf-8") as fh:
            self.docs: List[Dict[str, Any]] = json.load(fh)

        self.corpus_texts = [
            " ".join([
                d["sop_id"],
                d["title"],
                " ".join(d["machine_types"]),
                " ".join(d["fault_codes"]),
                d["part_sku"],
                d["part_code"],
                d["symptoms"],
                d["procedure"],
            ])
            for d in self.docs
        ]

        self.bm25 = BM25Okapi([_tokenize(t) for t in self.corpus_texts])
        self.vectorizer = TfidfVectorizer(ngram_range=(1, 2), stop_words="english")
        self.doc_matrix = self.vectorizer.fit_transform(self.corpus_texts)

    def search(self, query: str, top_k: int = 2) -> List[Dict[str, Any]]:
        bm25_scores = self.bm25.get_scores(_tokenize(query))
        q_vec = self.vectorizer.transform([query])
        dense_scores = cosine_similarity(q_vec, self.doc_matrix).flatten()

        bm25_rank = np.argsort(-bm25_scores)
        dense_rank = np.argsort(-dense_scores)

        rrf: Dict[int, float] = {}
        k_rrf = 60.0
        for rank, idx in enumerate(bm25_rank):
            rrf[int(idx)] = rrf.get(int(idx), 0.0) + 1.0 / (k_rrf + rank + 1)
        for rank, idx in enumerate(dense_rank):
            rrf[int(idx)] = rrf.get(int(idx), 0.0) + 1.0 / (k_rrf + rank + 1)

        top_indices = sorted(rrf.keys(), key=lambda i: rrf[i], reverse=True)[:top_k]
        results = []
        for idx in top_indices:
            doc = dict(self.docs[idx])
            doc["rrf_score"] = round(rrf[idx], 4)
            results.append(doc)
        return results
