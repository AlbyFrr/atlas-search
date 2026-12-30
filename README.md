# Atlas Search

A small, independent web search engine you run on your own computer. It crawls approved sites, builds its own inverted index, and ranks results with BM25, TF-IDF, optional semantic search, and hybrid ranking.

Atlas Search is a self-contained search engine: its own asynchronous crawler, its own inverted index, and its own ranking code, served by a FastAPI backend and a React frontend. It runs locally with SQLite by default and uses no paid APIs. It is built for small collections (hundreds to a few thousand pages), not for web scale. Every claim and number in this README comes from the code in this repository or was measured on the development PC.

[![Python](https://img.shields.io/badge/Python-3.13%2B-3776AB?logo=python&logoColor=white)](backend/pyproject.toml)
[![FastAPI](https://img.shields.io/badge/FastAPI-0.115%2B-009688?logo=fastapi&logoColor=white)](backend/pyproject.toml)
[![React](https://img.shields.io/badge/React-18-61DAFB?logo=react&logoColor=black)](frontend/package.json)
[![TypeScript](https://img.shields.io/badge/TypeScript-5-3178C6?logo=typescript&logoColor=white)](frontend/package.json)
[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](LICENSE)
[![Tests](https://img.shields.io/badge/tests-166%20passing-brightgreen)](backend/tests)

## What it does

- **Crawls approved sites.** An asynchronous breadth-first crawler fetches pages only from domains on an allowlist, obeys `robots.txt`, and checks every URL and redirect for safety. See [How the crawler is safe](#how-the-crawler-is-safe).
- **Extracts and cleans text.** It reads the title, meta description, main text, and links from each HTML page, removes boilerplate, normalizes Unicode and whitespace, tokenizes, removes stopwords (keeping position slots for phrases), and hashes the content to skip duplicates and unchanged pages.
- **Builds an inverted index.** Postings store per-field term frequencies (title, description, body) and token positions. A query reads only the posting lists of its own terms.
- **Ranks results.** Okapi BM25 is the default. TF-IDF is kept as a baseline. Semantic search uses a local `sentence-transformers` model when the optional extra is installed, and hybrid mixes keyword and semantic scores.
- **Searches the way users expect.** Plain words, `"phrases"`, `-exclusions`, AND/OR modes, pagination, highlighted snippets, prefix suggestions, and a per-term score breakdown ("Why this result?").
- **Shows real analytics.** A dashboard built only from rows in the database: top queries, zero-result queries, latency, indexing activity, and crawl job history.
- **Protects admin actions.** Starting and stopping crawls, deleting documents, and rebuilding the index need a signed admin token. Public search stays read-only and needs no login.

## Screenshots

All three images were captured from the local app at 1440 px wide on 2026-12-30, using the 3-page `docs.python.org` index on the development PC.

| Search with "Why this result?" open | Analytics | Admin (signed in) |
| --- | --- | --- |
| ![Search page](docs/screenshots/search.png) | ![Analytics dashboard](docs/screenshots/analytics.png) | ![Admin console](docs/screenshots/admin.png) |

## Quickstart

### One click on Windows

Double-click **`start-atlas.bat`** in the project folder. It installs missing dependencies, starts the backend on port 8000 and the frontend on port 3000 in two new windows, waits until `http://127.0.0.1:3000` answers, and opens your browser. If Atlas Search is already running, it only opens the browser. If it fails, it shows the error and keeps the window open.

On the development PC, `npm` is broken, so the launcher falls back to Bun for the frontend.

### Manually

```bash
git clone https://github.com/AlbyFrr/atlas-search.git
cd atlas-search
cp .env.example .env

# Backend (creates backend/.venv from uv.lock)
cd backend
uv sync --group dev            # runtime + pytest + ruff
uv sync --extra semantic       # optional: local sentence-transformers model (large download)

# Frontend (new terminal)
cd ../frontend
npm install                    # or: bun install
```

Start the servers in two terminals:

```bash
# Terminal 1 - backend
cd backend
uv run uvicorn app.main:app --reload --host 127.0.0.1 --port 8000

# Terminal 2 - frontend
cd frontend
npm run dev                    # or: bun run dev
```

Open <http://127.0.0.1:3000>. API docs: <http://127.0.0.1:8000/docs>. Health check: <http://127.0.0.1:8000/api/health>.

**Local admin login:** `admin` / `atlas-local-admin` (from `.env`). These are development defaults. Change `ATLAS_ADMIN_PASSWORD` and `ATLAS_SECRET_KEY` before exposing the app anywhere.

Requirements: Python 3.13+ with [uv](https://docs.astral.sh/uv/), and Node.js 18+ with npm, or Bun. Docker files are included but were not built or run (see [Limitations](#limitations)).

## Architecture

```
                         frontend (React + Vite, :3000)
                    SearchPage   AnalyticsPage   AdminPage
                                 │  fetch /api  (Vite proxy in dev;
                                 ▼               FastAPI serves it in prod)
┌──────────────────────────── FastAPI app (backend/app, :8000) ───────────────────────────┐
│  middleware: request id + JSON log · rate limit · body limit · security headers · CORS  │
│  api/        health · search · suggest · documents · stats · crawl jobs · admin         │
│                                                                                          │
│  REQUEST PATH                                                                            │
│  GET /api/search                                                                         │
│    → SearchService: parse query → load index snapshot → rank → snippets → log query     │
│    → engine: AND/OR candidates, phrases, exclusions, phrase bonus, pagination           │
│    → bm25 / tfidf / semantic / hybrid             InMemoryIndex ◀── version check        │
│                                                                                          │
│  CRAWL PATH                                                                              │
│  POST /api/crawl/jobs (admin)                                                            │
│    → CrawlService: validate policy → create job → asyncio background task               │
│    → AsyncCrawler: BFS queue, work           Fetcher: allowlist, SSRF check, DNS check,  │
│      per-domain rate limit, stop event   →   robots.txt, redirect hops, size/type caps   │
│    → extractor (BeautifulSoup) → hash → duplicate? → indexer: postings + index_version  │
└──────────────────────────────────────────┬───────────────────────────────────────────────┘
                                           ▼
                         SQLAlchemy 2 → SQLite file (default) or PostgreSQL
                         tables: documents, postings, indexed_terms, crawl_jobs, ...
```

| Module | Responsibility |
| --- | --- |
| `backend/app/api/` | Thin FastAPI routers for search, suggest, documents, stats, crawl jobs, admin, health. |
| `backend/app/services/` | `SearchService`, `AnalyticsService`, `CrawlService`, `IndexManager` (cached index snapshot keyed by version). |
| `backend/app/search/` | In-memory inverted index snapshot, query parser, BM25, TF-IDF, semantic retriever, hybrid engine. |
| `backend/app/indexing/` | Tokenizer, text hashing and snippets, indexer (writes, updates, deletes, rebuilds postings). |
| `backend/app/crawler/` | BFS crawler, fetcher with safety guards, robots.txt parser and cache, URL normalization, HTML extractor. |
| `backend/app/models/` & `schemas/` | SQLAlchemy tables and Pydantic request/response models. |
| `backend/app/middleware/` | Rate limit, body size limit, security headers, request logging. |
| `backend/app/database.py` | Engine, session factory, and small ordered migrations. |
| `frontend/src/` | Search, analytics, and admin pages; typed API client; shared components. |

Full details and trade-offs: [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md).

## How ranking works

The same analyzer runs at index time and at query time: Unicode NFKC normalization, case folding, tokenization on letters and digits, English stopword removal (positions keep their slots), and terms cut at 60 characters. There is no stemming.

Field weights default to **title boost 2.5** and **description boost 1.5**:

```
weighted_tf(term, doc) = 2.5 * tf_title + 1.5 * tf_description + tf_body
doc_length(doc)        = 2.5 * len_title + 1.5 * len_description + len_body
```

**BM25 (default)** with `k1 = 1.5` and `b = 0.75` (`ATLAS_BM25_K1`, `ATLAS_BM25_B`):

```
IDF(t)   = ln(1 + (N - df(t) + 0.5) / (df(t) + 0.5))
score(t) = IDF(t) * wtf * (k1 + 1) / (wtf + k1 * (1 - b + b * dl / avgdl))
```

Scores sum over the query terms. `k1` controls term-frequency saturation and `b` controls length normalization.

**Phrase bonus:** when the query contains `"a phrase"` and a document matches it, the score adds `0.5 * Σ IDF(t)` over the unique terms of the phrase, multiplied by 1.5 when the phrase appears in the title. The bonus applies to BM25 and TF-IDF and is reported in `explanation.phrase_bonus`.

**TF-IDF (baseline):**

```
IDF(t)   = ln((N + 1) / (df(t) + 1)) + 1
score(t) = (1 + ln(wtf)) * IDF(t)
score(d) = (Σ_t score(t)) / sqrt(dl)
```

It uses the same field weights. It is kept to compare against BM25, not as the default.

**Semantic and hybrid:** with `sentence-transformers` installed, documents and queries are embedded locally with `all-MiniLM-L6-v2` and compared by cosine similarity. Without the package, a labelled lexical hashing fallback is used and marked `neural: false` in the API and UI. Hybrid combines the normalized BM25 score with the clamped cosine score:

```
combined(d) = (1 - α) * score_bm25(d) / max_bm25 + α * max(cosine(d), 0)      α = 0.5
```

Each result carries an explanation with `k1`, `b`, boosts, phrase bonus, cosine score, and per-term `df`, `idf`, raw field counts, `weighted_tf`, and `contribution`. Syntax and formulas in detail: [docs/SEARCH_ALGORITHMS.md](docs/SEARCH_ALGORITHMS.md).

## How the crawler is safe

- **Approved domains only.** `ATLAS_ALLOWED_DOMAINS` is the outer boundary; a job may use only a subset of it. Seeds, links, redirect targets, and robots.txt fetches are all checked.
- **robots.txt is obeyed.** Rules are matched for `AtlasSearchBot`, with `*` fallback. If robots.txt cannot be fetched (401/403/429/5xx/network error), the origin is not crawled.
- **SSRF checks.** Only `http`/`https`, no credentials in URLs, ports 80/443 only. The host is resolved and every returned address must be public; loopback, private, link-local (including `169.254.169.254`), multicast, reserved, and unspecified addresses are rejected.
- **Redirects are re-checked.** HTTPX does not follow redirects automatically; the fetcher follows at most 5 hops and validates each hop again.
- **Rate limits and caps.** Default 1 request per second per domain, concurrency 4, timeout 10 s, page body capped at 2 MB, job limits capped at 200 pages and depth 4. Only `text/html` and `application/xhtml+xml` are extracted.
- **Sensitive and binary URLs are skipped** before any request: login, account, admin, cart, checkout, session-like paths, and non-HTML file extensions.
- **Polite identification.** Each request sends an honest `User-Agent` with the project URL.

Details: [docs/CRAWLER_DESIGN.md](docs/CRAWLER_DESIGN.md) and [docs/SECURITY.md](docs/SECURITY.md).

## Benchmarks

The benchmark script indexes a hand-written mini corpus into a temporary SQLite database, runs every query in each ranking mode, and computes Precision@5, Precision@10, Recall@10, MRR, engine latency, and indexing throughput.

```bash
cd backend
uv run python ../benchmarks/run_benchmark.py --label mini-corpus
uv run python ../benchmarks/run_benchmark.py --query-mode and --skip-semantic --label mini-corpus-and
```

- **Corpus:** 28 short hand-written documents on 20+ topics (`benchmarks/corpus.json`).
- **Queries:** 20 natural-language queries with hand-written, **partial** relevance judgments (`benchmarks/queries.json`); most queries have 1 or 2 relevant documents.
- **Hardware:** Windows 11 (10.0.26300), 12 logical CPUs (Intel64 Family 6 Model 151), Python 3.15.3, CPU-only PyTorch, local `sentence-transformers/all-MiniLM-L6-v2`.
- **Method:** OR matching for the main table, top 10 results, one warm-up round, then latency over 3 rounds per query. Latency covers query parsing, candidate selection, and ranking only.

OR mode (28 documents, 20 queries, measured 2026-12-30):

| Mode | P@5 | P@10 | R@10 | MRR | Hits in top 10 | Avg latency | p50 | p95 |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| BM25 | 0.250 | 0.125 | 0.950 | 0.975 | 20/20 | 0.032 ms | 0.028 ms | 0.067 ms |
| TF-IDF | 0.250 | 0.125 | 0.950 | 0.975 | 20/20 | 0.042 ms | 0.032 ms | 0.094 ms |
| Hybrid (α = 0.5) | 0.260 | 0.135 | 1.000 | 1.000 | 20/20 | 7.168 ms | 7.120 ms | 7.915 ms |
| Semantic | 0.270 | 0.135 | 1.000 | 1.000 | 20/20 | 7.123 ms | 6.960 ms | 8.160 ms |

AND mode (stricter; BM25 and TF-IDF only):

| Mode | P@5 | P@10 | R@10 | MRR | Hits in top 10 | Avg latency |
| --- | --- | --- | --- | --- | --- | --- |
| BM25 | 0.130 | 0.065 | 0.575 | 0.650 | 13/20 | 0.017 ms |
| TF-IDF | 0.130 | 0.065 | 0.575 | 0.650 | 13/20 | 0.017 ms |

Indexing throughput in the same run: 28 documents in 0.150 s = **187.1 documents/s** (1,062 postings, 804 terms; a second run measured 231.4 documents/s).

**What these numbers prove and do not prove:** they show that the ranking pipeline, the index, and the evaluation script work end to end on a tiny corpus. Precision is low by arithmetic because most queries have only 1 or 2 judged relevant documents while P@k divides by k; MRR and Recall@10 are the useful columns here. BM25 and TF-IDF tie on this data. Semantic and hybrid find the two paraphrased queries (q19 and q20) that keyword search misses, at about 200 times the keyword latency, almost all of it from encoding the query with the model. They do not prove anything about quality or speed on the open web. Raw JSON reports are written to `benchmarks/results/` and are git-ignored.

## Testing

```bash
cd backend
uv run pytest -q                    # 166 tests pass
uv run ruff check app tests         # All checks passed
uv run ruff format --check app tests

cd ../frontend
npm run typecheck                   # tsc --noEmit (or: bun run typecheck)
npm run build                       # typecheck + vite build
```

The 166 backend tests cover the tokenizer, text processing, query parser, indexer, BM25 and TF-IDF math, semantic fallback, URL normalization, crawler safety (allowlist, SSRF, robots.txt, redirects), extraction, database setup, the search API, and the crawl API end to end. Tests use temporary SQLite databases, a temporary index, and mocked HTTP, so they need no network. Ruff lint and format checks are clean.

## Limitations

- **Small corpus.** The benchmark has 28 documents and 20 queries with partial judgments. It is a sanity check, not a TREC-style evaluation. The local demo index holds 3 pages from `docs.python.org`.
- **Single-node, in-memory index.** The whole inverted index is loaded into RAM on first search and reloaded when the index version changes. This is fast for thousands of pages; it is not a distributed index.
- **No auth for public search.** Search, suggest, stats, document details, and crawl job status are open read endpoints. Only admin actions need a token.
- **Docker not built or run.** The `Dockerfile` and `docker-compose.yml` are written but were never built in this environment.
- **PostgreSQL not run.** The database URL and SQLAlchemy models support PostgreSQL, but no PostgreSQL server was available to test it.
- **npm broken on the dev PC.** Local `npm` fails on the development PC, so the launcher and the author use Bun for the frontend. `npm` commands are documented because they are standard; they were not verified on that PC.
- **SQLite concurrency.** One writer at a time; a crawl during an index rebuild can hit lock contention, reduced by WAL mode but not eliminated.
- **Crawler scope.** HTML only, no JavaScript rendering, no sitemap ingestion, no recrawl scheduling, and `Crawl-delay` is recorded but not enforced as a separate timer.
- **Phrase edge case.** Phrases made only of stopwords match nothing, because stopwords are not indexed.
- **Semantic scale.** Semantic scoring compares the query with every indexed document (a linear scan over cached vectors); fine for small collections, not for millions of documents.
- **Model startup.** With `sentence-transformers` installed, the first start downloads and loads the model. Keyword search does not depend on it.
- **Frontend checks.** TypeScript typecheck and the Vite production build pass; no frontend unit tests exist.
- **Single process.** Crawl jobs and rate limits live in memory in one process; run one uvicorn worker.

## What I would build next

1. **Disk-based index.** Store posting lists in per-term files or SQLite FTS and compare latency and memory against the in-memory snapshot.
2. **Resumable crawl jobs.** Persist the crawl frontier and visited set so an interrupted job continues instead of being marked failed.
3. **Sitemap and recrawl scheduling.** Ingest `sitemap.xml`, honor per-URL recrawl intervals, and send conditional GET headers (`If-Modified-Since`, `ETag`).
4. **Vector index for semantic search.** Replace the linear cosine scan with FAISS or HNSW and measure recall and latency as the collection grows.
5. **Better evaluation.** Grow the corpus and add complete judgments, so BM25, TF-IDF, hybrid, and semantic can be compared on more than 20 queries.
6. **CI and integration tests.** A workflow that runs pytest, Ruff, typecheck, and the benchmark, plus tests against a real PostgreSQL service and a built Docker image.

## Project structure

```
backend/
  app/
    main.py            FastAPI app factory, middleware, static frontend serving
    config.py          Settings (ATLAS_* env vars) and production checks
    database.py        Engine, session factory, migration runner
    models/            Document, CrawlJob, CrawlError, Posting, IndexedTerm, AppSetting, SearchQueryLog
    schemas/           Pydantic request/response models
    api/               health, search, documents, stats, crawl, admin, deps (auth)
    crawler/           crawler, fetcher, robots, safety, extractor, url_utils
    indexing/          tokenizer, text, indexer
    search/            inverted_index, query, bm25, tfidf, engine, semantic
    services/          crawl_service, search_service, analytics_service, index_manager
    middleware/        rate limit, body limit, security headers, request logging
    utils/             JSON logging, token signing and credential helpers
  tests/               pytest suite (166 tests)
  pyproject.toml, uv.lock
frontend/
  src/{components,pages,hooks,services,types,styles}
  index.html, vite.config.ts, package.json, tsconfig.json
benchmarks/            corpus.json, queries.json, run_benchmark.py, results/ (git-ignored)
docs/                  ARCHITECTURE, SEARCH_ALGORITHMS, CRAWLER_DESIGN, API, DEVELOPMENT, SECURITY, screenshots/
scripts/               create_admin_token.py (prints a Bearer token for curl)
start-atlas.bat / start-atlas.ps1   Windows one-click launcher
Dockerfile, docker-compose.yml, .env.example, LICENSE, CONTRIBUTING.md
```

## Documentation

- [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md): modules, request lifecycle, index versioning, database schema, error handling.
- [docs/SEARCH_ALGORITHMS.md](docs/SEARCH_ALGORITHMS.md): analyzer, inverted index, query syntax, BM25/TF-IDF/semantic/hybrid formulas, benchmark details.
- [docs/CRAWLER_DESIGN.md](docs/CRAWLER_DESIGN.md): crawl pipeline, URL rules, robots.txt behavior, safety checks, indexing decisions.
- [docs/API.md](docs/API.md): endpoint reference with request and response examples.
- [docs/DEVELOPMENT.md](docs/DEVELOPMENT.md): setup, scripts, conventions, tests, troubleshooting.
- [docs/SECURITY.md](docs/SECURITY.md): threat model, admin auth, input handling, privacy, deployment checklist.
- [CONTRIBUTING.md](CONTRIBUTING.md): how to run, test, and check the project locally.

## License

MIT. See [LICENSE](LICENSE).
