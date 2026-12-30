"""Administrator endpoints: login, approved domains, index rebuild."""

from __future__ import annotations

import asyncio
import logging

from fastapi import APIRouter, Depends, HTTPException, Request
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.api.deps import (
    get_db,
    get_settings_dep,
    require_admin,
)
from app.config import Settings
from app.indexing.indexer import rebuild_index
from app.schemas.admin import (
    AdminSessionInfo,
    AllowedDomainsResponse,
    LoginRequest,
    LoginResponse,
    RebuildResponse,
)
from app.utils.security import (
    SessionClaims,
    create_session_token,
    hash_client_id,
    verify_admin_credentials,
)

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/api/admin", tags=["admin"])


@router.post(
    "/login",
    response_model=LoginResponse,
    summary="Exchange admin credentials for a signed token",
    responses={401: {"description": "Invalid username or password"}},
)
async def login(
    payload: LoginRequest,
    request: Request,
    settings: Settings = Depends(get_settings_dep),
) -> LoginResponse:
    if not verify_admin_credentials(settings, payload.username, payload.password):
        await asyncio.sleep(0.3)  # slow down guessing
        ip = request.client.host if request.client else "unknown"
        logger.warning("failed admin login", extra={"client": hash_client_id(settings, ip)})
        raise HTTPException(status_code=401, detail="Invalid username or password.")
    token, expires_at = create_session_token(settings, payload.username)
    return LoginResponse(token=token, expires_at=expires_at, username=payload.username)


@router.get("/session", response_model=AdminSessionInfo, summary="Check the current admin session")
def session_info(admin: SessionClaims = Depends(require_admin)) -> AdminSessionInfo:
    return AdminSessionInfo(username=admin.username, expires_at=admin.expires_at)


@router.get(
    "/domains",
    response_model=AllowedDomainsResponse,
    summary="List the domains the crawler may visit (admin)",
)
def allowed_domains(
    settings: Settings = Depends(get_settings_dep),
    _admin: SessionClaims = Depends(require_admin),
) -> AllowedDomainsResponse:
    return AllowedDomainsResponse(
        allowed_domains=settings.allowed_domain_list,
        max_pages_limit=settings.crawler_max_pages_limit,
        max_depth_limit=settings.crawler_max_depth_limit,
        crawler_user_agent=settings.crawler_user_agent,
    )


@router.post(
    "/index/rebuild",
    response_model=RebuildResponse,
    summary="Rebuild the inverted index from stored documents (admin)",
    responses={500: {"description": "Rebuild failed"}},
)
def rebuild(
    request: Request,
    db: Session = Depends(get_db),
    _admin: SessionClaims = Depends(require_admin),
) -> RebuildResponse:
    try:
        report = rebuild_index(db)
        db.commit()
    except SQLAlchemyError as exc:
        db.rollback()
        logger.exception("index rebuild failed")
        raise HTTPException(status_code=500, detail="Index rebuild failed.") from exc
    request.app.state.index_manager.invalidate()
    return RebuildResponse(
        documents=report.documents,
        indexed=report.indexed,
        duplicates=report.duplicates,
        terms=report.terms,
        postings=report.postings,
        duration_ms=report.duration_ms,
        message=f"Rebuilt the index from {report.documents} stored document(s).",
    )
