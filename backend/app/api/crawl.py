"""Crawl job endpoints. Creating and stopping jobs requires an administrator."""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.api.deps import get_crawl_service, get_db, require_admin
from app.models import CrawlError, CrawlJob
from app.schemas.crawl import (
    CrawlErrorList,
    CrawlErrorRead,
    CrawlJobCreate,
    CrawlJobList,
    CrawlJobRead,
)
from app.services.crawl_service import CrawlRequestError, CrawlService
from app.utils.security import SessionClaims

router = APIRouter(prefix="/api/crawl", tags=["crawl"])


@router.post(
    "/jobs",
    response_model=CrawlJobRead,
    status_code=201,
    summary="Create a crawl job (admin)",
    responses={422: {"description": "Seed URL or limit violates the crawl policy"}},
)
async def create_job(
    payload: CrawlJobCreate,
    db: Session = Depends(get_db),
    service: CrawlService = Depends(get_crawl_service),
    admin: SessionClaims = Depends(require_admin),
) -> CrawlJobRead:
    try:
        job = service.create_job(db, payload, created_by=admin.username)
    except CrawlRequestError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    if payload.start:
        service.start(job.id)
    return CrawlJobRead.from_job(job)


@router.get("/jobs", response_model=CrawlJobList, summary="List crawl jobs")
def list_jobs(
    limit: int = Query(default=20, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    db: Session = Depends(get_db),
) -> CrawlJobList:
    total = int(db.scalar(select(func.count()).select_from(CrawlJob)) or 0)
    jobs = db.scalars(
        select(CrawlJob)
        .order_by(CrawlJob.created_at.desc(), CrawlJob.id.desc())
        .offset(offset)
        .limit(limit)
    ).all()
    return CrawlJobList(jobs=[CrawlJobRead.from_job(job) for job in jobs], total=total)


@router.get("/jobs/{job_id}", response_model=CrawlJobRead, summary="Inspect one crawl job")
def get_job(job_id: int, db: Session = Depends(get_db)) -> CrawlJobRead:
    job = db.get(CrawlJob, job_id)
    if job is None:
        raise HTTPException(status_code=404, detail="Crawl job not found.")
    return CrawlJobRead.from_job(job)


@router.post(
    "/jobs/{job_id}/stop",
    response_model=CrawlJobRead,
    summary="Stop a running crawl job (admin)",
    responses={409: {"description": "Job is not running"}},
)
async def stop_job(
    job_id: int,
    db: Session = Depends(get_db),
    service: CrawlService = Depends(get_crawl_service),
    _admin: SessionClaims = Depends(require_admin),
) -> CrawlJobRead:
    job = db.get(CrawlJob, job_id)
    if job is None:
        raise HTTPException(status_code=404, detail="Crawl job not found.")
    if job.status not in ("queued", "running") or not service.is_running(job_id):
        raise HTTPException(status_code=409, detail="Crawl job is not running.")
    await service.stop(job_id)
    db.expire_all()
    job = db.get(CrawlJob, job_id)
    if job is None:
        raise HTTPException(status_code=404, detail="Crawl job not found.")
    return CrawlJobRead.from_job(job)


@router.get(
    "/jobs/{job_id}/errors", response_model=CrawlErrorList, summary="Errors for one crawl job"
)
def job_errors(
    job_id: int,
    limit: int = Query(default=100, ge=1, le=500),
    db: Session = Depends(get_db),
) -> CrawlErrorList:
    if db.get(CrawlJob, job_id) is None:
        raise HTTPException(status_code=404, detail="Crawl job not found.")
    total = int(
        db.scalar(select(func.count()).select_from(CrawlError).where(CrawlError.job_id == job_id))
        or 0
    )
    errors = db.scalars(
        select(CrawlError)
        .where(CrawlError.job_id == job_id)
        .order_by(CrawlError.id.desc())
        .limit(limit)
    ).all()
    return CrawlErrorList(
        job_id=job_id,
        errors=[CrawlErrorRead.model_validate(error) for error in errors],
        total=total,
    )
