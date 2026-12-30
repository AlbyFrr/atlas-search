# Development guide

Everything needed to set up, run, change and test Atlas Search locally.

## Prerequisites

- Python 3.13+ and `uv` (`pip install --user uv`, then make sure `uv` is on your `PATH`; on Windows
  that is usually `%APPDATA%\Python\Python3xx\Scripts`).
- Node.js 18+ with npm, or Bun. The project was developed with Bun 1.4.2 because local npm was
  unavailable; both work (`bun install && bun run dev` or `npm install && npm run dev`).
- Git Bash on Windows works with all commands below.
- Optional: Docker (not run in this environment).

## First-time setup

```bash
cp .env.example .env

cd backend
uv sync --group dev           # runtime + pytest + ruff
uv sync --extra semantic      # optional: sentence-transformers + torch for real embeddings

cd ../frontend
npm install                   # or: bun install
```

`uv sync` creates `backend/.venv` from `uv.lock`. `--group dev` and `--extra semantic` can be
combined in one command (`uv sync --all-extras --group dev`).

## Run in development

Terminal 1 — API:

```bash
cd backend
uv run uvicorn app.main:app --reload --host 127.0.0.1 --port 8000
```

Terminal 2 — UI:

```bash
cd frontend
npm run dev                   # http://127.0.0.1:3000, proxies /api and /docs to :8000
```

Useful URLs: <http://127.0.0.1:8000/docs>, <http://127.0.0.1:8000/api/health>,
<http://127.0.0.1:3000/>, <http://127.0.0.1:3000/analytics>, <http://127.0.0.1:3000/admin>.

The backend prints a JSON log line per request. With `--reload`, editing files restarts it; a
crawl job that was running is then marked failed on startup.

### Frontend scripts (`frontend/package.json`)

| Script | Action |
| --- | --- |
| `dev` | Vite dev server on 127.0.0.1:3000 (`strictPort`), API proxy to `VITE_PROXY_TARGET` (default `http://127.0.0.1:8000`). |
| `build` | `tsc --noEmit && vite build` → `frontend/dist`. |
| `preview` | Serve the built files on :3000. |
| `typecheck` | `tsc --noEmit`. |

### Production-style single process

```bash
cd frontend && npm run build
cd ../backend && uv run uvicorn app.main:app --host 127.0.0.1 --port 8000
```

FastAPI serves `frontend/dist` at `/` with an SPA fallback, while `/api`, `/docs`, `/redoc` and
`/openapi.json` stay on the API.

## Project layout

```
backend/app/
  main.py           create_app(settings), middleware, routers, static files, lifespan
  config.py         Settings (ATLAS_*), production validation
  database.py       engine/session factory, init_db, MIGRATIONS
  models/           document.py, crawl.py, index.py, analytics.py
  schemas/          document.py, search.py, crawl.py, admin.py, analytics.py, common.py
  api/              health.py, search.py, documents.py, stats.py, crawl.py, admin.py, deps.py
  crawler/          crawler.py, fetcher.py, robots.py, safety.py, url_utils.py, extractor.py
  indexing/         tokenizer.py, text.py, indexer.py
  search/           inverted_index.py, query.py, bm25.py, tfidf.py, semantic.py, engine.py
  services/         search_service.py, analytics_service.py, crawl_service.py, index_manager.py
  middleware/       core.py (logging, rate limit, body limit, security headers)
  utils/            logging.py, security.py
backend/tests/      one test module per area (see below), shared fixtures in conftest.py
frontend/src/       components/, pages/, hooks/, services/, types/, styles/, App.tsx, main.tsx
benchmarks/         corpus.json, queries.json, run_benchmark.py, results/ (git-ignored)
scripts/            create_admin_token.py
docs/               this guide and the other documents
```

## Coding conventions

- Python: type hints everywhere, `from __future__ import annotations`, dataclasses for value
  types, small pure functions (BM25, TF-IDF, URL normalization) separate from I/O.
- Ruff is the formatter and linter (`line-length = 100`, see `backend/pyproject.toml`). Run
  `uv run ruff format app tests` and `uv run ruff check app tests`.
- Errors: raise small domain exceptions (`QueryError`, `CrawlRequestError`) in the service layer
  and map them to HTTP status codes in the routers.
- Settings: read through `Settings` only; never `os.environ` in modules. New settings get an
  `ATLAS_` field with a safe default and a line in `.env.example`.
- Frontend: strict TypeScript, no `any` unless unavoidable, fetch calls through `services/api.ts`,
  state kept in the URL for search parameters so results are linkable.
- Styling: Tailwind v4 utility classes plus a few component classes in `styles/index.css`
  (`.surface`, `.btn-primary`, `.input`, ...). Tailwind v4 does not allow `@apply` of custom
  component classes, so use utilities, not `.btn` inside another class.

## Tests

```bash
cd backend
uv run pytest -q
uv run pytest tests/test_api_crawl.py -q      # one module
```

166 tests cover:

