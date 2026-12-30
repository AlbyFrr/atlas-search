"""URL normalization and skip-rule tests."""

from __future__ import annotations

from app.crawler.url_utils import host_of, normalize_url, site_domain, skippable_reason


def test_normalize_url_lowercases_host_and_drops_tracking_and_fragment():
    url = "HTTPS://Example.COM:443/Path/?b=2&utm_source=news&a=1#section"
    assert normalize_url(url) == "https://example.com/Path?a=1&b=2"


def test_normalize_url_drops_default_port_and_trailing_slash():
    assert normalize_url("http://example.com:80") == "http://example.com/"
    assert normalize_url("http://example.com/docs/") == "http://example.com/docs"
    assert normalize_url("http://example.com:8080/a/") == "http://example.com:8080/a"


def test_normalize_url_collapses_duplicate_slashes():
    assert normalize_url("https://example.com/a//b///c") == "https://example.com/a/b/c"


def test_normalize_url_resolves_relative_links():
    base = "https://example.com/guide/index.html"
    assert normalize_url("../docs/page.html", base=base) == "https://example.com/docs/page.html"
    assert normalize_url("/top", base=base) == "https://example.com/top"


def test_normalize_url_rejects_unusable_urls():
    assert normalize_url(None) is None
    assert normalize_url("") is None
    assert normalize_url("mailto:someone@example.com") is None
    assert normalize_url("javascript:alert(1)") is None
    assert normalize_url("ftp://example.com/file") is None
    assert normalize_url("#only-a-fragment") is None
    assert normalize_url("http://example.com:notaport/") is None


def test_equivalent_urls_normalize_to_the_same_value():
    variants = [
        "https://example.com/docs/page",
        "https://example.com/docs/page/",
        "https://EXAMPLE.com/docs/page#top",
        "https://example.com/docs/page?utm_medium=email",
        "https://example.com:443/docs/page",
    ]
    assert len({normalize_url(v) for v in variants}) == 1


def test_skippable_reason_for_file_types():
    assert skippable_reason("https://example.com/image.PNG") == "unsupported_url"
    assert skippable_reason("https://example.com/static/app.js") == "unsupported_url"
    assert skippable_reason("https://example.com/manual.pdf") == "unsupported_url"
    assert skippable_reason("https://example.com/downloads") is None


def test_skippable_reason_for_login_and_session_urls():
    assert skippable_reason("https://example.com/login") == "sensitive_url"
    assert skippable_reason("https://example.com/user/account/settings") == "sensitive_url"
    assert skippable_reason("https://example.com/page?sessionid=abc") == "sensitive_url"
    assert skippable_reason("https://example.com/docs/intro") is None


def test_host_and_site_domain():
    assert host_of("https://Example.com:8443/x") == "example.com"
    assert site_domain("https://www.example.com/a") == "example.com"
    assert site_domain("https://docs.python.org/3/") == "docs.python.org"
