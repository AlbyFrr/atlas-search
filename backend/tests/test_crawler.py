"""Crawler tests using mocked HTTP responses (httpx.MockTransport)."""

from __future__ import annotations

import asyncio
import time
from urllib.parse import urlsplit

import httpx
import pytest

from app.crawler.crawler import AsyncCrawler, CrawlPage, DomainRateLimiter
from app.crawler.fetcher import Fetcher, FetchError
from tests.conftest import make_settings, mock_fetcher_factory

ALLOWED = ["example.com"]


def html_page(title: str, body: str = "Some useful body text for this page.", links=()) -> str:
    anchors = "".join(f'<a href="{href}">link</a>' for href in links)
    return (
        f"<html><head><title>{title}</title></head><body><main>"
        f"<h1>{title}</h1><p>{body}</p>{anchors}</main></body></html>"
    )


class FakeSite:
    """In-memory web site served through httpx.MockTransport."""

    def __init__(self, robots: str | None = "User-agent: *\nAllow: /") -> None:
        self.robots = robots
        self.routes: dict[str, dict] = {}
        self.requests: list[str] = []
        self.user_agents: list[str] = []

    def add(
        self,
        path: str,
        body: str,
        status: int = 200,
        content_type: str = "text/html; charset=utf-8",
        location: str | None = None,
    ) -> FakeSite:
        self.routes[path] = {
            "body": body,
            "status": status,
            "content_type": content_type,
            "location": location,
        }
        return self

    def handler(self, request: httpx.Request) -> httpx.Response:
        url = str(request.url)
        self.requests.append(url)
        self.user_agents.append(request.headers.get("user-agent", ""))
        path = urlsplit(url).path or "/"
        if path == "/robots.txt":
            if self.robots is None:
                return httpx.Response(404, text="no robots", headers={"content-type": "text/plain"})
            if self.robots == "__500__":
                return httpx.Response(500, text="error", headers={"content-type": "text/plain"})
            return httpx.Response(200, text=self.robots, headers={"content-type": "text/plain"})
        route = self.routes.get(path)
        if route is None:
            return httpx.Response(
                404, text="<html><body>missing</body></html>", headers={"content-type": "text/html"}
            )
        headers = {"content-type": route["content_type"]}
        if route["location"]:
            headers["location"] = route["location"]
        return httpx.Response(route["status"], text=route["body"], headers=headers)

    def fetched_paths(self) -> list[str]:
        return [urlsplit(url).path for url in self.requests]


def make_crawler(settings, site: FakeSite, **overrides):
    pages: list[CrawlPage] = []

    async def on_page(page: CrawlPage) -> None:
        pages.append(page)

    kwargs = {
        "allowed_domains": ALLOWED,
        "max_depth": 1,
        "max_pages": 10,
        "requests_per_second": 0.0,
        "max_concurrency": 4,
        "on_page": on_page,
    }
    kwargs.update(overrides)
    fetcher = mock_fetcher_factory(site.handler, settings)()
    crawler = AsyncCrawler(fetcher, **kwargs)
    return crawler, fetcher, pages


def run_crawl(settings, site: FakeSite, seeds: list[str], **overrides):
    async def _run():
        crawler, fetcher, pages = make_crawler(settings, site, **overrides)
        try:
            summary = await crawler.run(seeds)
        finally:
            await fetcher.aclose()
        return summary, pages

    return asyncio.run(_run())


@pytest.fixture
def settings(tmp_path):
    return make_settings(tmp_path)


def test_crawler_follows_only_allowed_links(settings):
    site = FakeSite()
    site.add(
        "/", html_page("Home", links=["/a", "/b", "https://other.org/x", "/login", "/file.pdf"])
    )
    site.add("/a", html_page("Page A", links=["/a/deep"]))
    site.add("/b", html_page("Page B"))
    site.add("/a/deep", html_page("Deep"))
    site.add("/login", html_page("Login"))
    site.add("/file.pdf", "%PDF-1.4", content_type="application/pdf")

    summary, pages = run_crawl(settings, site, ["https://example.com/"], max_depth=1)

    assert summary.fetched == 3
    assert summary.ok == 3
    assert summary.failed == 0
    assert {urlsplit(page.url).path for page in pages} == {"/", "/a", "/b"}
    paths = site.fetched_paths()
    assert "/a/deep" not in paths  # depth limit reached
    assert "/login" not in paths
    assert "/file.pdf" not in paths
    assert all(url.startswith("https://example.com/") for url in site.requests)
    depths = {urlsplit(page.url).path: page.depth for page in pages}
    assert depths["/"] == 0
    assert depths["/a"] == 1


