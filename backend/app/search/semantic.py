"""Optional semantic retrieval.

Two interchangeable embedding backends:

* ``sentence-transformers:<model>`` - a real neural sentence-embedding model.
  Used only when the optional ``sentence-transformers`` package is installed
  and the model loads. No paid API is involved.
* ``hashing-lexical-fallback`` - a dependency-free vector space over words and
  word bigrams. It is lexical, not neural: it finds documents that share
  vocabulary with the query. It keeps semantic/hybrid endpoints usable when
  the model is not available, and is always labelled as the fallback.

Doc vectors are cached per index version in memory. Keyword search never uses
this module.
"""

from __future__ import annotations

import hashlib
import logging
import threading
from dataclasses import dataclass
from typing import Protocol

import numpy as np
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import Settings
from app.indexing.tokenizer import tokenize
from app.models import Document
from app.search.inverted_index import InMemoryIndex

logger = logging.getLogger(__name__)

MAX_EMBED_CHARS = 4000


class EmbeddingBackend(Protocol):
    name: str
    is_neural: bool

    def encode(self, texts: list[str]) -> np.ndarray: ...


class HashingEmbeddingBackend:
    """Deterministic hashed bag-of-words / bigrams with L2 normalization."""

    name = "hashing-lexical-fallback"
    is_neural = False

    def __init__(self, dimension: int = 512) -> None:
        self.dimension = dimension

    def _feature_vector(self, text: str) -> np.ndarray:
        vector = np.zeros(self.dimension, dtype=np.float32)
        terms = tokenize(text)[:400]
        if not terms:
            return vector
        features = terms + [
            f"{first}_{second}" for first, second in zip(terms, terms[1:], strict=False)
        ]
        counts: dict[str, int] = {}
        for feature in features:
            counts[feature] = counts.get(feature, 0) + 1
        for feature, count in counts.items():
            digest = hashlib.blake2b(feature.encode("utf-8"), digest_size=16).digest()
            index = int.from_bytes(digest[:8], "little") % self.dimension
            sign = 1.0 if digest[8] & 1 else -1.0
            vector[index] += sign * (1.0 + np.log(count))
        norm = float(np.linalg.norm(vector))
        if norm > 0:
            vector /= norm
        return vector

    def encode(self, texts: list[str]) -> np.ndarray:
        if not texts:
            return np.zeros((0, self.dimension), dtype=np.float32)
        return np.vstack([self._feature_vector(text) for text in texts])


class SentenceTransformerBackend:
    """Local sentence-transformers model. Loading is lazy and can fail."""

    is_neural = True

    def __init__(self, model_name: str) -> None:
        self.model_name = model_name
        self.name = f"sentence-transformers:{model_name}"
        self._model = None
        self._lock = threading.Lock()

    def _load(self) -> None:
        with self._lock:
            if self._model is None:
                from sentence_transformers import SentenceTransformer

                logger.info("loading semantic model", extra={"model": self.model_name})
                self._model = SentenceTransformer(self.model_name)

    def encode(self, texts: list[str]) -> np.ndarray:
        if not texts:
            return np.zeros((0, 1), dtype=np.float32)
        self._load()
        matrix = self._model.encode(
            texts,
            normalize_embeddings=True,
            convert_to_numpy=True,
            show_progress_bar=False,
        )
        return np.asarray(matrix, dtype=np.float32)


@dataclass
class SemanticScores:
    scores: dict[int, float]
    backend: str
    neural: bool


