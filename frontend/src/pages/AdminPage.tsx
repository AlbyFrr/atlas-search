import {
  AlertTriangle,
  Check,
  ChevronDown,
  Database,
  FileWarning,
  KeyRound,
  Loader2,
  LogOut,
  Play,
  RefreshCw,
  RotateCcw,
  ShieldCheck,
  Square,
} from "lucide-react";
import { useCallback, useEffect, useState, type FormEvent } from "react";
import StatusBadge from "../components/StatusBadge";
import { ApiError, api } from "../services/api";
import { formatDateTime, formatMs, formatNumber, shortUrl } from "../services/format";
import type {
  AdminSessionInfo,
  AllowedDomainsResponse,
  CrawlErrorList,
  CrawlJob,
  StatsResponse,
} from "../types/api";

interface AdminSession {
  token: string;
  username: string;
  expiresAt: number;
}

const TOKEN_KEY = "atlas.admin.session";

function loadSession(): AdminSession | null {
  try {
    const raw = window.sessionStorage.getItem(TOKEN_KEY);
    if (!raw) return null;
    const parsed = JSON.parse(raw) as AdminSession;
    if (!parsed.token || !parsed.username || parsed.expiresAt * 1000 < Date.now()) {
      window.sessionStorage.removeItem(TOKEN_KEY);
      return null;
    }
    return parsed;
  } catch {
    return null;
  }
}

function storeSession(session: AdminSession | null) {
  try {
    if (session) window.sessionStorage.setItem(TOKEN_KEY, JSON.stringify(session));
    else window.sessionStorage.removeItem(TOKEN_KEY);
  } catch {
    // Storage can be unavailable (private mode); the session then lasts for this page only.
  }
}

