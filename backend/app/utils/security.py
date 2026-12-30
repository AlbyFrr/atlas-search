"""Credential checks, admin session tokens and small crypto helpers (stdlib only)."""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import secrets
import time
from dataclasses import dataclass

from app.config import Settings


@dataclass(frozen=True)
class SessionClaims:
    username: str
    expires_at: int


def _b64encode(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode("ascii")


def _b64decode(text_value: str) -> bytes:
    padding = "=" * (-len(text_value) % 4)
    return base64.urlsafe_b64decode(text_value + padding)


def verify_admin_credentials(settings: Settings, username: str, password: str) -> bool:
    """Constant-time comparison of submitted admin credentials."""
    user_ok = hmac.compare_digest(username.encode("utf-8"), settings.admin_username.encode("utf-8"))
    password_ok = hmac.compare_digest(
        password.encode("utf-8"), settings.admin_password.encode("utf-8")
    )
    return user_ok and password_ok


def create_session_token(
    settings: Settings, username: str, ttl_seconds: int | None = None
) -> tuple[str, int]:
    """Create an HMAC-signed token. Format: ``v1.<payload>.<signature>``."""
    ttl = settings.admin_token_ttl_seconds if ttl_seconds is None else ttl_seconds
    expires_at = int(time.time()) + ttl
    payload = {"sub": username, "exp": expires_at, "jti": secrets.token_hex(8)}
    body = _b64encode(json.dumps(payload, separators=(",", ":")).encode("utf-8"))
    signature = _b64encode(
        hmac.new(settings.secret_key.encode("utf-8"), body.encode("ascii"), hashlib.sha256).digest()
    )
    return f"v1.{body}.{signature}", expires_at


def verify_session_token(settings: Settings, token: str) -> SessionClaims | None:
    """Return the token claims when the signature and expiry are valid."""
    parts = token.split(".")
    if len(parts) != 3 or parts[0] != "v1":
        return None
    body, signature = parts[1], parts[2]
    expected = _b64encode(
        hmac.new(settings.secret_key.encode("utf-8"), body.encode("ascii"), hashlib.sha256).digest()
    )
    if not hmac.compare_digest(signature, expected):
        return None
    try:
        payload = json.loads(_b64decode(body))
    except (ValueError, json.JSONDecodeError):
        return None
    exp = int(payload.get("exp", 0))
    if exp < int(time.time()):
        return None
    username = payload.get("sub")
    if not isinstance(username, str) or not hmac.compare_digest(
        username.encode("utf-8"), settings.admin_username.encode("utf-8")
    ):
        return None
    return SessionClaims(username=username, expires_at=exp)


def hash_client_id(settings: Settings, client_ip: str) -> str:
    """Pseudonymous client identifier for analytics. The raw IP is never stored."""
    digest = hmac.new(
        settings.secret_key.encode("utf-8"),
        f"client:{client_ip}".encode(),
        hashlib.sha256,
    ).hexdigest()
    return digest[:16]
