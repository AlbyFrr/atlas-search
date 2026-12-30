# Security

Atlas Search handles untrusted web content on the crawler side and protects a small set of admin
actions on the API side. This document lists what is implemented and what is out of scope.

## Threat model (what we defend against)

1. A crawl request that tries to reach internal services, cloud metadata, localhost or non-approved
   domains (SSRF).
2. A crawled page that tries to inject scripts or markup into the UI (stored XSS).
3. Guessing the admin password or reusing a stolen token.
4. Abuse of the public API: oversized requests, long queries, request floods.
5. Leaking secrets or internals in errors, logs or the frontend bundle.

## Out of scope

- Public user accounts, sign-up, per-user search history or multi-tenant access control.
- DDoS protection at network level (put a reverse proxy / CDN in front for public deployments).
- Malware analysis of downloaded content (only HTML is read, stored as plain text).
- Encryption at rest.

## Controls

### Crawler (SSRF and politeness)

- **Scheme and shape**: only `http` and `https`; no URLs with credentials (`user:pass@host`), no
  control characters or whitespace, ports 80/443 only (unless private addresses are explicitly
  enabled for local tests).
- **Domain allowlist**: `ATLAS_ALLOWED_DOMAINS` is the outer boundary; a job may only use a subset.
  Seeds, links, redirect targets and robots.txt fetches are all checked against it. Hosts are
  compared case-insensitively after stripping a trailing dot; a `www.` prefix is accepted only
  when the bare domain is itself on the list.
- **IP checks**: the host is resolved through a resolver hook and every returned address must be
  public. Loopback, private, link-local (including `169.254.169.254`), multicast, reserved and
  unspecified ranges are rejected. This runs for each redirect hop, closing DNS-rebinding and
  open-redirect tricks.
- **Redirects**: not followed automatically by HTTPX; handled by the fetcher, maximum 5 hops, each
  hop validated again.
- **robots.txt**: obeyed; fail closed when the file cannot be fetched (401/403/429/5xx/network
  error). This can reduce coverage, but never bypasses a site's wishes.
- **Sensitive paths**: login, account, admin, cart, checkout, session-like URLs and non-HTML file
  extensions are skipped before a request is made.
- **Resource limits**: request timeout 10 s, page body ≤ 2 MB (streamed and cut off), max
  concurrency 4, per-domain rate 1 req/s, job limits `max_pages` and `max_depth` bounded by
  `ATLAS_CRAWLER_MAX_PAGES_LIMIT` (200) and `ATLAS_CRAWLER_MAX_DEPTH_LIMIT` (4).
- **Honest identification**: every request carries `ATLAS_CRAWLER_USER_AGENT` with a contact URL.

### Admin authentication and authorization

- **Credentials** live only in server settings (`ATLAS_ADMIN_USERNAME`, `ATLAS_ADMIN_PASSWORD`)
  and are never sent to the browser bundle. Login is `POST /api/admin/login`.
- **Constant-time comparison** (`hmac.compare_digest`) for username and password.
- **Login brute-force slowdown**: failed logins wait 300 ms, are logged with a pseudonymous client
  hash, and share the login rate limit of 10 requests per minute per IP.
- **Tokens**: `v1.<base64url(payload)>.<base64url(HMAC-SHA256)>`, payload `{sub, exp, jti}`,
  default lifetime 12 h (`ATLAS_ADMIN_TOKEN_TTL_SECONDS`). Signature is checked in constant time;
  expiry and subject are re-checked on every request.
- **HTTP Basic** is also accepted on admin endpoints for curl users.
- **Protected endpoints**: create/stop crawl job, delete document, index rebuild, admin session
  info and domain list. Public endpoints are read-only: search, suggest, stats, document details,
  crawl job status and errors.
- **Frontend token storage**: `sessionStorage` (cleared when the tab closes), sent only as an
  `Authorization: Bearer` header, removed on 401 or sign-out.
- **Production startup checks**: with `ATLAS_ENV=production` the app refuses to start if the admin
  password is still the default, if `ATLAS_SECRET_KEY` is the default or shorter than 24
  characters, or if private-address crawling is enabled.

