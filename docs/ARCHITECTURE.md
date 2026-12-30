# Architecture

This document explains how Atlas Search is put together, why the parts are separated the way
they are, and where the trade-offs are.

## Overview

Atlas Search is one FastAPI process that owns the database, the crawler and the search index,
plus an optional React frontend. In development the frontend runs in Vite and proxies `/api` to
FastAPI. In production the frontend is built to static files and FastAPI serves both under one
origin.

```
 Browser
   │  HTTP (React SPA)
   ▼
 Vite dev server :3000 ── proxy /api, /docs ──▶ FastAPI :8000 ──▶ SQLAlchemy ──▶ SQLite / PostgreSQL
   (production: FastAPI serves frontend/dist on :8000)         │
                                                               ├── In-memory inverted-index snapshot
                                                               ├── Keyboard crawler (async tasks)
                                                               └── Semantic retriever (optional local model)
```

## Backend modules

| Package | Responsibility |
| --- | --- |
| `app/config.py` | `Settings` (pydantic-settings). All `ATLAS_*` variables, computed properties, production safety checks. |
| `app/database.py` | SQLAlchemy 2 engine (SQLite WAL + foreign keys, or another URL), session factory, `init_db`, and an ordered `MIGRATIONS` list recorded in `schema_migrations`. |
| `app/models/` | ORM models: documents, crawl jobs/errors, index terms/postings, settings, search query logs. |
| `app/schemas/` | Pydantic request/response contracts. Separate from ORM so API shape can change without touching storage. |
| `app/crawler/` | `url_utils` (normalize, resolve, dedupe keys), `safety` (SSRF/allowlist guards), `robots` (robots.txt parser and cache), `fetcher` (HTTP with redirect and byte limits), `extractor` (BeautifulSoup text, title, description, links), `crawler` (BFS loop, rate limit, concurrency). |
| `app/indexing/` | `tokenizer` (analysis, stopwords, positions), `text` (hashing, snippets, highlight terms), `indexer` (write/update/delete documents and postings, rebuild). |
| `app/search/` | `inverted_index` (snapshot type and loader), `query` (parser), `bm25`, `tfidf`, `semantic`, `engine` (candidate selection, phrases, exclusions, hybrid, pagination). |
| `app/services/` | `search_service` (orchestrates search, logging, explanations, snippets), `analytics_service` (dashboard aggregates), `crawl_service` (job creation, background tasks, stop), `index_manager` (cached index snapshot keyed by version). |
| `app/api/` | Thin FastAPI routers. `deps.py` holds DB session, services and `require_admin`. |
| `app/middleware/core.py` | Pure ASGI middleware: request logging + request id, rate limit, body size limit, security headers. |
| `app/utils/` | JSON logging setup; token signing, constant-time credential checks, client-id hashing. |

### Request lifecycle (search)

1. Middleware assigns a request id, checks the body limit (for non-GET), applies the per-IP rate
   limit, and adds security headers to the response.
2. `GET /api/search` validates parameters with Pydantic/FastAPI. Bad values give 422 with
   `{"detail": "Invalid request.", "errors": [...]}`.
3. `SearchService` parses the query (`QueryError` → 400), loads the index snapshot from
   `IndexManager`, runs the engine, builds snippets and explanations, fetches the page of
   documents, and logs the query for analytics (unless disabled).
4. The response contains results, pagination, timing, terms, an optional warning, the semantic
   backend label and the number of indexed documents.

### Index snapshot and versioning

The inverted index lives in memory as `InMemoryIndex`: postings per term (doc id → per-field term
frequencies and positions), document frequencies, document length stats, stored term frequency
lists and cached document vectors. It is built from the `postings` and `indexed_terms` tables by
`load_index`.

Every indexing change bumps `app_settings.index_version` in the same transaction as the postings.
`IndexManager` holds the current snapshot with the version it was built from; before each search
it compares versions inside the database and reloads only when they differ. This gives fast reads
with no cache-coherence bugs, and rebuilds or deletes are visible immediately.

Trade-off: first search after an index change pays the load cost, and the whole index must fit
in RAM. For the intended collection size this is milliseconds and tens of megabytes. A
disk-based or distributed index would be the next step at web scale.

