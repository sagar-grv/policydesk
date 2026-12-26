"""Local embeddings.

Two backends, chosen at start-up:

* `fastembed` with BAAI/bge-small-en-v1.5 (384 dims, ONNX, runs on CPU). This is
  what the deployed demo uses: real sentence embeddings, no API key, no per-query
  cost.
* A hashed bag-of-words fallback used when the model cannot be loaded (no model
  cache and no network at start-up). Retrieval still works, just with weaker
  paraphrase handling. The fallback exists so a reviewer's offline `docker
  compose up` never fails on a model download.
"""
from __future__ import annotations

import hashlib
import re
import numpy as np

DIM = 384
TOKEN_RE = re.compile(r"[a-z0-9]+")


def _normalise(matrix: np.ndarray) -> np.ndarray:
    norms = np.linalg.norm(matrix, axis=1, keepdims=True)
    norms[norms == 0] = 1.0
    return matrix / norms


class Embedder:
    def __init__(self, model_name: str = "BAAI/bge-small-en-v1.5"):
        self.model_name = model_name
        self.backend = "hashed"
        self._model = None
        try:
            from fastembed import TextEmbedding

            self._model = TextEmbedding(model_name=model_name)
            # Force a real encode so a broken model cache fails here, not mid-request.
            next(iter(self._model.embed(["warm up"])))
            self.backend = "fastembed"
        except Exception:  # pragma: no cover - depends on the machine
            self._model = None

    def encode(self, texts: list[str]) -> np.ndarray:
        if self.backend == "fastembed" and self._model is not None:
            vectors = np.asarray(list(self._model.embed(texts)), dtype="float32")
            return _normalise(vectors)
        return self._hashed(texts)

    def _hashed(self, texts: list[str]) -> np.ndarray:
        matrix = np.zeros((len(texts), DIM), dtype="float32")
        for row, text in enumerate(texts):
            for token in TOKEN_RE.findall(text.lower()):
                digest = hashlib.md5(token.encode()).digest()
                bucket = int.from_bytes(digest[:4], "little") % DIM
                sign = 1.0 if digest[4] % 2 else -1.0
                matrix[row, bucket] += sign
        return _normalise(matrix)
