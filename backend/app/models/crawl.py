"""Crawl jobs and crawl errors."""

from __future__ import annotations

from datetime import datetime
from typing import Any

from sqlalchemy import JSON, DateTime, ForeignKey, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database import Base
from app.models.document import utcnow


class CrawlJob(Base):
    """One crawl run over a set of seed URLs on approved domains."""

    __tablename__ = "crawl_jobs"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    seed_urls: Mapped[list[str]] = mapped_column(JSON, nullable=False)
    allowed_domains: Mapped[list[str]] = mapped_column(JSON, nullable=False)
    max_depth: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    max_pages: Mapped[int] = mapped_column(Integer, nullable=False, default=10)

    # queued | running | completed | stopped | failed
    status: Mapped[str] = mapped_column(String(16), nullable=False, default="queued", index=True)
    pages_fetched: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    pages_indexed: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    pages_unchanged: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    pages_duplicate: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    pages_skipped: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    pages_failed: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    current_url: Mapped[str | None] = mapped_column(String(2048), nullable=True)
    message: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_by: Mapped[str | None] = mapped_column(String(64), nullable=True)

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow
    )
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    errors: Mapped[list[CrawlError]] = relationship(
        back_populates="job", cascade="all, delete-orphan", passive_deletes=True
    )

    def as_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "seed_urls": self.seed_urls,
            "allowed_domains": self.allowed_domains,
            "max_depth": self.max_depth,
            "max_pages": self.max_pages,
            "status": self.status,
            "pages_fetched": self.pages_fetched,
            "pages_indexed": self.pages_indexed,
            "pages_unchanged": self.pages_unchanged,
            "pages_duplicate": self.pages_duplicate,
            "pages_skipped": self.pages_skipped,
            "pages_failed": self.pages_failed,
            "current_url": self.current_url,
            "message": self.message,
            "created_by": self.created_by,
            "created_at": self.created_at,
            "started_at": self.started_at,
            "finished_at": self.finished_at,
        }


class CrawlError(Base):
    """A single failed or skipped URL during a crawl job."""

    __tablename__ = "crawl_errors"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    job_id: Mapped[int] = mapped_column(
        ForeignKey("crawl_jobs.id", ondelete="CASCADE"), nullable=False, index=True
    )
    url: Mapped[str] = mapped_column(String(2048), nullable=False)
    error_type: Mapped[str] = mapped_column(String(40), nullable=False)
    message: Mapped[str] = mapped_column(Text, nullable=False, default="")
    status_code: Mapped[int | None] = mapped_column(Integer, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow
    )

    job: Mapped[CrawlJob] = relationship(back_populates="errors")
