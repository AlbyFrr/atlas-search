"""URL normalization, domain helpers and URL skip rules."""

from __future__ import annotations

import re
from urllib.parse import parse_qsl, urlencode, urljoin, urlsplit, urlunsplit

MAX_URL_LENGTH = 2048

DEFAULT_PORTS = {"http": 80, "https": 443}

# Query parameters that never change page content.
TRACKING_PARAMS = frozenset(
    {
        "utm_source",
        "utm_medium",
        "utm_campaign",
        "utm_term",
        "utm_content",
        "utm_id",
        "gclid",
        "fbclid",
        "mc_cid",
        "mc_eid",
        "ref_src",
        "ref_url",
    }
)

# File types the crawler cannot index as HTML documents.
SKIP_EXTENSIONS = frozenset(
    {
        ".jpg",
        ".jpeg",
        ".png",
        ".gif",
        ".svg",
        ".webp",
        ".ico",
        ".bmp",
        ".tif",
        ".tiff",
        ".avif",
        ".pdf",
        ".zip",
        ".gz",
        ".tgz",
        ".tar",
        ".rar",
        ".7z",
        ".exe",
        ".msi",
        ".dmg",
        ".apk",
        ".bin",
        ".mp3",
        ".mp4",
        ".m4a",
        ".wav",
        ".ogg",
        ".avi",
        ".mov",
        ".mkv",
        ".webm",
        ".woff",
        ".woff2",
        ".ttf",
        ".eot",
        ".otf",
        ".css",
        ".js",
        ".mjs",
        ".map",
        ".json",
        ".xml",
        ".rss",
        ".atom",
        ".ics",
        ".vcf",
        ".doc",
        ".docx",
        ".xls",
        ".xlsx",
        ".ppt",
        ".pptx",
        ".csv",
        ".rtf",
        ".epub",
    }
)

# Login, account and transaction pages are never crawled.
SENSITIVE_PATH_RE = re.compile(
    r"/(?:login|log-in|signin|sign-in|sign_in|logout|signout|sign-out|register|signup|sign-up|"
    r"account|my-account|profile|admin|wp-admin|wp-login|cart|checkout|basket|password|"
    r"reset-password|forgot-password|oauth|auth|session|settings|billing|payment)(?:/|$|\.)",
    re.IGNORECASE,
)

# Query parameters that suggest a personal session or secret.
SENSITIVE_QUERY_PARAMS = frozenset(
    {
        "token",
        "sessionid",
        "session_id",
        "password",
        "passwd",
        "access_token",
        "auth",
        "signature",
        "secret",
        "api_key",
        "apikey",
    }
)

_SKIP_MESSAGES = {
    "unsupported_url": "URL points to an unsupported file type.",
    "sensitive_url": "Skipped login, account or session URL.",
    "invalid_url": "URL is not a valid http(s) URL.",
}


def normalize_url(url: str | None, base: str | None = None) -> str | None:
    """Return a canonical absolute URL, or ``None`` when the URL is unusable.

    Rules: resolve relative URLs, keep http/https only, lower-case scheme and
    host, drop default ports, drop fragments, drop tracking parameters, sort
    the remaining query parameters, collapse duplicate slashes, remove a
    trailing slash from non-root paths.
    """
    if not url:
        return None
    raw = url.strip()
    if not raw or raw.startswith(("#", "javascript:", "mailto:", "tel:", "data:", "ftp:")):
        return None
    if base:
        try:
            raw = urljoin(base, raw)
        except ValueError:
            return None
    try:
        parts = urlsplit(raw)
    except ValueError:
        return None
    scheme = parts.scheme.lower()
    if scheme not in DEFAULT_PORTS:
        return None
    host = (parts.hostname or "").lower().rstrip(".")
    if not host:
        return None
    try:
        port = parts.port
    except ValueError:
        return None
    netloc = host if port in (None, DEFAULT_PORTS[scheme]) else f"{host}:{port}"

    path = re.sub(r"/{2,}", "/", parts.path or "/")
    if len(path) > 1:
        path = path.rstrip("/")
    if not path:
        path = "/"

    pairs = [
        (key, value)
        for key, value in parse_qsl(parts.query, keep_blank_values=True)
        if key.lower() not in TRACKING_PARAMS
    ]
    pairs.sort()
    query = urlencode(pairs)
    normalized = urlunsplit((scheme, netloc, path, query, ""))
    if len(normalized) > MAX_URL_LENGTH:
        return None
    return normalized


def host_of(url: str) -> str:
    """Lower-case host name of a URL (without port)."""
    try:
        return (urlsplit(url).hostname or "").lower().rstrip(".")
    except ValueError:
        return ""


def site_domain(url_or_host: str) -> str:
    """Domain used for grouping: host without a leading ``www.``."""
    host = host_of(url_or_host) if "://" in url_or_host else url_or_host.lower().rstrip(".")
    return host[4:] if host.startswith("www.") else host


def skippable_reason(url: str) -> str | None:
    """Return an error type when a URL should not be fetched, else ``None``."""
    try:
        parts = urlsplit(url)
    except ValueError:
        return "invalid_url"
    path = parts.path.lower()
    dot = path.rfind(".")
    slash = path.rfind("/")
    if dot > slash:
        extension = path[dot:]
        if extension in SKIP_EXTENSIONS:
            return "unsupported_url"
    if SENSITIVE_PATH_RE.search(path):
        return "sensitive_url"
    for key, _ in parse_qsl(parts.query, keep_blank_values=True):
        if key.lower() in SENSITIVE_QUERY_PARAMS:
            return "sensitive_url"
    return None


def skip_message(reason: str) -> str:
    return _SKIP_MESSAGES.get(reason, "URL skipped.")
