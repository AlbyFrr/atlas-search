import { CornerDownLeft, Loader2, Search, X } from "lucide-react";
import {
  useEffect,
  useId,
  useRef,
  useState,
  type FormEvent,
  type KeyboardEvent,
} from "react";
import { api } from "../services/api";
import { formatNumber } from "../services/format";
import type { SuggestItem } from "../types/api";
import { useDebouncedValue } from "../hooks/useDebouncedValue";

interface SearchBarProps {
  value: string;
  onChange: (value: string) => void;
  onSubmit: (value: string) => void;
  size?: "hero" | "compact";
  autoFocus?: boolean;
  loading?: boolean;
}

/** Extract the partial word at the end of the input, if any, for suggestions. */
export function suggestPrefix(text: string): string {
  if (!text || /\s$/.test(text)) return "";
  const tail = text.split(/\s+/).pop() ?? "";
  const cleaned = tail.replace(/^[-"+]+/, "").replace(/"$/, "");
  if (cleaned.length < 2) return "";
  return /^[\p{L}\p{N}]+$/u.test(cleaned) ? cleaned : "";
}

/** Replace the trailing partial word with the chosen suggestion. */
export function applySuggestion(text: string, term: string): string {
  const match = text.match(/(\S*)$/);
  const tail = match ? match[1] : "";
  if (tail.trim().length === 0) {
    return `${text}${term}`.trim();
  }
  return text.slice(0, text.length - tail.length) + term;
}

export default function SearchBar({
  value,
  onChange,
  onSubmit,
  size = "compact",
  autoFocus = false,
  loading = false,
}: SearchBarProps) {
  const [focused, setFocused] = useState(false);
  const [suggestions, setSuggestions] = useState<SuggestItem[]>([]);
  const [activeIndex, setActiveIndex] = useState(-1);
  const inputRef = useRef<HTMLInputElement>(null);
  const listId = useId();
  const debounced = useDebouncedValue(value, 140);
  const hero = size === "hero";

  useEffect(() => {
    const prefix = suggestPrefix(debounced);
    if (!prefix) {
      setSuggestions([]);
      setActiveIndex(-1);
      return;
    }
    const controller = new AbortController();
    api
      .suggest(prefix, controller.signal)
      .then((response) => {
        setSuggestions(response.suggestions);
        setActiveIndex(-1);
      })
      .catch(() => {
        if (!controller.signal.aborted) setSuggestions([]);
      });
    return () => controller.abort();
  }, [debounced]);

  const open = focused && suggestions.length > 0;

  const pick = (term: string) => {
    const next = applySuggestion(value, term);
    onChange(next);
    setSuggestions([]);
    setActiveIndex(-1);
    setFocused(false);
    inputRef.current?.blur();
    onSubmit(next);
  };

  const handleSubmit = (event: FormEvent) => {
    event.preventDefault();
    if (open && activeIndex >= 0 && suggestions[activeIndex]) {
      pick(suggestions[activeIndex].term);
      return;
    }
    setFocused(false);
    inputRef.current?.blur();
    onSubmit(value);
  };

  const handleKeyDown = (event: KeyboardEvent<HTMLInputElement>) => {
    if (event.key === "ArrowDown" && open) {
      event.preventDefault();
      setActiveIndex((index) => (index + 1) % suggestions.length);
    } else if (event.key === "ArrowUp" && open) {
      event.preventDefault();
      setActiveIndex((index) => (index <= 0 ? suggestions.length - 1 : index - 1));
    } else if (event.key === "Escape") {
      setFocused(false);
      setActiveIndex(-1);
    }
  };

  const clear = () => {
    onChange("");
    setSuggestions([]);
    setActiveIndex(-1);
    inputRef.current?.focus();
  };

  return (
    <div
      className="relative w-full"
      onBlur={(event) => {
        if (!event.currentTarget.contains(event.relatedTarget as Node | null)) {
          setFocused(false);
        }
      }}
    >
      <form
        role="search"
        onSubmit={handleSubmit}
        className={[
          "group flex w-full items-center gap-2 border bg-ink-850/90 transition-all duration-200",
          hero
            ? "rounded-2xl border-white/10 px-4 py-2.5 shadow-card focus-within:border-accent-400/60 focus-within:shadow-glow sm:px-5 sm:py-3"
            : "rounded-xl border-white/10 px-3 py-1.5 focus-within:border-accent-400/60 focus-within:shadow-glow",
        ].join(" ")}
      >
        <Search
          aria-hidden="true"
          className={[
            "shrink-0 text-mist-500 transition-colors group-focus-within:text-accent-400",
            hero ? "h-5 w-5 sm:h-6 sm:w-6" : "h-4 w-4",
          ].join(" ")}
        />
        <input
          ref={inputRef}
          type="search"
          name="q"
          value={value}
          onChange={(event) => onChange(event.target.value)}
          onFocus={() => setFocused(true)}
          onKeyDown={handleKeyDown}
          placeholder={'Search the Atlas index — try "inverted index" or python -basics'}
          autoComplete="off"
          autoCorrect="off"
          autoCapitalize="off"
          spellCheck={false}
          autoFocus={autoFocus}
          enterKeyHint="search"
          maxLength={256}
          role="combobox"
          aria-expanded={open}
          aria-controls={listId}
          aria-autocomplete="list"
          aria-label="Search query"
          className={[
            "min-w-0 flex-1 bg-transparent text-mist-50 placeholder:text-mist-500 focus:outline-none [&::-webkit-search-cancel-button]:hidden",
            hero ? "py-1 text-base sm:text-lg" : "text-sm sm:text-base",
          ].join(" ")}
        />
        {value.length > 0 && (
          <button
            type="button"
            onClick={clear}
            aria-label="Clear search"
            className="grid h-7 w-7 shrink-0 cursor-pointer place-items-center rounded-full text-mist-400 transition-colors hover:bg-white/10 hover:text-mist-100"
          >
            <X className="h-4 w-4" />
          </button>
        )}
        <button
          type="submit"
          aria-label="Search"
          className={[
            "inline-flex shrink-0 cursor-pointer items-center gap-1.5 rounded-lg bg-accent-400 font-medium text-ink-950 transition-colors hover:bg-accent-300 active:bg-accent-500",
            hero ? "px-4 py-2 text-sm" : "px-3 py-1.5 text-sm",
          ].join(" ")}
        >
          {loading ? (
            <Loader2 className="h-4 w-4 animate-spin" aria-hidden="true" />
          ) : (
            <CornerDownLeft className="h-4 w-4" aria-hidden="true" />
          )}
          <span className={hero ? "inline" : "hidden sm:inline"}>Search</span>
        </button>
      </form>

      {open && (
        <ul
          id={listId}
          role="listbox"
          aria-label="Query suggestions"
          className="absolute inset-x-0 top-[calc(100%+8px)] z-30 overflow-hidden rounded-xl border border-white/10 bg-ink-850/95 py-1 shadow-2xl backdrop-blur-md"
        >
          {suggestions.map((item, index) => (
            <li key={item.term} role="option" aria-selected={index === activeIndex}>
              <button
                type="button"
                tabIndex={-1}
                onMouseDown={(event) => event.preventDefault()}
                onMouseEnter={() => setActiveIndex(index)}
                onClick={() => pick(item.term)}
                className={[
                  "flex w-full cursor-pointer items-center justify-between gap-3 px-4 py-2 text-left text-sm transition-colors",
                  index === activeIndex ? "bg-white/10 text-mist-50" : "text-mist-200",
                ].join(" ")}
              >
                <span className="inline-flex min-w-0 items-center gap-2">
                  <Search className="h-3.5 w-3.5 shrink-0 text-mist-500" aria-hidden="true" />
                  <span className="truncate font-mono">{item.term}</span>
                </span>
                <span className="chip shrink-0">{formatNumber(item.df)} docs</span>
              </button>
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}
