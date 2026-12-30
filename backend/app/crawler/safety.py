"""Crawler safety checks: approved domains, SSRF protection and DNS validation."""

from __future__ import annotations

import asyncio
import ipaddress
import socket
from collections.abc import Awaitable, Callable, Iterable
from urllib.parse import urlsplit

ALLOWED_SCHEMES = frozenset({"http", "https"})
ALLOWED_PORTS = frozenset({80, 443})
BLOCKED_HOST_SUFFIXES = (".local", ".internal", ".localhost", ".home.arpa", ".localdomain")
BLOCKED_HOSTS = frozenset({"localhost", "localhost.localdomain", "ip6-localhost", "ip6-loopback"})


class UnsafeURLError(ValueError):
    """Raised when a URL fails a crawler safety check."""

    def __init__(self, message: str, error_type: str = "blocked_url") -> None:
        super().__init__(message)
        self.error_type = error_type


def host_matches_domain(host: str, domain: str) -> bool:
    """True when ``host`` equals ``domain`` or is one of its subdomains."""
    host = host.lower().rstrip(".")
    domain = domain.lower().rstrip(".")
    if not host or not domain:
        return False
    return host == domain or host.endswith("." + domain)


def is_domain_allowed(host: str, allowed_domains: Iterable[str]) -> bool:
    return any(host_matches_domain(host, domain) for domain in allowed_domains if domain)


def _is_global_ip(ip: ipaddress.IPv4Address | ipaddress.IPv6Address) -> bool:
    return ip.is_global and not (
        ip.is_private
        or ip.is_loopback
        or ip.is_link_local
        or ip.is_multicast
        or ip.is_reserved
        or ip.is_unspecified
    )


def check_url_safety(url: str, *, allow_private: bool = False) -> None:
    """Static SSRF checks that need no network access."""
    try:
        parts = urlsplit(url)
    except ValueError as exc:
        raise UnsafeURLError("URL cannot be parsed.", "invalid_url") from exc
    if parts.scheme not in ALLOWED_SCHEMES:
        raise UnsafeURLError("Only http and https URLs can be crawled.", "unsupported_scheme")
    if parts.username is not None or parts.password is not None:
        raise UnsafeURLError("URLs with embedded credentials are blocked.", "credentials_in_url")
    host = (parts.hostname or "").lower().rstrip(".")
    if not host:
        raise UnsafeURLError("URL has no host.", "invalid_url")
    try:
        port = parts.port
    except ValueError as exc:
        raise UnsafeURLError("URL has an invalid port.", "invalid_url") from exc
    if allow_private:
        return
    if port is not None and port not in ALLOWED_PORTS:
        raise UnsafeURLError(f"Port {port} is not allowed for crawling.", "blocked_port")
    if host in BLOCKED_HOSTS or host.endswith(BLOCKED_HOST_SUFFIXES):
        raise UnsafeURLError("Local host names are blocked.", "private_address")
    try:
        ip = ipaddress.ip_address(host)
    except ValueError:
        ip = None
    if ip is not None and not _is_global_ip(ip):
        raise UnsafeURLError("IP address is not public.", "private_address")


async def resolve_and_check(url: str, *, allow_private: bool = False) -> None:
    """Resolve the host and reject any non-public address (DNS rebinding guard)."""
    parts = urlsplit(url)
    host = (parts.hostname or "").lower().rstrip(".")
    if not host:
        raise UnsafeURLError("URL has no host.", "invalid_url")
    try:
        literal: ipaddress.IPv4Address | ipaddress.IPv6Address | None = ipaddress.ip_address(host)
    except ValueError:
        literal = None
    if literal is not None:
        if not allow_private and not _is_global_ip(literal):
            raise UnsafeURLError("IP address is not public.", "private_address")
        return

    port = parts.port or (443 if parts.scheme == "https" else 80)
    loop = asyncio.get_running_loop()
    try:
        infos = await loop.getaddrinfo(host, port, type=socket.SOCK_STREAM)
    except (socket.gaierror, OSError) as exc:
        raise UnsafeURLError(f"Could not resolve host {host}.", "dns_error") from exc
    addresses = {info[4][0] for info in infos}
    if not addresses:
        raise UnsafeURLError(f"Could not resolve host {host}.", "dns_error")
    if allow_private:
        return
    for address in addresses:
        try:
            ip = ipaddress.ip_address(address.split("%", 1)[0])
        except ValueError as exc:
            raise UnsafeURLError(
                "Host resolved to an unparseable address.", "private_address"
            ) from exc
        if not _is_global_ip(ip):
            raise UnsafeURLError("Host resolves to a non-public address.", "private_address")


DnsChecker = Callable[[str], Awaitable[None]]