// ------------------------------------------------------------------ login card
function LoginCard({ onLogin }: { onLogin: (session: AdminSession) => void }) {
  const [username, setUsername] = useState("");
  const [password, setPassword] = useState("");
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const handleSubmit = async (event: FormEvent) => {
    event.preventDefault();
    if (!username.trim() || !password) {
      setError("Enter the administrator username and password.");
      return;
    }
    setSubmitting(true);
    setError(null);
    try {
      const response = await api.login(username.trim(), password);
      const session: AdminSession = {
        token: response.token,
        username: response.username,
        expiresAt: response.expires_at,
      };
      storeSession(session);
      onLogin(session);
      setPassword("");
    } catch (caught) {
      setError(caught instanceof Error ? caught.message : "Login failed.");
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <div className="mx-auto flex w-full max-w-md flex-col px-4 pt-14 pb-8 sm:px-6">
      <div className="surface p-6 sm:p-8">
        <span className="grid h-11 w-11 place-items-center rounded-xl border border-accent-400/25 bg-accent-400/10 text-accent-300">
          <KeyRound className="h-5 w-5" aria-hidden="true" />
        </span>
        <h1 className="mt-4 text-2xl font-semibold tracking-tight text-mist-50">Admin sign in</h1>
        <p className="mt-1.5 text-sm leading-relaxed text-mist-400">
          Crawl jobs, index rebuilds and the approved-domain list need an administrator session.
          Credentials are checked by the API and are not part of the frontend build.
        </p>

        <form className="mt-6 space-y-4" onSubmit={handleSubmit} noValidate>
          <div>
            <label htmlFor="admin-username" className="label">
              Username
            </label>
            <input
              id="admin-username"
              className="input"
              autoComplete="username"
              value={username}
              onChange={(event) => setUsername(event.target.value)}
              placeholder="admin"
              maxLength={64}
            />
          </div>
          <div>
            <label htmlFor="admin-password" className="label">
              Password
            </label>
            <input
              id="admin-password"
              className="input"
              type="password"
              autoComplete="current-password"
              value={password}
              onChange={(event) => setPassword(event.target.value)}
              placeholder="••••••••••••"
              maxLength={256}
            />
          </div>
          {error && (
            <p
              role="alert"
              className="flex items-start gap-2 rounded-lg border border-danger-400/25 bg-danger-500/10 px-3 py-2 text-sm text-danger-300"
            >
              <AlertTriangle className="mt-0.5 h-4 w-4 shrink-0" aria-hidden="true" />
              {error}
            </p>
          )}
          <button type="submit" className="btn-primary w-full py-2.5" disabled={submitting}>
            {submitting ? (
              <Loader2 className="h-4 w-4 animate-spin" aria-hidden="true" />
            ) : (
              <ShieldCheck className="h-4 w-4" aria-hidden="true" />
            )}
            Sign in
          </button>
        </form>

        <p className="mt-5 rounded-lg border border-white/10 bg-white/4 px-3 py-2.5 text-xs leading-relaxed text-mist-500">
          Local development default: <code className="font-mono text-mist-300">admin</code> /{" "}
          <code className="font-mono text-mist-300">atlas-local-admin</code>. Change{" "}
          <code className="font-mono text-mist-300">ATLAS_ADMIN_PASSWORD</code> in{" "}
          <code className="font-mono text-mist-300">.env</code> before exposing the API.
        </p>
      </div>
    </div>
  );
}

// -------------------------------------------------------------------- job card
interface ErrorState {
  loading: boolean;
  data?: CrawlErrorList;
  error?: string;
}

function JobCard({
  job,
  stopping,
  errorState,
  errorsOpen,
  onStop,
  onToggleErrors,
}: {
  job: CrawlJob;
  stopping: boolean;
  errorState: ErrorState | undefined;
  errorsOpen: boolean;
  onStop: (jobId: number) => void;
  onToggleErrors: (jobId: number) => void;
}) {
  const active = job.status === "running" || job.status === "queued";
  const counters = [
    { label: "Fetched", value: job.pages_fetched, tone: "text-mist-100" },
    { label: "Indexed", value: job.pages_indexed, tone: "text-signal-300" },
    { label: "Unchanged", value: job.pages_unchanged, tone: "text-mist-300" },
    { label: "Duplicate", value: job.pages_duplicate, tone: "text-mist-300" },
    { label: "Skipped", value: job.pages_skipped, tone: "text-mist-300" },
    { label: "Failed", value: job.pages_failed, tone: "text-danger-300" },
  ];
  const canListErrors = job.pages_failed + job.pages_skipped > 0 || errorsOpen;

  return (
    <li className="rounded-xl border border-white/10 bg-ink-900/60 p-4">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="flex items-center gap-2.5">
          <span className="font-mono text-sm font-semibold text-mist-100">#{job.id}</span>
          <StatusBadge status={job.status} />
          {job.created_by && <span className="text-xs text-mist-500">by {job.created_by}</span>}
        </div>
        <span className="font-mono text-xs text-mist-500">{formatDateTime(job.created_at)}</span>
      </div>

      <p className="mt-2 truncate font-mono text-xs text-mist-300" title={job.seed_urls.join("\n")}>
        {job.seed_urls.join(", ")}
      </p>
      <p className="mt-1 text-[11px] text-mist-500">
        depth ≤ {job.max_depth} · page cap {job.max_pages} · domains: {job.allowed_domains.join(", ")}
      </p>

      <div className="mt-3 grid grid-cols-3 gap-2 sm:grid-cols-6">
        {counters.map((counter) => (
          <div key={counter.label} className="rounded-lg border border-white/5 bg-white/3 px-2.5 py-1.5">
            <p className="text-[10px] tracking-wider text-mist-500 uppercase">{counter.label}</p>
            <p className={`font-mono text-base font-semibold ${counter.tone}`}>{counter.value}</p>
          </div>
        ))}
      </div>

      <div className="mt-3">
        <div className="flex items-center justify-between text-[11px] text-mist-500">
          <span>Progress</span>
          <span className="font-mono">{job.progress_percent.toFixed(1)}%</span>
        </div>
        <div
          className="mt-1 h-1.5 overflow-hidden rounded-full bg-white/5"
          role="progressbar"
          aria-valuemin={0}
          aria-valuemax={100}
          aria-valuenow={Math.round(job.progress_percent)}
          aria-label={`Crawl job ${job.id} progress`}
        >
          <div
            className={[
              "h-full rounded-full transition-all duration-500",
              job.status === "failed"
                ? "bg-danger-400"
                : job.status === "completed"
                  ? "bg-linear-to-r from-signal-500 to-signal-300"
                  : "bg-linear-to-r from-accent-500 to-accent-300",
            ].join(" ")}
            style={{ width: `${Math.max(job.pages_fetched > 0 ? 4 : 0, job.progress_percent)}%` }}
          />
        </div>
      </div>

      {job.current_url && active && (
        <p className="mt-2 truncate font-mono text-[11px] text-accent-200/90" title={job.current_url}>
          → {shortUrl(job.current_url)}
        </p>
      )}
      {job.message && <p className="mt-2 text-xs text-mist-400">{job.message}</p>}

      <div className="mt-3 flex flex-wrap items-center gap-2">
        {active && (
          <button
            type="button"
            className="btn-danger px-3 py-1.5 text-xs"
            disabled={stopping}
            onClick={() => onStop(job.id)}
          >
            {stopping ? (
              <Loader2 className="h-3.5 w-3.5 animate-spin" aria-hidden="true" />
            ) : (
              <Square className="h-3.5 w-3.5" aria-hidden="true" />
            )}
            Stop job
          </button>
        )}
        {canListErrors && (
          <button
            type="button"
            className="btn-ghost px-3 py-1.5 text-xs"
            aria-expanded={errorsOpen}
            onClick={() => onToggleErrors(job.id)}
          >
            <FileWarning className="h-3.5 w-3.5" aria-hidden="true" />
            {errorsOpen ? "Hide errors" : "View crawl errors"}
            <ChevronDown
              className={`h-3.5 w-3.5 transition-transform ${errorsOpen ? "rotate-180" : ""}`}
              aria-hidden="true"
            />
          </button>
        )}
        {job.finished_at && (
          <span className="ml-auto font-mono text-[11px] text-mist-500">
            finished {formatDateTime(job.finished_at)}
          </span>
        )}
      </div>

      {errorsOpen && (
        <div className="mt-3 rounded-lg border border-white/10 bg-ink-950/60 p-3">
          {errorState?.loading && (
            <p className="text-xs text-mist-400" role="status">
              Loading crawl errors…
            </p>
          )}
          {errorState?.error && <p className="text-xs text-danger-300">{errorState.error}</p>}
          {errorState?.data && errorState.data.errors.length === 0 && (
            <p className="text-xs text-mist-500">No errors were recorded for this job.</p>
          )}
          {errorState?.data && errorState.data.errors.length > 0 && (
            <ul className="max-h-64 space-y-2 overflow-y-auto pr-1">
              {errorState.data.errors.map((error) => (
                <li key={error.id} className="text-xs">
                  <div className="flex flex-wrap items-center gap-2">
                    <span className="chip border-danger-400/25 bg-danger-500/10 text-danger-300">
                      {error.error_type}
                      {error.status_code ? ` · HTTP ${error.status_code}` : ""}
                    </span>
                    <span className="truncate font-mono text-mist-300" title={error.url}>
                      {shortUrl(error.url)}
                    </span>
                  </div>
                  <p className="mt-1 text-mist-500">{error.message}</p>
                </li>
              ))}
            </ul>
          )}
          {errorState?.data && errorState.data.total > errorState.data.errors.length && (
            <p className="mt-2 text-[11px] text-mist-500">
              Showing {errorState.data.errors.length} of {errorState.data.total} recorded issues.
            </p>
          )}
        </div>
      )}
    </li>
  );
}

// -------------------------------------------------------------------- dashboard
function Dashboard({
  session,
  sessionInfo,
  onSignOut,
  onExpired,
}: {
  session: AdminSession;
  sessionInfo: AdminSessionInfo | null;
  onSignOut: () => void;
  onExpired: () => void;
}) {
  const token = session.token;
  const [config, setConfig] = useState<AllowedDomainsResponse | null>(null);
  const [configError, setConfigError] = useState<string | null>(null);
  const [selectedDomains, setSelectedDomains] = useState<Set<string>>(new Set());
  const [jobs, setJobs] = useState<CrawlJob[]>([]);
  const [jobsTotal, setJobsTotal] = useState(0);
  const [jobsError, setJobsError] = useState<string | null>(null);
  const [stats, setStats] = useState<StatsResponse | null>(null);
  const [errorStates, setErrorStates] = useState<Record<number, ErrorState>>({});
  const [openErrorsJob, setOpenErrorsJob] = useState<number | null>(null);
  const [stoppingId, setStoppingId] = useState<number | null>(null);

  const [seedText, setSeedText] = useState("https://docs.python.org/3/tutorial/index.html");
  const [maxDepth, setMaxDepth] = useState("1");
  const [maxPages, setMaxPages] = useState("5");
  const [formError, setFormError] = useState<string | null>(null);
  const [formNotice, setFormNotice] = useState<string | null>(null);
  const [submitting, setSubmitting] = useState(false);

  const [rebuilding, setRebuilding] = useState(false);
  const [rebuildNotice, setRebuildNotice] = useState<string | null>(null);
  const [rebuildError, setRebuildError] = useState<string | null>(null);

  const checkAuth = useCallback(
    (caught: unknown): boolean => {
      if (caught instanceof ApiError && caught.status === 401) {
        onExpired();
        return true;
      }
      return false;
    },
    [onExpired],
  );

  const refreshJobs = useCallback(async () => {
    try {
      const data = await api.listJobs(15, 0);
      setJobs(data.jobs);
      setJobsTotal(data.total);
      setJobsError(null);
    } catch (caught) {
      if (!checkAuth(caught)) {
        setJobsError(caught instanceof Error ? caught.message : "Could not load crawl jobs.");
      }
    }
  }, [checkAuth]);

  const refreshStats = useCallback(async () => {
    try {
      setStats(await api.stats());
    } catch {
      // The index panel keeps its last known values.
    }
  }, []);

  useEffect(() => {
    const controller = new AbortController();
    api
      .adminDomains(token, controller.signal)
      .then((data) => {
        setConfig(data);
        setConfigError(null);
        setSelectedDomains(new Set(data.allowed_domains));
      })
      .catch((caught: unknown) => {
        if (caught instanceof DOMException && caught.name === "AbortError") return;
        if (!checkAuth(caught)) {
          setConfigError(caught instanceof Error ? caught.message : "Could not load domains.");
        }
      });
    api
      .stats(controller.signal)
      .then(setStats)
      .catch(() => undefined);
    void refreshJobs();
    return () => controller.abort();
  }, [token, checkAuth, refreshJobs]);

  const hasActiveJobs = jobs.some((job) => job.status === "running" || job.status === "queued");
  useEffect(() => {
    if (!hasActiveJobs) return;
    const timer = window.setInterval(() => {
      void refreshJobs();
      void refreshStats();
    }, 1500);
    return () => window.clearInterval(timer);
  }, [hasActiveJobs, refreshJobs, refreshStats]);

  const toggleDomain = (domain: string) => {
    setSelectedDomains((current) => {
      const next = new Set(current);
      if (next.has(domain)) next.delete(domain);
      else next.add(domain);
      return next;
    });
  };

  const handleStartCrawl = async (event: FormEvent) => {
    event.preventDefault();
    setFormError(null);
    setFormNotice(null);
    const seeds = seedText
      .split(/[\n,]+/)
      .map((value) => value.trim())
      .filter(Boolean);
    if (seeds.length === 0) {
      setFormError("Add at least one seed URL.");
      return;
    }
    if (selectedDomains.size === 0) {
      setFormError("Select at least one approved domain for this crawl.");
      return;
    }
    const depth = Number.parseInt(maxDepth, 10);
    const pages = Number.parseInt(maxPages, 10);
    if (!Number.isFinite(depth) || depth < 0) {
      setFormError("Max depth must be 0 or more.");
      return;
    }
    if (!Number.isFinite(pages) || pages < 1) {
      setFormError("Max pages must be 1 or more.");
      return;
    }
    setSubmitting(true);
    try {
      const allowed = config
        ? config.allowed_domains.filter((domain) => selectedDomains.has(domain))
        : [...selectedDomains];
      const job = await api.createJob(token, {
        seed_urls: seeds,
        allowed_domains: allowed,
        max_depth: depth,
        max_pages: pages,
        start: true,
      });
      setFormNotice(`Crawl job #${job.id} started. Progress appears below.`);
      await refreshJobs();
      void refreshStats();
    } catch (caught) {
      if (!checkAuth(caught)) {
        setFormError(caught instanceof Error ? caught.message : "Could not start the crawl.");
      }
    } finally {
      setSubmitting(false);
    }
  };

  const handleStop = async (jobId: number) => {
    setStoppingId(jobId);
    setJobsError(null);
    try {
      await api.stopJob(token, jobId);
      await refreshJobs();
      void refreshStats();
    } catch (caught) {
      if (!checkAuth(caught)) {
        setJobsError(caught instanceof Error ? caught.message : "Could not stop the job.");
      }
    } finally {
      setStoppingId(null);
    }
  };

  const handleToggleErrors = async (jobId: number) => {
    if (openErrorsJob === jobId) {
      setOpenErrorsJob(null);
      return;
    }
    setOpenErrorsJob(jobId);
    setErrorStates((current) => ({ ...current, [jobId]: { loading: true } }));
    try {
      const data = await api.jobErrors(jobId);
      setErrorStates((current) => ({ ...current, [jobId]: { loading: false, data } }));
    } catch (caught) {
      if (!checkAuth(caught)) {
        setErrorStates((current) => ({
          ...current,
          [jobId]: {
            loading: false,
            error: caught instanceof Error ? caught.message : "Could not load errors.",
          },
        }));
      }
    }
  };

  const handleRebuild = async () => {
    setRebuilding(true);
    setRebuildNotice(null);
    setRebuildError(null);
    try {
      const result = await api.rebuildIndex(token);
      setRebuildNotice(
        `${result.message} ${result.indexed} indexed, ${result.duplicates} duplicate(s), ${formatNumber(result.terms)} terms, ${formatNumber(result.postings)} postings in ${formatMs(result.duration_ms)}.`,
      );
      void refreshStats();
    } catch (caught) {
      if (!checkAuth(caught)) {
        setRebuildError(caught instanceof Error ? caught.message : "Index rebuild failed.");
      }
    } finally {
      setRebuilding(false);
    }
  };

  const expiresAt = sessionInfo?.expires_at ?? session.expiresAt;

  return (
    <div className="mx-auto w-full max-w-6xl px-4 pt-8 pb-8 sm:px-6">
      <div className="flex flex-wrap items-end justify-between gap-4">
        <div>
          <p className="chip border-accent-400/20 bg-accent-400/10 text-accent-200">
            <ShieldCheck className="h-3 w-3" aria-hidden="true" />
            Administrator session
          </p>
          <h1 className="mt-3 text-3xl font-semibold tracking-tight text-mist-50">
            Crawl &amp; index admin
          </h1>
          <p className="mt-1.5 text-sm text-mist-400">
            Signed in as{" "}
            <span className="font-mono text-mist-200">
              {sessionInfo?.username ?? session.username}
            </span>
            <span className="text-mist-600"> · </span>
            session expires {formatDateTime(new Date(expiresAt * 1000).toISOString())}
          </p>
        </div>
        <button type="button" className="btn-secondary" onClick={onSignOut}>
          <LogOut className="h-4 w-4" aria-hidden="true" />
          Sign out
        </button>
      </div>

      <div className="mt-6 grid gap-6 lg:grid-cols-5">
        <div className="space-y-6 lg:col-span-2">
          <section className="surface p-5">
            <h2 className="flex items-center gap-2 text-sm font-semibold tracking-wide text-mist-100">
              <Play className="h-4 w-4 text-accent-300" aria-hidden="true" />
              Start a crawl
            </h2>
            <p className="mt-1 text-xs leading-relaxed text-mist-500">
              Seed URLs must belong to the selected approved domains. The crawler fetches at most{" "}
              {config ? config.max_pages_limit : "the configured number of"} pages per job, obeys
              robots.txt and skips login, account and binary URLs.
            </p>

            {configError && (
              <p
                role="alert"
                className="mt-3 rounded-lg border border-danger-400/25 bg-danger-500/10 px-3 py-2 text-xs text-danger-300"
              >
                {configError}
              </p>
            )}

            <form className="mt-4 space-y-4" onSubmit={handleStartCrawl} noValidate>
              <div>
                <label htmlFor="seed-urls" className="label">
                  Seed URLs (one per line)
                </label>
                <textarea
                  id="seed-urls"
                  className="input min-h-24 font-mono text-xs leading-relaxed"
                  value={seedText}
                  onChange={(event) => setSeedText(event.target.value)}
                  spellCheck={false}
                  rows={3}
                />
              </div>

              <fieldset>
                <legend className="label">Approved domains for this job</legend>
                {config ? (
                  <div className="flex flex-wrap gap-2">
                    {config.allowed_domains.map((domain) => {
                      const selected = selectedDomains.has(domain);
                      return (
                        <button
                          key={domain}
                          type="button"
                          aria-pressed={selected}
                          onClick={() => toggleDomain(domain)}
                          className={[
                            "inline-flex cursor-pointer items-center gap-1.5 rounded-lg border px-2.5 py-1.5 font-mono text-xs transition-colors",
                            selected
                              ? "border-accent-400/50 bg-accent-400/15 text-accent-200"
                              : "border-white/10 bg-white/4 text-mist-400 hover:border-white/20 hover:text-mist-200",
                          ].join(" ")}
                        >
                          <span
                            className={[
                              "grid h-3.5 w-3.5 place-items-center rounded-[4px] border",
                              selected
                                ? "border-accent-300 bg-accent-400 text-ink-950"
                                : "border-white/20",
                            ].join(" ")}
                          >
                            {selected && (
                              <Check className="h-3 w-3" strokeWidth={3} aria-hidden="true" />
                            )}
                          </span>
                          {domain}
                        </button>
                      );
                    })}
                  </div>
                ) : (
                  <p className="text-xs text-mist-500">Loading approved domains…</p>
                )}
              </fieldset>

              <div className="grid grid-cols-2 gap-3">
                <div>
                  <label htmlFor="max-depth" className="label">
                    Max depth
                  </label>
                  <input
                    id="max-depth"
                    className="input font-mono"
                    type="number"
                    min={0}
                    max={config?.max_depth_limit ?? 4}
                    value={maxDepth}
                    onChange={(event) => setMaxDepth(event.target.value)}
                  />
                </div>
                <div>
                  <label htmlFor="max-pages" className="label">
                    Max pages
                  </label>
                  <input
                    id="max-pages"
                    className="input font-mono"
                    type="number"
                    min={1}
                    max={config?.max_pages_limit ?? 200}
                    value={maxPages}
                    onChange={(event) => setMaxPages(event.target.value)}
                  />
                </div>
              </div>

              {formError && (
                <p
                  role="alert"
                  className="flex items-start gap-2 rounded-lg border border-danger-400/25 bg-danger-500/10 px-3 py-2 text-xs text-danger-300"
                >
                  <AlertTriangle className="mt-0.5 h-3.5 w-3.5 shrink-0" aria-hidden="true" />
                  {formError}
                </p>
              )}
              {formNotice && (
                <p
                  role="status"
                  className="rounded-lg border border-signal-400/25 bg-signal-400/10 px-3 py-2 text-xs text-signal-300"
                >
                  {formNotice}
                </p>
              )}

              <button type="submit" className="btn-primary w-full py-2.5" disabled={submitting}>
                {submitting ? (
                  <Loader2 className="h-4 w-4 animate-spin" aria-hidden="true" />
                ) : (
                  <Play className="h-4 w-4" aria-hidden="true" />
                )}
                Start crawl
              </button>
            </form>
          </section>

          <section className="surface p-5">
            <h2 className="flex items-center gap-2 text-sm font-semibold tracking-wide text-mist-100">
              <Database className="h-4 w-4 text-signal-300" aria-hidden="true" />
              Inverted index
            </h2>
            <dl className="mt-4 grid grid-cols-2 gap-3 text-sm">
              <div className="rounded-lg border border-white/5 bg-white/3 px-3 py-2">
                <dt className="text-[10px] tracking-wider text-mist-500 uppercase">
                  Documents indexed
                </dt>
                <dd className="mt-0.5 font-mono text-xl font-semibold text-mist-50">
                  {stats ? formatNumber(stats.documents.indexed) : "—"}
                </dd>
              </div>
              <div className="rounded-lg border border-white/5 bg-white/3 px-3 py-2">
                <dt className="text-[10px] tracking-wider text-mist-500 uppercase">
                  Duplicates skipped
                </dt>
                <dd className="mt-0.5 font-mono text-xl font-semibold text-mist-50">
                  {stats ? formatNumber(stats.documents.duplicates) : "—"}
                </dd>
              </div>
              <div className="rounded-lg border border-white/5 bg-white/3 px-3 py-2">
                <dt className="text-[10px] tracking-wider text-mist-500 uppercase">Terms</dt>
                <dd className="mt-0.5 font-mono text-xl font-semibold text-mist-50">
                  {stats ? formatNumber(stats.index.terms) : "—"}
                </dd>
              </div>
              <div className="rounded-lg border border-white/5 bg-white/3 px-3 py-2">
                <dt className="text-[10px] tracking-wider text-mist-500 uppercase">Postings</dt>
                <dd className="mt-0.5 font-mono text-xl font-semibold text-mist-50">
                  {stats ? formatNumber(stats.index.postings) : "—"}
                </dd>
              </div>
            </dl>
            <p className="mt-3 text-xs leading-relaxed text-mist-500">
              A rebuild re-tokenizes every stored document, recomputes postings, document
              frequencies and duplicate flags, and bumps the index version used for search
              snapshots.
            </p>
            <button
              type="button"
              className="btn-secondary mt-4 w-full"
              onClick={handleRebuild}
              disabled={rebuilding}
            >
              {rebuilding ? (
                <Loader2 className="h-4 w-4 animate-spin" aria-hidden="true" />
              ) : (
                <RotateCcw className="h-4 w-4" aria-hidden="true" />
              )}
              Rebuild index
            </button>
            {rebuildNotice && (
              <p
                role="status"
                className="mt-3 rounded-lg border border-signal-400/25 bg-signal-400/10 px-3 py-2 text-xs text-signal-300"
              >
                {rebuildNotice}
              </p>
            )}
            {rebuildError && (
              <p
                role="alert"
                className="mt-3 rounded-lg border border-danger-400/25 bg-danger-500/10 px-3 py-2 text-xs text-danger-300"
              >
                {rebuildError}
              </p>
            )}
          </section>
        </div>

        <section className="surface p-5 lg:col-span-3">
          <div className="flex items-start justify-between gap-3">
            <div>
              <h2 className="text-sm font-semibold tracking-wide text-mist-100">Crawl jobs</h2>
              <p className="mt-1 text-xs text-mist-500">
                {jobsTotal} job{jobsTotal === 1 ? "" : "s"} in total · newest {jobs.length} shown
                {hasActiveJobs ? " · refreshing every 1.5 s while a job is active" : ""}
              </p>
            </div>
            <button
              type="button"
              className="btn-ghost px-2.5 py-1.5 text-xs"
              onClick={() => void refreshJobs()}
            >
              <RefreshCw className="h-3.5 w-3.5" aria-hidden="true" />
              Refresh
            </button>
          </div>

          {jobsError && (
            <p
              role="alert"
              className="mt-4 rounded-lg border border-danger-400/25 bg-danger-500/10 px-3 py-2 text-xs text-danger-300"
            >
              {jobsError}
            </p>
          )}

          {jobs.length === 0 ? (
            <div className="mt-6 rounded-xl border border-dashed border-white/10 px-4 py-10 text-center">
              <p className="text-sm text-mist-300">No crawl jobs yet.</p>
              <p className="mt-1 text-xs text-mist-500">
                Add a seed URL on the left and start the first crawl.
              </p>
            </div>
          ) : (
            <ul className="mt-4 space-y-3">
              {jobs.map((job) => (
                <JobCard
                  key={job.id}
                  job={job}
                  stopping={stoppingId === job.id}
                  errorState={errorStates[job.id]}
                  errorsOpen={openErrorsJob === job.id}
                  onStop={(jobId) => void handleStop(jobId)}
                  onToggleErrors={(jobId) => void handleToggleErrors(jobId)}
                />
              ))}
            </ul>
          )}
        </section>
      </div>
    </div>
  );
}

// ------------------------------------------------------------------------ page
export default function AdminPage() {
  const [session, setSession] = useState<AdminSession | null>(() => loadSession());
  const [sessionInfo, setSessionInfo] = useState<AdminSessionInfo | null>(null);
  const [notice, setNotice] = useState<string | null>(null);

  const handleLogin = (next: AdminSession) => {
    setSession(next);
    setSessionInfo(null);
    setNotice(null);
  };

  const signOut = useCallback(() => {
    storeSession(null);
    setSession(null);
    setSessionInfo(null);
  }, []);

  const handleExpired = useCallback(() => {
    storeSession(null);
    setSession(null);
    setSessionInfo(null);
    setNotice("Your admin session expired. Sign in again to continue.");
  }, []);

  useEffect(() => {
    if (!session) return;
    const controller = new AbortController();
    api
      .session(session.token, controller.signal)
      .then((info) => setSessionInfo(info))
      .catch((caught: unknown) => {
        if (caught instanceof DOMException && caught.name === "AbortError") return;
        if (caught instanceof ApiError && caught.status === 401) handleExpired();
      });
    return () => controller.abort();
  }, [session, handleExpired]);

  if (!session) {
    return (
      <>
        {notice && (
          <div className="mx-auto w-full max-w-md px-4 pt-6 sm:px-6">
            <p
              role="status"
              className="rounded-lg border border-accent-400/25 bg-accent-400/10 px-3 py-2 text-sm text-accent-200"
            >
              {notice}
            </p>
          </div>
        )}
        <LoginCard onLogin={handleLogin} />
      </>
    );
  }

  return (
    <Dashboard
      session={session}
      sessionInfo={sessionInfo}
      onSignOut={signOut}
      onExpired={handleExpired}
    />
  );
}
