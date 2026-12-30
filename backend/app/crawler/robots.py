"""robots.txt handling with a per-origin cache."""

from __future__ import annotations

import asyncio
import logging
from collections.abc import Awaitable, Callable
from urllib.parse import urlsplit
from urllib.robotparser import RobotFileParser

logger = logging.getLogger(__name__)

# loader(origin) -> (http_status or None on network error, robots.txt text)
RobotsLoader = Callable[[str], Awaitable[tuple[int | None, str]]]


def _disallow_all() -> RobotFileParser:
    parser = RobotFileParser()
    parser.parse(["User-agent: *", "Disallow: /"])
    return parser


def _allow_all() -> RobotFileParser:
    parser = RobotFileParser()
    parser.parse(["User-agent: *", "Allow: /"])
    return parser


class RobotsCache:
    """Fetch and cache robots.txt once per origin.

    Policy: a missing robots.txt (404) allows crawling. 401/403, 429, 5xx and
    network failures disallow crawling for that origin (fail closed).
    """

    def __init__(self, loader: RobotsLoader) -> None:
        self._loader = loader
        self._parsers: dict[str, RobotFileParser] = {}
        self._locks: dict[str, asyncio.Lock] = {}

    async def _parser_for(self, origin: str) -> RobotFileParser:
        cached = self._parsers.get(origin)
        if cached is not None:
            return cached
        lock = self._locks.setdefault(origin, asyncio.Lock())
        async with lock:
            cached = self._parsers.get(origin)
            if cached is not None:
                return cached
            parser = await self._build(origin)
            self._parsers[origin] = parser
            return parser

    async def _build(self, origin: str) -> RobotFileParser:
        try:
            status, text = await self._loader(origin)
        except Exception as exc:  # network problems: fail closed
            logger.info(
                "robots.txt fetch failed", extra={"origin": origin, "reason": type(exc).__name__}
            )
            return _disallow_all()
        if status is None:
            return _disallow_all()
        if status == 200:
            if not text.strip():
                return _allow_all()
            parser = RobotFileParser()
            parser.parse(text.splitlines())
            return parser
        if status in (401, 403) or status == 429 or status >= 500:
            return _disallow_all()
        return _allow_all()

    async def allowed(self, url: str, user_agent: str) -> bool:
        parts = urlsplit(url)
        origin = f"{parts.scheme}://{parts.netloc}"
        parser = await self._parser_for(origin)
        try:
            return parser.can_fetch(user_agent, url)
        except Exception:  # malformed rules: fail closed
            return False
