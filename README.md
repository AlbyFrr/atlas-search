# Atlas Search

Atlas Search is a small, independent web search engine that you run yourself. It crawls a
few permitted public websites, extracts their text, builds its own inverted index, and ranks
results with Okapi BM25. It has a REST API, a React frontend with search, analytics and
an admin page, automated tests, and a reproducible benchmark.

It is a real, working product for small collections (hundreds to a few thousand pages). It
is not a web-scale search engine, and this README says clearly where the limits are.

---

## Screenshots

Screenshots of the search page, the analytics dashboard and the admin console belong in
`docs/screenshots/`. They were not captured in this environment (no browser automation was
used); open the frontend and add them there:

| Page | Suggested file |
| --- | --- |
| Search results with "Why this result?" open | `docs/screenshots/search.png` |
| Analytics dashboard | `docs/screenshots/analytics.png` |
| Admin: crawl form and job progress | `docs/screenshots/admin.png` |

## Features

**Crawler**
- Asynchronous breadth-first crawler (HTTPX + BeautifulSoup) with a crawl queue, depth limit,
  page limit, concurrency limit, per-domain rate limit and a descriptive `User-Agent`.
- Approved-domain allowlist enforced on seeds, links, robots.txt fetches and redirect targets.
- SSRF protection: http/https only, no credentials in URLs, no private/loopback/link-local IPs,
  DNS resolution checked for every hop, ports 80/443 only (outside local tests).
- Obeys robots.txt (cached per origin; fails closed on 401/403/429/5xx/network errors).
- Skips login, account, cart, session and binary/unsupported URLs and non-HTML content types.
- URL normalization (fragments, tracking parameters, default ports, trailing slashes, sorted
  query), duplicate URL removal and duplicate **content** detection.
- Crawl jobs with live status, counters, progress, current URL and recorded errors; jobs can be
  stopped by an administrator. Jobs interrupted by a restart are marked failed.

**Document pipeline and storage**
- Text cleaning, whitespace normalization, Unicode normalization, case folding, tokenization,
  stopword removal (positions keep stopword slots for phrase matching), SHA-256 content hashes.
- SQLAlchemy 2 models: `documents`, `crawl_jobs`, `crawl_errors`, `indexed_terms`, `postings`,
  `app_settings`, `search_query_logs`, `schema_migrations`. SQLite works locally with no server;
  the same URL accepts PostgreSQL.

**Search engine**
- Real inverted index: postings store per-field term frequencies (title, description, body) and
  token positions. Queries read only the posting lists of their terms.
- BM25 with field boosts and configurable `k1` / `b`; TF-IDF as a comparison baseline; optional
  semantic (sentence-transformers) and hybrid ranking.
- Exact words, multi-word queries, `"phrases"`, `-exclusions`, `AND`/`OR` modes, title and
  description boosting, phrase bonus, plain-text snippets around the densest match cluster,
  pagination, per-term score explanations.
- Index updates, deletion, full rebuild, versioned in-memory snapshots that reload on change.

**API and security**
- REST API with OpenAPI docs at `/docs`, input validation, limits, consistent error bodies.
- Admin endpoints protected by a signed Bearer token (or HTTP Basic). No credentials in the
  frontend build or in the public API.
- Rate limiting, request body size limit, security headers, CORS allowlist, structured JSON logs,
  generic 500 responses that never leak stack traces.

**Frontend**
- Dark navy, amber-accent, minimalist design (Tailwind CSS 4, Lucide icons, Inter + JetBrains
  Mono variable fonts bundled locally).
- Search page: suggestions, keyboard navigation, modes/ranking switch, loading, empty, error and
  pagination states, safe client-side highlighting, score explanation panel.
- Analytics dashboard built only from real database values.
- Admin console: sign in, pick approved domains and seed URLs, start/stop crawls, watch progress,
  inspect crawl errors, see index stats, rebuild the index.

**Benchmarks and tests**
- 166 backend tests (pytest), Ruff clean; reproducible benchmark comparing BM25, TF-IDF, hybrid
  and semantic ranking with real measurements (see below).

## Architecture

