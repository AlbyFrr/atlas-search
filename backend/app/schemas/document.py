"""Document schemas."""

from __future__ import annotations

from pydantic import BaseModel, ConfigDict

from app.schemas.common import UtcDatetime


class DocumentSummary(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    url: str
    canonical_url: str | None = None
    domain: str
    title: str
    description: str
    http_status: int | None = None
    crawl_status: str
    duplicate_of_id: int | None = None
    crawl_job_id: int | None = None
    content_hash: str
    len_title: int
    len_description: int
    len_body: int
    indexed_at: UtcDatetime | None = None
    last_crawled_at: UtcDatetime
    created_at: UtcDatetime
    updated_at: UtcDatetime


class DocumentDetail(DocumentSummary):
    language: str | None = None
    published_at: UtcDatetime | None = None
    modified_at: UtcDatetime | None = None
    content_text: str
