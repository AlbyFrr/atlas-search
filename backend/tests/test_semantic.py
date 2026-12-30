"""Semantic retrieval tests (lexical fallback backend, no model download needed)."""

from __future__ import annotations

import numpy as np
import pytest

from app.search.semantic import (
    HashingEmbeddingBackend,
    SemanticRetriever,
)
from tests.conftest import seed_documents

DOCS = [
    {
        "url": "https://example.com/gardening",
        "title": "Gardening Tips",
        "content": "Water your tomatoes daily. Compost helps plants grow in the garden.",
    },
    {
        "url": "https://example.com/ranking",
        "title": "Search Ranking with BM25",
        "content": "BM25 scores documents by term frequency and inverse document frequency.",
    },
    {
        "url": "https://example.com/index",
        "title": "Inverted Index",
        "content": "An inverted index maps terms to documents for fast retrieval.",
    },
]


def test_hashing_backend_produces_normalized_deterministic_vectors():
    backend = HashingEmbeddingBackend(dimension=256)
    matrix = backend.encode(["search engine ranking", "gardening tomatoes"])
    assert matrix.shape == (2, 256)
    norms = np.linalg.norm(matrix, axis=1)
    assert np.allclose(norms, 1.0, atol=1e-5)
    again = backend.encode(["search engine ranking", "gardening tomatoes"])
    assert np.array_equal(matrix, again)


def test_hashing_backend_similarity_prefers_shared_vocabulary():
    backend = HashingEmbeddingBackend()
    query, related, unrelated = backend.encode(
        [
            "ranking documents bm25",
            "bm25 ranking scores documents",
            "water tomatoes garden compost",
        ]
    )
    assert float(query @ related) > float(query @ unrelated)


def test_retriever_uses_labelled_fallback_when_model_disabled(settings):
    retriever = SemanticRetriever(settings)
    status = retriever.status()
    assert status["enabled"] is False
    assert status["backend"] == "hashing-lexical-fallback"
    assert status["neural"] is False


def test_semantic_scores_rank_related_document_first(app, settings):
    seed_documents(app, DOCS)
    retriever = SemanticRetriever(settings)
    with app.state.sessionmaker() as session:
        index = app.state.index_manager.get(session)
        result = retriever.score_all(session, index, "how does bm25 rank documents")
    assert result.backend == "hashing-lexical-fallback"
    assert result.neural is False
    best_doc_id = max(result.scores, key=lambda doc_id: result.scores[doc_id])
    assert best_doc_id == 2  # the BM25 ranking document
    assert all(-1.0001 <= score <= 1.0001 for score in result.scores.values())


def test_semantic_search_via_api(client, app):
    seed_documents(app, DOCS)
    response = client.get(
        "/api/search", params={"q": "tomatoes garden compost", "ranking": "semantic"}
    )
    assert response.status_code == 200
    body = response.json()
    assert body["ranking"] == "semantic"
    assert body["semantic_backend"] == "hashing-lexical-fallback"
    assert body["total_results"] >= 1
    assert body["results"][0]["title"] == "Gardening Tips"
    assert body["results"][0]["explanation"]["semantic_score"] > 0


def test_hybrid_search_via_api(client, app):
    seed_documents(app, DOCS)
    response = client.get("/api/search", params={"q": "inverted index terms", "ranking": "hybrid"})
    assert response.status_code == 200
    body = response.json()
    assert body["ranking"] == "hybrid"
    assert body["total_results"] >= 1
    assert body["results"][0]["title"] == "Inverted Index"
    explanation = body["results"][0]["explanation"]
    assert explanation["algorithm"] == "hybrid"
    assert explanation["semantic_score"] is not None
    assert explanation["k1"] == pytest.approx(1.5)


def test_keyword_search_does_not_depend_on_semantic_backend(client, app):
    seed_documents(app, DOCS)
    response = client.get("/api/search", params={"q": "bm25 ranking"})
    assert response.status_code == 200
    body = response.json()
    assert body["ranking"] == "bm25"
    assert body["semantic_backend"] is None
    assert body["results"][0]["title"] == "Search Ranking with BM25"


def test_semantic_search_paginates(client, app):
    seed_documents(app, DOCS)
    response = client.get(
        "/api/search",
        params={"q": "documents terms", "ranking": "semantic", "page": 2, "page_size": 2},
    )
    assert response.status_code == 200
    body = response.json()
    assert body["page"] == 2
    assert body["pagination"]["page"] == 2
    assert len(body["results"]) <= 2
