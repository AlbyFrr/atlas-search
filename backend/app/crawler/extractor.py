"""HTML parsing and content extraction with BeautifulSoup."""

from __future__ import annotations

import logging
from dataclasses import dataclass, field
from datetime import UTC, datetime

from bs4 import BeautifulSoup, Tag

from app.crawler.url_utils import normalize_url
from app.indexing.text import normalize_document_text, normalize_whitespace

logger = logging.getLogger(__name__)

MAX_TEXT_CHARS = 200_000
MAX_LINKS = 500
MAX_HEADINGS = 60
MAX_TITLE = 300
MAX_DESCRIPTION = 600

_BOILERPLATE_TAGS = (
    "script",
    "style",
    "noscript",
    "template",
    "svg",
    "canvas",
    "iframe",
    "form",
    "nav",
    "footer",
    "header",
    "aside",
    "button",
    "dialog",
    "select",
)
_MAIN_SELECTORS = (
    "main",
    "[role=main]",
    "article",
    "#content",
    ".content",
    "#main-content",
    ".markdown-body",
    ".document",
)
_DATE_META: dict[str, tuple[dict[str, str], ...]] = {
    "published_at": (
        {"property": "article:published_time"},
        {"property": "og:article:published_time"},
        {"name": "date"},
        {"itemprop": "datePublished"},
        {"name": "DC.date.issued"},
    ),
    "modified_at": (
        {"property": "article:modified_time"},
        {"property": "og:updated_time"},
        {"itemprop": "dateModified"},
    ),
}


@dataclass
class ExtractedPage:
    url: str
    title: str
    description: str
    canonical_url: str | None
    headings: list[dict] = field(default_factory=list)
    text: str = ""
    links: list[str] = field(default_factory=list)
    language: str | None = None
    published_at: datetime | None = None
    modified_at: datetime | None = None


def _meta_content(soup: BeautifulSoup, attrs: dict) -> str | None:
    tag = soup.find("meta", attrs=attrs)
    if tag is None:
        return None
    content = tag.get("content")
    if isinstance(content, str) and content.strip():
        return content.strip()
    return content if isinstance(content, list) else None


def parse_timestamp(value: str | None) -> datetime | None:
    """Parse an ISO-8601 or common date string into an aware UTC datetime."""
    if not value:
        return None
    text = str(value).strip()
    if not text:
        return None
    candidate = text[:-1] + "+00:00" if text.endswith("Z") else text
    try:
        parsed = datetime.fromisoformat(candidate)
    except ValueError:
        parsed = None
        for fmt in ("%Y-%m-%d", "%Y/%m/%d", "%d %B %Y", "%B %d, %Y", "%d %b %Y", "%b %d, %Y"):
            try:
                parsed = datetime.strptime(text[:32], fmt)
                break
            except ValueError:
                continue
    if parsed is None:
        return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=UTC)
    return parsed.astimezone(UTC)


def _pick_main_content(soup: BeautifulSoup) -> Tag:
    for selector in _MAIN_SELECTORS:
        node = soup.select_one(selector)
        if isinstance(node, Tag) and len(node.get_text(strip=True)) >= 80:
            return node
    body = soup.body or soup
    return body if isinstance(body, Tag) else soup


def extract_page(html: str, url: str) -> ExtractedPage:
    """Extract title, description, headings, main text, links and dates from HTML."""
    soup = BeautifulSoup(html, "html.parser")

    title = ""
    if soup.title and soup.title.string:
        title = normalize_whitespace(soup.title.string)
    if not title:
        first_h1 = soup.find("h1")
        if first_h1 is not None:
            title = normalize_whitespace(first_h1.get_text(" "))
    if not title:
        title = normalize_whitespace(_meta_content(soup, {"property": "og:title"}) or "")
    title = title[:MAX_TITLE]

    description = (
        _meta_content(soup, {"name": "description"})
        or _meta_content(soup, {"property": "og:description"})
        or _meta_content(soup, {"name": "twitter:description"})
        or ""
    )
    description = normalize_document_text(description)[:MAX_DESCRIPTION]

    canonical_url = None
    canonical_tag = soup.find("link", rel=lambda value: value and "canonical" in value)
    if isinstance(canonical_tag, Tag):
        href = canonical_tag.get("href")
        if isinstance(href, str):
            canonical_url = normalize_url(href, base=url)

    html_tag = soup.find("html")
    language = None
    if isinstance(html_tag, Tag):
        lang = html_tag.get("lang")
        if isinstance(lang, str) and lang.strip():
            language = lang.strip()[:16]

    published_at = None
    modified_at = None
    for attrs in _DATE_META["published_at"]:
        published_at = parse_timestamp(_meta_content(soup, attrs))
        if published_at:
            break
    for attrs in _DATE_META["modified_at"]:
        modified_at = parse_timestamp(_meta_content(soup, attrs))
        if modified_at:
            break
    if published_at is None:
        time_tag = soup.find("time")
        if isinstance(time_tag, Tag):
            dt_attr = time_tag.get("datetime")
            if isinstance(dt_attr, str):
                published_at = parse_timestamp(dt_attr)
            elif isinstance(dt_attr, list):
                published_at = parse_timestamp(str(dt_attr[0])) if dt_attr else None
            if published_at is None:
                published_at = parse_timestamp(time_tag.get_text(" "))

    # Links from the whole document, normalized and de-duplicated in order.
    links: list[str] = []
    seen_links: set[str] = set()
    for anchor in soup.find_all("a", href=True):
        href = anchor.get("href")
        if not isinstance(href, str):
            continue
        normalized = normalize_url(href, base=url)
        if normalized and normalized not in seen_links:
            seen_links.add(normalized)
            links.append(normalized)
            if len(links) >= MAX_LINKS:
                break

    # Main content: prefer the primary content container, remove boilerplate.
    main = _pick_main_content(soup)
    headings: list[dict] = []
    for heading in main.find_all(["h1", "h2", "h3", "h4", "h5", "h6"]):
        heading_text = normalize_whitespace(heading.get_text(" "))
        if heading_text:
            headings.append({"level": int(heading.name[1]), "text": heading_text[:200]})
            if len(headings) >= MAX_HEADINGS:
                break

    for tag in main.find_all(_BOILERPLATE_TAGS):
        tag.decompose()
    for hidden in main.find_all(attrs={"aria-hidden": "true"}):
        hidden.decompose()
    text = normalize_document_text(main.get_text(" "))

    return ExtractedPage(
        url=url,
        title=title,
        description=description,
        canonical_url=canonical_url,
        headings=headings,
        text=text,
        links=links,
        language=language,
        published_at=published_at,
        modified_at=modified_at,
    )
