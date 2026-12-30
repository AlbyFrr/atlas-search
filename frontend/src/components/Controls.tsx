import type { Mode, Ranking } from "../types/api";

interface ControlsProps {
  mode: Mode;
  ranking: Ranking;
  onModeChange: (mode: Mode) => void;
  onRankingChange: (ranking: Ranking) => void;
}

const MODES: { value: Mode; label: string; hint: string }[] = [
  { value: "and", label: "All words", hint: "Every word must appear in the document (AND)" },
  { value: "or", label: "Any word", hint: "At least one word must appear (OR)" },
];

const RANKINGS: { value: Ranking; label: string; hint: string }[] = [
  { value: "bm25", label: "BM25", hint: "Okapi BM25 with field boosts (default)" },
  { value: "tfidf", label: "TF-IDF", hint: "Classic TF-IDF baseline for comparison" },
  { value: "semantic", label: "Semantic", hint: "Vector similarity (local model or lexical fallback)" },
  { value: "hybrid", label: "Hybrid", hint: "BM25 blended with vector similarity" },
];

function Segmented<T extends string>({
  label,
  value,
  options,
  onChange,
}: {
  label: string;
  value: T;
  options: { value: T; label: string; hint: string }[];
  onChange: (value: T) => void;
}) {
  return (
    <div className="flex items-center gap-2">
      <span className="text-[11px] font-medium tracking-wider text-mist-500 uppercase">{label}</span>
      <div
        role="group"
        aria-label={label}
        className="inline-flex rounded-lg border border-white/10 bg-ink-900/70 p-0.5"
      >
        {options.map((option) => {
          const active = option.value === value;
          return (
            <button
              key={option.value}
              type="button"
              title={option.hint}
              aria-pressed={active}
              onClick={() => onChange(option.value)}
              className={[
                "cursor-pointer rounded-md px-2.5 py-1 text-xs font-medium transition-colors duration-150",
                active
                  ? "bg-accent-400 text-ink-950 shadow-sm"
                  : "text-mist-400 hover:text-mist-100",
              ].join(" ")}
            >
              {option.label}
            </button>
          );
        })}
      </div>
    </div>
  );
}

export default function Controls({ mode, ranking, onModeChange, onRankingChange }: ControlsProps) {
  return (
    <div className="flex flex-wrap items-center gap-x-5 gap-y-2">
      <Segmented label="Match" value={mode} options={MODES} onChange={onModeChange} />
      <Segmented label="Rank" value={ranking} options={RANKINGS} onChange={onRankingChange} />
    </div>
  );
}