class SemanticRetriever:
    """Owns the embedding backend and the cached document vector matrix."""

    def __init__(self, settings: Settings) -> None:
        self.settings = settings
        self._backend: EmbeddingBackend | None = None
        self._backend_checked = False
        self._matrix: np.ndarray | None = None
        self._doc_ids: np.ndarray | None = None
        self._cache_key: tuple[int, str] | None = None
        self._lock = threading.RLock()

    # ---------------------------------------------------------------- backend
    def _resolve_backend(self) -> EmbeddingBackend:
        if self._backend_checked and self._backend is not None:
            return self._backend
        with self._lock:
            if self._backend_checked and self._backend is not None:
                return self._backend
            backend: EmbeddingBackend | None = None
            if self.settings.semantic_enabled and self.settings.semantic_model:
                try:
                    import sentence_transformers  # noqa: F401

                    candidate = SentenceTransformerBackend(self.settings.semantic_model)
                    candidate._load()
                    backend = candidate
                except Exception as exc:  # model or package missing: use fallback
                    logger.info(
                        "sentence-transformers unavailable, using lexical fallback vectors",
                        extra={"reason": type(exc).__name__},
                    )
            if backend is None:
                backend = HashingEmbeddingBackend()
            self._backend = backend
            self._backend_checked = True
            self._matrix = None
            self._doc_ids = None
            self._cache_key = None
            return backend

    def status(self) -> dict:
        backend = self._resolve_backend()
        return {
            "enabled": self.settings.semantic_enabled,
            "requested_model": self.settings.semantic_model
            if self.settings.semantic_enabled
            else None,
            "backend": backend.name,
            "neural": backend.is_neural,
        }

    # ------------------------------------------------------------------ cache
    def _document_texts(
        self, session: Session, index: InMemoryIndex
    ) -> tuple[list[int], list[str]]:
        doc_ids = sorted(index.doc_lengths)
        if not doc_ids:
            return [], []
        texts: dict[int, str] = {}
        for start in range(0, len(doc_ids), 500):
            chunk = doc_ids[start : start + 500]
            rows = session.execute(
                select(
                    Document.id,
                    Document.title,
                    Document.domain,
                    Document.description,
                    Document.content_text,
                ).where(Document.id.in_(chunk))
            ).all()
            for doc_id, title, domain, description, content in rows:
                texts[doc_id] = f"{title}. {description}. {domain}. {content}"[:MAX_EMBED_CHARS]
        kept_ids = [doc_id for doc_id in doc_ids if doc_id in texts]
        return kept_ids, [texts[doc_id] for doc_id in kept_ids]

    def _ensure_matrix(
        self, session: Session, index: InMemoryIndex, backend: EmbeddingBackend
    ) -> None:
        cache_key = (index.version, backend.name)
        if self._cache_key == cache_key and self._matrix is not None and self._doc_ids is not None:
            return
        with self._lock:
            if (
                self._cache_key == cache_key
                and self._matrix is not None
                and self._doc_ids is not None
            ):
                return
            doc_ids, texts = self._document_texts(session, index)
            if not texts:
                self._doc_ids = np.zeros(0, dtype=np.int64)
                self._matrix = np.zeros((0, 1), dtype=np.float32)
            else:
                self._matrix = backend.encode(texts)
                self._doc_ids = np.asarray(doc_ids, dtype=np.int64)
            self._cache_key = cache_key

    # ----------------------------------------------------------------- search
    def score_all(self, session: Session, index: InMemoryIndex, query: str) -> SemanticScores:
        """Cosine similarity of the query against every indexed document."""
        backend = self._resolve_backend()
        if not query.strip() or index.doc_count == 0:
            return SemanticScores(scores={}, backend=backend.name, neural=backend.is_neural)
        self._ensure_matrix(session, index, backend)
        if self._matrix is None or self._doc_ids is None or len(self._doc_ids) == 0:
            return SemanticScores(scores={}, backend=backend.name, neural=backend.is_neural)
        query_vector = backend.encode([query])[0]
        similarities = self._matrix @ query_vector
        scores = {
            int(doc_id): float(similarity)
            for doc_id, similarity in zip(
                self._doc_ids.tolist(), similarities.tolist(), strict=False
            )
        }
        return SemanticScores(scores=scores, backend=backend.name, neural=backend.is_neural)

    def search(
        self, session: Session, index: InMemoryIndex, query: str, top_k: int
    ) -> SemanticScores:
        result = self.score_all(session, index, query)
        ranked = sorted(result.scores.items(), key=lambda item: (-item[1], item[0]))[:top_k]
        return SemanticScores(scores=dict(ranked), backend=result.backend, neural=result.neural)
