"""Okapi BM25 ranking.

Formula (per query term t, summed over query terms), with the field-weighted
term frequency ``wtf = w_title*tf_title + w_desc*tf_desc + tf_body`` and the
document length ``dl = w_title*len_title + w_desc*len_desc + len_body``::

    IDF(t)   = ln(1 + (N - df(t) + 0.5) / (df(t) + 0.5))
    score(t) = IDF(t) * wtf * (k1 + 1) / (wtf + k1 * (1 - b + b * dl / avgdl))

N is the number of indexed documents, avgdl the mean weighted document length,
k1 controls term-frequency saturation and b controls length normalization.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field

from app.search.inverted_index import InMemoryIndex, PostingEntry


@dataclass(frozen=True)
class RankingParams:
    k1: float = 1.5
    b: float = 0.75
    title_boost: float = 2.5
    description_boost: float = 1.5


@dataclass(frozen=True)
class TermContribution:
    """Per-term score breakdown, returned to API clients as the explanation."""

    term: str
    df: int
    idf: float
    tf_title: int
    tf_description: int
    tf_body: int
    weighted_tf: float
    contribution: float


@dataclass
class ScoredDocument:
    doc_id: int
    score: float = 0.0
    contributions: list[TermContribution] = field(default_factory=list)


def bm25_idf(df: int, doc_count: int) -> float:
    """Robertson-Sparck Jones IDF with the +1 shift so it stays positive."""
    if doc_count <= 0 or df <= 0:
        return 0.0
    return math.log(1.0 + (doc_count - df + 0.5) / (df + 0.5))


def bm25_tf_weight(
    weighted_tf: float, doc_length: float, avgdl: float, k1: float, b: float
) -> float:
    """Saturated, length-normalized term frequency component of BM25."""
    if weighted_tf <= 0:
        return 0.0
    length_norm = doc_length / avgdl if avgdl > 0 else 0.0
    denominator = weighted_tf + k1 * (1.0 - b + b * length_norm)
    if denominator <= 0:
        return 0.0
    return weighted_tf * (k1 + 1.0) / denominator


def term_doc_maps(index: InMemoryIndex, terms: list[str]) -> dict[str, dict[int, PostingEntry]]:
    """Map each term to ``{doc_id: posting}``. Only touches the given posting lists."""
    return {term: {entry.doc_id: entry for entry in index.postings.get(term, ())} for term in terms}


def candidate_doc_ids(term_maps: dict[str, dict[int, PostingEntry]], mode: str) -> set[int]:
    """Return candidate documents for a query without scanning all documents."""
    sets = [set(posting_map) for posting_map in term_maps.values()]
    if not sets:
        return set()
    if mode == "and":
        return set.intersection(*sets)
    return set.union(*sets)


def score_bm25(
    index: InMemoryIndex,
    terms: list[str],
    params: RankingParams,
    term_maps: dict[str, dict[int, PostingEntry]],
    candidates: set[int],
) -> list[ScoredDocument]:
    """Score candidate documents with BM25. Returns documents sorted by score."""
    doc_count = index.doc_count
    avgdl = index.avgdl
    scored: dict[int, ScoredDocument] = {
        doc_id: ScoredDocument(doc_id=doc_id) for doc_id in candidates
    }

    for term in terms:
        posting_map = term_maps.get(term, {})
        df = index.df(term)
        idf = bm25_idf(df, doc_count)
        if idf <= 0:
            continue
        for doc_id, entry in posting_map.items():
            document = scored.get(doc_id)
            if document is None:
                continue
            weighted_tf = index.weighted_tf(entry, params.title_boost, params.description_boost)
            doc_length = index.doc_length(doc_id)
            contribution = idf * bm25_tf_weight(weighted_tf, doc_length, avgdl, params.k1, params.b)
            document.score += contribution
            document.contributions.append(
                TermContribution(
                    term=term,
                    df=df,
                    idf=round(idf, 6),
                    tf_title=entry.tf_title,
                    tf_description=entry.tf_description,
                    tf_body=entry.tf_body,
                    weighted_tf=weighted_tf,
                    contribution=round(contribution, 6),
                )
            )

    return sorted(scored.values(), key=lambda doc: (-doc.score, doc.doc_id))
