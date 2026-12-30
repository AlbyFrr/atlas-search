"""REST API tests: search, suggest, documents, stats, admin auth and hardening."""

from __future__ import annotations

from fastapi.testclient import TestClient

from app.main import create_app
from tests.conftest import (
    ADMIN_PASSWORD,
    ADMIN_USER,
    make_settings,
    seed_documents,
)

DOCS = [
    {
        "url": "https://example.com/python-index",
        "title": "Python Inverted Index",
        "description": "How an inverted index works",
        "content": (
            "An inverted index maps terms to documents. Python makes building an inverted "
            "index simple. BM25 ranking scores documents."
        ),
    },
    {
        "url": "https://example.com/python-basics",
        "title": "Python Basics",
        "description": "Learn Python programming",
        "content": "Python is a programming language for beginners. Variables, loops and functions.",
    },
    {
        "url": "https://example.com/search-ranking",
        "title": "Search Ranking with BM25",
        "description": "Ranking search results",
        "content": "BM25 is a ranking function used by search engines to score documents.",
    },
    {
        "url": "https://example.com/gardening",
        "title": "Gardening Tips",
        "description": "Grow tomatoes",
        "content": "Water your tomatoes daily. Gardening is relaxing. Compost helps plants grow.",
    },
]


def seed_sample(app) -> list[int]:
    return seed_documents(app, DOCS)


# --------------------------------------------------------------------- system
def test_health_endpoint(client):
    response = client.get("/api/health")
    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "ok"
    assert body["database"] == "ok"
    assert body["indexed_documents"] == 0
    assert body["semantic_backend"] == "hashing-lexical-fallback"
    assert body["version"]


def test_openapi_and_docs_are_available(client):
    schema = client.get("/openapi.json")
    assert schema.status_code == 200
    paths = schema.json()["paths"]
    for path in (
        "/api/health",
        "/api/search",
        "/api/suggest",
        "/api/documents/{document_id}",
        "/api/stats",
        "/api/crawl/jobs",
        "/api/crawl/jobs/{job_id}",
        "/api/crawl/jobs/{job_id}/stop",
        "/api/admin/login",
        "/api/admin/index/rebuild",
    ):
        assert path in paths, path
    assert client.get("/docs").status_code == 200


# --------------------------------------------------------------------- search
def test_search_returns_ranked_results_with_explanations(client, app):
    seed_sample(app)
    response = client.get("/api/search", params={"q": "bm25 ranking"})
    assert response.status_code == 200
    body = response.json()

    assert body["query"] == "bm25 ranking"
    assert body["mode"] == "and"
    assert body["ranking"] == "bm25"
    assert body["total_results"] == 2
    assert body["indexed_documents"] == 4
    assert body["execution_time_ms"] >= 0
    assert body["pagination"] == {
        "page": 1,
        "page_size": 10,
        "total_results": 2,
        "total_pages": 1,
        "has_previous": False,
        "has_next": False,
    }
    assert body["results"][0]["title"] == "Search Ranking with BM25"
    assert body["results"][1]["title"] == "Python Inverted Index"

    first = body["results"][0]
    assert first["url"] == "https://example.com/search-ranking"
    assert first["domain"] == "example.com"
    assert first["description"] == "Ranking search results"
    assert "BM25" in first["snippet"]
    assert first["score"] > 0
    assert set(first["highlight_terms"]) == {"bm25", "ranking"}
    explanation = first["explanation"]
    assert explanation["algorithm"] == "bm25"
    assert explanation["k1"] == 1.5
    assert explanation["b"] == 0.75
    assert explanation["title_boost"] == 2.5
    assert explanation["description_boost"] == 1.5
    terms = {term["term"]: term for term in explanation["terms"]}
    assert {"bm25", "ranking"} <= set(terms)
    assert terms["bm25"]["tf_title"] == 1
    assert terms["bm25"]["contribution"] > 0
    scores = [result["score"] for result in body["results"]]
    assert scores == sorted(scores, reverse=True)


