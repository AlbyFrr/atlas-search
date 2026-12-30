"""Classic TF-IDF ranking, kept as a comparison baseline for BM25.

Formula (per query term t, summed over query terms), with the same
field-weighted term frequency ``wtf`` as BM25::

    IDF(t)   = ln((N + 1) / (df(t) + 1)) + 1
    score(t) = (1 + ln(wtf)) * IDF(t)
    score(d) = sum_t score(t) / sqrt(dl)

The final division by ``sqrt(dl)`` is cosine-style length normalization.
"""

from __future__ import annotations

import math
from dataclasses import dataclass

from app.search.bm25 import RankingParams, ScoredDocument, TermContribution
from app.search.inverted_index import InMemoryIndex, PostingEntry


@dataclass(frozen=True)
class TfidfParams:
    title_boost: float = 2.5
    description_boost: float = 1.5


def tfidf_params_from(ranking: RankingParams) -> TfidfParams:
    return TfidfParams(title_boost=ranking.title_boost, description_boost=ranking.description_boost)


def tfidf_idf(df: int, doc_count: int) -> float:
    return math.log((doc_count + 1.0) / (df + 1.0)) + 1.0


def tfidf_tf_weight(weighted_tf: float) -> float:
    """Sublinear (logarithmic) term frequency damping."""
    if weighted_tf <= 0:
        return 0.0
    return 1.0 + math.log(weighted_tf)


def score_tfidf(
    index: InMemoryIndex,
    terms: list[str],
    params: RankingParams,
    term_maps: dict[str, dict[int, PostingEntry]],
    candidates: set[int],
) -> list[ScoredDocument]:
    """Score candidate documents with TF-IDF. Returns documents sorted by score."""
    doc_count = index.doc_count
    scored: dict[int, ScoredDocument] = {
        doc_id: ScoredDocument(doc_id=doc_id) for doc_id in candidates
    }

    for term in terms:
        posting_map = term_maps.get(term, {})
        df = index.df(term)
        idf = tfidf_idf(df, doc_count)
        for doc_id, entry in posting_map.items():
            document = scored.get(doc_id)
            if document is None:
                continue
            weighted_tf = index.weighted_tf(entry, params.title_boost, params.description_boost)
            contribution = tfidf_tf_weight(weighted_tf) * idf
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

    for document in scored.values():
        doc_length = index.doc_length(document.doc_id)
        if doc_length > 0:
            document.score = document.score / math.sqrt(doc_length)

    return sorted(scored.values(), key=lambda doc: (-doc.score, doc.doc_id))
