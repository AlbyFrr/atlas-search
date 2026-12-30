import { ChevronDown, Globe, SlidersHorizontal } from "lucide-react";
import { useState } from "react";
import { formatDateTime, formatScore, shortUrl } from "../services/format";
import type { RankingExplanation, SearchResult } from "../types/api";
import Highlight from "./Highlight";

function ExplanationPanel({ explanation }: { explanation: RankingExplanation }) {
  return (
    <div className="mt-3 rounded-xl border border-white/10 bg-ink-900/70 p-4 text-xs">
      <div className="flex flex-wrap items-center gap-x-4 gap-y-1 font-mono text-mist-400">
        <span className="text-accent-300">algorithm: {explanation.algorithm}</span>
        {explanation.k1 !== null && <span>k1: {explanation.k1}</span>}
        {explanation.b !== null && <span>b: {explanation.b}</span>}
        <span>title boost: ×{explanation.title_boost}</span>
        <span>description boost: ×{explanation.description_boost}</span>
        {explanation.phrase_bonus > 0 && <span>phrase bonus: +{formatScore(explanation.phrase_bonus)}</span>}
        {explanation.semantic_score !== null && (
          <span>cosine: {formatScore(explanation.semantic_score)}</span>
        )}
      </div>
      {explanation.matched_phrases.length > 0 && (
        <p className="mt-2 text-mist-400">
          Matched phrases:{" "}
          {explanation.matched_phrases.map((phrase) => (
            <span key={phrase} className="chip mr-1.5">
              “{phrase}”
            </span>
          ))}
        </p>
      )}
      {explanation.semantic_backend !== null && (
        <p className="mt-2 text-mist-400">Embedding backend: {explanation.semantic_backend}</p>
      )}
      {explanation.terms.length > 0 ? (
        <div className="mt-3 overflow-x-auto">
          <table className="w-full min-w-[420px] text-left font-mono">
            <thead className="text-[10px] tracking-wider text-mist-500 uppercase">
              <tr>
                <th className="py-1.5 pr-3 font-medium">Term</th>
                <th className="py-1.5 pr-3 font-medium">df</th>
                <th className="py-1.5 pr-3 font-medium">idf</th>
                <th className="py-1.5 pr-3 font-medium">tf title/desc/body</th>
                <th className="py-1.5 text-right font-medium">Score</th>
              </tr>
            </thead>
            <tbody className="text-mist-300">
              {explanation.terms.map((term) => (
                <tr key={term.term} className="border-t border-white/5">
                  <td className="py-1.5 pr-3 text-mist-100">{term.term}</td>
                  <td className="py-1.5 pr-3">{term.df}</td>
                  <td className="py-1.5 pr-3">{term.idf.toFixed(3)}</td>
                  <td className="py-1.5 pr-3">
                    {term.tf_title} / {term.tf_description} / {term.tf_body}
                  </td>
                  <td className="py-1.5 text-right text-accent-300">
                    +{formatScore(term.contribution)}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      ) : (
        explanation.algorithm === "semantic" && (
          <p className="mt-3 text-mist-400">
            Semantic ranking orders documents by cosine similarity between the query vector and each
            document vector; there are no per-term contributions.
          </p>
        )
      )}
    </div>
  );
}

export default function ResultCard({ result }: { result: SearchResult }) {
  const [open, setOpen] = useState(false);
  const hasExplanation = result.explanation !== null;

  return (
    <li className="surface animate-rise p-5 transition-colors duration-200 hover:border-white/15">
      <div className="flex items-center justify-between gap-3">
        <div className="flex min-w-0 items-center gap-2 text-xs text-mist-400">
          <span className="grid h-6 w-6 shrink-0 place-items-center rounded-md border border-white/10 bg-white/5">
            <Globe className="h-3.5 w-3.5 text-accent-300" aria-hidden="true" />
          </span>
          <span className="truncate font-mono text-mist-300">{shortUrl(result.url)}</span>
        </div>
        <span
          className="chip shrink-0 border-accent-400/20 bg-accent-400/10 text-accent-200"
          title="Relevance score from the ranking function"
        >
          score {formatScore(result.score)}
        </span>
      </div>

      <h3 className="mt-3 text-lg leading-snug font-semibold tracking-tight text-mist-50">
        <a
          href={result.url}
          target="_blank"
          rel="noopener noreferrer nofollow"
          className="decoration-accent-400/50 underline-offset-4 transition-colors hover:text-accent-200 hover:underline"
        >
          <Highlight text={result.title} terms={result.highlight_terms} />
        </a>
      </h3>

      {result.description && (
        <p className="mt-1.5 text-sm text-mist-400">
          <Highlight text={result.description} terms={result.highlight_terms} />
        </p>
      )}

      <p className="mt-2.5 text-sm leading-relaxed text-mist-300">
        <Highlight text={result.snippet} terms={result.highlight_terms} />
      </p>

      <div className="mt-4 flex flex-wrap items-center justify-between gap-2 text-xs text-mist-500">
        <span>
          {result.content_length > 0
            ? `${result.content_length.toLocaleString("en-US")} indexed terms`
            : "Duplicate content"}
          {result.indexed_at ? ` · indexed ${formatDateTime(result.indexed_at)}` : ""}
          {` · crawled ${formatDateTime(result.last_crawled_at)}`}
        </span>
        {hasExplanation && (
          <button
            type="button"
            onClick={() => setOpen((value) => !value)}
            aria-expanded={open}
            className="inline-flex cursor-pointer items-center gap-1.5 rounded-md px-2 py-1 font-medium text-mist-400 transition-colors hover:bg-white/5 hover:text-accent-200"
          >
            <SlidersHorizontal className="h-3.5 w-3.5" aria-hidden="true" />
            Why this result?
            <ChevronDown
              className={`h-3.5 w-3.5 transition-transform duration-200 ${open ? "rotate-180" : ""}`}
              aria-hidden="true"
            />
          </button>
        )}
      </div>

      {open && result.explanation && <ExplanationPanel explanation={result.explanation} />}
    </li>
  );
}
