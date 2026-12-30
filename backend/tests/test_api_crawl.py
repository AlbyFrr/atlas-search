"""End-to-end crawl job API tests with mocked HTTP (admin flows, policy, stop)."""

from __future__ import annotations

import time

import pytest
from fastapi.testclient import TestClient

from app.main import create_app
from tests.conftest import ADMIN_PASSWORD, ADMIN_USER, make_settings, mock_fetcher_factory
from tests.test_crawler import FakeSite, html_page


def build_site() -> FakeSite:
    site = FakeSite()
    site.add(
        "/",
        html_page(
            "Atlas Docs Home",
            body="Atlas Search crawls polite public pages and builds an inverted index.",
            links=["/guide", "/copy", "/missing", "/login", "https://evil.org/out", "/file.pdf"],
        ),
    )
    site.add(
        "/guide",
        html_page(
            "Atlas Indexing Guide",
            body="An inverted index maps terms to documents. BM25 ranking scores documents well.",
            links=["/copy"],
        ),
    )
    # Same text (including the link anchor) as /guide: detected as a duplicate document.
    site.add(
        "/copy",
        html_page(
            "Atlas Indexing Guide",
            body="An inverted index maps terms to documents. BM25 ranking scores documents well.",
            links=["/copy"],
        ),
    )
    site.add("/login", html_page("Login", body="Sign in please"))
    site.add("/file.pdf", "%PDF-1.4", content_type="application/pdf")
    return site


@pytest.fixture
def crawl_env(tmp_path):
    settings = make_settings(
        tmp_path, allowed_domains="example.com", crawler_requests_per_second=0.0
    )
    app = create_app(settings)
    site = build_site()
    app.state.crawl_service.fetcher_factory = mock_fetcher_factory(site.handler, settings)
    with TestClient(app) as client:
        login = client.post(
            "/api/admin/login", json={"username": ADMIN_USER, "password": ADMIN_PASSWORD}
        )
        headers = {"Authorization": f"Bearer {login.json()['token']}"}
        yield {"app": app, "client": client, "site": site, "headers": headers, "settings": settings}
    app.state.engine.dispose()


def wait_for_job(client, job_id: int, timeout: float = 15.0) -> dict:
    deadline = time.monotonic() + timeout
    last = None
    while time.monotonic() < deadline:
        response = client.get(f"/api/crawl/jobs/{job_id}")
        assert response.status_code == 200
        last = response.json()
        if last["status"] not in ("queued", "running"):
            return last
        time.sleep(0.02)
    raise AssertionError(f"crawl job did not finish in time: {last}")


