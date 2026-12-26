"""Hybrid vector + keyword retrieval over the policy corpus."""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

import numpy as np

from .bm25 import BM25
from .expand import expand_query
from .chunker import Chunk, load_corpus
from .embedder import Embedder


@dataclass
class Hit:
    chunk: Chunk
    dense: float
    keyword: float
    fused: float

    def as_dict(self) -> dict:
        return {
            "chunk_id": self.chunk.chunk_id,
            "citation": self.chunk.citation,
            "doc_id": self.chunk.doc_id,
            "section": self.chunk.section,
            "heading": self.chunk.heading,
            "dense": round(self.dense, 3),
            "keyword": round(self.keyword, 3),
            "text": self.chunk.body,
        }


class PolicyIndex:
    """FAISS (inner product on normalised vectors) fused with BM25 by reciprocal rank."""

    def __init__(self, chunks: list[Chunk], embedder: Embedder | None = None):
        if not chunks:
            raise ValueError("policy corpus is empty")
        self.chunks = chunks
        self.embedder = embedder or Embedder()
        self.vectors = self.embedder.encode([c.text for c in chunks])
        self.bm25 = BM25([c.text for c in chunks])
        self._faiss = None
        try:
            import faiss

            index = faiss.IndexFlatIP(self.vectors.shape[1])
            index.add(self.vectors)
            self._faiss = index
        except Exception:  # pragma: no cover - faiss is optional at runtime
            self._faiss = None

    @classmethod
    def from_dir(cls, policies_dir: Path, embedder: Embedder | None = None) -> "PolicyIndex":
        return cls(load_corpus(policies_dir), embedder)

    def _dense_scores(self, query_vector: np.ndarray, k: int) -> tuple[np.ndarray, np.ndarray]:
        if self._faiss is not None:
            scores, indices = self._faiss.search(query_vector, min(k, len(self.chunks)))
            return scores[0], indices[0]
        sims = (self.vectors @ query_vector.T).ravel()
        order = np.argsort(-sims)[: min(k, len(self.chunks))]
        return sims[order], order

    def search(self, query: str, k: int = 4) -> list[Hit]:
        """Dense + BM25 candidates, then a single weighted rerank.

        Candidate generation is cheap and recall-oriented; the rerank is what
        decides the order, so a section that is dense-similar but does not contain
        the question's terms does not win.
        """
        query_vector = self.embedder.encode([query])
        expanded = expand_query(query)
        _, dense_idx = self._dense_scores(query_vector, 12)
        keyword_scores = np.asarray(self.bm25.scores(expanded), dtype="float32")
        top_keyword = float(keyword_scores.max()) or 1.0
        keyword_order = np.argsort(-keyword_scores)[:12]

        candidates = {int(i) for i in dense_idx} | {int(i) for i in keyword_order if keyword_scores[i] > 0}
        scored: list[tuple[float, int]] = []
        for idx in candidates:
            dense = float(self.vectors[idx] @ query_vector[0])
            keyword = float(keyword_scores[idx]) / top_keyword
            cover = coverage(expanded, self.chunks[idx].body)
            score = 0.50 * dense + 0.28 * keyword + 0.22 * cover
            scored.append((score, idx))

        scored.sort(reverse=True)
        hits: list[Hit] = []
        for score, idx in scored[:k]:
            hits.append(
                Hit(
                    chunk=self.chunks[idx],
                    dense=float(self.vectors[idx] @ query_vector[0]),
                    keyword=float(keyword_scores[idx]) / top_keyword,
                    fused=score,
                )
            )
        return hits

    def best_relevance(self, hits: list[Hit]) -> float:
        return max((h.dense for h in hits), default=0.0)


# Words that appear in almost every policy document and so say nothing about
# whether a question is covered. Coverage is measured on the remaining terms.
GENERIC = {
    "policy", "policies", "company", "halcyon", "employee", "employees", "staff", "work", "working",
    "apply", "applies", "applied", "allowed", "allow", "need", "needs", "want", "get", "take", "taken",
    "please", "tell", "know", "question", "regarding", "about", "does", "have", "has", "can", "could",
    "the", "and", "for", "with", "from", "into", "this", "that", "what", "whats", "which", "who", "how",
    "many", "much", "days", "day", "time", "when", "where", "there", "here", "our", "you", "your",
}


def coverage(question: str, body: str) -> float:
    """Share of the question's content words that actually appear in the passage."""
    from .bm25 import tokenize

    query = {t for t in tokenize(question) if t not in GENERIC}
    if not query:
        return 1.0
    document = set(tokenize(body))
    return len(query & document) / len(query)
