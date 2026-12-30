"""HTML extraction tests."""

from __future__ import annotations

from datetime import UTC, datetime

from app.crawler.extractor import extract_page, parse_timestamp

SAMPLE_HTML = """<!doctype html>
<html lang="en">
<head>
  <title>  Atlas   Search Guide </title>
  <meta name="description" content="A guide to building an inverted index.">
  <link rel="canonical" href="/guide/atlas?utm_source=feed">
  <meta property="article:published_time" content="2024-05-01T10:00:00Z">
  <meta property="article:modified_time" content="2024-06-02T12:30:00+02:00">
</head>
<body>
  <nav><a href="/nav">Navigation only</a> navtext</nav>
  <main>
    <h1>Atlas Search Guide</h1>
    <h2>Indexing</h2>
    <p>An inverted index maps terms to documents.</p>
    <script>alert('x')</script>
    <style>.x { color: red; }</style>
    <a href="/docs/page.html#frag">Docs</a>
    <a href="mailto:team@example.com">Mail us</a>
    <a href="/docs/page.html">Duplicate link</a>
  </main>
  <footer>Footer text that should not be indexed</footer>
</body>
</html>"""


def test_extract_page_reads_core_metadata():
    page = extract_page(SAMPLE_HTML, "https://example.com/guide/index.html")
    assert page.title == "Atlas Search Guide"
    assert page.description == "A guide to building an inverted index."
    assert page.canonical_url == "https://example.com/guide/atlas"
    assert page.language == "en"
    assert page.published_at == datetime(2024, 5, 1, 10, 0, tzinfo=UTC)
    assert page.modified_at == datetime(2024, 6, 2, 10, 30, tzinfo=UTC)


def test_extract_page_collects_headings():
    page = extract_page(SAMPLE_HTML, "https://example.com/guide/index.html")
    assert page.headings == [
        {"level": 1, "text": "Atlas Search Guide"},
        {"level": 2, "text": "Indexing"},
    ]


def test_extract_page_removes_boilerplate_and_scripts():
    page = extract_page(SAMPLE_HTML, "https://example.com/guide/index.html")
    assert "An inverted index maps terms to documents." in page.text
    assert "Navigation only" not in page.text
    assert "navtext" not in page.text
    assert "Footer text" not in page.text
    assert "alert" not in page.text
    assert "color: red" not in page.text


def test_extract_page_normalizes_and_deduplicates_links():
    page = extract_page(SAMPLE_HTML, "https://example.com/guide/index.html")
    assert page.links == [
        "https://example.com/nav",
        "https://example.com/docs/page.html",
    ]


def test_extract_page_falls_back_to_h1_and_body():
    html = "<html><body><h1>Fallback Title</h1><p>Body text only here.</p></body></html>"
    page = extract_page(html, "https://example.com/")
    assert page.title == "Fallback Title"
    assert page.description == ""
    assert page.canonical_url is None
    assert "Body text only here." in page.text


def test_extract_page_uses_og_description_when_meta_missing():
    html = (
        '<html><head><meta property="og:title" content="OG Title">'
        '<meta property="og:description" content="OG description text"></head>'
        "<body><p>hello</p></body></html>"
    )
    page = extract_page(html, "https://example.com/")
    assert page.title == "OG Title"
    assert page.description == "OG description text"


def test_parse_timestamp_formats():
    assert parse_timestamp("2024-05-01") == datetime(2024, 5, 1, tzinfo=UTC)
    assert parse_timestamp("2024-05-01T10:00:00Z") == datetime(2024, 5, 1, 10, 0, tzinfo=UTC)
    assert parse_timestamp("not a date") is None
    assert parse_timestamp(None) is None