### Crawl execution model

`CrawlService.create_job` validates the request against the crawl policy (allowlist, limits, URL
safety), stores a `CrawlJob`, and — when `start` is true — launches `asyncio.create_task` running
`AsyncCrawler` and returns at once. The crawler fetches pages with bounded concurrency, applies a
per-domain rate limiter, writes each page to the database on its own short-lived session, updates
job counters on a separate session, and records skipped/failed URLs in `crawl_errors`. A stop
sets an `asyncio.Event`; the crawler finishes the in-flight fetches and exits.

On startup, any job still marked `running` from a previous process is marked `failed` with a
message — the in-memory task and queue are gone. Only one crawl job runs at a time per process
(the service refuses a second running job).

### Authentication model

- Admin credentials come from settings (`ATLAS_ADMIN_USERNAME` / `ATLAS_ADMIN_PASSWORD`), compared
  in constant time.
- `POST /api/admin/login` returns an HMAC-SHA256 signed token `v1.<payload>.<signature>` valid for
  12 hours. `require_admin` accepts `Authorization: Bearer <token>` or HTTP Basic.
- The frontend stores the token in `sessionStorage` only, sends it as a Bearer header, and clears
  it on 401 or sign-out. Nothing about the admin credentials is part of the frontend bundle.
- Public read endpoints (search, suggest, stats, document details, job status) need no auth;
  creating/stopping crawls, deleting documents and rebuilding the index do.

### Frontend structure

- `pages/SearchPage.tsx`: URL-driven state (`q`, `mode`, `ranking`, `page`), suggestion fetch with
  debounce, abortable search requests, loading/empty/error states, pagination controls.
- `pages/AnalyticsPage.tsx`: summary cards, top queries, zero-result queries, click-through,
  recent searches, index and crawl summaries.
- `pages/AdminPage.tsx`: login card, approved-domain picker, seed editor, limits, start/stop, job
  list with polling, logs/errors, index rebuild. Sends credentials only to `/api/admin/login`.
- `components/`: header/footer, search bar with keyboard navigation, result cards with the
  explanation panel, safe `<mark>` highlighter, pagination, stat cards, badges.
- `services/api.ts`: typed fetch wrapper (`ApiError`), base URL from `VITE_API_BASE_URL` (empty =
  same origin).

## Database schema (summary)

| Table | Purpose / key columns |
| --- | --- |
| `documents` | One row per URL. `url`, `canonical_url`, `domain`, `title`, `description`, `content_text`, `content_hash` (unique), `http_status`, `crawl_status`, `duplicate_of_id`, `crawl_job_id`, length columns, timestamps. |
| `crawl_jobs` | Seed URLs (JSON), allowed domains (JSON), `max_depth`, `max_pages`, `status`, counters, `progress_percent`, `current_url`, `message`, `created_by`, timestamps. |
| `crawl_errors` | `job_id`, `url`, `error_type`, `message`, `status_code`, `created_at`. |
| `indexed_terms` | `term` (unique), `df`, `collection_tf`. |
| `postings` | `(term, document_id)` unique; `tf_title`, `tf_description`, `tf_body`, `weighted_tf`, JSON positions per field. |
| `app_settings` | Key/value settings, including `index_version`. |
| `search_query_logs` | Query text, mode, ranking, result count, latency, page, clicked result/document, pseudonymous client hash. |
| `schema_migrations` | Applied migration names. |

## Error handling

- Query syntax and size problems → 400 with a readable message.
- Policy violations on crawl requests → 422 (same status as validation errors).
- Missing resources → 404; conflicting state (stop a job that is not running) → 409.
- Rate limit → 429 with `Retry-After`; oversized body → 413.
- Unexpected exceptions → 500 with `{"detail": "Internal server error."}`; details go to the log
  with the request id, never to the client.

## Known architectural limits

- Single process: crawl jobs live in the process; multiple uvicorn workers would each have their
  own crawl service. Use one worker or move jobs to a shared queue for multi-worker setups.
- The rate limiter is in memory per process.
- No Alembic; migrations are small SQL/DDL steps in code.
- Analytics and documents share one database; heavy analytics queries on huge log tables would
  need retention or a separate store.
