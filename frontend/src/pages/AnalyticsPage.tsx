import {
  Activity,
  AlertCircle,
  BarChart3,
  Clock,
  Database,
  FileText,
  Globe2,
  Layers,
  RefreshCw,
  Search,
  ShieldCheck,
  Timer,
} from "lucide-react";
import { useCallback, useEffect, useState, type ReactNode } from "react";
import StatCard from "../components/StatCard";
import StatusBadge from "../components/StatusBadge";
import { api } from "../services/api";
import { formatDateTime, formatMs, formatNumber, shortUrl } from "../services/format";
import type { StatsResponse } from "../types/api";

function Panel({
  title,
  description,
  children,
  className = "",
}: {
  title: string;
  description?: string;
  children: ReactNode;
  className?: string;
}) {
  return (
    <section className={`surface p-5 ${className}`}>
      <h2 className="text-sm font-semibold tracking-wide text-mist-100">{title}</h2>
      {description && <p className="mt-1 text-xs text-mist-500">{description}</p>}
      <div className="mt-4">{children}</div>
    </section>
  );
}

function EmptyLine({ children }: { children: ReactNode }) {
  return <p className="py-6 text-center text-sm text-mist-500">{children}</p>;
}

export default function AnalyticsPage() {
  const [stats, setStats] = useState<StatsResponse | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [refreshedAt, setRefreshedAt] = useState<Date | null>(null);

  const load = useCallback((signal?: AbortSignal) => {
    setLoading(true);
    setError(null);
    api
      .stats(signal)
      .then((data) => {
        setStats(data);
        setRefreshedAt(new Date());
        setLoading(false);
      })
      .catch((caught: unknown) => {
        if (caught instanceof DOMException && caught.name === "AbortError") return;
        setError(caught instanceof Error ? caught.message : "Could not load statistics.");
        setLoading(false);
      });
  }, []);

  useEffect(() => {
    const controller = new AbortController();
    load(controller.signal);
    return () => controller.abort();
  }, [load]);

  const maxDomainCount = stats ? Math.max(1, ...stats.domains.map((item) => item.documents)) : 1;
  const latency = stats?.search.latency;

  return (
    <div className="mx-auto w-full max-w-6xl px-4 pt-8 pb-8 sm:px-6">
      <div className="flex flex-wrap items-end justify-between gap-4">
        <div>
          <p className="chip border-signal-400/20 bg-signal-400/10 text-signal-300">
            <BarChart3 className="h-3 w-3" aria-hidden="true" />
            Live from the database
          </p>
          <h1 className="mt-3 text-3xl font-semibold tracking-tight text-mist-50">Analytics</h1>
          <p className="mt-1.5 max-w-2xl text-sm text-mist-400">
            Every number on this page is computed from real rows in the Atlas database: documents,
            the inverted index, crawl jobs and logged searches.
          </p>
        </div>
        <div className="flex items-center gap-3">
          {refreshedAt && (
            <span className="hidden font-mono text-xs text-mist-500 sm:inline">
              updated {refreshedAt.toLocaleTimeString()}
            </span>
          )}
          <button type="button" className="btn-secondary" onClick={() => load()} disabled={loading}>
            <RefreshCw className={`h-4 w-4 ${loading ? "animate-spin" : ""}`} aria-hidden="true" />
            Refresh
          </button>
        </div>
      </div>

      {error && (
        <div
          role="alert"
          className="surface mt-6 flex items-center justify-between gap-4 border-danger-400/25 p-5"
        >
          <p className="text-sm text-danger-300">{error}</p>
          <button type="button" className="btn-secondary" onClick={() => load()}>
            Retry
          </button>
        </div>
      )}

      {!stats && loading && (
        <p className="mt-10 text-center text-sm text-mist-400" role="status">
          Loading analytics…
        </p>
      )}

      {stats && (
        <div className={`mt-6 space-y-6 ${loading ? "opacity-60 transition-opacity" : ""}`}>
          <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
            <StatCard
              label="Indexed documents"
              value={formatNumber(stats.documents.indexed)}
              hint={`${formatNumber(stats.documents.duplicates)} duplicate URL(s) stored but not indexed`}
              icon={FileText}
              tone="accent"
            />
            <StatCard
              label="Indexed domains"
              value={formatNumber(stats.documents.domains)}
              hint={`Avg. ${stats.documents.avg_body_tokens.toLocaleString("en-US")} body terms per page`}
              icon={Globe2}
              tone="signal"
            />
            <StatCard
              label="Index terms"
              value={formatNumber(stats.index.terms)}
              hint={`${formatNumber(stats.index.postings)} postings · version ${stats.index.index_version} · avg length ${stats.index.avg_weighted_length.toFixed(1)}`}
              icon={Layers}
            />
            <StatCard
              label="Crawl jobs"
              value={formatNumber(stats.crawler.total_jobs)}
              hint={`${stats.crawler.completed_jobs} completed · ${stats.crawler.failed_jobs} failed · ${stats.crawler.stopped_jobs} stopped · ${stats.crawler.running_jobs} active`}
              icon={ShieldCheck}
            />
            <StatCard
              label="Pages fetched"
              value={formatNumber(stats.crawler.pages_fetched)}
              hint={`${stats.crawler.pages_indexed} indexed · ${stats.crawler.pages_failed} failed · ${stats.crawler.pages_skipped} skipped · last crawl ${formatDateTime(stats.crawler.last_crawl_at)}`}
              icon={Activity}
            />
            <StatCard
              label="Search queries"
              value={formatNumber(stats.search.total_queries)}
              hint={`${formatNumber(stats.search.queries_today)} in the last 24 h · ${formatNumber(stats.search.zero_result_queries)} returned no results`}
              icon={Search}
              tone="accent"
            />
            <StatCard
              label="Median latency"
              value={latency && latency.samples > 0 ? formatMs(latency.p50_ms) : "—"}
              hint={
                latency && latency.samples > 0
                  ? `p95 ${formatMs(latency.p95_ms)} · max ${formatMs(latency.max_ms)} · avg ${formatMs(latency.avg_ms)} over ${latency.samples} searches`
                  : "No searches logged yet"
              }
              icon={Timer}
            />
            <StatCard
              label="Vector backend"
              value={stats.semantic.neural ? "Neural model" : "Lexical fallback"}
              hint={
                stats.semantic.neural
                  ? stats.semantic.backend
                  : `BM25 + TF-IDF are fully active. Semantic/hybrid use ${stats.semantic.backend} (no neural model installed).`
              }
              icon={Database}
              tone="signal"
            />
          </div>

          <div className="grid gap-6 lg:grid-cols-3">
            <Panel
              title="Documents by domain"
              description="Indexed pages grouped by site domain."
            >
              {stats.domains.length === 0 ? (
                <EmptyLine>No documents yet. Run a crawl from the Admin page.</EmptyLine>
              ) : (
                <ul className="space-y-3">
                  {stats.domains.map((item) => (
                    <li key={item.domain}>
                      <div className="flex items-center justify-between gap-3 text-sm">
                        <span className="truncate font-mono text-mist-200">{item.domain}</span>
                        <span className="font-mono text-xs text-mist-400">{item.documents}</span>
                      </div>
                      <div className="mt-1.5 h-1.5 overflow-hidden rounded-full bg-white/5">
                        <div
                          className="h-full rounded-full bg-linear-to-r from-accent-500 to-accent-300"
                          style={{ width: `${Math.max(6, (item.documents / maxDomainCount) * 100)}%` }}
                        />
                      </div>
                    </li>
                  ))}
                </ul>
              )}
            </Panel>

            <Panel
              title="Most common queries"
              description={
                stats.analytics_enabled
                  ? "Grouped from the search query log."
                  : "Query analytics are disabled by configuration."
              }
              className="lg:col-span-2"
            >
              {stats.search.top_queries.length === 0 ? (
                <EmptyLine>
                  {stats.analytics_enabled
                    ? "No searches recorded yet. Run a search to see query statistics."
                    : "Enable ATLAS_ANALYTICS_ENABLED to collect query statistics."}
                </EmptyLine>
              ) : (
                <ol className="grid gap-2 sm:grid-cols-2">
                  {stats.search.top_queries.map((item, index) => (
                    <li
                      key={item.query}
                      className="flex items-center justify-between gap-3 rounded-lg border border-white/5 bg-white/3 px-3 py-2"
                    >
                      <span className="flex min-w-0 items-center gap-2.5">
                        <span className="w-5 shrink-0 font-mono text-xs text-mist-500">
                          {String(index + 1).padStart(2, "0")}
                        </span>
                        <span className="truncate font-mono text-sm text-mist-100">{item.query}</span>
                      </span>
                      <span className="chip shrink-0">
                        ×{item.count} · avg {item.avg_results} results
                      </span>
                    </li>
                  ))}
                </ol>
              )}
            </Panel>
          </div>

          <div className="grid gap-6 lg:grid-cols-2">
            <Panel
              title="Recent indexing activity"
              description="The latest documents touched by the pipeline."
            >
              {stats.recent_documents.length === 0 ? (
                <EmptyLine>Nothing indexed yet.</EmptyLine>
              ) : (
                <div className="overflow-x-auto">
                  <table className="w-full min-w-[460px] text-left text-sm">
                    <thead className="text-[11px] tracking-wider text-mist-500 uppercase">
                      <tr>
                        <th className="pb-2 pr-3 font-medium">Document</th>
                        <th className="pb-2 pr-3 font-medium">Status</th>
                        <th className="pb-2 font-medium">Indexed</th>
                      </tr>
                    </thead>
                    <tbody>
                      {stats.recent_documents.map((doc) => (
                        <tr key={doc.id} className="border-t border-white/5">
                          <td className="max-w-[260px] py-2.5 pr-3">
                            <p className="truncate text-mist-100" title={doc.title}>
                              {doc.title}
                            </p>
                            <p className="truncate font-mono text-xs text-mist-500" title={doc.url}>
                              {shortUrl(doc.url)}
                            </p>
                          </td>
                          <td className="py-2.5 pr-3">
                            <StatusBadge status={doc.crawl_status} />
                          </td>
                          <td className="py-2.5 text-xs whitespace-nowrap text-mist-400">
                            {formatDateTime(doc.indexed_at ?? doc.last_crawled_at)}
                          </td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              )}
            </Panel>

            <Panel
              title="Recent crawl jobs"
              description="Status and totals for the newest crawl jobs."
            >
              {stats.recent_jobs.length === 0 ? (
                <EmptyLine>No crawl jobs yet. Start one from the Admin page.</EmptyLine>
              ) : (
                <div className="overflow-x-auto">
                  <table className="w-full min-w-[460px] text-left text-sm">
                    <thead className="text-[11px] tracking-wider text-mist-500 uppercase">
                      <tr>
                        <th className="pb-2 pr-3 font-medium">Job</th>
                        <th className="pb-2 pr-3 font-medium">Status</th>
                        <th className="pb-2 pr-3 font-medium">Fetched</th>
                        <th className="pb-2 pr-3 font-medium">Indexed</th>
                        <th className="pb-2 font-medium">Failed</th>
                      </tr>
                    </thead>
                    <tbody>
                      {stats.recent_jobs.map((job) => (
                        <tr key={job.id} className="border-t border-white/5">
                          <td className="max-w-[220px] py-2.5 pr-3">
                            <p className="font-mono text-xs text-mist-400">#{job.id}</p>
                            <p className="truncate font-mono text-xs text-mist-200" title={job.seed_urls.join(", ")}>
                              {job.seed_urls[0] ?? "—"}
                            </p>
                          </td>
                          <td className="py-2.5 pr-3">
                            <StatusBadge status={job.status} />
                          </td>
                          <td className="py-2.5 pr-3 font-mono text-xs text-mist-300">
                            {job.pages_fetched}
                          </td>
                          <td className="py-2.5 pr-3 font-mono text-xs text-signal-300">
                            {job.pages_indexed}
                          </td>
                          <td className="py-2.5 font-mono text-xs text-mist-300">{job.pages_failed}</td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              )}
            </Panel>
          </div>

          <Panel
            title="Recent searches"
            description="The last few queries logged by the search endpoint (newest first)."
          >
            {stats.search.recent_searches.length === 0 ? (
              <EmptyLine>No search activity recorded.</EmptyLine>
            ) : (
              <ul className="divide-y divide-white/5">
                {stats.search.recent_searches.map((item, index) => (
                  <li
                    key={`${item.created_at}-${index}`}
                    className="flex flex-wrap items-center justify-between gap-x-4 gap-y-1 py-2.5 text-sm"
                  >
                    <span className="flex min-w-0 items-center gap-2.5">
                      <Clock className="h-3.5 w-3.5 shrink-0 text-mist-500" aria-hidden="true" />
                      <span className="truncate font-mono text-mist-100">{item.query}</span>
                    </span>
                    <span className="flex shrink-0 items-center gap-2 font-mono text-xs text-mist-500">
                      <span className="chip">{item.ranking}</span>
                      <span>{item.result_count} results</span>
                      <span>·</span>
                      <span>{formatMs(item.latency_ms)}</span>
                      <span>·</span>
                      <span>{formatDateTime(item.created_at)}</span>
                    </span>
                  </li>
                ))}
              </ul>
            )}
          </Panel>

          {stats.search.total_queries === 0 && stats.search.latency.samples === 0 && (
            <p className="flex items-center gap-2 text-xs text-mist-500">
              <AlertCircle className="h-3.5 w-3.5" aria-hidden="true" />
              Search latency statistics appear after the first search request is logged.
            </p>
          )}
        </div>
      )}
    </div>
  );
}
