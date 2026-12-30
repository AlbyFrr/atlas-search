import {
  ArrowRight,
  BarChart3,
  Database,
  Eye,
  Globe2,
  Info,
  Layers,
  RefreshCw,
  SearchX,
  ShieldCheck,
  Sparkles,
  Telescope,
} from "lucide-react";
import { useCallback, useEffect, useState } from "react";
import { Link, useSearchParams } from "react-router-dom";
import Controls from "../components/Controls";
import Pagination from "../components/Pagination";
import ResultCard from "../components/ResultCard";
import SearchBar from "../components/SearchBar";
import { api } from "../services/api";
import { formatMs, formatNumber } from "../services/format";
import type { Mode, Ranking, SearchResponse, StatsResponse } from "../types/api";

const PAGE_SIZE = 10;
const RANKINGS: Ranking[] = ["bm25", "tfidf", "semantic", "hybrid"];

function buildParams(next: { q: string; mode: Mode; ranking: Ranking; page: number }): URLSearchParams {
  const params = new URLSearchParams();
  const query = next.q.trim();
  if (query) params.set("q", query);
  if (next.mode !== "and") params.set("mode", next.mode);
  if (next.ranking !== "bm25") params.set("ranking", next.ranking);
  if (next.page > 1) params.set("page", String(next.page));
  return params;
}

function ResultsSkeleton() {
  return (
    <div className="space-y-4" aria-hidden="true">
      {[0, 1, 2].map((index) => (
        <div key={index} className="surface animate-pulse p-5">
          <div className="flex items-center justify-between">
            <div className="h-3 w-48 rounded bg-white/10" />
            <div className="h-4 w-24 rounded-full bg-white/10" />
          </div>
          <div className="mt-4 h-5 w-2/3 rounded bg-white/10" />
          <div className="mt-3 h-3 w-full rounded bg-white/5" />
          <div className="mt-2 h-3 w-11/12 rounded bg-white/5" />
          <div className="mt-2 h-3 w-3/5 rounded bg-white/5" />
        </div>
      ))}
      <span className="sr-only" role="status">
        Searching the index…
      </span>
    </div>
  );
}

