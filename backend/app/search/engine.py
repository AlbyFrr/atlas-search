"""Query execution: candidate selection, phrase filtering, ranking and pagination."""

from __future__ import annotations

from dataclasses import dataclass, field

from app.search.bm25 import (
    RankingParams,
    bm25_idf,
    candidate_doc_ids,
    score_bm25,
    term_doc_maps,
)
from app.search.inverted_index import InMemoryIndex, PostingEntry
from app.search.query import ParsedQuery, Phrase
from app.search.tfidf import score_tfidf

RANKING_MODES = ("bm25", "tfidf", "semantic", "hybrid")
QUERY_MODES = ("and", "or")

PHRASE_BONUS = 0.5
TITLE_PHRASE_MULTIPLIER = 1.5
_FIELD_ORDER = ("title", "description", "body")


@dataclass
class SearchHit:
    doc_id: int
    score: float
    contributions: list = field(default_factory=list)
    phrase_bonus: float = 0.0
    matched_phrases: list[str] = field(default_factory=list)
    semantic_score: float | None = None


@dataclass
class EngineResult:
    hits: list[SearchHit]
    total: int
    parsed: ParsedQuery
    ranking: str
    page: int
    page_size: int
    warning: str | None = None


def phrase_match_field(entry_map: dict[str, PostingEntry], phrase: Phrase) -> str | None:
    """Return the first field (title, description, body) that holds the phrase."""
    for field_name in _FIELD_ORDER:
        position_sets: list[set[int]] = []
        for term in phrase.terms:
            posting = entry_map.get(term)
            if posting is None:
                break
            positions = posting.positions.get(field_name)
            if not positions:
                break
            position_sets.append(set(positions))
        else:
            for start in position_sets[0]:
                if all(
                    start + offset in positions
                    for offset, positions in zip(phrase.offsets, position_sets, strict=False)
                ):
                    return field_name
    return None


def _excluded_doc_ids(index: InMemoryIndex, parsed: ParsedQuery) -> set[int]:
    excluded: set[int] = set()
    for term in parsed.excluded_terms:
        excluded.update(entry.doc_id for entry in index.postings.get(term, ()))
    for phrase in parsed.excluded_phrases:
        unique_terms = list(dict.fromkeys(phrase.terms))
        maps = [{entry.doc_id: entry for entry in index.postings.get(t, ())} for t in unique_terms]
        if not maps or any(not m for m in maps):
            continue
        common = set(maps[0])
        for posting_map in maps[1:]:
            common &= set(posting_map)
        for doc_id in common:
            entry_map = {term: maps[i][doc_id] for i, term in enumerate(unique_terms)}
            if phrase_match_field(entry_map, phrase):
                excluded.add(doc_id)
    return excluded


def _empty(
    parsed: ParsedQuery, ranking: str, page: int, page_size: int, warning: str | None
) -> EngineResult:
    return EngineResult(
        hits=[],
        total=0,
        parsed=parsed,
        ranking=ranking,
        page=page,
        page_size=page_size,
        warning=warning,
    )


def _apply_phrase_bonus(
    index: InMemoryIndex,
    parsed: ParsedQuery,
    scored_docs: list,
    doc_entry_maps: dict[int, dict[str, PostingEntry]],
) -> list[SearchHit]:
    idf_cache = {
        term: bm25_idf(index.df(term), index.doc_count)
        for phrase in parsed.phrases
        for term in phrase.terms
    }
    hits: list[SearchHit] = []
    for scored in scored_docs:
        bonus = 0.0
        matched: list[str] = []
        entry_map = doc_entry_maps.get(scored.doc_id, {})
        for phrase in parsed.phrases:
            field_name = phrase_match_field(entry_map, phrase)
            if field_name is None:
                continue
            idf_sum = sum(idf_cache[term] for term in dict.fromkeys(phrase.terms))
            multiplier = TITLE_PHRASE_MULTIPLIER if field_name == "title" else 1.0
            bonus += PHRASE_BONUS * idf_sum * multiplier
            matched.append(phrase.text)
        hits.append(
            SearchHit(
                doc_id=scored.doc_id,
                score=scored.score + bonus,
                contributions=scored.contributions,
                phrase_bonus=round(bonus, 6),
                matched_phrases=matched,
            )
        )
    hits.sort(key=lambda hit: (-hit.score, hit.doc_id))
    return hits


