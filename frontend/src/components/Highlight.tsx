import { useMemo } from "react";

export interface TextPart {
  text: string;
  match: boolean;
}

function escapeRegExp(value: string): string {
  return value.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
}

/**
 * Split `text` into plain and matched parts for query highlighting.
 * The result is plain data; React renders every part as a text node,
 * so page content can never inject HTML or scripts.
 */
export function splitByTerms(text: string, terms: string[]): TextPart[] {
  const cleanTerms = Array.from(
    new Set(
      terms
        .map((term) => term.trim())
        .filter((term) => term.length > 0 && term.length <= 60),
    ),
  ).sort((a, b) => b.length - a.length);

  if (!text) return [];
  if (cleanTerms.length === 0) return [{ text, match: false }];

  const pattern = new RegExp(`(${cleanTerms.map(escapeRegExp).join("|")})`, "gi");
  const parts: TextPart[] = [];
  let lastIndex = 0;
  for (const found of text.matchAll(pattern)) {
    const index = found.index ?? 0;
    if (index > lastIndex) {
      parts.push({ text: text.slice(lastIndex, index), match: false });
    }
    parts.push({ text: found[0], match: true });
    lastIndex = index + found[0].length;
  }
  if (lastIndex < text.length) {
    parts.push({ text: text.slice(lastIndex), match: false });
  }
  return parts;
}

interface HighlightProps {
  text: string;
  terms: string[];
  className?: string;
}

export default function Highlight({ text, terms, className }: HighlightProps) {
  const parts = useMemo(() => splitByTerms(text, terms), [text, terms]);
  return (
    <span className={className}>
      {parts.map((part, index) =>
        part.match ? (
          <mark key={index} className="mark">
            {part.text}
          </mark>
        ) : (
          <span key={index}>{part.text}</span>
        ),
      )}
    </span>
  );
}
