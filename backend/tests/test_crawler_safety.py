"""Crawler safety tests: domain allowlist and SSRF protections."""

from __future__ import annotations

import pytest

from app.crawler.safety import (
    UnsafeURLError,
    check_url_safety,
    host_matches_domain,
    is_domain_allowed,
    resolve_and_check,
)


def test_host_matches_domain_allows_exact_and_subdomains_only():
    assert host_matches_domain("example.com", "example.com")
    assert host_matches_domain("docs.example.com", "example.com")
    assert not host_matches_domain("notexample.com", "example.com")
    assert not host_matches_domain("example.com.evil.net", "example.com")


def test_is_domain_allowed():
    allowed = ["example.com", "docs.python.org"]
    assert is_domain_allowed("example.com", allowed)
    assert is_domain_allowed("www.example.com", allowed)
    assert is_domain_allowed("docs.python.org", allowed)
    assert not is_domain_allowed("evil.com", allowed)
    assert not is_domain_allowed("", allowed)


def test_check_url_safety_accepts_normal_https():
    check_url_safety("https://example.com/docs/page")
    check_url_safety("https://93.184.216.34/docs")


@pytest.mark.parametrize(
    ("url", "error_type"),
    [
        ("ftp://example.com/file", "unsupported_scheme"),
        ("https://user:pass@example.com/", "credentials_in_url"),
        ("http://127.0.0.1/", "private_address"),
        ("http://localhost/", "private_address"),
        ("http://[::1]/", "private_address"),
        ("http://169.254.169.254/latest/meta-data/", "private_address"),
        ("http://10.0.0.5/", "private_address"),
        ("http://192.168.1.1/", "private_address"),
        ("http://printer.local/", "private_address"),
        ("http://example.com:8080/", "blocked_port"),
    ],
)
def test_check_url_safety_blocks_dangerous_urls(url, error_type):
    with pytest.raises(UnsafeURLError) as excinfo:
        check_url_safety(url)
    assert excinfo.value.error_type == error_type


def test_check_url_safety_can_allow_private_for_local_tests():
    check_url_safety("http://127.0.0.1:8080/", allow_private=True)
    check_url_safety("http://localhost/", allow_private=True)


async def test_resolve_and_check_rejects_private_literals():
    with pytest.raises(UnsafeURLError) as excinfo:
        await resolve_and_check("http://127.0.0.1/")
    assert excinfo.value.error_type == "private_address"


async def test_resolve_and_check_accepts_public_literal():
    await resolve_and_check("http://93.184.216.34/")


async def test_resolve_and_check_reports_dns_failures():
    with pytest.raises(UnsafeURLError) as excinfo:
        await resolve_and_check("http://atlas-no-such-host.invalid/")
    assert excinfo.value.error_type == "dns_error"
