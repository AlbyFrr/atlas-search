# Crawler design

Atlas Search crawls only sites its operator has approved. The crawler is built to be predictable,
polite and hard to trick into touching anything it should not.

## Goals

1. Fetch public HTML pages from approved domains, starting at seed URLs, breadth first.
2. Never request a URL outside the policy — including robots.txt, links, and redirect targets.
3. Be polite: honest User-Agent, per-domain rate limit, robots.txt, bounded concurrency and page
   size, timeouts.
4. Record what happened: counters on the job and a row per skipped or failed URL.

## Pipeline

```
 seed URLs ─▶ validate (scheme, credentials, port, allowlist, sensitive path)
           ─▶ normalize URL ─▶ queue (BFS by depth, visited set)
                                 │
                 ┌───────────────▼───────────────┐
                 │ worker tasks (max_concurrency)│
                 └───────────────┬───────────────┘
                                 │  per-domain rate limiter (requests_per_second)
                                 ▼
   Fetcher: SSRF check → DNS resolve + check → GET (UA, timeout, size cap)
            → validate each redirect hop → read up to max_page_bytes → content-type check
                                 │
                                 ▼
   Extract: BeautifulSoup → title, meta description, main text (boilerplate removed), links
                                 │
                                 ▼
   URL filter for links: normalize, drop non-http(s)/sensitive/off-domain/visited
                                 │
                                 ▼
   Index: hash content → duplicate? → unchanged? → new/updated document + postings
```

### URL utilities (`crawler/url_utils.py`)

- `normalize_url`: lowercases scheme/host, strips default ports (`:80`, `:443`), removes
  fragments, removes tracking parameters (`utm_*`, `fbclid`, `gclid`, ...), sorts remaining query
  parameters, drops empty query, removes trailing slash on non-root paths, keeps path case.
- `is_crawlable_url_shape`: only `http`/`https`, no username/password, no whitespace/control
  characters, port 80/443/null (with an exception for local tests), host present.
- `is_likely_sensitive_url`: paths containing login/signin/logout/account/settings/checkout/cart/
  admin/session-destroy-like words, or common non-HTML file extensions (images, video, archives,
  office documents, binaries) are skipped before any request.
- `url_key`: the dedupe key used in the visited set (normalized URL without fragment).
- `resolve_link`: `urljoin` against the page URL, then normalize.

### Safety (`crawler/safety.py`)

Checked for seeds, every link, every redirect hop and for robots.txt fetches:

- The host must be in the job's allowed domains (which must be a subset of the configured
  `ATLAS_ALLOWED_DOMAINS`). A leading `www.` may be dropped only if the bare domain is itself
  approved; otherwise the exact host must match. Subdomains are matched against the allowlist
  entry that contains them (`docs.python.org` allows `docs.python.org`, not `evil.com`).
- No private, loopback, link-local, multicast, reserved or unspecified IP addresses. The host is
  resolved through an injectable resolver and **every** returned address is checked, so DNS
  rebinding to `127.0.0.1` or `169.254.169.254` is rejected. Tests inject a fake resolver and
  fake HTTP transport.
- `ATLAS_CRAWLER_ALLOW_PRIVATE_ADDRESSES=true` relaxes the IP check for local tests only; the
  server refuses to start with it in production.
- Redirects are followed only up to 5 hops and each hop is re-checked against the policy.
- Request bodies are never sent; the crawler only performs GET requests.

### robots.txt (`crawler/robots.py`)

- Fetched once per origin and cached for the run; parsed with a small parser for `User-agent`,
  `Allow`, `Disallow` and `Crawl-delay` groups (longest-match rule, wildcard `*` and `$` support).
- The crawler selects the group for the product token `AtlasSearchBot`, falling back to `*`.
- Behaviour: 2xx and 4xx — the file is usable (on 404, everything is allowed). 401, 403, 429,
  5xx, timeouts and network errors — the crawler **does not crawl that origin** (fails closed).
- A `Disallow: /` blocks the whole site; a disallowed path is recorded as a skipped URL
  (`robots_disallowed`) and not fetched.
- `Crawl-delay` is recorded but Atlas Search uses a fixed per-domain rate (`ATLAS_CRAWLER_REQUESTS_PER_SECOND`)
  which is the stricter of the two only when the delay is shorter; the delay value is not yet
  enforced as a separate timer (see README Limitations).

### Fetching (`crawler/fetcher.py`)

