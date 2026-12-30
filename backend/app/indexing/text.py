"""Text normalization, hashing and snippet extraction."""

from __future__ import annotations

import hashlib
import re
from collections.abc import Iterable

_WHITESPACE_RE = re.compile(r"\s+")
_CONTROL_RE = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")

MAX_STORED_TEXT = 200_000


def normalize_whitespace(text: str) -> str:
    """Collapse all whitespace runs to single spaces and strip the ends."""
    return _WHITESPACE_RE.sub(" ", text).strip()


def normalize_document_text(text: str) -> str:
    """Clean extracted text before it is stored or indexed."""
    cleaned = _CONTROL_RE.sub(" ", text or "")
    cleaned = normalize_whitespace(cleaned)
    return cleaned[:MAX_STORED_TEXT]


def content_hash(text: str) -> str:
    """SHA-256 of the normalized text. Used for change and duplicate detection."""
    normalized = normalize_whitespace(text).casefold()
    return hashlib.sha256(normalized.encode("utf-8")).hexdigest()


def doc_uid(url: str) -> str:
    """Stable short identifier derived from a normalized URL."""
    return hashlib.sha1(url.encode("utf-8")).hexdigest()[:16]


def _trim_window(text: str, start: int, end: int) -> tuple[int, int]:
    """Move window edges outward to word boundaries (within the text)."""
    if start > 0:
        space = text.find(" ", start)
        next_space = text.rfind(" ", 0, start)
        if space != -1 and next_space != -1 and start - next_space < 24:
            start = next_space + 1
    if end < len(text):
        space = text.rfind(" ", start, end)
        if space > start:
            end = space
    return start, end


def best_snippet(text: str, terms: Iterable[str], max_chars: int = 240) -> str:
    """Return a plain-text snippet centered on the densest cluster of query terms.

    The snippet is plain text: callers must highlight it safely on the client.
    """
    clean = normalize_whitespace(text)
    if not clean:
        return ""
    if len(clean) <= max_chars:
        return clean

    query_terms = [t for t in dict.fromkeys(terms) if t]
    if not query_terms:
        return _cut(clean, max_chars)

    # Case-insensitive search that keeps original character offsets.
    pattern = re.compile(
        r"\b(?:" + "|".join(re.escape(t) for t in query_terms) + r")",
        re.IGNORECASE,
    )
    matches = list(pattern.finditer(clean))
    if not matches:
        return _cut(clean, max_chars)

    # Score a window around each match: more query-term occurrences is better,
    # with a small bonus for covering more distinct query terms.
    lead = min(24, max_chars // 3)
    best_start = max(0, min(matches[0].start() - lead, len(clean) - max_chars))
    best_score = -1.0
    for match in matches:
        start = max(0, min(match.start() - lead, len(clean) - max_chars))
        window = clean[start : start + max_chars]
        occurrences = len(pattern.findall(window))
        lowered = window.lower()
        distinct = sum(1 for term in query_terms if term in lowered)
        score = occurrences + 0.05 * distinct
        if score > best_score:
            best_score = score
            best_start = start
    if best_start + max_chars >= len(clean):
        best_start = max(0, len(clean) - max_chars)
    start, end = _trim_window(clean, best_start, min(len(clean), best_start + max_chars))
    snippet = clean[start:end].strip()
    prefix = "… " if start > 0 else ""
    suffix = " …" if end < len(clean) else ""
    return f"{prefix}{snippet}{suffix}"


def _cut(text: str, max_chars: int) -> str:
    if len(text) <= max_chars:
        return text
    end = text.rfind(" ", 0, max_chars)
    if end <= 0:
        end = max_chars
    return text[:end].rstrip() + " …"