def search_index(
    index: InMemoryIndex,
    parsed: ParsedQuery,
    *,
    ranking: str = "bm25",
    params: RankingParams | None = None,
    page: int = 1,
    page_size: int = 10,
) -> EngineResult:
    """Run a keyword query (BM25 or TF-IDF) against an in-memory index snapshot."""
    if ranking not in ("bm25", "tfidf"):
        raise ValueError(f"Keyword ranking must be 'bm25' or 'tfidf', got {ranking!r}.")
    params = params or RankingParams()
    if not parsed.has_searchable_terms:
        return _empty(
            parsed,
            ranking,
            page,
            page_size,
            "empty_query" if parsed.is_blank else "no_searchable_terms",
        )

    terms = parsed.terms
    term_maps = term_doc_maps(index, terms)
    candidates = candidate_doc_ids(term_maps, parsed.mode)

    needs_entry_maps = bool(parsed.phrases or parsed.excluded_terms or parsed.excluded_phrases)
    doc_entry_maps: dict[int, dict[str, PostingEntry]] = {}
    if needs_entry_maps:
        for term, posting_map in term_maps.items():
            for doc_id, entry in posting_map.items():
                doc_entry_maps.setdefault(doc_id, {})[term] = entry

    excluded = _excluded_doc_ids(index, parsed)
    if excluded:
        candidates -= excluded

    if parsed.phrases and candidates:
        candidates = {
            doc_id
            for doc_id in candidates
            if all(
                phrase_match_field(doc_entry_maps.get(doc_id, {}), phrase) is not None
                for phrase in parsed.phrases
            )
        }

    if not candidates:
        return _empty(parsed, ranking, page, page_size, None)

    scorer = score_bm25 if ranking == "bm25" else score_tfidf
    scored_docs = scorer(index, terms, params, term_maps, candidates)
    hits = (
        _apply_phrase_bonus(index, parsed, scored_docs, doc_entry_maps)
        if parsed.phrases
        else [
            SearchHit(
                doc_id=scored.doc_id,
                score=scored.score,
                contributions=scored.contributions,
            )
            for scored in scored_docs
        ]
    )

    total = len(hits)
    start = (page - 1) * page_size
    return EngineResult(
        hits=hits[start : start + page_size],
        total=total,
        parsed=parsed,
        ranking=ranking,
        page=page,
        page_size=page_size,
    )


def keyword_scores(
    index: InMemoryIndex, parsed: ParsedQuery, *, ranking: str, params: RankingParams
) -> list[SearchHit]:
    """Return all keyword hits (no pagination), used by hybrid ranking."""
    result = search_index(index, parsed, ranking=ranking, params=params, page=1, page_size=1)
    if not result.hits and result.total == 0:
        return []
    full = search_index(
        index, parsed, ranking=ranking, params=params, page=1, page_size=max(result.total, 1)
    )
    return full.hits


def search_hybrid(
    index: InMemoryIndex,
    parsed: ParsedQuery,
    semantic_scores: dict[int, float],
    *,
    alpha: float,
    ranking: str = "bm25",
    params: RankingParams | None = None,
    page: int = 1,
    page_size: int = 10,
) -> EngineResult:
    """Combine keyword scores (normalized) with semantic cosine similarity.

    ``combined = (1 - alpha) * bm25 / max_bm25 + alpha * max(cosine, 0)``
    """
    params = params or RankingParams()
    alpha = min(max(alpha, 0.0), 1.0)
    if not parsed.has_searchable_terms:
        return _empty(parsed, "hybrid", page, page_size, "no_searchable_terms")

    keyword_hits = keyword_scores(index, parsed, ranking=ranking, params=params)
    max_keyword = max((hit.score for hit in keyword_hits), default=0.0)
    by_doc = {hit.doc_id: hit for hit in keyword_hits}

    combined: list[SearchHit] = []
    for doc_id in set(by_doc) | set(semantic_scores):
        keyword_score = by_doc[doc_id].score if doc_id in by_doc else 0.0
        cosine = max(semantic_scores.get(doc_id, 0.0), 0.0)
        normalized = keyword_score / max_keyword if max_keyword > 0 else 0.0
        total = (1.0 - alpha) * normalized + alpha * cosine
        if total <= 0:
            continue
        base = by_doc.get(doc_id)
        combined.append(
            SearchHit(
                doc_id=doc_id,
                score=total,
                contributions=base.contributions if base else [],
                phrase_bonus=base.phrase_bonus if base else 0.0,
                matched_phrases=base.matched_phrases if base else [],
                semantic_score=round(cosine, 6),
            )
        )
    combined.sort(key=lambda hit: (-hit.score, hit.doc_id))
    total_hits = len(combined)
    start = (page - 1) * page_size
    return EngineResult(
        hits=combined[start : start + page_size],
        total=total_hits,
        parsed=parsed,
        ranking="hybrid",
        page=page,
        page_size=page_size,
    )
