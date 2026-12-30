"""Crawl job orchestration: create, run in the background, persist progress, stop."""

from __future__ import annotations

import asyncio
import logging
from datetime import UTC, datetime
from urllib.parse import urlsplit

from sqlalchemy import func, select
from sqlalchemy.orm import Session, sessionmaker

from app.config import Settings
from app.crawler.crawler import AsyncCrawler, CrawlPage, CrawlSummary
from app.crawler.fetcher import Fetcher
from app.crawler.safety import UnsafeURLError, check_url_safety, is_domain_allowed
from app.crawler.url_utils import (
    host_of,
    normalize_url,
    site_domain,
    skip_message,
    skippable_reason,
)
from app.indexing.indexer import DocumentInput, index_document
from app.models import CrawlError, CrawlJob
from app.schemas.crawl import CrawlJobCreate

logger = logging.getLogger(__name__)

MAX_ERRORS_PER_JOB = 200


class CrawlRequestError(ValueError):
    """Raised when a crawl request violates the approved-domain or limit policy."""


class CrawlService:
    def __init__(self, settings: Settings, session_factory: sessionmaker[Session]) -> None:
        self.settings = settings
        self.session_factory = session_factory
        self._tasks: dict[int, asyncio.Task] = {}
        self._stop_events: dict[int, asyncio.Event] = {}
        # Replaceable for tests (mocked HTTP transport, fake DNS checker).
        self.fetcher_factory = lambda: Fetcher(self.settings)

    # -------------------------------------------------------------- job policy
    def validate_request(self, payload: CrawlJobCreate) -> tuple[list[str], list[str]]:
        """Validate limits and domains. Returns (normalized seeds, job domains)."""
        if payload.max_pages > self.settings.crawler_max_pages_limit:
            raise CrawlRequestError(
                f"max_pages exceeds the server limit of {self.settings.crawler_max_pages_limit}."
            )
        if payload.max_depth > self.settings.crawler_max_depth_limit:
            raise CrawlRequestError(
                f"max_depth exceeds the server limit of {self.settings.crawler_max_depth_limit}."
            )
        configured = self.settings.allowed_domain_list
        if not configured:
            raise CrawlRequestError("No approved domains are configured on the server.")
        if payload.allowed_domains is None:
            job_domains = list(configured)
        else:
            if not payload.allowed_domains:
                raise CrawlRequestError(
                    "allowed_domains must contain at least one approved domain."
                )
            unapproved = [d for d in payload.allowed_domains if d not in configured]
            if unapproved:
                raise CrawlRequestError(
                    "These domains are not approved on the server: " + ", ".join(unapproved)
                )
            job_domains = list(payload.allowed_domains)

        seeds: list[str] = []
        for raw in payload.seed_urls:
            try:
                raw_parts = urlsplit(raw.strip())
            except ValueError as exc:
                raise CrawlRequestError("Seed URL is not a valid http(s) URL.") from exc
            if raw_parts.username is not None or raw_parts.password is not None:
                raise CrawlRequestError(
                    "Seed URL refused: URLs with embedded credentials are blocked."
                )
            normalized = normalize_url(raw)
            if normalized is None:
                raise CrawlRequestError(f"Seed URL is not a valid http(s) URL: {raw[:100]}")
            host = host_of(normalized)
            if not is_domain_allowed(host, job_domains):
                raise CrawlRequestError(
                    f"Seed URL host '{host}' is not in the approved domains for this job."
                )
            try:
                check_url_safety(
                    normalized, allow_private=self.settings.crawler_allow_private_addresses
                )
            except UnsafeURLError as exc:
                raise CrawlRequestError(f"Seed URL refused: {exc}") from exc
            reason = skippable_reason(normalized)
            if reason is not None:
                raise CrawlRequestError(f"Seed URL refused: {skip_message(reason)}")
            if normalized not in seeds:
                seeds.append(normalized)
        if not seeds:
            raise CrawlRequestError("At least one seed URL is required.")
        return seeds, job_domains

    def create_job(self, session: Session, payload: CrawlJobCreate, created_by: str) -> CrawlJob:
        seeds, job_domains = self.validate_request(payload)
        job = CrawlJob(
            seed_urls=seeds,
            allowed_domains=job_domains,
            max_depth=payload.max_depth,
            max_pages=payload.max_pages,
            status="queued",
            created_by=created_by,
            created_at=datetime.now(UTC),
        )
        session.add(job)
        session.commit()
        session.refresh(job)
        return job

    # ------------------------------------------------------------- job control
    def is_running(self, job_id: int) -> bool:
        task = self._tasks.get(job_id)
        return task is not None and not task.done()

    def start(self, job_id: int) -> None:
        """Schedule the job on the current event loop."""
        if self.is_running(job_id):
            return
        stop_event = asyncio.Event()
        self._stop_events[job_id] = stop_event
        task = asyncio.create_task(self._run_job(job_id, stop_event), name=f"atlas-crawl-{job_id}")
        self._tasks[job_id] = task
        task.add_done_callback(lambda finished: self._cleanup(job_id, finished))

    def _cleanup(self, job_id: int, task: asyncio.Task) -> None:
        self._tasks.pop(job_id, None)
        self._stop_events.pop(job_id, None)
        if not task.cancelled():
            exc = task.exception()
            if exc is not None:
                logger.error("crawl task crashed", extra={"job_id": job_id, "error": repr(exc)})

    def request_stop(self, job_id: int) -> bool:
        event = self._stop_events.get(job_id)
        if event is None:
            return False
        event.set()
        return True

    async def stop(self, job_id: int, timeout: float = 10.0) -> bool:
        """Ask a running job to stop and wait briefly for it to finish."""
        if not self.request_stop(job_id):
            return False
        task = self._tasks.get(job_id)
        if task is not None:
            try:
                await asyncio.wait_for(asyncio.shield(task), timeout=timeout)
            except (TimeoutError, asyncio.CancelledError):
                logger.warning("crawl job did not stop within timeout", extra={"job_id": job_id})
        return True

    async def shutdown(self) -> None:
        """Cancel all running crawl tasks (called when the app stops)."""
        tasks = [task for task in self._tasks.values() if not task.done()]
        for task in tasks:
            task.cancel()
        if tasks:
            await asyncio.gather(*tasks, return_exceptions=True)

    def recover_interrupted_jobs(self) -> int:
        """Mark jobs left in queued/running state by a previous process as failed."""
        with self.session_factory() as session:
            jobs = list(
                session.scalars(select(CrawlJob).where(CrawlJob.status.in_(("queued", "running"))))
            )
            now = datetime.now(UTC)
            for job in jobs:
                job.status = "failed"
                job.finished_at = now
                job.message = "Interrupted by a server restart."
                job.current_url = None
            session.commit()
            return len(jobs)

    # ------------------------------------------------------------- job running
    async def _run_job(self, job_id: int, stop_event: asyncio.Event) -> None:
        with self.session_factory() as session:
            job = session.get(CrawlJob, job_id)
            if job is None:
                return
            job.status = "running"
            job.started_at = datetime.now(UTC)
            job.finished_at = None
            job.message = None
            job.current_url = None
            seeds = list(job.seed_urls)
            allowed_domains = list(job.allowed_domains)
            max_depth = job.max_depth
            max_pages = job.max_pages
            session.commit()

        fetcher = self.fetcher_factory()

        async def on_page(page_result: CrawlPage) -> None:
            await asyncio.to_thread(self._persist_page, job_id, page_result)

        crawler = AsyncCrawler(
            fetcher,
            allowed_domains=allowed_domains,
            max_depth=max_depth,
            max_pages=max_pages,
            requests_per_second=self.settings.crawler_requests_per_second,
            max_concurrency=self.settings.crawler_max_concurrency,
            stop_event=stop_event,
            on_page=on_page,
        )
        summary: CrawlSummary | None = None
        try:
            summary = await crawler.run(seeds)
        except asyncio.CancelledError:
            await asyncio.to_thread(
                self._finalize, job_id, "stopped", "Crawl was cancelled at shutdown."
            )
            raise
        except Exception as exc:
            logger.exception("crawl job failed", extra={"job_id": job_id})
            await asyncio.to_thread(
                self._finalize, job_id, "failed", f"Crawl failed: {type(exc).__name__}: {exc}"
            )
        else:
            if summary.stopped or stop_event.is_set():
                await asyncio.to_thread(
                    self._finalize, job_id, "stopped", "Stopped by an administrator."
                )
            else:
                message = (
                    f"Fetched {summary.fetched} page(s): {summary.ok} ok, "
                    f"{summary.failed} failed, {summary.skipped} skipped."
                )
                await asyncio.to_thread(self._finalize, job_id, "completed", message)
        finally:
            await fetcher.aclose()

    def _persist_page(self, job_id: int, page: CrawlPage) -> None:
        """Store one crawl result and update the job counters (runs in a worker thread)."""
        with self.session_factory() as session:
            job = session.get(CrawlJob, job_id)
            if job is None:
                return
            job.pages_fetched += 1
            job.current_url = page.url

            if page.status == "ok" and page.page is not None:
                extracted = page.page
                doc_input = DocumentInput(
                    url=page.url,
                    domain=site_domain(page.url),
                    title=extracted.title,
                    description=extracted.description,
                    content_text=extracted.text,
                    canonical_url=extracted.canonical_url,
                    http_status=page.http_status,
                    language=extracted.language,
                    published_at=extracted.published_at,
                    modified_at=extracted.modified_at,
                    crawl_job_id=job_id,
                )
                try:
                    outcome = index_document(session, doc_input)
                except Exception as exc:
                    logger.exception("indexing failed", extra={"job_id": job_id, "url": page.url})
                    session.rollback()
                    self._record_index_failure(job_id, page, f"{type(exc).__name__}: {exc}")
                    return
                if outcome.status in ("indexed", "updated"):
                    job.pages_indexed += 1
                elif outcome.status == "unchanged":
                    job.pages_unchanged += 1
                elif outcome.status == "duplicate":
                    job.pages_duplicate += 1
                session.commit()
                logger.info(
                    "crawled page indexed",
                    extra={
                        "job_id": job_id,
                        "url": page.url,
                        "status": outcome.status,
                        "document_id": outcome.document_id,
                    },
                )
                return

            if page.status == "skipped":
                job.pages_skipped += 1
            else:
                job.pages_failed += 1
            self._add_error(session, job, page)
            session.commit()

    def _record_index_failure(self, job_id: int, page: CrawlPage, message: str) -> None:
        with self.session_factory() as session:
            job = session.get(CrawlJob, job_id)
            if job is None:
                return
            job.pages_fetched += 1
            job.pages_failed += 1
            job.current_url = page.url
            self._add_error(
                session,
                job,
                CrawlPage(
                    url=page.url,
                    depth=page.depth,
                    status="failed",
                    error_type="index_error",
                    message=message,
                    http_status=page.http_status,
                ),
            )
            session.commit()

    @staticmethod
    def _add_error(session: Session, job: CrawlJob, page: CrawlPage) -> None:
        existing = int(
            session.scalar(
                select(func.count()).select_from(CrawlError).where(CrawlError.job_id == job.id)
            )
            or 0
        )
        if existing >= MAX_ERRORS_PER_JOB:
            return
        session.add(
            CrawlError(
                job_id=job.id,
                url=page.url[:2048],
                error_type=(page.error_type or "error")[:40],
                message=(page.message or "")[:1000],
                status_code=page.http_status,
                created_at=datetime.now(UTC),
            )
        )

    def _finalize(self, job_id: int, status: str, message: str) -> None:
        with self.session_factory() as session:
            job = session.get(CrawlJob, job_id)
            if job is None:
                return
            job.status = status
            job.message = message[:1000]
            job.finished_at = datetime.now(UTC)
            job.current_url = None
            session.commit()
            logger.info(
                "crawl job finished",
                extra={
                    "job_id": job_id,
                    "status": status,
                    "fetched": job.pages_fetched,
                    "indexed": job.pages_indexed,
                    "failed": job.pages_failed,
                },
            )
