# API reference

Base URL in development: `http://127.0.0.1:8000` (the Vite dev server proxies the same paths under
`http://127.0.0.1:3000`). All request and response bodies are JSON unless noted. Timestamps are
UTC ISO-8601 strings.

Interactive docs: `/docs` (Swagger UI), `/redoc`, schema at `/openapi.json`.

## Authentication

Public endpoints need no credentials. Admin endpoints accept either:

- `Authorization: Bearer <token>` from `POST /api/admin/login` (valid 12 hours by default), or
- `Authorization: Basic base64(username:password)` with the admin credentials.

Without valid credentials admin endpoints return **401**:

```json
{ "detail": "Administrator authentication required." }
```

Local development login: `admin` / `atlas-local-admin` (from `.env`; change it for any real use).

## Errors and limits

| Status | Body | When |
| --- | --- | --- |
| 400 | `{"detail": "Unbalanced quotes in query."}` | Malformed query: unbalanced `"`, more than 256 characters, more than 16 terms. |
| 401 | `{"detail": "Invalid username or password."}` / `"Administrator authentication required."` | Failed login or missing admin auth. |
| 404 | `{"detail": "Document not found."}` (similar for jobs) | Unknown id. |
| 409 | `{"detail": "Crawl job is not running."}` | Stop requested for a job that is not queued/running. |
| 413 | `{"detail": "Request body is too large."}` | Body above `ATLAS_MAX_REQUEST_BODY_BYTES` (default 65,536 bytes). |
| 422 | `{"detail": "Invalid request.", "errors": [{"field": "...", "message": "..."}]}` | Parameter validation failed. |
| 422 | `{"detail": "Seed URL host 'x' is not in the approved domains for this job."}` | Crawl request violates policy (domain, limits, login URL, credentials in URL). |
| 429 | `{"detail": "Too many requests. Try again shortly."}` + `Retry-After: 60` | Rate limit: 240 requests/min per IP on `/api/*`; login is limited to 10/min. |
| 500 | `{"detail": "Internal server error.", "request_id": "..."}` | Unexpected error; details are only in the server log. |

Hard limits: query ≤ 256 characters and ≤ 16 unique terms; `page` 1..1000; `page_size` ≤ 50;
suggest `q` ≤ 64 characters, `limit` ≤ 20; crawl seeds 1..10 URLs (≤ 2048 chars each),
`allowed_domains` ≤ 20, `max_depth` 0..10, `max_pages` 1..1000 (then clamped by server limits).

Every response carries `X-Request-ID` and `X-Response-Time-Ms` headers.

---

## Health

### `GET /api/health`

```json
{
  "status": "ok",
  "version": "0.1.0",
  "database": "ok",
  "environment": "development",
  "time": "2026-12-30T00:26:16.972843Z",
  "indexed_documents": 12,
  "semantic_backend": "sentence-transformers:sentence-transformers/all-MiniLM-L6-v2"
}
```

## Search

### `GET /api/search`

| Parameter | Type | Default | Notes |
| --- | --- | --- | --- |
| `q` | string | `""` | Query text. Supports `"phrases"`, `-exclusions`, `OR`, `AND`. |
| `mode` | `and` \| `or` | `and` | `and`: every term is required. `or`: any term. An upper-case `OR` in `q` forces OR for that query. |
| `ranking` | `bm25` \| `tfidf` \| `semantic` \| `hybrid` | `bm25` | Ranking function. |
| `page` | int | `1` | 1-based, 1..1000. |
| `page_size` | int | `10` | 1..50. |

Phrase example: `q="inverted index" -ads` requires the exact phrase and excludes documents with
`ads`. See [SEARCH_ALGORITHMS.md](SEARCH_ALGORITHMS.md) for syntax details and formulas.

Example:

```bash
curl -s "http://127.0.0.1:8000/api/search?q=%22inverted+index%22+bm25&mode=and&ranking=bm25&page=1&page_size=5"
```

Response (200):