function Landing({
  stats,
  statsFailed,
  mode,
  ranking,
  input,
  onInputChange,
  onSubmit,
  onModeChange,
  onRankingChange,
  onSearch,
}: {
  stats: StatsResponse | null;
  statsFailed: boolean;
  mode: Mode;
  ranking: Ranking;
  input: string;
  onInputChange: (value: string) => void;
  onSubmit: (value: string) => void;
  onModeChange: (mode: Mode) => void;
  onRankingChange: (ranking: Ranking) => void;
  onSearch: (query: string) => void;
}) {
  const indexed = stats?.documents.indexed ?? 0;
  const features = [
    {
      icon: ShieldCheck,
      title: "Crawl politely",
      text: "The crawler only visits approved domains, obeys robots.txt and rate-limits requests per host.",
    },
    {
      icon: Layers,
      title: "Rank with BM25",
      text: "Results come from a real inverted index, field-weighted BM25 and configurable k1 / b parameters.",
    },
    {
      icon: Eye,
      title: "Look inside the score",
      text: "Open “Why this result?” on any hit to see per-term document frequency, IDF and score contribution.",
    },
  ];

  return (
    <section className="pt-10 pb-4 sm:pt-20">
      <div className="flex flex-col items-center text-center">
        <span className="chip border-accent-400/20 bg-accent-400/10 text-accent-200">
          <Sparkles className="h-3 w-3" aria-hidden="true" />
          Independent small-scale search
        </span>
        <h1 className="mt-6 max-w-2xl text-4xl font-semibold tracking-tight text-balance text-mist-50 sm:text-6xl">
          Find what the index <span className="text-accent-300">remembers.</span>
        </h1>
        <p className="mt-4 max-w-xl text-base text-pretty text-mist-400 sm:text-lg">
          Atlas Search crawls permitted public pages, builds its own inverted index, and ranks
          results with BM25. No ads, no tracking, no black box.
        </p>
      </div>

      <div className="mx-auto mt-8 w-full max-w-2xl">
        <SearchBar size="hero" value={input} onChange={onInputChange} onSubmit={onSubmit} autoFocus />
        <div className="mt-4 flex justify-center">
          <Controls
            mode={mode}
            ranking={ranking}
            onModeChange={onModeChange}
            onRankingChange={onRankingChange}
          />
        </div>
      </div>

      <div className="mt-8 flex flex-wrap items-center justify-center gap-x-3 gap-y-2 text-xs text-mist-500">
        {statsFailed ? (
          <span className="inline-flex items-center gap-1.5 text-danger-300">
            <Info className="h-3.5 w-3.5" aria-hidden="true" />
            Index statistics are unavailable. Is the API running on port 8000?
          </span>
        ) : stats ? (
          <>
            <span className="inline-flex items-center gap-1.5">
              <Database className="h-3.5 w-3.5 text-accent-400" aria-hidden="true" />
              <strong className="font-semibold text-mist-200">{formatNumber(indexed)}</strong>
              {indexed === 1 ? "document indexed" : "documents indexed"}
            </span>
            <span className="text-mist-600" aria-hidden="true">
              ·
            </span>
            <span className="inline-flex items-center gap-1.5">
              <Globe2 className="h-3.5 w-3.5 text-signal-400" aria-hidden="true" />
              <strong className="font-semibold text-mist-200">{formatNumber(stats.documents.domains)}</strong>
              {stats.documents.domains === 1 ? "domain" : "domains"}
            </span>
            <span className="text-mist-600" aria-hidden="true">
              ·
            </span>
            <span>
              <strong className="font-semibold text-mist-200">{formatNumber(stats.index.terms)}</strong>{" "}
              index terms
            </span>
            <span className="text-mist-600" aria-hidden="true">
              ·
            </span>
            <span>
              <strong className="font-semibold text-mist-200">{formatNumber(stats.crawler.completed_jobs)}</strong>{" "}
              completed crawls
            </span>
          </>
        ) : (
          <span className="inline-flex items-center gap-1.5">
            <RefreshCw className="h-3.5 w-3.5 animate-spin" aria-hidden="true" />
            Reading index statistics…
          </span>
        )}
      </div>

      {stats && stats.documents.indexed === 0 && (
        <div className="mx-auto mt-8 flex max-w-2xl items-start gap-3 rounded-xl border border-accent-400/25 bg-accent-400/8 p-4 text-sm text-mist-200">
          <Telescope className="mt-0.5 h-4 w-4 shrink-0 text-accent-300" aria-hidden="true" />
          <p>
            The index is empty.{" "}
            <Link to="/admin" className="link-accent font-medium">
              Open the Admin page
            </Link>{" "}
            to crawl an approved seed URL, then come back and search.
          </p>
        </div>
      )}

      {stats && stats.search.top_queries.length > 0 && (
        <div className="mx-auto mt-8 max-w-2xl text-center">
          <p className="text-[11px] font-medium tracking-wider text-mist-500 uppercase">
            Recent searches on Atlas
          </p>
          <div className="mt-2.5 flex flex-wrap justify-center gap-2">
            {stats.search.top_queries.slice(0, 6).map((item) => (
              <button
                key={item.query}
                type="button"
                onClick={() => onSearch(item.query)}
                className="inline-flex cursor-pointer items-center gap-2 rounded-full border border-white/10 bg-white/4 px-3 py-1 font-mono text-xs text-mist-300 transition-colors hover:border-accent-400/40 hover:bg-accent-400/10 hover:text-accent-200"
              >
                {item.query}
                <span className="text-mist-500">×{item.count}</span>
              </button>
            ))}
          </div>
        </div>
      )}

      <div className="mt-12 grid gap-4 sm:grid-cols-3">
        {features.map(({ icon: Icon, title, text }) => (
          <div key={title} className="surface p-5">
            <span className="grid h-9 w-9 place-items-center rounded-lg border border-accent-400/20 bg-accent-400/10 text-accent-300">
              <Icon className="h-4.5 w-4.5" aria-hidden="true" />
            </span>
            <h2 className="mt-3 text-sm font-semibold text-mist-100">{title}</h2>
            <p className="mt-1.5 text-sm leading-relaxed text-mist-400">{text}</p>
          </div>
        ))}
      </div>

      <div className="mt-6 flex flex-wrap items-center justify-center gap-3 text-sm">
        <Link to="/analytics" className="btn-secondary">
          <BarChart3 className="h-4 w-4 text-accent-300" aria-hidden="true" />
          Open analytics
        </Link>
        <Link to="/admin" className="btn-secondary">
          <ShieldCheck className="h-4 w-4 text-signal-300" aria-hidden="true" />
          Crawl &amp; index admin
        </Link>
        <a href="/docs" target="_blank" rel="noreferrer" className="btn-ghost">
          API reference
          <ArrowRight className="h-4 w-4" aria-hidden="true" />
        </a>
      </div>
    </section>
  );
}