> The default local credentials (`admin` / `atlas-local-admin`) are a development convenience, not
> a secret. Change `ATLAS_ADMIN_PASSWORD` and `ATLAS_SECRET_KEY` before exposing the app anywhere.

### Input handling and output encoding

- **Search input**: max 256 characters, max 16 terms, validated `mode` and `ranking` enums,
  `page` 1..1000, `page_size` 1..50. All database access goes through SQLAlchemy bound parameters
  (no string-built SQL; `LIKE` patterns escape `%` and `_` in suggestion input).
- **Query errors** return a specific 400 message; validation errors return 422 with a generic
  `detail` and field-level `errors` (without echoing full input).
- **No HTML generation from content**: snippets are plain text. The React frontend renders text as
  text nodes and highlights by wrapping matched terms in `<mark>` — no `dangerouslySetInnerHTML`
  anywhere. Crawled titles/descriptions cannot become markup.
- **Request body limit**: `ATLAS_MAX_REQUEST_BODY_BYTES` (default 64 KB). Larger requests get 413
  before parsing.
- **Crawl request validation**: seed list 1..10 URLs, each ≤ 2048 characters; allowed domains ≤ 20;
  `max_depth` 0..10 and `max_pages` 1..1000 at the schema level, then clamped to the configured
  limits and allowlist; policy violations return 422.

### Transport, headers and CORS

- **CORS**: allowlist from `ATLAS_CORS_ORIGINS` (defaults are localhost dev origins). No wildcard
  with credentials.
- **Security headers** on every response: `X-Content-Type-Options: nosniff`,
  `X-Frame-Options: DENY`, `Referrer-Policy: strict-origin-when-cross-origin`, a restrictive
  `Permissions-Policy`, `Cross-Origin-Opener-Policy: same-origin`, and `Content-Security-Policy`
  (`default-src 'self'`, styles `'self' 'unsafe-inline'`, images `'self' data:`, `frame-ancestors
  'none'`). HSTS is left to the TLS-terminating proxy (the app itself serves plain HTTP).
- **Rate limiting**: `ATLAS_RATE_LIMIT_PER_MINUTE` (default 240) per client IP on `/api/*`, fixed
  one-minute window, 429 with `Retry-After`. The login route has its own 10/min limit.
- **Error responses**: unexpected errors log the traceback with the request id server-side and
  return `{"detail": "Internal server error."}`. Stack traces and SQL errors are never sent to
  clients.

### Privacy and logging

- **Analytics**: search queries are logged (query text, mode, ranking, result count, latency, page)
  when `ATLAS_ANALYTICS_ENABLED=true`. The client IP is **not** stored; a 16-hex-character HMAC of
  the IP keyed with `ATLAS_SECRET_KEY` is used to count clicks. Set the flag to `false` to disable
  query logging.
- **Logs**: structured JSON lines with timestamp, level, logger, message, request id, method,
  path, status and duration. Admin logins (success and failure) are logged with the hashed client
  id, never the password or token. Request bodies are not logged.
- **Secrets**: `.env` is git-ignored; `.env.example` contains only placeholder values. Rotate
  `ATLAS_SECRET_KEY` to invalidate all admin tokens.

## Deployment checklist

- [ ] Set strong `ATLAS_ADMIN_PASSWORD` and random `ATLAS_SECRET_KEY` (32+ characters).
- [ ] `ATLAS_ENV=production`.
- [ ] Keep `ATLAS_CRAWLER_ALLOW_PRIVATE_ADDRESSES=false`; restrict `ATLAS_ALLOWED_DOMAINS`.
- [ ] Set `ATLAS_CORS_ORIGINS` to the real frontend origin only.
- [ ] Serve behind HTTPS (reverse proxy); add HSTS there.
- [ ] Protect `/api/admin/*` and `/docs` at the proxy if the instance is public, or disable docs.
- [ ] Persist and back up the database file or database server; review analytics retention.
- [ ] Consider setting `ATLAS_ANALYTICS_ENABLED=false` on shared or public instances.

## Reporting a problem

This is a personal/educational project by Alby. If you find a security problem, open a private
report or issue with reproduction steps rather than a public exploit post.