def test_depth_zero_fetches_only_the_seed(settings):
    site = FakeSite()
    site.add("/", html_page("Home", links=["/a", "/b"]))
    site.add("/a", html_page("Page A"))
    site.add("/b", html_page("Page B"))
    summary, pages = run_crawl(settings, site, ["https://example.com/"], max_depth=0)
    assert summary.fetched == 1
    assert [urlsplit(page.url).path for page in pages] == ["/"]


def test_max_pages_caps_the_crawl(settings):
    site = FakeSite()
    site.add("/", html_page("Home", links=["/a", "/b", "/c", "/d"]))
    for letter in "abcd":
        site.add(f"/{letter}", html_page(f"Page {letter}"))
    summary, _pages = run_crawl(settings, site, ["https://example.com/"], max_depth=1, max_pages=2)
    assert summary.fetched == 2
    assert len([p for p in site.fetched_paths() if p != "/robots.txt"]) == 2


def test_robots_disallowed_urls_are_skipped(settings):
    site = FakeSite(robots="User-agent: *\nDisallow: /private")
    site.add("/", html_page("Home", links=["/private/page", "/public"]))
    site.add("/private/page", html_page("Private"))
    site.add("/public", html_page("Public"))

    summary, pages = run_crawl(settings, site, ["https://example.com/"], max_depth=1)

    skipped = [page for page in pages if page.status == "skipped"]
    assert len(skipped) == 1
    assert skipped[0].error_type == "robots_disallowed"
    assert "Private" not in {page.page.title for page in pages if page.page}
    assert summary.ok == 2


def test_blocked_domain_is_never_requested(settings):
    site = FakeSite()
    site.add("/", html_page("Evil"))
    summary, pages = run_crawl(
        settings, site, ["https://evil.org/"], allowed_domains=["example.com"]
    )
    assert summary.fetched == 1
    assert summary.skipped == 1
    assert pages[0].error_type == "blocked_domain"
    assert site.requests == []


def test_redirect_to_blocked_domain_is_rejected(settings):
    site = FakeSite()
    site.add("/go", "", status=302, location="https://evil.org/landing")
    summary, pages = run_crawl(settings, site, ["https://example.com/go"])
    assert summary.skipped == 1
    assert pages[0].error_type == "redirect_blocked"
    page_requests = [url for url in site.requests if not url.endswith("/robots.txt")]
    assert page_requests == ["https://example.com/go"]


def test_http_errors_are_recorded_as_failed(settings):
    site = FakeSite()
    summary, pages = run_crawl(settings, site, ["https://example.com/missing"])
    assert summary.failed == 1
    assert pages[0].status == "failed"
    assert pages[0].error_type == "http_error"
    assert pages[0].http_status == 404


def test_unsupported_content_type_is_skipped(settings):
    site = FakeSite()
    site.add("/data", "binary-ish", content_type="application/pdf")
    summary, pages = run_crawl(settings, site, ["https://example.com/data"])
    assert summary.skipped == 1
    assert pages[0].error_type == "unsupported_content_type"


def test_oversized_pages_are_skipped(tmp_path):
    small = make_settings(tmp_path, crawler_max_page_bytes=200)
    site = FakeSite()
    site.add("/big", html_page("Big", body="word " * 200))
    summary, pages = run_crawl(small, site, ["https://example.com/big"])
    assert summary.skipped == 1
    assert pages[0].error_type == "too_large"


def test_duplicate_links_are_fetched_once(settings):
    site = FakeSite()
    site.add("/", html_page("Home", links=["/a", "/a/", "/a#fragment", "/a?utm_source=test"]))
    site.add("/a", html_page("Page A"))
    summary, _pages = run_crawl(
        settings, site, ["https://example.com/", "https://example.com/#top"]
    )
    assert summary.fetched == 2
    assert site.fetched_paths().count("/a") == 1


def test_robots_txt_is_cached_per_origin(settings):
    site = FakeSite()
    site.add("/", html_page("Home", links=["/a", "/b"]))
    site.add("/a", html_page("A"))
    site.add("/b", html_page("B"))
    run_crawl(settings, site, ["https://example.com/"], max_depth=1)
    assert site.fetched_paths().count("/robots.txt") == 1


def test_robots_404_allows_crawling(settings):
    site = FakeSite(robots=None)
    site.add("/", html_page("Home"))
    summary, _pages = run_crawl(settings, site, ["https://example.com/"])
    assert summary.ok == 1


def test_robots_server_error_fails_closed(settings):
    site = FakeSite(robots="__500__")
    site.add("/", html_page("Home"))
    summary, pages = run_crawl(settings, site, ["https://example.com/"])
    assert summary.skipped == 1
    assert pages[0].error_type == "robots_disallowed"