export default function SearchPage() {
  const [searchParams, setSearchParams] = useSearchParams();
  const q = searchParams.get("q") ?? "";
  const modeParam = searchParams.get("mode");
  const mode: Mode = modeParam === "or" ? "or" : "and";
  const rankingParam = searchParams.get("ranking") as Ranking | null;
  const ranking: Ranking =
    rankingParam && RANKINGS.includes(rankingParam) ? rankingParam : "bm25";
  const page = Math.max(1, Number.parseInt(searchParams.get("page") ?? "1", 10) || 1);

  const [input, setInput] = useState(q);
  const [response, setResponse] = useState<SearchResponse | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [reloadKey, setReloadKey] = useState(0);
  const [stats, setStats] = useState<StatsResponse | null>(null);
  const [statsFailed, setStatsFailed] = useState(false);

  useEffect(() => {
    setInput(q);
  }, [q]);

  useEffect(() => {
    const controller = new AbortController();
    api
      .stats(controller.signal)
      .then((data) => {
        setStats(data);
        setStatsFailed(false);
      })
      .catch(() => {
        if (!controller.signal.aborted) setStatsFailed(true);
      });
    return () => controller.abort();
  }, [reloadKey]);

  useEffect(() => {
    if (!q.trim()) {
      setResponse(null);
      setError(null);
      setLoading(false);
      return;
    }
    const controller = new AbortController();
    setLoading(true);
    setError(null);
    api
      .search({ q, mode, ranking, page, pageSize: PAGE_SIZE }, controller.signal)
      .then((data) => {
        setResponse(data);
        setLoading(false);
      })
      .catch((caught: unknown) => {
        if (caught instanceof DOMException && caught.name === "AbortError") return;
        setError(caught instanceof Error ? caught.message : "Search failed.");
        setLoading(false);
      });
    return () => controller.abort();
  }, [q, mode, ranking, page, reloadKey]);

  const submit = useCallback(
    (value: string) => {
      const next = value.trim();
      if (!next) {
        setSearchParams(new URLSearchParams());
        return;
      }
      setSearchParams(buildParams({ q: next, mode, ranking, page: 1 }));
      window.scrollTo({ top: 0, behavior: "smooth" });
    },
    [mode, ranking, setSearchParams],
  );

  const changeMode = (nextMode: Mode) => {
    if (!q.trim()) {
      submit("");
      return;
    }
    setSearchParams(buildParams({ q, mode: nextMode, ranking, page: 1 }));
  };

  const changeRanking = (nextRanking: Ranking) => {
    if (!q.trim()) return;
    setSearchParams(buildParams({ q, mode, ranking: nextRanking, page: 1 }));
  };

  const goToPage = (nextPage: number) => {
    setSearchParams(buildParams({ q, mode, ranking, page: nextPage }));
    window.scrollTo({ top: 0, behavior: "smooth" });
  };

  const hasQuery = q.trim().length > 0;
  const semanticNote =
    response && (response.ranking === "semantic" || response.ranking === "hybrid")
      ? response.semantic_backend === "hashing-lexical-fallback"
        ? "Vector ranking is using the local hashing fallback (lexical vectors, not a neural model) because no sentence-transformers model is installed."
        : `Vector ranking is using the local model ${response.semantic_backend}.`
      : null;

  return (
    <div className="mx-auto w-full max-w-3xl px-4 pb-8 sm:px-6">
      {!hasQuery ? (
        <Landing
          stats={stats}
          statsFailed={statsFailed}
          mode={mode}
          ranking={ranking}
          input={input}
          onInputChange={setInput}
          onSubmit={submit}
          onModeChange={(next) => setSearchParams(buildParams({ q, mode: next, ranking, page: 1 }))}
          onRankingChange={(next) => setSearchParams(buildParams({ q, mode, ranking: next, page: 1 }))}
          onSearch={submit}
        />
      ) : (
        <>
          <section className="pt-6 pb-5 sm:pt-8">
            <SearchBar value={input} onChange={setInput} onSubmit={submit} loading={loading} />
            <div className="mt-3.5 flex flex-wrap items-center justify-between gap-3">
              <Controls
                mode={mode}
                ranking={ranking}
                onModeChange={changeMode}
                onRankingChange={changeRanking}
              />
              {response && !loading && (
                <span className="font-mono text-xs text-mist-500">
                  {formatMs(response.execution_time_ms)} · {formatNumber(response.indexed_documents)}{" "}
                  docs
                </span>
              )}
            </div>
          </section>

          {loading && <ResultsSkeleton />}

          {!loading && error && (
            <div
              role="alert"
              className="surface flex flex-col items-start gap-3 border-danger-400/25 p-5 sm:flex-row sm:items-center sm:justify-between"
            >
              <div>
                <p className="font-medium text-danger-300">The search could not be completed.</p>
                <p className="mt-1 text-sm text-mist-400">{error}</p>
              </div>
              <button
                type="button"
                className="btn-secondary shrink-0"
                onClick={() => setReloadKey((value) => value + 1)}
              >
                <RefreshCw className="h-4 w-4" aria-hidden="true" />
                Try again
              </button>
            </div>
          )}

          {!loading && !error && response && (
            <section aria-live="polite">
              <div className="mb-4 flex flex-wrap items-baseline justify-between gap-x-4 gap-y-1 text-sm text-mist-400">
                <p>
                  <span className="font-semibold text-mist-100">
                    {formatNumber(response.total_results)}
                  </span>{" "}
                  {response.total_results === 1 ? "result" : "results"} for{" "}
                  <span className="font-medium text-mist-100">“{response.query}”</span>
                  {response.total_pages > 1 && (
                    <span className="text-mist-500">
                      {" "}
                      · page {response.page} of {response.total_pages}
                    </span>
                  )}
                </p>
                <p className="font-mono text-xs text-mist-500">
                  {response.ranking.toUpperCase()} · {response.mode.toUpperCase()} ·{" "}
                  {formatMs(response.execution_time_ms)}
                </p>
              </div>

              {response.warning === "no_searchable_terms" && (
                <div className="mb-4 flex items-start gap-2.5 rounded-xl border border-white/10 bg-white/4 p-4 text-sm text-mist-300">
                  <Info className="mt-0.5 h-4 w-4 shrink-0 text-accent-300" aria-hidden="true" />
                  <p>
                    This query only contains common words such as “the”, “and” or “of”, which are
                    not stored in the index. Add a more specific word and try again.
                  </p>
                </div>
              )}

              {semanticNote && (
                <div className="mb-4 flex items-start gap-2.5 rounded-xl border border-signal-400/20 bg-signal-400/8 p-4 text-sm text-mist-300">
                  <Layers className="mt-0.5 h-4 w-4 shrink-0 text-signal-300" aria-hidden="true" />
                  <p>{semanticNote}</p>
                </div>
              )}

              {response.results.length === 0 ? (
                <div className="surface flex flex-col items-center px-6 py-12 text-center">
                  <span className="grid h-12 w-12 place-items-center rounded-2xl border border-white/10 bg-white/5">
                    <SearchX className="h-5 w-5 text-mist-300" aria-hidden="true" />
                  </span>
                  {response.warning !== "no_searchable_terms" && (
                    <>
                      <h2 className="mt-4 text-lg font-semibold text-mist-100">
                        Nothing in the index matches this query
                      </h2>
                      <p className="mt-2 max-w-md text-sm leading-relaxed text-mist-400">
                        {response.total_pages > 0 && response.page > response.total_pages
                          ? `Page ${response.page} is past the last page of results.`
                          : "Check the spelling, try fewer words, remove an exclusion, or let any word match."}
                      </p>
                    </>
                  )}
                  <div className="mt-5 flex flex-wrap justify-center gap-2">
                    {response.page > 1 && response.total_pages > 0 && (
                      <button type="button" className="btn-primary" onClick={() => goToPage(1)}>
                        Go to page 1
                      </button>
                    )}
                    {response.mode === "and" && response.warning !== "no_searchable_terms" && (
                      <button type="button" className="btn-secondary" onClick={() => changeMode("or")}>
                        Switch to “Any word”
                      </button>
                    )}
                    {stats && stats.documents.indexed === 0 && (
                      <Link to="/admin" className="btn-secondary">
                        Crawl a seed URL
                        <ArrowRight className="h-4 w-4" aria-hidden="true" />
                      </Link>
                    )}
                  </div>
                </div>
              ) : (
                <ol className="space-y-4">
                  {response.results.map((result) => (
                    <ResultCard key={result.id} result={result} />
                  ))}
                </ol>
              )}

              <Pagination
                page={response.page}
                totalPages={response.total_pages}
                onChange={goToPage}
              />
            </section>
          )}
        </>
      )}
    </div>
  );
}