def test_search_pagination(client, app):
    seed_sample(app)
    page1 = client.get(
        "/api/search", params={"q": "python bm25 gardening", "mode": "or", "page_size": 2}
    )
    assert page1.status_code == 200
    body1 = page1.json()
    assert body1["total_results"] == 4
    assert body1["total_pages"] == 2
    assert len(body1["results"]) == 2
    assert body1["pagination"]["has_next"] is True
    assert body1["pagination"]["has_previous"] is False

    page2 = client.get(
        "/api/search",
        params={"q": "python bm25 gardening", "mode": "or", "page": 2, "page_size": 2},
    )
    body2 = page2.json()
    assert len(body2["results"]) == 2
    assert body2["pagination"]["has_next"] is False
    assert body2["pagination"]["has_previous"] is True
    ids1 = {result["id"] for result in body1["results"]}
    ids2 = {result["id"] for result in body2["results"]}
    assert ids1.isdisjoint(ids2)


def test_search_tfidf_ranking_via_api(client, app):
    seed_sample(app)
    body = client.get("/api/search", params={"q": "bm25", "ranking": "tfidf"}).json()
    assert body["ranking"] == "tfidf"
    assert body["total_results"] == 2
    assert body["results"][0]["explanation"]["algorithm"] == "tfidf"
    assert body["results"][0]["explanation"]["k1"] is None


def test_search_phrase_via_api(client, app):
    seed_sample(app)
    body = client.get("/api/search", params={"q": '"inverted index maps"'}).json()
    assert body["total_results"] == 1
    assert body["results"][0]["title"] == "Python Inverted Index"
    assert body["results"][0]["explanation"]["phrase_bonus"] > 0


def test_empty_search_query_returns_empty_result_set(client, app):
    seed_sample(app)
    body = client.get("/api/search", params={"q": ""}).json()
    assert body["query"] == ""
    assert body["results"] == []
    assert body["total_results"] == 0
    assert body["total_pages"] == 0
    assert body["warning"] == "empty_query"
    assert body["pagination"]["has_next"] is False

    no_param = client.get("/api/search")
    assert no_param.status_code == 200
    assert no_param.json()["total_results"] == 0


def test_stopword_only_query_returns_warning(client, app):
    seed_sample(app)
    body = client.get("/api/search", params={"q": "the and of"}).json()
    assert body["total_results"] == 0
    assert body["warning"] == "no_searchable_terms"


def test_search_with_no_matches(client, app):
    seed_sample(app)
    body = client.get("/api/search", params={"q": "quantum entanglement"}).json()
    assert body["total_results"] == 0
    assert body["results"] == []
    assert body["warning"] is None


def test_malformed_queries_return_400(client):
    unbalanced = client.get("/api/search", params={"q": '"broken phrase'})
    assert unbalanced.status_code == 400
    assert "Unbalanced quotes" in unbalanced.json()["detail"]

    too_long = client.get("/api/search", params={"q": "word " * 70})
    assert too_long.status_code == 400
    assert "too long" in too_long.json()["detail"]

    too_many = client.get("/api/search", params={"q": " ".join(f"term{i}" for i in range(25))})
    assert too_many.status_code == 400
    assert "too many terms" in too_many.json()["detail"]


def test_search_validation_errors_return_422(client):
    cases = [
        {"q": "python", "page": 0},
        {"q": "python", "page_size": 0},
        {"q": "python", "page_size": 51},
        {"q": "python", "mode": "xor"},
        {"q": "python", "ranking": "magic"},
        {"q": "python", "page": "abc"},
        {"q": "x" * 600},
    ]
    for params in cases:
        response = client.get("/api/search", params=params)
        assert response.status_code == 422, params
        body = response.json()
        assert body["detail"] == "Invalid request."
        assert body["errors"]