```json
{
  "query": "\"inverted index\" bm25",
  "mode": "and",
  "ranking": "bm25",
  "results": [
    {
      "id": 2,
      "title": "BM25 Ranking Function",
      "url": "https://benchmark.atlas.invalid/docs/bm25",
      "domain": "benchmark.atlas.invalid",
      "description": "Okapi BM25 scores documents with term frequency saturation and length normalization.",
      "snippet": "BM25 is a ranking function used by many search engines. For each query term, BM25 multiplies the inverse document frequency by a saturated term frequency factor. …",
      "score": 5.284961,
      "highlight_terms": ["inverted", "index", "bm25"],
      "explanation": {
        "algorithm": "bm25",
        "k1": 1.5,
        "b": 0.75,
        "title_boost": 2.5,
        "description_boost": 1.5,
        "phrase_bonus": 1.1,
        "matched_phrases": ["inverted index"],
        "semantic_score": null,
        "semantic_backend": null,
        "terms": [
          {
            "term": "inverted",
            "df": 2,
            "idf": 2.70805,
            "tf_title": 0,
            "tf_description": 1,
            "tf_body": 1,
            "weighted_tf": 2.5,
            "contribution": 1.630929
          }
        ]
      },
      "content_length": 94,
      "indexed_at": "2026-12-30T00:10:01Z",
      "last_crawled_at": "2026-12-30T00:10:01Z"
    }
  ],
  "total_results": 2,
  "page": 1,
  "page_size": 5,
  "total_pages": 1,
  "execution_time_ms": 1.482,
  "pagination": {
    "page": 1,
    "page_size": 5,
    "total_results": 2,
    "total_pages": 1,
    "has_previous": false,
    "has_next": false
  },
  "terms": ["inverted", "index", "bm25"],
  "warning": null,
  "semantic_backend": null,
  "indexed_documents": 28
}
```

(Values shown are illustrative; real numbers depend on the index.)

Field notes:

- `results[].score`: ranking score (BM25, TF-IDF, cosine, or hybrid combined value).
- `explanation.terms[]`: per-term `df`, `idf`, raw field counts, `weighted_tf`, `contribution`.
  `tf_title` / `tf_description` / `tf_body` are 0 when the term is not in that field.
- `explanation.semantic_score` is set for `semantic` and `hybrid`; `semantic_backend` is reported
  at the top level and inside the explanation for those modes.
- `snippet` is plain text (no HTML). `highlight_terms` tells the client what to mark.
- `warning`: `"empty_query"` (blank `q`), `"no_searchable_terms"` (only stopwords/punctuation), or
  `null`. A warning still returns 200 with an empty `results` list.
- `total_results` counts all matches before pagination; `total_pages` is 0 when there are none.
- `execution_time_ms` is the server-side time for the whole search, including the analytics write.
- `indexed_documents` is the number of documents in the index at query time.
- In `semantic` mode, AND/OR term requirements do not apply; results are all documents with
  positive cosine similarity, ordered by similarity.

### `GET /api/suggest`

| Parameter | Type | Default | Notes |
| --- | --- | --- | --- |
| `q` | string | `""` | Partial text; the last token is used as the prefix. |
| `limit` | int | `8` | 1..20. |

Returns index terms that start with the prefix, ordered by document frequency, excluding an exact
match of the prefix:

```json
{ "query": "inv", "suggestions": [{ "term": "inverted", "df": 3 }, { "term": "invite", "df": 1 }] }
```

## Documents

### `GET /api/documents/{document_id}`

Returns the stored document: all summary fields (`id`, `url`, `canonical_url`, `domain`, `title`,
`description`, `http_status`, `crawl_status`, `duplicate_of_id`, `crawl_job_id`, `content_hash`,
`len_title`, `len_description`, `len_body`, `indexed_at`, `last_crawled_at`, `created_at`,
`updated_at`) plus `language`, `published_at`, `modified_at` and the full `content_text`.
404 when unknown.

### `DELETE /api/documents/{document_id}` (admin)

