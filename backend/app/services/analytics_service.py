"""Analytics computed from real database rows. No numbers are invented here."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

import numpy as np
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.config import Settings
from app.indexing.indexer import get_index_version
from app.models import CrawlJob, Document, IndexedTerm, Posting, SearchQueryLog
from app.schemas.analytics import (
    CrawlerStats,
    DocumentStats,
    DomainDocumentCount,
    IndexStats,
    LatencyStats,
    RecentDocument,
    RecentJob,
    RecentSearch,
    SearchStats,
    SemanticStatus,
    StatsResponse,
    TopQuery,
)
from app.search.semantic import SemanticRetriever
from app.services.index_manager import IndexManager


def _as_utc(value: datetime | str | None) -> datetime | None:
    if value is None:
        return None
    if isinstance(value, str):
        try:
            value = datetime.fromisoformat(value)
        except ValueError:
            return None
    if value.tzinfo is None:
        return value.replace(tzinfo=UTC)
    return value.astimezone(UTC)


class AnalyticsService:
    def __init__(
        self, settings: Settings, index_manager: IndexManager, retriever: SemanticRetriever
    ) -> None:
        self.settings = settings
        self.index_manager = index_manager
        self.retriever = retriever

    def get_stats(self, session: Session) -> StatsResponse:
        now = datetime.now(UTC)

        # ---- documents
        total_docs = int(session.scalar(select(func.count()).select_from(Document)) or 0)
        indexed_docs = int(
            session.scalar(
                select(func.count()).select_from(Document).where(Document.crawl_status == "indexed")
            )
            or 0
        )
        domain_rows = session.execute(
            select(Document.domain, func.count(Document.id))
            .group_by(Document.domain)
            .order_by(func.count(Document.id).desc(), Document.domain.asc())
        ).all()
        avg_body = float(
            session.scalar(
                select(func.avg(Document.len_body)).where(Document.crawl_status == "indexed")
            )
            or 0.0
        )

        # ---- index
        term_count = int(session.scalar(select(func.count()).select_from(IndexedTerm)) or 0)
        posting_count = int(session.scalar(select(func.count()).select_from(Posting)) or 0)
        index_snapshot = self.index_manager.get(session)

        # ---- crawler
        job_rows = dict(
            session.execute(
                select(CrawlJob.status, func.count(CrawlJob.id)).group_by(CrawlJob.status)
            ).all()
        )
        totals = session.execute(
            select(
                func.coalesce(func.sum(CrawlJob.pages_fetched), 0),
                func.coalesce(func.sum(CrawlJob.pages_indexed), 0),
                func.coalesce(func.sum(CrawlJob.pages_failed), 0),
                func.coalesce(func.sum(CrawlJob.pages_skipped), 0),
                func.max(CrawlJob.finished_at),
            )
        ).one()

        # ---- search analytics
        total_queries = int(session.scalar(select(func.count()).select_from(SearchQueryLog)) or 0)
        day_start = now - timedelta(hours=24)
        queries_today = int(
            session.scalar(
                select(func.count())
                .select_from(SearchQueryLog)
                .where(SearchQueryLog.created_at >= day_start)
            )
            or 0
        )
        zero_result = int(
            session.scalar(
                select(func.count())
                .select_from(SearchQueryLog)
                .where(SearchQueryLog.total_results == 0)
            )
            or 0
        )
        latencies = list(
            session.scalars(
                select(SearchQueryLog.latency_ms).order_by(SearchQueryLog.id.desc()).limit(2000)
            )
        )
        latency_stats = self._latency_stats(latencies)

        top_queries: list[TopQuery] = []
        recent_searches: list[RecentSearch] = []
        if self.settings.analytics_enabled:
            top_rows = session.execute(
                select(
                    SearchQueryLog.query,
                    func.count(SearchQueryLog.id),
                    func.avg(SearchQueryLog.total_results),
                )
                .group_by(SearchQueryLog.query)
                .order_by(func.count(SearchQueryLog.id).desc(), SearchQueryLog.query.asc())
                .limit(10)
            ).all()
            top_queries = [
                TopQuery(query=query, count=int(count), avg_results=round(float(avg or 0.0), 2))
                for query, count, avg in top_rows
            ]
            recent_rows = session.scalars(
                select(SearchQueryLog).order_by(SearchQueryLog.id.desc()).limit(8)
            )
            recent_searches = [
                RecentSearch(
                    query=row.query,
                    result_count=row.result_count,
                    latency_ms=round(row.latency_ms, 3),
                    mode=row.mode,
                    ranking=row.ranking,
                    created_at=row.created_at,
                )
                for row in recent_rows
            ]

        recent_docs = session.scalars(
            select(Document).order_by(Document.updated_at.desc(), Document.id.desc()).limit(8)
        )
        recent_jobs = session.scalars(
            select(CrawlJob).order_by(CrawlJob.created_at.desc(), CrawlJob.id.desc()).limit(8)
        )

        semantic = self.retriever.status()
        return StatsResponse(
            documents=DocumentStats(
                total=total_docs,
                indexed=indexed_docs,
                duplicates=total_docs - indexed_docs,
                domains=len(domain_rows),
                avg_body_tokens=round(avg_body, 1),
            ),
            index=IndexStats(
                terms=term_count,
                postings=posting_count,
                index_version=get_index_version(session),
                avg_weighted_length=round(index_snapshot.avgdl, 2),
                title_boost=self.settings.title_boost,
                description_boost=self.settings.description_boost,
            ),
            crawler=CrawlerStats(
                total_jobs=sum(int(v) for v in job_rows.values()),
                running_jobs=int(job_rows.get("running", 0)) + int(job_rows.get("queued", 0)),
                completed_jobs=int(job_rows.get("completed", 0)),
                stopped_jobs=int(job_rows.get("stopped", 0)),
                failed_jobs=int(job_rows.get("failed", 0)),
                pages_fetched=int(totals[0] or 0),
                pages_indexed=int(totals[1] or 0),
                pages_failed=int(totals[2] or 0),
                pages_skipped=int(totals[3] or 0),
                last_crawl_at=_as_utc(totals[4]),
            ),
            search=SearchStats(
                total_queries=total_queries,
                queries_today=queries_today,
                zero_result_queries=zero_result,
                latency=latency_stats,
                top_queries=top_queries,
                recent_searches=recent_searches,
            ),
            domains=[
                DomainDocumentCount(domain=domain, documents=int(count))
                for domain, count in domain_rows
            ],
            recent_documents=[
                RecentDocument(
                    id=doc.id,
                    title=doc.title or doc.url,
                    url=doc.url,
                    domain=doc.domain,
                    crawl_status=doc.crawl_status,
                    indexed_at=doc.indexed_at,
                    last_crawled_at=doc.last_crawled_at,
                )
                for doc in recent_docs
            ],
            recent_jobs=[
                RecentJob(
                    id=job.id,
                    status=job.status,
                    seed_urls=list(job.seed_urls or []),
                    pages_fetched=job.pages_fetched,
                    pages_indexed=job.pages_indexed,
                    pages_failed=job.pages_failed,
                    created_at=job.created_at,
                    finished_at=job.finished_at,
                )
                for job in recent_jobs
            ],
            semantic=SemanticStatus(**semantic),
            analytics_enabled=self.settings.analytics_enabled,
            generated_at=now,
        )

    @staticmethod
    def _latency_stats(values: list[float]) -> LatencyStats:
        if not values:
            return LatencyStats(avg_ms=0.0, p50_ms=0.0, p95_ms=0.0, max_ms=0.0, samples=0)
        array = np.asarray(values, dtype=np.float64)
        return LatencyStats(
            avg_ms=round(float(array.mean()), 3),
            p50_ms=round(float(np.percentile(array, 50)), 3),
            p95_ms=round(float(np.percentile(array, 95)), 3),
            max_ms=round(float(array.max()), 3),
            samples=len(values),
        )
