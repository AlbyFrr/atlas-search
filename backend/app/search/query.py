"""Query parsing.

Supported syntax:
  * plain words            -> terms (mode ``and`` requires all, ``or`` requires any)
  * ``"exact phrase"``     -> phrase filter (terms must appear next to each other)
  * ``-word`` / ``-"phrase"`` -> exclude matching documents
  * ``OR`` (upper case)    -> switch the query to OR mode
  * ``AND`` (upper case)   -> explicit AND (the default)
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

from app.indexing.text import normalize_whitespace
from app.indexing.tokenizer import analyze

_ITEM_RE = re.compile(r'(-?)"([^"]*)"|(-?)([^\s"]+)')


class QueryError(ValueError):
    """Raised for malformed or oversized queries. Maps to HTTP 400/422."""


@dataclass(frozen=True)
class Phrase:
    terms: tuple[str, ...]
    offsets: tuple[int, ...]
    text: str


@dataclass
class ParsedQuery:
    raw: str
    terms: list[str] = field(default_factory=list)
    phrases: list[Phrase] = field(default_factory=list)
    excluded_terms: list[str] = field(default_factory=list)
    excluded_phrases: list[Phrase] = field(default_factory=list)
    mode: str = "and"
    skipped_stopwords: int = 0

    @property
    def is_blank(self) -> bool:
        return not self.raw.strip()

    @property
    def has_searchable_terms(self) -> bool:
        return bool(self.terms)

    @property
    def highlight_terms(self) -> list[str]:
        seen: list[str] = []
        for term in self.terms + [t for p in self.phrases for t in p.terms]:
            if term not in seen:
                seen.append(term)
        return seen


def _analyze_phrase(text: str) -> Phrase | None:
    pairs = analyze(text)
    if not pairs:
        return None
    first_position = pairs[0][1]
    return Phrase(
        terms=tuple(term for term, _ in pairs),
        offsets=tuple(position - first_position for _, position in pairs),
        text=normalize_whitespace(text),
    )


def parse_query(
    raw: str, *, mode: str = "and", max_terms: int = 16, max_length: int = 256
) -> ParsedQuery:
    """Parse a raw query string into terms, phrases and exclusions."""
    if mode not in {"and", "or"}:
        raise QueryError("mode must be 'and' or 'or'.")
    text = (raw or "").strip()
    if len(text) > max_length:
        raise QueryError(f"Query is too long. The limit is {max_length} characters.")
    if text.count('"') % 2 == 1:
        raise QueryError("Unbalanced quotes in query.")
    parsed = ParsedQuery(raw=text, mode=mode)
    if not text:
        return parsed

    for match in _ITEM_RE.finditer(text):
        if match.group(2) is not None:
            negated = match.group(1) == "-"
            phrase = _analyze_phrase(match.group(2))
            if phrase is None:
                parsed.skipped_stopwords += 1
                continue
            if negated:
                parsed.excluded_phrases.append(phrase)
                for term in phrase.terms:
                    if term not in parsed.excluded_terms:
                        parsed.excluded_terms.append(term)
            else:
                parsed.phrases.append(phrase)
                for term in phrase.terms:
                    if term not in parsed.terms:
                        parsed.terms.append(term)
            continue

        negated = match.group(3) == "-"
        word = match.group(4)
        if word.startswith("+"):
            word = word[1:]
            negated = False
        if not negated and word.upper() == "OR":
            parsed.mode = "or"
            continue
        if not negated and word.upper() == "AND":
            continue
        if word == "-":
            continue
        terms = [term for term, _ in analyze(word)]
        if not terms:
            parsed.skipped_stopwords += 1
            continue
        for term in terms:
            if negated:
                if term not in parsed.excluded_terms:
                    parsed.excluded_terms.append(term)
            elif term not in parsed.terms:
                parsed.terms.append(term)

    if len(parsed.terms) > max_terms:
        raise QueryError(f"Query has too many terms. The limit is {max_terms}.")

    # A trailing OR without a right-hand term is a syntax error.
    if parsed.mode == "or" and mode == "and" and not parsed.terms:
        parsed.mode = mode
    return parsed
