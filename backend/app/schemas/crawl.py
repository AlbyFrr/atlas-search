"""Crawl job schemas."""

from __future__ import annotations

from typing import Any

from pydantic import BaseModel, Field, field_validator

from app.schemas.common import UtcDatetime


class CrawlJobCreate(BaseModel):
    seed_urls: list[str] = Field(
        min_length=1, max_length=10, description="Public http(s) URLs to start from."
    )
    allowed_domains: list[str] | None = Field(
        default=None,
        max_length=20,
        description="Optional subset of the server's approved domains to use for this job.",
    )
    max_depth: int = Field(default=1, ge=0, le=10, description="Link depth from the seeds.")
    max_pages: int = Field(default=5, ge=1, le=1000, description="Hard cap on pages fetched.")
    start: bool = Field(default=True, description="Start the job immediately after creation.")

    @field_validator("seed_urls")
    @classmethod
    def _clean_seeds(cls, value: list[str]) -> list[str]:
        cleaned = [seed.strip() for seed in value if seed and seed.strip()]
        if not cleaned:
            raise ValueError("At least one non-empty seed URL is required.")
        for seed in cleaned:
            if len(seed) > 2048:
                raise ValueError("Seed URL is too long.")
        return cleaned

    @field_validator("allowed_domains")
    @classmethod
    def _clean_domains(cls, value: list[str] | None) -> list[str] | None:
        if value is None:
            return None
        return list(
            dict.fromkeys(domain.strip().lower().rstrip(".") for domain in value if domain.strip())
        )


class CrawlJobRead(BaseModel):
    id: int
    seed_urls: list[str]
    allowed_domains: list[str]
    max_depth: int
    max_pages: int
    status: str
    pages_fetched: int
    pages_indexed: int
    pages_unchanged: int
    pages_duplicate: int
    pages_skipped: int
    pages_failed: int
    progress_percent: float
    current_url: str | None = None
    message: str | None = None
    created_by: str | None = None
    created_at: UtcDatetime
    started_at: UtcDatetime | None = None
    finished_at: UtcDatetime | None = None

    @classmethod
    def from_job(cls, job: Any) -> CrawlJobRead:
        data = job.as_dict()
        cap = max(job.max_pages, 1)
        data["progress_percent"] = round(min(100.0, 100.0 * job.pages_fetched / cap), 1)
        return cls(**data)


class CrawlJobList(BaseModel):
    jobs: list[CrawlJobRead]
    total: int


class CrawlErrorRead(BaseModel):
    model_config = {"from_attributes": True}

    id: int
    job_id: int
    url: str
    error_type: str
    message: str
    status_code: int | None = None
    created_at: UtcDatetime


class CrawlErrorList(BaseModel):
    job_id: int
    errors: list[CrawlErrorRead]
    total: int
