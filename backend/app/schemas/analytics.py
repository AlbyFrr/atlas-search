"""Analytics and health schemas."""

from __future__ import annotations

from pydantic import BaseModel, Field

from app.schemas.common import UtcDatetime


class DocumentStats(BaseModel):
    total: int
    indexed: int
    duplicates: int
    domains: int
    avg_body_tokens: float


class IndexStats(BaseModel):
    terms: int
    postings: int
    index_version: int
    avg_weighted_length: float
    title_boost: float
    description_boost: float


class CrawlerStats(BaseModel):
    total_jobs: int
    running_jobs: int
    completed_jobs: int
    stopped_jobs: int
    failed_jobs: int
    pages_fetched: int
    pages_indexed: int
    pages_failed: int
    pages_skipped: int
    last_crawl_at: UtcDatetime | None = None


class LatencyStats(BaseModel):
    avg_ms: float
    p50_ms: float
    p95_ms: float
    max_ms: float
    samples: int


class TopQuery(BaseModel):
    query: str
    count: int
    avg_results: float


class RecentSearch(BaseModel):
    query: str
    result_count: int
    latency_ms: float
    mode: str
    ranking: str
    created_at: UtcDatetime


class SearchStats(BaseModel):
    total_queries: int
    queries_today: int
    zero_result_queries: int
    latency: LatencyStats
    top_queries: list[TopQuery] = Field(default_factory=list)
    recent_searches: list[RecentSearch] = Field(default_factory=list)


class DomainDocumentCount(BaseModel):
    domain: str
    documents: int


class RecentDocument(BaseModel):
    id: int
    title: str
    url: str
    domain: str
    crawl_status: str
    indexed_at: UtcDatetime | None = None
    last_crawled_at: UtcDatetime


class RecentJob(BaseModel):
    id: int
    status: str
    seed_urls: list[str]
    pages_fetched: int
    pages_indexed: int
    pages_failed: int
    created_at: UtcDatetime
    finished_at: UtcDatetime | None = None


class SemanticStatus(BaseModel):
    enabled: bool
    requested_model: str | None
    backend: str
    neural: bool


class StatsResponse(BaseModel):
    documents: DocumentStats
    index: IndexStats
    crawler: CrawlerStats
    search: SearchStats
    domains: list[DomainDocumentCount]
    recent_documents: list[RecentDocument]
    recent_jobs: list[RecentJob]
    semantic: SemanticStatus
    analytics_enabled: bool
    generated_at: UtcDatetime


class HealthResponse(BaseModel):
    status: str
    version: str
    database: str
    environment: str
    time: UtcDatetime
    indexed_documents: int
    semantic_backend: str