```
                         ┌──────────────────────────── frontend (React + Vite) ───────────────────────────┐
                         │  SearchPage        AnalyticsPage        AdminPage (token in sessionStorage)    │
                         └───────────────────────────────┬───────────────────────────────────────────────┘
                                                         │ fetch /api (Vite proxy in dev, same origin in prod)
┌──────────────────────────────────────────── FastAPI app (backend/app) ───────────────────────────────────┐
│  middleware: request log + request id · rate limit · body limit · security headers · CORS               │
│                                                                                                          │
│  api/            health · search · suggest · documents · stats · crawl jobs · admin login/domains/rebuild│
│  api/deps.py     admin auth (Bearer token / Basic), DB session, services                                │
│                                                                                                          │
│  services/       SearchService · AnalyticsService · CrawlService · IndexManager                          │
│                     │                   │                  │              │                              │
│  search/         engine (AND/OR, phrase, exclusion, phrase bonus, pagination)                            │
│                  bm25 · tfidf · semantic (sentence-transformers or lexical fallback)                     │
│                  inverted_index (in-memory snapshot of postings, versioned)                              │
│                     ▲                                                                                    │
│  indexing/       tokenizer · text (hash, snippet) · indexer (writes postings/df, updates, deletes, rebuild)│
│                     ▲                                                                                    │
│  crawler/        AsyncCrawler → Fetcher (allowlist, SSRF, robots, redirects) → extractor (BeautifulSoup) │
│                     ▲                                                                                    │
│  database.py     SQLAlchemy 2 engine/session + migration runner                                          │
└──────────────────────────────────────────┬───────────────────────────────────────────────────────────────┘
                                           │
                            SQLite file (backend/data/atlas.db)  ─ or ─  PostgreSQL
```

More detail and trade-offs: [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md).

## Technology stack

| Layer | Tools |
| --- | --- |
| Backend | Python 3.13+ (the lockfile resolved to 3.15.3 here), FastAPI, SQLAlchemy 2, Pydantic 2, pydantic-settings, HTTPX, BeautifulSoup4, NumPy, Uvicorn |
| Search | Custom inverted index, Okapi BM25, TF-IDF baseline, optional `sentence-transformers` (`all-MiniLM-L6-v2`, local, no paid API) |
| Frontend | React 18, TypeScript, Vite 6, Tailwind CSS 4, Lucide icons, React Router, `@fontsource-variable` fonts |
| Quality | pytest, pytest-asyncio, Ruff, `tsc --noEmit` |
| Ops | uv, Dockerfile, Docker Compose, `.env` configuration, structured JSON logs |

## Prerequisites

