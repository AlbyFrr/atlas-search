"""Asynchronous breadth-first crawler with per-domain rate limiting."""

from __future__ import annotations

import asyncio
import logging
import time
from collections.abc import Awaitable, Callable
from dataclasses import dataclass

from app.crawler.extractor import ExtractedPage, extract_page
from app.crawler.fetcher import SKIP_ERROR_TYPES, Fetcher, FetchError
from app.crawler.safety import is_domain_allowed
from app.crawler.url_utils import host_of, normalize_url, skippable_reason

logger = logging.getLogger(__name__)

PageCallback = Callable[["CrawlPage"], Awaitable[None]]


@dataclass
class CrawlPage:
    """Outcome for one URL: fetched page content, or the reason it was skipped/failed."""

    url: str
    depth: int
    status: str  # ok | failed | skipped
    http_status: int | None = None
    error_type: str | None = None
    message: str | None = None
    page: ExtractedPage | None = None


@dataclass
class CrawlSummary:
    queued: int = 0
    fetched: int = 0
    ok: int = 0
    failed: int = 0
    skipped: int = 0
    stopped: bool = False


class DomainRateLimiter:
    """Ensures at most ``requests_per_second`` requests start per domain."""

    def __init__(self, requests_per_second: float) -> None:
        self._interval = 1.0 / requests_per_second if requests_per_second > 0 else 0.0
        self._next_allowed: dict[str, float] = {}
        self._locks: dict[str, asyncio.Lock] = {}

    async def acquire(self, host: str) -> None:
        if self._interval <= 0:
            return
        lock = self._locks.setdefault(host, asyncio.Lock())
        async with lock:
            loop = asyncio.get_running_loop()
            now = loop.time()
            wait = self._next_allowed.get(host, 0.0) - now
            if wait > 0:
                await asyncio.sleep(wait)
                now += wait
            self._next_allowed[host] = now + self._interval


class AsyncCrawler:
    """Breadth-first crawler. One instance runs one crawl job."""

    def __init__(
        self,
        fetcher: Fetcher,
        *,
        allowed_domains: list[str] | tuple[str, ...],
        max_depth: int = 1,
        max_pages: int = 10,
        requests_per_second: float = 1.0,
        max_concurrency: int = 4,
        stop_event: asyncio.Event | None = None,
        on_page: PageCallback | None = None,
    ) -> None:
        self.fetcher = fetcher
        self.allowed_domains = [d.lower().rstrip(".") for d in allowed_domains]
        self.max_depth = max(0, max_depth)
        self.max_pages = max(1, max_pages)
        self.max_concurrency = max(1, max_concurrency)
        self.stop_event = stop_event
        self.on_page = on_page
        self.limiter = DomainRateLimiter(requests_per_second)

    def _stopping(self) -> bool:
        return self.stop_event is not None and self.stop_event.is_set()

    async def _process(self, url: str, depth: int, semaphore: asyncio.Semaphore) -> CrawlPage:
        host = host_of(url)
        async with semaphore:
            if self._stopping():
                return CrawlPage(
                    url, depth, "skipped", error_type="stopped", message="Crawl stopped."
                )
            await self.limiter.acquire(host)
            if self._stopping():
                return CrawlPage(
                    url, depth, "skipped", error_type="stopped", message="Crawl stopped."
                )
            try:
                fetched = await self.fetcher.fetch(url, self.allowed_domains)
            except FetchError as exc:
                status = "skipped" if exc.error_type in SKIP_ERROR_TYPES else "failed"
                return CrawlPage(
                    url,
                    depth,
                    status,
                    http_status=exc.status_code,
                    error_type=exc.error_type,
                    message=exc.message,
                )
            except Exception as exc:  # defensive: one bad page must not stop the crawl
                logger.exception("unexpected crawler error", extra={"url": url})
                return CrawlPage(
                    url,
                    depth,
                    "failed",
                    error_type="fetch_error",
                    message=f"{type(exc).__name__}: {exc}",
                )
            try:
                page = extract_page(fetched.text, fetched.final_url)
            except Exception as exc:
                logger.exception("html extraction failed", extra={"url": fetched.final_url})
                return CrawlPage(
                    fetched.final_url,
                    depth,
                    "failed",
                    http_status=fetched.status_code,
                    error_type="parse_error",
                    message=f"{type(exc).__name__}: {exc}",
                )
            return CrawlPage(
                fetched.final_url,
                depth,
                "ok",
                http_status=fetched.status_code,
                page=page,
            )

    async def run(self, seed_urls: list[str]) -> CrawlSummary:
        """Crawl from the seed URLs and return counters for the run."""
        summary = CrawlSummary()
        visited: set[str] = set()
        frontier: list[tuple[str, int]] = []
        for raw in seed_urls:
            normalized = normalize_url(raw)
            if normalized is None or normalized in visited:
                continue
            visited.add(normalized)
            frontier.append((normalized, 0))
        summary.queued = len(frontier)

        semaphore = asyncio.Semaphore(self.max_concurrency)
        pending_limit = max(self.max_pages * 5, 50)

        while frontier and not self._stopping() and summary.fetched < self.max_pages:
            room = self.max_pages - summary.fetched
            level = frontier[:room]
            frontier = []
            next_level: list[tuple[str, int]] = []
            pending: set[asyncio.Task] = {
                asyncio.create_task(self._process(url, depth, semaphore)) for url, depth in level
            }
            try:
                while pending and not self._stopping():
                    done, pending = await asyncio.wait(pending, return_when=asyncio.FIRST_COMPLETED)
                    for task in done:
                        if self._stopping():
                            break
                        result = task.result()
                        summary.fetched += 1
                        if result.status == "ok":
                            summary.ok += 1
                        elif result.status == "failed":
                            summary.failed += 1
                        else:
                            summary.skipped += 1
                        if self.on_page is not None:
                            try:
                                await self.on_page(result)
                            except Exception:
                                logger.exception(
                                    "crawl page callback failed", extra={"url": result.url}
                                )
                        if (
                            result.status == "ok"
                            and result.page is not None
                            and result.depth < self.max_depth
                        ):
                            for link in result.page.links:
                                if len(next_level) >= pending_limit:
                                    break
                                if link in visited or skippable_reason(link) is not None:
                                    continue
                                if not is_domain_allowed(host_of(link), self.allowed_domains):
                                    continue
                                visited.add(link)
                                next_level.append((link, result.depth + 1))
                                summary.queued += 1
            finally:
                for task in pending:
                    if not task.done():
                        task.cancel()
                if pending:
                    await asyncio.gather(*pending, return_exceptions=True)
            frontier = next_level

        summary.stopped = self._stopping()
        return summary


def crawl_rate_from_settings(settings, overridden: float | None = None) -> float:
    """Small helper so callers can cap request rate per job."""
    rate = settings.crawler_requests_per_second if overridden is None else overridden
    return max(0.1, min(float(rate), 10.0))


def monotonic() -> float:  # pragma: no cover - tiny test helper
    return time.monotonic()