Removes the document from the index (postings and term statistics updated, `index_version` bumped)
and returns `{"deleted": true, "document_id": 3}`. 404 when unknown.

## Statistics

### `GET /api/stats`

Dashboard data computed from the database:

```json
{
  "documents": { "total": 12, "indexed": 10, "duplicates": 1, "domains": 1, "avg_body_tokens": 640.5 },
  "index": { "terms": 802, "postings": 1050, "index_version": 9, "avg_weighted_length": 990.2, "title_boost": 2.5, "description_boost": 1.5 },
  "crawler": { "total_jobs": 3, "running_jobs": 0, "completed_jobs": 2, "stopped_jobs": 1, "failed_jobs": 0, "pages_fetched": 9, "pages_indexed": 6, "pages_failed": 0, "pages_skipped": 3, "last_crawl_at": "2026-12-30T00:31:00Z" },
  "search": {
    "total_queries": 14,
    "queries_today": 14,
    "zero_result_queries": 2,
    "latency": { "avg_ms": 2.1, "p50_ms": 1.4, "p95_ms": 6.8, "max_ms": 9.2, "samples": 14 },
    "top_queries": [{ "query": "inverted index", "count": 2, "avg_results": 1.0 }],
    "recent_searches": [{ "query": "inverted index", "result_count": 1, "latency_ms": 1.2, "mode": "and", "ranking": "bm25", "created_at": "2026-12-30T00:30:00Z" }]
  },
  "domains": [{ "domain": "docs.python.org", "documents": 10 }],
  "recent_documents": [{ "id": 10, "title": "…", "url": "…", "domain": "docs.python.org", "crawl_status": "indexed", "indexed_at": "…", "last_crawled_at": "…" }],
  "recent_jobs": [{ "id": 3, "status": "completed", "seed_urls": ["…"], "pages_fetched": 4, "pages_indexed": 3, "pages_failed": 0, "created_at": "…", "finished_at": "…" }],
  "semantic": { "enabled": true, "requested_model": "sentence-transformers/all-MiniLM-L6-v2", "backend": "sentence-transformers:sentence-transformers/all-MiniLM-L6-v2", "neural": true },
  "analytics_enabled": true,
  "generated_at": "2026-12-30T00:32:00Z"
}
```

(Illustrative values.) `search` values come only from real logged queries; zero when analytics is
disabled or no searches have run.

## Crawl jobs

### `POST /api/crawl/jobs` (admin) — status 201

```json
{
  "seed_urls": ["https://docs.python.org/3/tutorial/index.html"],
  "allowed_domains": ["docs.python.org"],
  "max_depth": 1,
  "max_pages": 4,
  "start": true
}
```

| Field | Type | Default | Notes |
| --- | --- | --- | --- |
| `seed_urls` | string[] | required | 1..10 public http(s) URLs; each must pass the URL policy and be in the job's allowed domains. |
| `allowed_domains` | string[] \| null | `null` | Subset of `ATLAS_ALLOWED_DOMAINS`; `null` means all configured domains. |
| `max_depth` | int | `1` | 0 = seeds only; capped by `ATLAS_CRAWLER_MAX_DEPTH_LIMIT`. |
| `max_pages` | int | `5` | Hard cap on pages fetched; capped by `ATLAS_CRAWLER_MAX_PAGES_LIMIT`. |
| `start` | bool | `true` | Start immediately in the background. |

Returns the created `CrawlJob`:

```json
{
  "id": 4,
  "seed_urls": ["https://docs.python.org/3/tutorial/index.html"],
  "allowed_domains": ["docs.python.org"],
  "max_depth": 1,
  "max_pages": 4,
  "status": "queued",
  "pages_fetched": 0, "pages_indexed": 0, "pages_unchanged": 0,
  "pages_duplicate": 0, "pages_skipped": 0, "pages_failed": 0,
  "progress_percent": 0.0,
  "current_url": null,
  "message": null,
  "created_by": "admin",
  "created_at": "2026-12-30T00:30:00Z",
  "started_at": null,
  "finished_at": null
}
```