def test_search_snippet_is_plain_text_without_injected_markup(client, app):
    seed_documents(
        app,
        [
            {
                "url": "https://example.com/xss",
                "title": "XSS <script>alert(1)</script> test",
                "content": "This page mentions indexing and <img src=x onerror=alert(1)> in text.",
            }
        ],
    )
    body = client.get("/api/search", params={"q": "indexing"}).json()
    result = body["results"][0]
    # The API returns stored text verbatim and never adds HTML (no <mark>, no <em>).
    # The frontend renders it as text nodes and highlights client-side.
    assert (
        result["snippet"] == "This page mentions indexing and <img src=x onerror=alert(1)> in text."
    )
    assert "<mark>" not in result["snippet"]
    assert "<em>" not in result["snippet"]
    assert result["highlight_terms"] == ["indexing"]


# --------------------------------------------------------------------- suggest
def test_suggest_returns_prefix_matches_ordered_by_frequency(client, app):
    seed_sample(app)
    body = client.get("/api/suggest", params={"q": "py"}).json()
    terms = [item["term"] for item in body["suggestions"]]
    assert terms and all(term.startswith("py") for term in terms)
    assert "python" in terms
    assert body["suggestions"][0]["term"] == "python"
    assert body["suggestions"][0]["df"] == 2


def test_suggest_handles_empty_and_stopword_prefix(client, app):
    seed_sample(app)
    assert client.get("/api/suggest", params={"q": ""}).json()["suggestions"] == []
    assert client.get("/api/suggest", params={"q": "the"}).json()["suggestions"] == []
    assert client.get("/api/suggest", params={"q": "zzzz"}).json()["suggestions"] == []


def test_suggest_validates_limit(client):
    assert client.get("/api/suggest", params={"q": "py", "limit": 0}).status_code == 422
    assert client.get("/api/suggest", params={"q": "py", "limit": 100}).status_code == 422
    assert client.get("/api/suggest", params={"q": "p" * 100}).status_code == 422


# -------------------------------------------------------------------- documents
def test_document_detail_and_404(client, app):
    ids = seed_sample(app)
    response = client.get(f"/api/documents/{ids[0]}")
    assert response.status_code == 200
    body = response.json()
    assert body["id"] == ids[0]
    assert body["url"] == "https://example.com/python-index"
    assert "inverted index maps terms" in body["content_text"]
    assert body["content_hash"]
    assert body["len_body"] > 0

    missing = client.get("/api/documents/99999")
    assert missing.status_code == 404
    assert missing.json()["detail"] == "Document not found."
    assert client.get("/api/documents/not-an-int").status_code == 422


# ------------------------------------------------------------------------ stats
def test_stats_reflect_real_database_values(client, app):
    seed_sample(app)
    client.get("/api/search", params={"q": "bm25"})
    client.get("/api/search", params={"q": "bm25"})
    client.get("/api/search", params={"q": "nonexistentterm"})

    body = client.get("/api/stats").json()
    assert body["documents"]["total"] == 4
    assert body["documents"]["indexed"] == 4
    assert body["documents"]["duplicates"] == 0
    assert body["documents"]["domains"] == 1
    assert body["documents"]["avg_body_tokens"] > 0
    assert body["index"]["terms"] > 0
    assert body["index"]["postings"] > 0
    assert body["index"]["index_version"] > 0
    assert body["index"]["avg_weighted_length"] > 0
    assert body["domains"] == [{"domain": "example.com", "documents": 4}]
    assert len(body["recent_documents"]) == 4

    search = body["search"]
    assert search["total_queries"] == 3
    assert search["queries_today"] == 3
    assert search["zero_result_queries"] == 1
    assert search["latency"]["samples"] == 3
    assert search["latency"]["avg_ms"] >= 0
    assert search["latency"]["p95_ms"] >= search["latency"]["p50_ms"]
    top = {item["query"]: item for item in search["top_queries"]}
    assert top["bm25"]["count"] == 2
    assert top["bm25"]["avg_results"] == 2
    assert len(search["recent_searches"]) == 3
    assert body["analytics_enabled"] is True
    assert body["semantic"]["backend"] == "hashing-lexical-fallback"


