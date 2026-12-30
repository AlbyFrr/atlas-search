"""Guarded HTTP fetching for the crawler (HTTPX)."""

from __future__ import annotations

import logging
from dataclasses import dataclass
from urllib.parse import urljoin, urlsplit

import httpx

from app.config import Settings
from app.crawler.robots import RobotsCache
from app.crawler.safety import (
    DnsChecker,
    UnsafeURLError,
    check_url_safety,
    is_domain_allowed,
    resolve_and_check,
)
from app.crawler.url_utils import host_of, normalize_url, skip_message, skippable_reason

logger = logging.getLogger(__name__)

REDIRECT_CODES = frozenset({301, 302, 303, 307, 308})
HTML_CONTENT_TYPES = frozenset({"text/html", "application/xhtml+xml"})
# Error types that mean "intentionally skipped", not "request failed".
SKIP_ERROR_TYPES = frozenset(
    {
        "blocked_domain",
        "robots_disallowed",
        "sensitive_url",
        "unsupported_url",
        "unsupported_content_type",
        "too_large",
        "redirect_blocked",
        "invalid_url",
        "stopped",
    }
)
MAX_REDIRECTS = 5
MAX_ROBOTS_BYTES = 512_000


class FetchError(Exception):
    """A fetch was refused, skipped or failed. ``error_type`` says which."""

    def __init__(self, error_type: str, message: str, status_code: int | None = None) -> None:
        super().__init__(message)
        self.error_type = error_type
        self.message = message
        self.status_code = status_code


@dataclass
class FetchResult:
    url: str
    final_url: str
    status_code: int
    content_type: str
    text: str


