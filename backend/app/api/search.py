"""Search and suggestion endpoints."""

from __future__ import annotations

from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from sqlalchemy.orm import Session

from app.api.deps import client_hash, get_db, get_search_service, get_settings_dep
from app.config import Settings
from app.schemas.search import SearchResponse, SuggestResponse
from app.search.query import QueryError
from app.services.search_service import SearchService

router = APIRouter(prefix="/api", tags=["search"])


@router.get(
    "/search",
    response_model=SearchResponse,
    summary="Search indexed documents",
    responses={
        400: {"description": "Malformed query (unbalanced quotes, too long, too many terms)"}
    },
)
def search(
    request: Request,
    q: str = Query(
        default="",
        max_length=512,
        description='Query text. Supports "phrases", -exclusions and OR.',
    ),
    mode: Literal["and", "or"] = Query(
        default="and", description="and = all terms required, or = any term"
    ),
    ranking: Literal["bm25", "tfidf", "semantic", "hybrid"] = Query(
        default="bm25", description="Ranking algorithm"
    ),
    page: int = Query(default=1, ge=1, le=1000, description="1-based page number"),
    page_size: int | None = Query(
        default=None, ge=1, le=50, description="Results per page (max 50)"
    ),
    db: Session = Depends(get_db),
    service: SearchService = Depends(get_search_service),
    settings: Settings = Depends(get_settings_dep),
) -> SearchResponse:
    try:
        return service.search(
            db,
            query=q,
            mode=mode,
            ranking=ranking,
            page=page,
            page_size=page_size,
            client_hash=client_hash(request, settings),
        )
    except QueryError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.get("/suggest", response_model=SuggestResponse, summary="Query suggestions from the index")
def suggest(
    q: str = Query(default="", max_length=64, description="Partial query prefix"),
    limit: int = Query(default=8, ge=1, le=20),
    db: Session = Depends(get_db),
    service: SearchService = Depends(get_search_service),
) -> SuggestResponse:
    return service.suggest(db, q, limit)