- `httpx.AsyncClient` with `follow_redirects=False` so that redirects are validated hop by hop.
- `User-Agent` is `ATLAS_CRAWLER_USER_AGENT` (honest identification with a contact URL).
- Timeout per request (`ATLAS_CRAWLER_TIMEOUT_SECONDS`, default 10 s).
- Responses are streamed and the body is read up to `ATLAS_CRAWLER_MAX_PAGE_BYTES` (default 2 MB).
  If the `Content-Length` header or the streamed bytes exceed the limit, the page is skipped with
  `too_large`.
- Only `text/html` and `application/xhtml+xml` are extracted; other content types are skipped
  (`unsupported_content_type`). The charset comes from the header or `<meta charset>`.
- Fetch failures are classified: `timeout`, `network_error`, `too_many_redirects`, `http_error`
  (with status), `blocked_by_policy`, `robots_unavailable`, `too_large`, `unsupported_content_type`.

### Extraction (`crawler/extractor.py`)

- BeautifulSoup with the stdlib `html.parser`.
- Removes scripts, styles, templates, `noscript`, `svg`, `iframe`, `form`, `nav`, `footer`,
  `header`, `aside` once the main content is chosen.
- Chooses the main content container by preference: `main`, `article`, then the element with the
  largest text mass; falls back to `<body>`.
- Reads `<title>`, `meta[name=description]` or `og:description`, and optional
  `article:published_time` / `article:modified_time` / `<meta name=language>`.
- Normalizes whitespace and drops empty blocks; extracts links from `<a href>` (absolute,
  normalized, deduplicated), and returns them with the final (post-redirect) page URL as base.
- HTML entities are decoded by the parser; scripts and hidden text are not extracted.

### Scheduler (`crawler/crawler.py`)

- A deque of `(url, depth)`; links are enqueued only when `depth < max_depth` and the page count
  has not reached `max_pages`.
- `max_pages` caps pages fetched (skips and failures count toward the fetch budget so a job can
  never run forever).
- Workers pull from the queue; a per-domain rate limiter spaces requests to one host.
- Stop signal (`asyncio.Event`) is checked between pages; a stop marks the job `stopped` with the
  counters reached so far.
- Each outcome updates exactly one counter: `pages_indexed` (new or updated), `pages_unchanged`
  (same content hash), `pages_duplicate` (same content as another URL), `pages_skipped`,
  `pages_failed`, and `pages_fetched` for every completed fetch attempt.

### Indexing decisions

| Situation | Action |
| --- | --- |
| New URL, new content hash | Insert document, postings and `indexed_terms`; bump `index_version`. |
| Known URL, same hash | Update `last_crawled_at` only (`pages_unchanged`). |
| New URL, hash already used by another document | Record as duplicate (`duplicate_of_id`, `crawl_status=duplicate`), do not index. |
| Known URL, different hash | Replace fields, delete old postings, write new ones; bump `index_version`. |

## Configuration reference (crawler)

| Setting | Default | Effect |
| --- | --- | --- |
| `ATLAS_ALLOWED_DOMAINS` | 5 example/docs hosts | The only domains allowed in any job. |
| `ATLAS_CRAWLER_USER_AGENT` | `AtlasSearchBot/0.1 (...)` | Sent on every request. |
| `ATLAS_CRAWLER_TIMEOUT_SECONDS` | `10` | Per-request timeout. |
| `ATLAS_CRAWLER_MAX_CONCURRENCY` | `4` | Parallel requests. |
| `ATLAS_CRAWLER_REQUESTS_PER_SECOND` | `1.0` | Per-domain rate. |
| `ATLAS_CRAWLER_MAX_PAGES_LIMIT` | `200` | Upper bound for `max_pages` in a job. |
| `ATLAS_CRAWLER_MAX_DEPTH_LIMIT` | `4` | Upper bound for `max_depth` in a job. |
| `ATLAS_CRAWLER_MAX_PAGE_BYTES` | `2000000` | Body size cap. |
| `ATLAS_CRAWLER_ALLOW_PRIVATE_ADDRESSES` | `false` | Test-only override; forbidden in production. |

## What the crawler deliberately does not do

- No JavaScript execution (pages that render content client-side produce little or no text).
- No form submission, login flows, paywall bypass or anti-bot evasion.
- No sitemap ingestion or recrawl scheduling yet.
- Does not send conditional GET headers (`If-Modified-Since`/`ETag`); change detection is by
  content hash after download.
- No persisted frontier: a job interrupted by a restart is marked failed; start a new job.