class Fetcher:
    """Polite, guarded HTTP fetcher.

    The fetcher enforces, in order: approved domains, static URL safety, DNS
    resolution checks, robots.txt, redirect re-validation, content type and a
    response size cap. It never bypasses access controls or anti-bot pages.
    """

    def __init__(
        self,
        settings: Settings,
        *,
        transport: httpx.AsyncBaseTransport | None = None,
        dns_checker: DnsChecker | None = None,
        user_agent: str | None = None,
    ) -> None:
        self.settings = settings
        self.allow_private = settings.crawler_allow_private_addresses
        self.max_page_bytes = settings.crawler_max_page_bytes
        self.user_agent = user_agent or settings.crawler_user_agent
        self._client = httpx.AsyncClient(
            transport=transport,
            follow_redirects=False,
            timeout=httpx.Timeout(settings.crawler_timeout_seconds),
            headers={
                "User-Agent": self.user_agent,
                "Accept": "text/html,application/xhtml+xml;q=0.9,*/*;q=0.1",
                "Accept-Language": "en-US,en;q=0.8",
            },
            limits=httpx.Limits(
                max_connections=max(2, settings.crawler_max_concurrency * 2),
                max_keepalive_connections=4,
            ),
        )
        self._dns_checker: DnsChecker = dns_checker or (
            lambda url: resolve_and_check(url, allow_private=self.allow_private)
        )
        self.robots = RobotsCache(self._load_robots)

    async def aclose(self) -> None:
        await self._client.aclose()

    # ----------------------------------------------------------------- checks
    def _precheck(self, url: str, allowed_domains: list[str] | tuple[str, ...]) -> str:
        normalized = normalize_url(url)
        if normalized is None:
            raise FetchError("invalid_url", skip_message("invalid_url"))
        host = host_of(normalized)
        if not is_domain_allowed(host, allowed_domains):
            raise FetchError(
                "blocked_domain", f"Domain '{host}' is not in the approved domain list."
            )
        try:
            check_url_safety(normalized, allow_private=self.allow_private)
        except UnsafeURLError as exc:
            raise FetchError(exc.error_type, str(exc)) from exc
        reason = skippable_reason(normalized)
        if reason is not None:
            raise FetchError(reason, skip_message(reason))
        return normalized

    async def _dns(self, url: str) -> None:
        try:
            await self._dns_checker(url)
        except UnsafeURLError as exc:
            raise FetchError(exc.error_type, str(exc)) from exc

    # -------------------------------------------------------------- robots.txt
    async def _load_robots(self, origin: str) -> tuple[int | None, str]:
        url = origin + "/robots.txt"
        try:
            if not self.allow_private:
                check_url_safety(url, allow_private=False)
            await self._dns(url)
        except (UnsafeURLError, FetchError):
            return None, ""
        current = url
        try:
            for _ in range(MAX_REDIRECTS + 1):
                async with self._client.stream("GET", current) as response:
                    if response.status_code in REDIRECT_CODES:
                        location = response.headers.get("location")
                        if not location:
                            return response.status_code, ""
                        next_url = normalize_url(urljoin(current, location))
                        if next_url is None:
                            return None, ""
                        try:
                            check_url_safety(next_url, allow_private=self.allow_private)
                            await self._dns(next_url)
                        except (UnsafeURLError, FetchError):
                            return None, ""
                        current = next_url
                        continue
                    if response.status_code != 200:
                        return response.status_code, ""
                    chunks: list[bytes] = []
                    total = 0
                    async for chunk in response.aiter_bytes():
                        total += len(chunk)
                        if total > MAX_ROBOTS_BYTES:
                            break
                        chunks.append(chunk)
                    text = b"".join(chunks).decode(
                        response.charset_encoding or "utf-8", errors="replace"
                    )
                    return 200, text
            return None, ""
        except httpx.HTTPError:
            return None, ""

    # ------------------------------------------------------------------ fetch
    async def fetch(self, url: str, allowed_domains: list[str] | tuple[str, ...]) -> FetchResult:
        """Fetch one permitted HTML page or raise ``FetchError``."""
        current = self._precheck(url, allowed_domains)
        original = current
        try:
            for _ in range(MAX_REDIRECTS + 1):
                await self._dns(current)
                if not await self.robots.allowed(current, self.user_agent):
                    raise FetchError(
                        "robots_disallowed", "robots.txt does not allow crawling this URL."
                    )
                async with self._client.stream("GET", current) as response:
                    status = response.status_code
                    if status in REDIRECT_CODES:
                        location = response.headers.get("location")
                        if not location:
                            raise FetchError(
                                "http_error", f"HTTP {status} redirect without Location.", status
                            )
                        next_url = normalize_url(urljoin(current, location))
                        if next_url is None:
                            raise FetchError(
                                "redirect_blocked",
                                "Redirect target is not a valid http(s) URL.",
                                status,
                            )
                        try:
                            current = self._precheck(next_url, allowed_domains)
                        except FetchError as exc:
                            raise FetchError(
                                "redirect_blocked", f"Redirect blocked: {exc.message}", status
                            ) from exc
                        continue
                    if status >= 400 or status < 200:
                        raise FetchError("http_error", f"HTTP {status} response.", status)
                    content_type = (
                        response.headers.get("content-type", "").split(";", 1)[0].strip().lower()
                    )
                    if content_type not in HTML_CONTENT_TYPES:
                        raise FetchError(
                            "unsupported_content_type",
                            f"Unsupported content type: {content_type or 'unknown'}.",
                            status,
                        )
                    chunks: list[bytes] = []
                    total = 0
                    async for chunk in response.aiter_bytes():
                        total += len(chunk)
                        if total > self.max_page_bytes:
                            raise FetchError(
                                "too_large",
                                f"Page exceeds the {self.max_page_bytes}-byte limit.",
                                status,
                            )
                        chunks.append(chunk)
                    raw = b"".join(chunks)
                    encoding = response.charset_encoding or "utf-8"
                    try:
                        text = raw.decode(encoding, errors="replace")
                    except LookupError:
                        text = raw.decode("utf-8", errors="replace")
                    return FetchResult(
                        url=original,
                        final_url=current,
                        status_code=status,
                        content_type=content_type,
                        text=text,
                    )
            raise FetchError("http_error", "Too many redirects.")
        except FetchError:
            raise
        except httpx.TimeoutException as exc:
            raise FetchError("timeout", "Request timed out.") from exc
        except httpx.HTTPError as exc:
            logger.info("fetch failed", extra={"url": current, "reason": type(exc).__name__})
            raise FetchError("fetch_error", f"Network error: {type(exc).__name__}") from exc

    def origin_of(self, url: str) -> str:
        parts = urlsplit(url)
        return f"{parts.scheme}://{parts.netloc}"