- Python 3.13 or newer and [uv](https://docs.astral.sh/uv/) (`pip install --user uv`).
- Node.js 18+ with npm, or Bun (both run the Vite scripts).
- Optional: Docker + Docker Compose for the container image.
- Optional: ~1 GB free disk and internet access if you want the neural semantic model
  (`sentence-transformers/all-MiniLM-L6-v2`, about 90 MB, downloaded from Hugging Face once).

## Installation

```bash
git clone <your-repo-url> atlas-search && cd atlas-search
cp .env.example .env

# Backend (creates backend/.venv from uv.lock)
cd backend
uv sync --group dev                 # core + test tools
uv sync --extra semantic            # optional: real neural embeddings (downloads PyTorch etc.)

# Frontend
cd ../frontend
npm install                         # or: bun install
```

## Environment setup

All backend settings use the `ATLAS_` prefix and are read from the project-root `.env` (see
`.env.example` for the full annotated list). Important ones:

| Variable | Default | Meaning |
| --- | --- | --- |
| `ATLAS_DATABASE_URL` | `sqlite:///./data/atlas.db` | Database URL (relative to `backend/`). |
| `ATLAS_ADMIN_USERNAME` / `ATLAS_ADMIN_PASSWORD` | `admin` / `atlas-local-admin` | Admin login. **Change in production.** |
| `ATLAS_SECRET_KEY` | placeholder | Signs admin tokens. **Change in production.** |
| `ATLAS_ALLOWED_DOMAINS` | `example.com,www.example.com,docs.python.org,www.iana.org,iana.org` | The only domains the crawler may visit. |
| `ATLAS_BM25_K1` / `ATLAS_BM25_B` | `1.5` / `0.75` | BM25 parameters. |
| `ATLAS_TITLE_BOOST` / `ATLAS_DESCRIPTION_BOOST` | `2.5` / `1.5` | Field weights in the term-frequency and length calculation. |
| `ATLAS_ANALYTICS_ENABLED` | `true` | Log search queries for analytics. |
| `ATLAS_SEMANTIC_ENABLED` / `ATLAS_SEMANTIC_MODEL` | `true` / `sentence-transformers/all-MiniLM-L6-v2` | Semantic retrieval settings. |
| `ATLAS_RATE_LIMIT_PER_MINUTE` | `240` | API requests per client IP per minute. |
| `ATLAS_CRAWLER_REQUESTS_PER_SECOND` | `1.0` | Per-domain crawl rate. |

In production (`ATLAS_ENV=production`) the server refuses to start with the default admin
password, the default secret key, or private-address crawling enabled.

## Local development

**Backend** (terminal 1):

```bash
cd backend
uv run uvicorn app.main:app --reload --port 8000
```

- API: <http://127.0.0.1:8000/api/health>
- OpenAPI docs: <http://127.0.0.1:8000/docs>
- If `sentence-transformers` is installed, the first start downloads and loads the embedding
  model (takes a while). Keyword search does not depend on it.

**Frontend** (terminal 2):

```bash
cd frontend
npm run dev            # or: bun run dev
```

Open <http://127.0.0.1:3000>. The Vite dev server proxies `/api`, `/docs`, `/redoc` and
`/openapi.json` to `http://127.0.0.1:8000` (override with `VITE_PROXY_TARGET`).

**Production-style single server**: `npm run build` in `frontend/`, then start the backend. FastAPI
serves `frontend/dist` at <http://127.0.0.1:8000/> with an SPA fallback and a Content-Security-Policy.

## Database setup

No external service is needed. On startup the backend creates `backend/data/atlas.db`, enables
SQLite WAL mode and foreign keys, creates all tables with SQLAlchemy, and applies pending
migrations from `MIGRATIONS` in `backend/app/database.py` (recorded in `schema_migrations`).

To start with an empty index, stop the backend and delete `backend/data/atlas.db*`.
For PostgreSQL, set `ATLAS_DATABASE_URL=postgresql+psycopg://user:pass@host:5432/atlas` and add
`psycopg[binary]` to `backend/pyproject.toml`. The models and queries are portable, but the
PostgreSQL path was not run in this build (no server was available); see Limitations.

## Running tests and lint

```bash
cd backend
uv run pytest -q                 # 166 tests pass
uv run ruff check app tests      # All checks passed
uv run ruff format --check app tests

cd ../frontend
npm run typecheck                # tsc --noEmit
npm run build                    # typecheck + vite build
```

The tests use temporary SQLite databases, a temporary index, and mocked HTTP (httpx
`MockTransport`) — no real network access is needed.

## Starting a crawl

Through the admin UI (recommended):

1. Open <http://127.0.0.1:3000/admin> and sign in (local default: `admin` / `atlas-local-admin`).
2. Keep or edit the seed URL (default `https://docs.python.org/3/tutorial/index.html`).
3. Tick the approved domains to use, set max depth / max pages, click **Start crawl**.
4. Watch progress and counters; open **View crawl errors** for failed or skipped URLs.

Through the API:

```bash
TOKEN=$(curl -s -X POST http://127.0.0.1:8000/api/admin/login \
  -H "Content-Type: application/json" \
  -d '{"username":"admin","password":"atlas-local-admin"}' | python -c "import sys,json;print(json.load(sys.stdin)['token'])")

curl -s -X POST http://127.0.0.1:8000/api/crawl/jobs \
  -H "Authorization: Bearer $TOKEN" -H "Content-Type: application/json" \
  -d '{"seed_urls":["https://docs.python.org/3/tutorial/index.html"],"allowed_domains":["docs.python.org"],"max_depth":1,"max_pages":6}'

curl -s http://127.0.0.1:8000/api/crawl/jobs          # list jobs
curl -s http://127.0.0.1:8000/api/crawl/jobs/1        # status of job 1
curl -s http://127.0.0.1:8000/api/crawl/jobs/1/errors # skipped/failed URLs
```

Seeds outside the selected approved domains, disallowed limits, login URLs and URLs with
credentials are rejected with HTTP 422. HTTP Basic with the admin username/password also works
for admin endpoints. To crawl another site, add its domain to `ATLAS_ALLOWED_DOMAINS` in `.env`
and restart the backend.

## Searching indexed documents

- UI: type in the search box on <http://127.0.0.1:3000>. Use `"quotes"` for phrases, `-word` to
  exclude, and switch **Match: All words / Any word** and **Rank: BM25 / TF-IDF / Semantic / Hybrid**.
  Open **Why this result?** on a hit to see the per-term score breakdown.
- API:

```bash
curl -s "http://127.0.0.1:8000/api/search?q=inverted+index&page=1&page_size=10&mode=and&ranking=bm25"
curl -s "http://127.0.0.1:8000/api/search?q=%22scores+documents%22&ranking=tfidf"
curl -s "http://127.0.0.1:8000/api/search?q=python+OR+gardening&mode=or"
curl -s "http://127.0.0.1:8000/api/suggest?q=inv"
curl -s "http://127.0.0.1:8000/api/stats"
```

Query syntax, ranking options and response fields are described in [docs/API.md](docs/API.md).

## API documentation

Interactive OpenAPI documentation is generated by FastAPI and served at `/docs` (Swagger UI) and
`/redoc`; the schema is at `/openapi.json`. A hand-written reference with examples is in
[docs/API.md](docs/API.md).

| Method | Path | Auth | Purpose |
| --- | --- | --- | --- |
| GET | `/api/health` | – | Liveness, DB status, indexed documents, semantic backend |
| GET | `/api/search` | – | Ranked, paginated results with explanations |
| GET | `/api/suggest` | – | Prefix suggestions from index terms |
| GET | `/api/documents/{id}` | – | One stored document with its text |
| DELETE | `/api/documents/{id}` | admin | Remove a document from the index |
| GET | `/api/stats` | – | Documents, index, crawl and search statistics |
| GET | `/api/crawl/jobs`, `/api/crawl/jobs/{id}`, `/api/crawl/jobs/{id}/errors` | – | Crawl job status (read-only) |
| POST | `/api/crawl/jobs` | admin | Create (and start) a crawl job |
| POST | `/api/crawl/jobs/{id}/stop` | admin | Stop a running crawl job |
| POST | `/api/admin/login` | – | Exchange credentials for a signed token |
| GET | `/api/admin/session`, `/api/admin/domains` | admin | Session check, approved domains and limits |
| POST | `/api/admin/index/rebuild` | admin | Rebuild the inverted index from stored documents |

## Docker

The image builds the frontend with Node and serves the static build + API from one Python
container (no neural model in the image, so semantic/hybrid use the labelled lexical fallback).

```bash
echo "ATLAS_ADMIN_PASSWORD=choose-a-real-password" > .env.docker   # or export the variables
ATLAS_ADMIN_PASSWORD=... ATLAS_SECRET_KEY=$(openssl rand -hex 32) docker compose up --build
# open http://localhost:8000
```

`docker-compose.yml` also defines an optional PostgreSQL service under the `postgres` profile.
**Docker was not available in this environment, so neither the Dockerfile nor the Compose file
was built or run; they are provided as-is.**

## Benchmarks

The benchmark script indexes a hand-written mini corpus into a throw-away SQLite database, runs
every query with each ranking mode, and computes Precision@5, Precision@10, Recall@10, MRR,
engine latency and indexing throughput.

```bash
cd backend
uv run python ../benchmarks/run_benchmark.py --label mini-corpus          # bm25, tfidf, hybrid, semantic
uv run python ../benchmarks/run_benchmark.py --query-mode and --skip-semantic --label mini-corpus-and
```

- **Dataset**: `benchmarks/corpus.json` — 28 short documents on 20+ topics; `benchmarks/queries.json`
  — 20 queries with hand-written, **partial** relevance judgments (most queries have 1–2 relevant
  documents). This is a small sanity benchmark, not a TREC-style evaluation.
- **Methodology**: queries run with OR matching by default (natural-language queries), top 10
  results, one warm-up round, then latency over 3 rounds per query measured around query
  parsing + candidate selection + ranking only. JSON reports are written to `benchmarks/results/`
  (git-ignored).
- **Hardware (measured)**: Windows 11 (10.0.26300), 12 logical CPUs, Python 3.15.3, CPU-only
  PyTorch for the embedding model.
- **Semantic backend**: `sentence-transformers:sentence-transformers/all-MiniLM-L6-v2` (neural,
  local). Query encoding dominates the semantic/hybrid latency.

Measured on 2026-12-30 (OR mode, 28 documents, 20 queries):

| Mode | P@5 | P@10 | R@10 | MRR | Hits in top 10 | Avg latency | p50 | p95 |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| BM25 | 0.250 | 0.125 | 0.950 | 0.975 | 20/20 | 0.032 ms | 0.028 ms | 0.067 ms |
| TF-IDF | 0.250 | 0.125 | 0.950 | 0.975 | 20/20 | 0.042 ms | 0.032 ms | 0.094 ms |
| Hybrid (α = 0.5) | 0.260 | 0.135 | 1.000 | 1.000 | 20/20 | 7.168 ms | 7.120 ms | 7.915 ms |
| Semantic | 0.270 | 0.135 | 1.000 | 1.000 | 20/20 | 7.123 ms | 6.960 ms | 8.160 ms |

Indexing throughput in the same run: 28 documents in 0.150 s = **187.1 documents/s**, 1,062
postings, 804 terms (a second run measured 231.4 documents/s).

AND mode, BM25 and TF-IDF only (stricter; natural-language queries often miss a word):

| Mode | P@5 | P@10 | R@10 | MRR | Hits in top 10 | Avg latency |
| --- | --- | --- | --- | --- | --- | --- |
| BM25 | 0.130 | 0.065 | 0.575 | 0.650 | 13/20 | 0.017 ms |
| TF-IDF | 0.130 | 0.065 | 0.575 | 0.650 | 13/20 | 0.017 ms |

How to read these numbers honestly: precision is low by construction because most queries have
only one or two judged relevant documents while P@k divides by k. MRR, R@10 and Hits@10 are the
informative columns on this tiny corpus. BM25 and TF-IDF tie on this data; semantic and hybrid
answer the two "meaning-based" queries (q19, q20) better, which lifts their Recall@10 to 1.000,
at roughly 200× the latency of keyword ranking (mostly query embedding). No claim is made that
these numbers generalize to the open web.

## Project structure

```
backend/
  app/
    main.py            FastAPI app factory, middleware, static frontend serving
    config.py          Settings (ATLAS_* env vars)
    database.py        Engine, session factory, migration runner
    models/            Document, CrawlJob, CrawlError, Posting, IndexedTerm, AppSetting, SearchQueryLog
    schemas/           Pydantic request/response models
    api/               health, search, documents, stats, crawl, admin, deps (auth)
    crawler/           crawler (BFS, rate limit), fetcher (guards), robots, safety, extractor, url_utils
    indexing/          tokenizer, text, indexer
    search/            inverted_index, query, bm25, tfidf, engine, semantic
    services/          crawl_service, search_service, analytics_service, index_manager
    middleware/        rate limit, body limit, security headers, request logging
    utils/             logging (JSON), security (tokens, credentials)
  tests/               pytest suite (166 tests)
  pyproject.toml, uv.lock
frontend/
  src/{components,pages,hooks,services,types,styles}
  index.html, vite.config.ts, package.json, tsconfig.json
benchmarks/            corpus.json, queries.json, run_benchmark.py, results/ (git-ignored)
docs/                  ARCHITECTURE, SEARCH_ALGORITHMS, CRAWLER_DESIGN, API, DEVELOPMENT, SECURITY
scripts/               create_admin_token.py (helper for curl users)
Dockerfile, docker-compose.yml, .env.example, LICENSE
```

## Limitations

- **Scale**: the whole inverted index is loaded into memory on first search and reloaded when the
  index version changes. This is fast and simple for thousands of pages, but it is not a
  distributed index and reloads cost time on very large collections.
- **SQLite concurrency**: one writer at a time. A crawl while the index is rebuilt can hit lock
  contention (mitigated by WAL and a busy timeout, not eliminated).
- **Partial judgments and tiny corpus** in the benchmark: treat the numbers as a sanity check.
- **PostgreSQL** support is designed in (URL, portable SQLAlchemy) but was not executed here.
- **Docker** files were written but not built (Docker is not available in this environment).
- **Neural model startup**: with `sentence-transformers` installed, startup downloads/loads the
  model (slow first time; needs network or a cached model). Semantic/hybrid otherwise use the
  lexical fallback, clearly labelled in the UI and API.
- **Semantic scoring** compares the query with all indexed documents (a linear scan over cached
  vectors); fine for small collections, not for millions of documents.
- **Crawler**: HTML only, no JavaScript rendering, no sitemap ingestion, no incremental recrawl
  scheduling, no `Crawl-delay` directive support (only a fixed per-domain rate).
- **Phrase queries** ignore stopwords inside the phrase (positions keep their slots, so phrases
  across stopwords match, but a phrase made only of stopwords matches nothing).
- **Analytics** are stored in the main database and never expire automatically.

## Future improvements

Sitemap support and scheduled recrawls; persisted crawl frontier for resumable jobs; a disk-based
index (e.g. per-term posting files or SQLite FTS as a comparison); stemming and better
multilingual analysis; vector index (FAISS/HNSW) for larger semantic collections; document
deduplication by near-duplicate similarity; result caching; per-query relevance feedback;
Alembic migrations; CI workflow running pytest, Ruff, typecheck and the benchmark; PostgreSQL and
Docker integration tests.

## License

MIT — see [LICENSE](LICENSE).