def test_full_crawl_index_search_flow(crawl_env):
    client = crawl_env["client"]
    headers = crawl_env["headers"]

    created = client.post(
        "/api/crawl/jobs",
        headers=headers,
        json={"seed_urls": ["https://example.com/"], "max_depth": 1, "max_pages": 10},
    )
    assert created.status_code == 201, created.text
    job = created.json()
    assert job["status"] in ("queued", "running")
    assert job["seed_urls"] == ["https://example.com/"]
    assert job["allowed_domains"] == ["example.com"]
    assert job["created_by"] == ADMIN_USER

    finished = wait_for_job(client, job["id"])
    assert finished["status"] == "completed", finished
    assert finished["pages_fetched"] == 4
    assert finished["pages_indexed"] == 2
    assert finished["pages_duplicate"] == 1
    assert finished["pages_failed"] == 1
    assert finished["pages_skipped"] == 0
    assert finished["finished_at"] is not None
    assert finished["message"] and "Fetched 4 page(s)" in finished["message"]
    assert finished["progress_percent"] == 40.0

    # The crawler never fetched disallowed targets.
    fetched = set(crawl_env["site"].fetched_paths())
    assert fetched == {"/robots.txt", "/", "/guide", "/copy", "/missing"}
    assert all(url.startswith("https://example.com/") for url in crawl_env["site"].requests)

    # Errors are recorded.
    errors = client.get(f"/api/crawl/jobs/{job['id']}/errors").json()
    assert errors["total"] == 1
    assert errors["errors"][0]["url"] == "https://example.com/missing"
    assert errors["errors"][0]["error_type"] == "http_error"
    assert errors["errors"][0]["status_code"] == 404

    # Documents are stored and searchable.
    search = client.get("/api/search", params={"q": "inverted index"}).json()
    assert search["total_results"] == 2  # root page and guide; the duplicate is not indexed
    titles = [result["title"] for result in search["results"]]
    assert "Atlas Indexing Guide" in titles
    guide = next(
        result for result in search["results"] if result["title"] == "Atlas Indexing Guide"
    )
    assert guide["snippet"]

    detail = client.get(f"/api/documents/{guide['id']}").json()
    assert "inverted index maps terms" in detail["content_text"]
    assert detail["crawl_job_id"] == job["id"]
    assert detail["http_status"] == 200

    # BM25 ranks the guide first for its strongest query.
    ranked = client.get("/api/search", params={"q": "bm25 ranking documents"}).json()
    assert ranked["total_results"] == 1
    assert ranked["results"][0]["title"] == "Atlas Indexing Guide"
    assert ranked["results"][0]["explanation"]["terms"]

    # Analytics reflect the crawl.
    stats = client.get("/api/stats").json()
    assert stats["documents"]["total"] == 3
    assert stats["documents"]["indexed"] == 2
    assert stats["documents"]["duplicates"] == 1
    assert stats["crawler"]["total_jobs"] == 1
    assert stats["crawler"]["completed_jobs"] == 1
    assert stats["crawler"]["failed_jobs"] == 0
    assert stats["crawler"]["pages_fetched"] == 4
    assert stats["crawler"]["pages_indexed"] == 2
    assert stats["crawler"]["pages_failed"] == 1
    assert stats["recent_jobs"][0]["id"] == job["id"]
    assert stats["crawler"]["last_crawl_at"] is not None

    # Suggest reflects indexed terms.
    suggestions = [
        item["term"]
        for item in client.get("/api/suggest", params={"q": "inv"}).json()["suggestions"]
    ]
    assert "inverted" in suggestions


def test_recrawl_reports_unchanged_pages(crawl_env):
    client = crawl_env["client"]
    headers = crawl_env["headers"]
    payload = {"seed_urls": ["https://example.com/"], "max_depth": 1, "max_pages": 10}

    first = client.post("/api/crawl/jobs", headers=headers, json=payload).json()
    wait_for_job(client, first["id"])
    stats_before = client.get("/api/stats").json()

    second = client.post("/api/crawl/jobs", headers=headers, json=payload).json()
    finished = wait_for_job(client, second["id"])
    assert finished["status"] == "completed"
    assert finished["pages_unchanged"] == 2
    assert finished["pages_duplicate"] == 1
    assert finished["pages_failed"] == 1
    assert finished["pages_indexed"] == 0

    stats_after = client.get("/api/stats").json()
    assert stats_after["documents"]["total"] == stats_before["documents"]["total"] == 3
    assert stats_after["index"]["postings"] == stats_before["index"]["postings"]
    assert stats_after["index"]["index_version"] == stats_before["index"]["index_version"]


def test_crawl_jobs_are_listed_with_pagination(crawl_env):
    client = crawl_env["client"]
    headers = crawl_env["headers"]
    for _ in range(3):
        client.post(
            "/api/crawl/jobs",
            headers=headers,
            json={"seed_urls": ["https://example.com/"], "max_depth": 0, "max_pages": 1},
        )
    listing = client.get("/api/crawl/jobs", params={"limit": 2, "offset": 0}).json()
    assert listing["total"] == 3
    assert len(listing["jobs"]) == 2
    second_page = client.get("/api/crawl/jobs", params={"limit": 2, "offset": 2}).json()
    assert len(second_page["jobs"]) == 1
    assert client.get("/api/crawl/jobs/9999").status_code == 404
    assert client.get("/api/crawl/jobs/9999/errors").status_code == 404
    assert client.get("/api/crawl/jobs", params={"limit": 0}).status_code == 422


