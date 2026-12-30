"""Public statistics/analytics endpoint."""

from __future__ import annotations

from fastapi import APIRouter, Depends, Request
from sqlalchemy.orm import Session

from app.api.deps import get_db
from app.schemas.analytics import StatsResponse

router = APIRouter(prefix="/api", tags=["analytics"])


@router.get("/stats", response_model=StatsResponse, summary="Index, crawl and search statistics")
def stats(request: Request, db: Session = Depends(get_db)) -> StatsResponse:
    return request.app.state.analytics_service.get_stats(db)
