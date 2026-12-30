"""Shared FastAPI dependencies: database session, services and admin auth."""

from __future__ import annotations

import time
from collections.abc import Iterator

from fastapi import Depends, HTTPException, Request, status
from fastapi.security import (
    HTTPAuthorizationCredentials,
    HTTPBasic,
    HTTPBasicCredentials,
    HTTPBearer,
)
from sqlalchemy.orm import Session

from app.config import Settings
from app.services.crawl_service import CrawlService
from app.services.search_service import SearchService
from app.utils.security import (
    SessionClaims,
    hash_client_id,
    verify_admin_credentials,
    verify_session_token,
)

bearer_scheme = HTTPBearer(auto_error=False, description="Admin token from POST /api/admin/login")
basic_scheme = HTTPBasic(auto_error=False, description="Admin username and password")


def get_settings_dep(request: Request) -> Settings:
    return request.app.state.settings


def get_db(request: Request) -> Iterator[Session]:
    session = request.app.state.sessionmaker()
    try:
        yield session
    finally:
        session.close()


def get_search_service(request: Request) -> SearchService:
    return request.app.state.search_service


def get_crawl_service(request: Request) -> CrawlService:
    return request.app.state.crawl_service


def client_hash(request: Request, settings: Settings) -> str:
    host = request.client.host if request.client else "unknown"
    return hash_client_id(settings, host)


async def require_admin(
    request: Request,
    bearer: HTTPAuthorizationCredentials | None = Depends(bearer_scheme),
    basic: HTTPBasicCredentials | None = Depends(basic_scheme),
) -> SessionClaims:
    """Accept a signed admin token (Bearer) or HTTP Basic admin credentials."""
    settings: Settings = request.app.state.settings
    claims: SessionClaims | None = None
    if bearer is not None and bearer.scheme.lower() == "bearer":
        claims = verify_session_token(settings, bearer.credentials)
    elif basic is not None and verify_admin_credentials(settings, basic.username, basic.password):
        claims = SessionClaims(
            username=basic.username,
            expires_at=int(time.time()) + settings.admin_token_ttl_seconds,
        )
    if claims is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Administrator authentication required.",
            headers={"WWW-Authenticate": "Bearer"},
        )
    return claims