def test_stats_are_empty_for_fresh_database(client):
    body = client.get("/api/stats").json()
    assert body["documents"]["total"] == 0
    assert body["documents"]["indexed"] == 0
    assert body["index"]["terms"] == 0
    assert body["crawler"]["total_jobs"] == 0
    assert body["search"]["total_queries"] == 0
    assert body["search"]["latency"]["samples"] == 0
    assert body["recent_documents"] == []
    assert body["recent_jobs"] == []


def test_query_analytics_can_be_disabled(tmp_path):
    settings = make_settings(tmp_path, analytics_enabled=False)
    application = create_app(settings)
    try:
        with TestClient(application) as local_client:
            seed_documents(application, DOCS[:2])
            local_client.get("/api/search", params={"q": "python"})
            body = local_client.get("/api/stats").json()
            assert body["analytics_enabled"] is False
            assert body["search"]["total_queries"] == 0
            assert body["search"]["top_queries"] == []
            assert body["search"]["recent_searches"] == []
            assert (
                local_client.get("/api/search", params={"q": "python"}).json()["total_results"] == 2
            )
    finally:
        application.state.engine.dispose()


# ----------------------------------------------------------------- admin auth
def test_admin_endpoints_require_authentication(client):
    seed_sample(client.app)
    protected = [
        ("POST", "/api/crawl/jobs", {"seed_urls": ["https://example.com/"], "max_pages": 1}),
        ("POST", "/api/crawl/jobs/1/stop", None),
        ("POST", "/api/admin/index/rebuild", None),
        ("GET", "/api/admin/domains", None),
        ("GET", "/api/admin/session", None),
        ("DELETE", "/api/documents/1", None),
    ]
    for method, path, payload in protected:
        response = client.request(method, path, json=payload)
        assert response.status_code == 401, (method, path, response.text)
        assert response.headers.get("www-authenticate") == "Bearer"

    bad_token = client.get(
        "/api/admin/session", headers={"Authorization": "Bearer v1.invalid.token"}
    )
    assert bad_token.status_code == 401
    wrong_basic = client.get("/api/admin/session", auth=(ADMIN_USER, "wrong-password"))
    assert wrong_basic.status_code == 401
    good_basic = client.get("/api/admin/session", auth=(ADMIN_USER, ADMIN_PASSWORD))
    assert good_basic.status_code == 200
    assert good_basic.json()["username"] == ADMIN_USER


def test_admin_login(client):
    wrong = client.post("/api/admin/login", json={"username": ADMIN_USER, "password": "nope"})
    assert wrong.status_code == 401
    assert wrong.json()["detail"] == "Invalid username or password."

    wrong_user = client.post(
        "/api/admin/login", json={"username": "root", "password": ADMIN_PASSWORD}
    )
    assert wrong_user.status_code == 401

    ok = client.post("/api/admin/login", json={"username": ADMIN_USER, "password": ADMIN_PASSWORD})
    assert ok.status_code == 200
    body = ok.json()
    assert body["token_type"] == "bearer"
    assert body["username"] == ADMIN_USER
    assert body["expires_at"] > 0
    assert body["token"] != ADMIN_PASSWORD

    session = client.get("/api/admin/session", headers={"Authorization": f"Bearer {body['token']}"})
    assert session.status_code == 200
    assert session.json()["expires_at"] == body["expires_at"]

    missing = client.post("/api/admin/login", json={"username": "", "password": ""})
    assert missing.status_code == 422


def test_admin_domains_lists_only_configured_domains(client, admin_headers):
    response = client.get("/api/admin/domains", headers=admin_headers)
    assert response.status_code == 200
    body = response.json()
    assert body["allowed_domains"] == ["example.com", "docs.example.org", "www.iana.org"]
    assert body["max_pages_limit"] == 200
    assert body["max_depth_limit"] == 4
    assert "AtlasSearchBot" in body["crawler_user_agent"]


