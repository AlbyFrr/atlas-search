"""Admin authentication schemas."""

from __future__ import annotations

from pydantic import BaseModel, Field

from app.schemas.analytics import SemanticStatus


class LoginRequest(BaseModel):
    username: str = Field(min_length=1, max_length=64)
    password: str = Field(min_length=1, max_length=256)


class LoginResponse(BaseModel):
    token: str
    token_type: str = "bearer"
    expires_at: int
    username: str


class AdminSessionInfo(BaseModel):
    username: str
    expires_at: int


class AllowedDomainsResponse(BaseModel):
    allowed_domains: list[str]
    max_pages_limit: int
    max_depth_limit: int
    crawler_user_agent: str


class RebuildResponse(BaseModel):
    documents: int
    indexed: int
    duplicates: int
    terms: int
    postings: int
    duration_ms: float
    message: str


class SemanticStatusResponse(SemanticStatus):
    pass
