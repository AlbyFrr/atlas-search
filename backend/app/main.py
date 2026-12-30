"""Atlas Search API application factory and ASGI entry point."""

from __future__ import annotations

import logging
import uuid
from contextlib import asynccontextmanager

from fastapi import FastAPI, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from starlette.exceptions import HTTPException as StarletteHTTPException

from app import __version__
from app.api import admin, crawl, documents, health, search, stats
from app.config import Settings, get_settings
from app.database import create_db_engine, create_session_factory, init_db
from app.middleware.core import (
    REQUEST_ID_HEADER,
    RateLimitMiddleware,
    RequestLogMiddleware,
    RequestSizeLimitMiddleware,
    SecurityHeadersMiddleware,
)
from app.search.semantic import SemanticRetriever
from app.services.analytics_service import AnalyticsService
from app.services.crawl_service import CrawlService
from app.services.index_manager import IndexManager
from app.services.search_service import SearchService
from app.utils.logging import configure_logging

logger = logging.getLogger(__name__)

API_DESCRIPTION = """
Atlas Search is a small, independent web search engine: an allowlist-restricted
crawler, an inverted index with BM25 ranking (plus a TF-IDF baseline and optional
semantic retrieval), and search analytics.

* **Public endpoints** - `/api/health`, `/api/search`, `/api/suggest`, `/api/documents/{id}`,
  `/api/stats`, and read-only crawl job status.
* **Admin endpoints** - send `Authorization: Bearer <token>` from `POST /api/admin/login`
  (or HTTP Basic credentials) to create/stop crawl jobs, rebuild the index and delete documents.
"""


def _register_exception_handlers(app: FastAPI) -> None:
    @app.exception_handler(RequestValidationError)
    async def validation_handler(_request: Request, exc: RequestValidationError) -> JSONResponse:
        errors = [
            {
                "loc": [str(part) for part in error.get("loc", ())],
                "msg": str(error.get("msg", "Invalid value")),
            }
            for error in exc.errors()[:20]
        ]
        return JSONResponse(
            status_code=422, content={"detail": "Invalid request.", "errors": errors}
        )

    @app.exception_handler(StarletteHTTPException)
    async def http_handler(_request: Request, exc: StarletteHTTPException) -> JSONResponse:
        return JSONResponse(
            status_code=exc.status_code,
            content={"detail": exc.detail},
            headers=getattr(exc, "headers", None),
        )

    @app.exception_handler(Exception)
    async def unhandled_handler(request: Request, exc: Exception) -> JSONResponse:
        request_id = uuid.uuid4().hex[:16]
        logger.exception(
            "unhandled exception",
            extra={"request_id": request_id, "path": request.url.path, "error": type(exc).__name__},
        )
        return JSONResponse(
            status_code=500,
            content={"detail": "Internal server error.", "request_id": request_id},
            headers={REQUEST_ID_HEADER: request_id},
        )


def _mount_frontend(app: FastAPI, settings: Settings) -> None:
    """Serve the built frontend (if present) with an SPA fallback."""
    dist = settings.frontend_dist_path
    index_file = dist / "index.html"
    if not index_file.is_file():

        @app.get("/", include_in_schema=False)
        async def root() -> dict:
            return {
                "name": "Atlas Search API",
                "version": __version__,
                "docs": "/docs",
                "message": (
                    "Frontend build not found. "
                    "Run 'npm run build' (or 'bun run build') in frontend/."
                ),
            }

        return

    assets = dist / "assets"
    if assets.is_dir():
        app.mount("/assets", StaticFiles(directory=str(assets)), name="assets")
    dist_root = dist.resolve()

    @app.get("/{full_path:path}", include_in_schema=False)
    async def spa(full_path: str):
        if full_path == "api" or full_path.startswith("api/"):
            raise HTTPException(status_code=404, detail="Not found.")
        candidate = (dist_root / full_path).resolve()
        if full_path and candidate.is_file() and dist_root in candidate.parents:
            return FileResponse(candidate)
        return FileResponse(index_file)


def create_app(settings: Settings | None = None) -> FastAPI:
    """Build the FastAPI application. Tests call this with their own Settings."""
    settings = settings or get_settings()
    settings.validate_for_startup()
    configure_logging(settings.log_level)

    engine = create_db_engine(settings.database_url)
    init_db(engine)
    session_factory = create_session_factory(engine)
    index_manager = IndexManager(settings)
    retriever = SemanticRetriever(settings)
    search_service = SearchService(settings, index_manager, retriever)
    analytics_service = AnalyticsService(settings, index_manager, retriever)
    crawl_service = CrawlService(settings, session_factory)
    recovered = crawl_service.recover_interrupted_jobs()
    if recovered:
        logger.warning("marked interrupted crawl jobs as failed", extra={"count": recovered})

    @asynccontextmanager
    async def lifespan(_app: FastAPI):
        logger.info(
            "Atlas Search API starting",
            extra={
                "version": __version__,
                "environment": settings.env,
                "database": engine.dialect.name,
                "semantic_backend": retriever.status()["backend"],
            },
        )
        yield
        await crawl_service.shutdown()
        engine.dispose()
        logger.info("Atlas Search API stopped")

    app = FastAPI(
        title="Atlas Search API",
        summary="Independent small-scale web search engine",
        description=API_DESCRIPTION,
        version=__version__,
        docs_url="/docs",
        redoc_url="/redoc",
        openapi_url="/openapi.json",
        lifespan=lifespan,
    )

    app.state.settings = settings
    app.state.engine = engine
    app.state.sessionmaker = session_factory
    app.state.index_manager = index_manager
    app.state.retriever = retriever
    app.state.search_service = search_service
    app.state.analytics_service = analytics_service
    app.state.crawl_service = crawl_service

    _register_exception_handlers(app)

    app.add_middleware(SecurityHeadersMiddleware)
    app.add_middleware(RequestSizeLimitMiddleware)
    app.add_middleware(RateLimitMiddleware)
    app.add_middleware(RequestLogMiddleware)
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origin_list,
        allow_credentials=False,
        allow_methods=["GET", "POST", "DELETE", "OPTIONS"],
        allow_headers=["Authorization", "Content-Type"],
        expose_headers=[REQUEST_ID_HEADER, "X-Response-Time-Ms"],
        max_age=600,
    )

    for router in (
        health.router,
        search.router,
        documents.router,
        stats.router,
        crawl.router,
        admin.router,
    ):
        app.include_router(router)

    _mount_frontend(app, settings)
    return app


app = create_app()
