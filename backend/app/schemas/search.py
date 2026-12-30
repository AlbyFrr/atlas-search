"""Search and suggestion response schemas."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field

from app.schemas.common import UtcDatetime


class TermExplanation(BaseModel):
    term: str
    df: int
    idf: float
    tf_title: int
    tf_description: int
    tf_body: int
    weighted_tf: float
    contribution: float


class RankingExplanation(BaseModel):
    algorithm: Literal["bm25", "tfidf", "semantic", "hybrid"]
    k1: float | None = None
    b: float | None = None
    title_boost: float
    description_boost: float
    phrase_bonus: float = 0.0
    matched_phrases: list[str] = Field(default_factory=list)
    semantic_score: float | None = None
    semantic_backend: str | None = None
    terms: list[TermExplanation] = Field(default_factory=list)


class SearchResult(BaseModel):
    id: int
    title: str
    url: str
    domain: str
    description: str
    snippet: str
    score: float
    highlight_terms: list[str]
    explanation: RankingExplanation | None = None
    content_length: int
    indexed_at: UtcDatetime | None = None
    last_crawled_at: UtcDatetime | None = None


class PaginationMeta(BaseModel):
    page: int
    page_size: int
    total_results: int
    total_pages: int
    has_previous: bool
    has_next: bool


class SearchResponse(BaseModel):
    query: str
    mode: Literal["and", "or"]
    ranking: Literal["bm25", "tfidf", "semantic", "hybrid"]
    results: list[SearchResult]
    total_results: int
    page: int
    page_size: int
    total_pages: int
    execution_time_ms: float
    pagination: PaginationMeta
    terms: list[str]
    warning: str | None = None
    semantic_backend: str | None = None
    indexed_documents: int


class SuggestItem(BaseModel):
    term: str
    df: int


class SuggestResponse(BaseModel):
    query: str
    suggestions: list[SuggestItem]