def test_user_agent_is_sent_to_the_server(settings):
    site = FakeSite()
    site.add("/", html_page("Home"))
    run_crawl(settings, site, ["https://example.com/"])
    page_agents = [
        agent
        for url, agent in zip(site.requests, site.user_agents, strict=False)
        if not url.endswith("/robots.txt")
    ]
    assert page_agents and all(agent == settings.crawler_user_agent for agent in page_agents)


def test_preset_stop_event_prevents_any_fetch(settings):
    site = FakeSite()
    site.add("/", html_page("Home"))
    stop_event = asyncio.Event()
    stop_event.set()
    summary, pages = run_crawl(settings, site, ["https://example.com/"], stop_event=stop_event)
    assert summary.stopped is True
    assert summary.fetched == 0
    assert pages == []


def test_stop_event_set_during_crawl_stops_following_links(settings):
    site = FakeSite()
    site.add("/", html_page("Home", links=["/a", "/b"]))
    site.add("/a", html_page("A"))
    site.add("/b", html_page("B"))
    stop_event = asyncio.Event()

    async def on_page(page: CrawlPage) -> None:
        stop_event.set()

    async def _run():
        fetcher = mock_fetcher_factory(site.handler, settings)()
        crawler = AsyncCrawler(
            fetcher,
            allowed_domains=ALLOWED,
            max_depth=1,
            max_pages=5,
            requests_per_second=0.0,
            max_concurrency=1,
            stop_event=stop_event,
            on_page=on_page,
        )
        try:
            return await crawler.run(["https://example.com/"])
        finally:
            await fetcher.aclose()

    summary = asyncio.run(_run())
    assert summary.stopped is True
    assert summary.fetched == 1


def test_extracted_page_content_is_passed_to_callback(settings):
    site = FakeSite()
    site.add("/", html_page("Atlas Home", body="Atlas Search crawls polite public pages."))
    _summary, pages = run_crawl(settings, site, ["https://example.com/"])
    page = pages[0].page
    assert page is not None
    assert page.title == "Atlas Home"
    assert "crawls polite public pages" in page.text
    assert pages[0].http_status == 200


def test_domain_rate_limiter_spaces_requests_per_host():
    async def _run():
        limiter = DomainRateLimiter(10.0)  # one request every 0.1 s per host
        started = time.perf_counter()
        await limiter.acquire("a.example")
        await limiter.acquire("a.example")
        same_host = time.perf_counter() - started
        await limiter.acquire("b.example")
        other_host = time.perf_counter() - started
        return same_host, other_host

    same_host, other_host = asyncio.run(_run())
    assert same_host >= 0.08
    assert other_host - same_host < 0.05


def test_fetcher_blocks_private_and_unlisted_targets(settings):
    site = FakeSite()
    fetcher = mock_fetcher_factory(site.handler, settings)()

    async def _run():
        try:
            with pytest.raises(FetchError) as unlisted:
                await fetcher.fetch("https://evil.org/", ["example.com"])
            with pytest.raises(FetchError) as private:
                await fetcher.fetch("http://127.0.0.1/", ["127.0.0.1"])
            return unlisted.value.error_type, private.value.error_type
        finally:
            await fetcher.aclose()

    unlisted_type, private_type = asyncio.run(_run())
    assert unlisted_type == "blocked_domain"
    assert private_type == "private_address"
    assert site.requests == []


def test_fetcher_rejects_login_and_file_urls(settings):
    site = FakeSite()
    fetcher: Fetcher = mock_fetcher_factory(site.handler, settings)()

    async def _run():
        results = []
        for url in ("https://example.com/login", "https://example.com/archive.zip"):
            with pytest.raises(FetchError) as excinfo:
                await fetcher.fetch(url, ALLOWED)
            results.append(excinfo.value.error_type)
        await fetcher.aclose()
        return results

    assert asyncio.run(_run()) == ["sensitive_url", "unsupported_url"]
    assert site.requests == []


def test_single_worker_crawls_multiple_pages_in_order(tmp_path):
    settings = make_settings(tmp_path, crawler_max_concurrency=1)
    site = FakeSite()
    site.add("/", html_page("Home", links=["/a", "/b"]))
    site.add("/a", html_page("A"))
    site.add("/b", html_page("B"))
    summary, pages = run_crawl(
        settings, site, ["https://example.com/"], max_depth=1, max_concurrency=1
    )
    assert summary.ok == 3
    assert [urlsplit(page.url).path for page in pages][0] == "/"