def test_admin_can_delete_a_document_from_the_index(client, app, admin_headers):
    ids = seed_sample(app)
    assert client.get("/api/search", params={"q": "gardening"}).json()["total_results"] == 1

    response = client.delete(f"/api/documents/{ids[3]}", headers=admin_headers)
    assert response.status_code == 204
    assert client.get(f"/api/documents/{ids[3]}").status_code == 404
    assert client.get("/api/search", params={"q": "gardening"}).json()["total_results"] == 0
    assert client.delete("/api/documents/99999", headers=admin_headers).status_code == 404
    stats = client.get("/api/stats").json()
    assert stats["documents"]["total"] == 3


def test_admin_can_rebuild_the_index(client, app, admin_headers):
    seed_sample(app)
    response = client.post("/api/admin/index/rebuild", headers=admin_headers)
    assert response.status_code == 200
    body = response.json()
    assert body["documents"] == 4
    assert body["indexed"] == 4
    assert body["duplicates"] == 0
    assert body["postings"] > 0
    assert body["terms"] > 0
    assert body["duration_ms"] >= 0
    # Search still works against the rebuilt index.
    assert client.get("/api/search", params={"q": "bm25"}).json()["total_results"] == 2


# ------------------------------------------------------------- hardening tests
def test_security_headers_and_request_id(client):
    response = client.get("/api/health")
    assert response.headers["x-content-type-options"] == "nosniff"
    assert response.headers["x-frame-options"] == "DENY"
    assert response.headers["referrer-policy"] == "strict-origin-when-cross-origin"
    assert response.headers["cache-control"] == "no-store"
    assert len(response.headers["x-request-id"]) == 16
    assert float(response.headers["x-response-time-ms"]) >= 0


def test_cors_allows_configured_origin_only(client):
    allowed = client.get("/api/health", headers={"Origin": "http://localhost:3000"})
    assert allowed.headers.get("access-control-allow-origin") == "http://localhost:3000"
    denied = client.get("/api/health", headers={"Origin": "https://evil.example"})
    assert "access-control-allow-origin" not in denied.headers


def test_unknown_api_route_returns_json_404(client):
    response = client.get("/api/does-not-exist")
    assert response.status_code == 404
    assert response.json() == {"detail": "Not found."}


def test_rate_limit_returns_429(tmp_path):
    settings = make_settings(tmp_path, rate_limit_per_minute=5)
    application = create_app(settings)
    try:
        with TestClient(application) as local_client:
            statuses = [local_client.get("/api/health").status_code for _ in range(6)]
            assert statuses[:5] == [200] * 5
            assert statuses[5] == 429
            limited = local_client.get("/api/health")
            assert limited.json()["detail"] == "Too many requests. Try again shortly."
            assert limited.headers["retry-after"] == "60"
            # Non-API paths (e.g. docs) are not rate limited.
            assert local_client.get("/docs").status_code == 200
    finally:
        application.state.engine.dispose()


def test_request_body_size_limit_returns_413(tmp_path):
    settings = make_settings(tmp_path, max_request_body_bytes=120)
    application = create_app(settings)
    try:
        with TestClient(application) as local_client:
            big = local_client.post(
                "/api/admin/login", json={"username": ADMIN_USER, "password": "x" * 400}
            )
            assert big.status_code == 413
            assert big.json()["detail"] == "Request body is too large."
            small = local_client.post(
                "/api/admin/login", json={"username": ADMIN_USER, "password": "wrong"}
            )
            assert small.status_code == 401
    finally:
        application.state.engine.dispose()


def test_unhandled_errors_do_not_leak_details(app, monkeypatch):
    def boom(*_args, **_kwargs):
        raise RuntimeError("secret internal detail /etc/passwd")

    monkeypatch.setattr(app.state.search_service, "search", boom)
    with TestClient(app, raise_server_exceptions=False) as local_client:
        response = local_client.get("/api/search", params={"q": "python"})
    assert response.status_code == 500
    body = response.json()
    assert body["detail"] == "Internal server error."
    assert body["request_id"]
    assert "secret internal detail" not in response.text
    assert "Traceback" not in response.text