def test_crawl_request_policy_validation(crawl_env):
    client = crawl_env["client"]
    headers = crawl_env["headers"]

    def post(payload):
        return client.post("/api/crawl/jobs", headers=headers, json=payload)

    unapproved_seed = post({"seed_urls": ["https://evil.org/"]})
    assert unapproved_seed.status_code == 422
    assert "not in the approved domains" in unapproved_seed.json()["detail"]

    unapproved_domain = post(
        {"seed_urls": ["https://example.com/"], "allowed_domains": ["example.com", "evil.org"]}
    )
    assert unapproved_domain.status_code == 422
    assert "not approved" in unapproved_domain.json()["detail"]

    seed_outside_selected_domains = post(
        {"seed_urls": ["https://example.com/"], "allowed_domains": ["docs.example.org"]}
    )
    assert seed_outside_selected_domains.status_code == 422

    assert post({"seed_urls": ["not a url"]}).status_code == 422
    assert post({"seed_urls": ["ftp://example.com/file"]}).status_code == 422
    assert post({"seed_urls": ["https://example.com/login"]}).status_code == 422
    assert post({"seed_urls": ["https://user:pass@example.com/"]}).status_code == 422
    assert post({"seed_urls": ["https://example.com/"], "max_pages": 9999}).status_code == 422
    assert post({"seed_urls": ["https://example.com/"], "max_depth": 99}).status_code == 422
    assert post({"seed_urls": []}).status_code == 422
    assert post({"seed_urls": [f"https://example.com/{i}" for i in range(11)]}).status_code == 422
    assert post({"seed_urls": ["https://example.com/"], "max_pages": 0}).status_code == 422
    # Nothing above created a job.
    assert client.get("/api/crawl/jobs").json()["total"] == 0


def test_stopping_a_running_crawl(tmp_path):
    settings = make_settings(
        tmp_path, allowed_domains="example.com", crawler_requests_per_second=0.5
    )
    app = create_app(settings)
    site = FakeSite()
    site.add("/", html_page("Home", links=["/a", "/b", "/c", "/d"]))
    for letter in "abcd":
        site.add(f"/{letter}", html_page(f"Page {letter}", body=f"Content of page {letter}"))
    app.state.crawl_service.fetcher_factory = mock_fetcher_factory(site.handler, settings)
    try:
        with TestClient(app) as client:
            token = client.post(
                "/api/admin/login", json={"username": ADMIN_USER, "password": ADMIN_PASSWORD}
            ).json()["token"]
            headers = {"Authorization": f"Bearer {token}"}
            created = client.post(
                "/api/crawl/jobs",
                headers=headers,
                json={"seed_urls": ["https://example.com/"], "max_depth": 1, "max_pages": 5},
            )
            assert created.status_code == 201
            job_id = created.json()["id"]

            deadline = time.monotonic() + 5.0
            while time.monotonic() < deadline:
                current = client.get(f"/api/crawl/jobs/{job_id}").json()
                if current["pages_fetched"] >= 1:
                    break
                time.sleep(0.02)

            stopped = client.post(f"/api/crawl/jobs/{job_id}/stop", headers=headers)
            assert stopped.status_code == 200, stopped.text
            assert stopped.json()["status"] == "stopped"
            assert stopped.json()["message"] == "Stopped by an administrator."
            assert stopped.json()["pages_fetched"] < 5
            assert stopped.json()["finished_at"] is not None

            again = client.post(f"/api/crawl/jobs/{job_id}/stop", headers=headers)
            assert again.status_code == 409
            assert client.post("/api/crawl/jobs/9999/stop", headers=headers).status_code == 404
    finally:
        app.state.engine.dispose()
