"""Health check endpoint."""

from __future__ import annotations

from datetime import UTC, datetime

from fastapi import APIRouter, Depends, Request
from sqlalchemy import func, select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app import __version__
from app.api.deps import get_db
from app.models import Document
from app.schemas.analytics import HealthResponse

router = APIRouter(prefix="/api", tags=["system"])


@router.get("/health", response_model=HealthResponse, summary="Service health")
def health(request: Request, db: Session = Depends(get_db)) -> HealthResponse:
    settings = request.app.state.settings
    database = "ok"
    indexed = 0
    try:
        indexed = int(
            db.scalar(
                select(func.count()).select_from(Document).where(Document.crawl_status == "indexed")
            )
            or 0
        )
    except SQLAlchemyError:
        database = "error"
    semantic = request.app.state.retriever.status()
    return HealthResponse(
        status="ok" if database == "ok" else "degraded",
        version=__version__,
        database=database,
        environment=settings.env,
        time=datetime.now(UTC),
        indexed_documents=indexed,
        semantic_backend=semantic["backend"],
    )