| Module | Focus |
| --- | --- |
| `test_tokenizer.py` | Normalization, tokenization, stopwords, positions, Unicode, long tokens |
| `test_text_processing.py` | Hashing, snippets, highlight terms, whitespace |
| `test_query_parser.py` | Phrases, exclusions, OR/AND, limits, unbalanced quotes |
| `test_indexer.py` | Insert, update, delete, rebuild, duplicate handling, version bumps |
| `test_ranking.py` | BM25/TF-IDF math, field boosts, saturation, length normalization, explanations |
| `test_semantic.py` | Fallback backend determinism, semantic/hybrid ordering, backend labels |
| `test_url_utils.py`, `test_crawler_safety.py`, `test_crawler.py`, `test_extractor.py` | Normalization, allowlist, SSRF/IP guards, robots.txt, redirects, BFS limits, extraction |
| `test_database.py` | Engine setup, migrations, SQLite pragmas |
| `test_api.py` | Search, suggest, stats, documents, admin login/auth, error formats, rate limit |
| `test_api_crawl.py` | Crawl job API end to end with mocked HTTP, policy rejections, stop |

Fixtures in `backend/tests/conftest.py`: `make_settings` (temporary DB + temp directory, private
addresses allowed for the fake fetcher), `admin_headers`, `seed_documents`,
`mock_fetcher_factory` (HTTPX `MockTransport` plus a fake DNS resolver). No test uses the real
network or the real database file.

## Adding a ranking feature — checklist

1. Write or adjust the metric in `search/bm25.py` or `search/engine.py` as a pure function.
2. Add unit tests in `test_ranking.py` (math and ordering) and `test_api.py` (response shape).
3. If the API shape changes, update `schemas/search.py`, `docs/API.md` and `frontend/src/types/api.ts`.
4. Run `uv run python ../benchmarks/run_benchmark.py --label my-change` and keep the JSON for
   comparison; report the delta in the PR description.

## Adding a setting

1. Add the field to `Settings` in `app/config.py` (type, default, comment).
2. Use it via `settings.<name>`; do not read env directly.
3. Add it to `.env.example` and the configuration table in `docs/ARCHITECTURE.md` or the README.
4. If it affects security, add a production check in `validate_for_startup`.

## Database changes

The schema is created from the SQLAlchemy models on first start. For existing databases add an
idempotent step to `MIGRATIONS` in `app/database.py` (name + callable that checks before
altering); applied names are stored in `schema_migrations`. There is no Alembic. To start fresh,
stop the backend and delete `backend/data/atlas.db*`.

## Manual smoke test

```bash
# health
curl -s http://127.0.0.1:8000/api/health

# admin token and crawl
TOKEN=$(curl -s -X POST http://127.0.0.1:8000/api/admin/login -H "Content-Type: application/json" \
  -d '{"username":"admin","password":"atlas-local-admin"}' | python -c "import sys,json;print(json.load(sys.stdin)['token'])")
curl -s -X POST http://127.0.0.1:8000/api/crawl/jobs -H "Authorization: Bearer $TOKEN" \
  -H "Content-Type: application/json" \
  -d '{"seed_urls":["https://docs.python.org/3/tutorial/index.html"],"max_depth":1,"max_pages":4}'
curl -s http://127.0.0.1:8000/api/crawl/jobs/1

# search
curl -s "http://127.0.0.1:8000/api/search?q=python+tutorial&mode=or&ranking=bm25"
curl -s "http://127.0.0.1:8000/api/search?q=python+tutorial&mode=or&ranking=tfidf&page=2&page_size=2"

# auth is required for admin actions
curl -s -o /dev/null -w "%{http_code}\n" -X POST http://127.0.0.1:8000/api/crawl/jobs \
  -H "Content-Type: application/json" -d '{"seed_urls":["https://docs.python.org/3/tutorial/index.html"]}'
```

`scripts/create_admin_token.py` prints a ready Bearer token for curl (it reads the same `.env`).

## Benchmarks

```bash
cd backend
uv run python ../benchmarks/run_benchmark.py --label mini-corpus
uv run python ../benchmarks/run_benchmark.py --query-mode and --skip-semantic --label mini-corpus-and
```

Options: `--query-mode and|or`, `--skip-semantic`, `--label NAME`, `--top-k N`. The script creates
a temporary SQLite file and never touches `backend/data/atlas.db`. Results are JSON files under
`benchmarks/results/`.

## Docker

```bash
docker build -t atlas-search:0.1.0 .
ATLAS_ADMIN_PASSWORD=... ATLAS_SECRET_KEY=... docker compose up --build
```

The image builds `frontend/` with Node, installs locked runtime Python dependencies without the
semantic extra, and serves API + static files from port 8000 with a `/data` volume. **Not built or
run here — treat as untested.**

## Troubleshooting

| Symptom | Cause / fix |
| --- | --- |
| `uv: command not found` | Add the Python user Scripts folder to `PATH` (Windows: `%APPDATA%\Python\Python3xx\Scripts`). |
| Backend slow to start, log mentions Hugging Face | The semantic model is downloading/loading. Keyword search still works. Set `ATLAS_SEMANTIC_ENABLED=false` or call `uv sync --no-extra semantic` to skip it. |
| Search results say `hashing-lexical-fallback` | `sentence-transformers` is not installed or the model failed to load; semantic/hybrid use the labelled lexical fallback. |
| Port 3000 in use | Vite has `strictPort`; stop the other process or change the port and `ATLAS_CORS_ORIGINS`/`VITE_PROXY_TARGET` as needed. |
| Crawl job rejected with 422 | Seed not in `ATLAS_ALLOWED_DOMAINS`, or limits above the configured maximum. |
| All pages skipped with `robots_disallowed` | The site's robots.txt blocks the crawler; that is intended. |
| `database is locked` during rebuild + crawl | SQLite single writer; wait for the crawl to finish and retry. |
| Frontend shows "Cannot reach the API" | Backend not running on :8000 or proxy target wrong (`VITE_PROXY_TARGET`). |