`status` is one of `queued`, `running`, `completed`, `stopped`, `failed`. While running, poll the
job and show `progress_percent` (`pages_fetched / max_pages`).

Rejections (422): seed outside the approved domains, `allowed_domains` containing a domain not
approved on the server, limits above server maximums, login/account/cart-like seed URLs, URLs with
embedded credentials, non-http(s) schemes, private/loopback hosts.

### `GET /api/crawl/jobs?limit=20&offset=0`

`limit` 1..100, `offset` ≥ 0. Returns `{"jobs": [CrawlJob, ...], "total": N}` newest first.

### `GET /api/crawl/jobs/{job_id}`

One `CrawlJob`. 404 when unknown.

### `GET /api/crawl/jobs/{job_id}/errors?limit=100`

`limit` 1..500. Returns `{"job_id": 4, "errors": [...], "total": N}` — at most 200 errors are kept
per job:

```json
{
  "id": 11,
  "job_id": 4,
  "url": "https://docs.python.org/3/tutorial/classes.html",
  "error_type": "skipped",
  "message": "Page is larger than the 2000000-byte limit.",
  "status_code": null,
  "created_at": "2026-12-30T00:31:02Z"
}
```

`error_type` examples: `robots_disallowed`, `too_large`, `unsupported_content_type`,
`blocked_by_policy`, `robots_unavailable`, `http_error`, `timeout`, `network_error`,
`too_many_redirects`, `index_error`.

### `POST /api/crawl/jobs/{job_id}/stop` (admin)

Asks a queued/running job to stop and waits briefly. Returns the updated job with status
`stopped`. 404 unknown id; 409 when the job is not running.

## Admin

### `POST /api/admin/login`

```json
{ "username": "admin", "password": "atlas-local-admin" }
```

200:

```json
{ "token": "v1.eyJzdWIiOiJhZG1pbiIsImV4cCI6MTc5ODY2...,", "token_type": "bearer", "expires_at": 1798660000, "username": "admin" }
```

401 with `{"detail": "Invalid username or password."}` on bad credentials (after a 300 ms delay).

### `GET /api/admin/session` (admin)

`{"username": "admin", "expires_at": 1798660000}` — check whether a stored token is still valid.

### `GET /api/admin/domains` (admin)

```json
{
  "allowed_domains": ["example.com", "www.example.com", "docs.python.org", "www.iana.org", "iana.org"],
  "max_pages_limit": 200,
  "max_depth_limit": 4,
  "crawler_user_agent": "AtlasSearchBot/0.1 (+https://github.com/AlbyFrr/atlas-search; independent research crawler)"
}
```

### `POST /api/admin/index/rebuild` (admin)

Rebuilds all postings from the stored documents:

```json
{
  "documents": 12,
  "indexed": 11,
  "duplicates": 1,
  "terms": 802,
  "postings": 1050,
  "duration_ms": 41.7,
  "message": "Rebuilt the index from 12 stored document(s)."
}
```

## Quick curl session

```bash
B=http://127.0.0.1:8000
token=$(curl -s -X POST $B/api/admin/login -H 'Content-Type: application/json' \
  -d '{"username":"admin","password":"atlas-local-admin"}' | sed -n 's/.*"token":"\([^"]*\)".*/\1/p')

curl -s -X POST $B/api/crawl/jobs -H "Authorization: Bearer $token" \
  -H 'Content-Type: application/json' \
  -d '{"seed_urls":["https://docs.python.org/3/tutorial/index.html"],"allowed_domains":["docs.python.org"],"max_depth":1,"max_pages":4}'

curl -s "$B/api/search?q=python&mode=or&ranking=bm25&page_size=5"
curl -s "$B/api/search?q=python&mode=or&ranking=hybrid&page=2&page_size=2"
curl -s "$B/api/stats"
```

`scripts/create_admin_token.py` prints a Bearer token for curl without calling the login route.
