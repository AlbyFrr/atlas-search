"""BM25, TF-IDF, phrase matching, candidates and pagination tests."""

from __future__ import annotations

import math

import pytest

from app.search.bm25 import RankingParams, bm25_idf, bm25_tf_weight, score_bm25
from app.search.engine import search_hybrid, search_index
from app.search.inverted_index import InMemoryIndex, PostingEntry
from app.search.query import parse_query
from app.search.tfidf import score_tfidf
from tests.conftest import seed_documents

DOCS = [
    {
        "url": "https://example.com/python-index",
        "title": "Python Inverted Index",
        "description": "How an inverted index works",
        "content": (
            "An inverted index maps terms to documents. Python makes building an inverted "
            "index simple. BM25 ranking scores documents."
        ),
    },
    {
        "url": "https://example.com/python-basics",
        "title": "Python Basics",
        "description": "Learn Python programming",
        "content": (
            "Python is a programming language. Variables, loops and functions. "
            "A beginner guide to Python."
        ),
    },
    {
        "url": "https://example.com/search-ranking",
        "title": "Search Ranking with BM25",
        "description": "Ranking search results",
        "content": (
            "BM25 is a ranking function used by search engines. BM25 scores documents by term "
            "frequency and inverse document frequency. Ranking matters."
        ),
    },
    {
        "url": "https://example.com/gardening",
        "title": "Gardening Tips",
        "description": "Grow tomatoes",
        "content": "Water your tomatoes daily. Gardening is relaxing. Compost helps plants grow.",
    },
]

# Hand-computed weighted lengths (title weight 2.5, description weight 1.5, body weight 1.0):
#   doc1: 3 title, 3 desc, 15 body -> 27.0
#   doc2: 2 title, 3 desc,  9 body -> 18.5
#   doc3: 3 title, 3 desc, 16 body -> 28.0
#   doc4: 2 title, 2 desc,  9 body -> 17.0
AVGDL = (27.0 + 18.5 + 28.0 + 17.0) / 4


@pytest.fixture
def corpus(app):
    ids = seed_documents(app, DOCS)
    return {"app": app, "ids": ids}


@pytest.fixture
def snapshot(corpus):
    with corpus["app"].state.sessionmaker() as session:
        from app.search.inverted_index import load_index

        return load_index(session, version=0, title_boost=2.5, description_boost=1.5)


def urls_of(result, corpus):
    id_to_url = {
        "https://example.com/python-index": corpus["ids"][0],
        "https://example.com/python-basics": corpus["ids"][1],
        "https://example.com/search-ranking": corpus["ids"][2],
        "https://example.com/gardening": corpus["ids"][3],
    }
    return [
        url for url, doc_id in id_to_url.items() if doc_id in {hit.doc_id for hit in result.hits}
    ]


def test_snapshot_has_expected_statistics(snapshot):
    assert snapshot.doc_count == 4
    assert snapshot.avgdl == pytest.approx(AVGDL)
    assert snapshot.total_length == pytest.approx(90.5)
    assert snapshot.doc_length(1) == pytest.approx(27.0)
    assert snapshot.df("bm25") == 2
    assert snapshot.df("python") == 2
    assert snapshot.df("nonexistent") == 0


def test_bm25_formula_values_are_exact():
    assert bm25_idf(2, 4) == pytest.approx(math.log(2.0))
    assert bm25_idf(0, 4) == 0.0
    assert bm25_idf(4, 4) == pytest.approx(math.log(1 + 0.5 / 4.5))

    # tf=1, dl=27, avgdl=22.625, k1=1.5, b=0.75
    expected = 1 * 2.5 / (1 + 1.5 * (1 - 0.75 + 0.75 * 27 / AVGDL))
    assert bm25_tf_weight(1, 27, AVGDL, 1.5, 0.75) == pytest.approx(expected)
    assert bm25_tf_weight(0, 27, AVGDL, 1.5, 0.75) == 0.0


def test_bm25_scores_match_hand_computed_values(snapshot, corpus):
    params = RankingParams(k1=1.5, b=0.75, title_boost=2.5, description_boost=1.5)
    parsed = parse_query("bm25")
    result = search_index(snapshot, parsed, ranking="bm25", params=params)
    assert result.total == 2
    top, second = result.hits
    assert top.doc_id == corpus["ids"][2]  # doc3 has BM25 twice in the body
    assert second.doc_id == corpus["ids"][0]

    idf = math.log(1 + (4 - 2 + 0.5) / (2 + 0.5))
    # doc3: BM25 appears once in the title (weight 2.5) and twice in the body -> wtf 4.5, dl 28
    # doc1: BM25 appears once in the body -> wtf 1.0, dl 27
    expected_doc3 = idf * (4.5 * 2.5) / (4.5 + 1.5 * (1 - 0.75 + 0.75 * 28.0 / AVGDL))
    expected_doc1 = idf * (1.0 * 2.5) / (1.0 + 1.5 * (1 - 0.75 + 0.75 * 27.0 / AVGDL))
    assert top.score == pytest.approx(expected_doc3, rel=1e-6)
    assert second.score == pytest.approx(expected_doc1, rel=1e-6)
    assert top.contributions[0].term == "bm25"
    assert top.contributions[0].tf_title == 1
    assert top.contributions[0].tf_body == 2
    assert top.contributions[0].weighted_tf == 4.5
    assert top.contributions[0].df == 2
    assert top.contributions[0].idf == pytest.approx(idf, rel=1e-5)


def test_title_boost_puts_title_match_first_with_equal_body_lengths():
    # Two synthetic documents with identical lengths; only doc 1 has the term in the title.
    index = InMemoryIndex()
    index.postings["atlas"] = [
        PostingEntry(doc_id=1, tf_title=1, tf_description=0, tf_body=1, positions={}),
        PostingEntry(doc_id=2, tf_title=0, tf_description=0, tf_body=1, positions={}),
    ]
    index.doc_lengths = {1: 12.5, 2: 10.0, 3: 10.0}
    index.total_length = 32.5
    params = RankingParams(k1=1.5, b=0.75, title_boost=2.5, description_boost=1.5)
    parsed = parse_query("atlas")
    hits = search_index(index, parsed, ranking="bm25", params=params).hits
    assert [hit.doc_id for hit in hits] == [1, 2]
    assert hits[0].score > hits[1].score
    assert hits[0].contributions[0].weighted_tf == 3.5
    assert hits[1].contributions[0].weighted_tf == 1.0


def test_description_boost_is_applied():
    index = InMemoryIndex()
    index.postings["atlas"] = [
        PostingEntry(doc_id=1, tf_title=0, tf_description=1, tf_body=0, positions={}),
        PostingEntry(doc_id=2, tf_title=0, tf_description=0, tf_body=1, positions={}),
    ]
    index.doc_lengths = {1: 10.0, 2: 10.0}
    index.total_length = 20.0
    hits = search_index(index, parse_query("atlas"), ranking="bm25").hits
    assert hits[0].doc_id == 1
    assert hits[0].contributions[0].weighted_tf == 1.5


def test_tfidf_scores_match_hand_computed_values(snapshot, corpus):
    params = RankingParams(k1=1.5, b=0.75, title_boost=2.5, description_boost=1.5)
    result = search_index(snapshot, parse_query("bm25"), ranking="tfidf", params=params)
    assert result.total == 2
    idf = math.log((4 + 1) / (2 + 1)) + 1
    expected_doc3 = (1 + math.log(4.5)) * idf / math.sqrt(28.0)
    expected_doc1 = (1 + math.log(1.0)) * idf / math.sqrt(27.0)
    assert result.hits[0].doc_id == corpus["ids"][2]
    assert result.hits[0].score == pytest.approx(expected_doc3, rel=1e-6)
    assert result.hits[1].score == pytest.approx(expected_doc1, rel=1e-6)


def test_tfidf_and_bm25_agree_on_clear_winner(snapshot, corpus):
    for ranking in ("bm25", "tfidf"):
        result = search_index(snapshot, parse_query("gardening tomatoes"), ranking=ranking)
        assert result.total == 1
        assert result.hits[0].doc_id == corpus["ids"][3]


def test_or_query_matches_more_documents_than_and(snapshot, corpus):
    parsed_and = parse_query("python ranking", mode="and")
    parsed_or = parse_query("python ranking", mode="or")
    and_result = search_index(snapshot, parsed_and, ranking="bm25")
    or_result = search_index(snapshot, parsed_or, ranking="bm25")
    assert and_result.total == 1
    assert and_result.hits[0].doc_id == corpus["ids"][0]
    assert or_result.total == 3
    # The document containing both terms ranks first.
    assert or_result.hits[0].doc_id == corpus["ids"][0]


def test_and_query_with_missing_term_returns_nothing(snapshot):
    result = search_index(snapshot, parse_query("python gardening", mode="and"), ranking="bm25")
    assert result.total == 0
    assert result.hits == []


def test_rare_terms_outweigh_common_terms(snapshot, corpus):
    # "gardening" appears in one document, "python" in three (two docs + title in doc1).
    result = search_index(snapshot, parse_query("python gardening", mode="or"), ranking="bm25")
    assert result.total == 3
    assert result.hits[0].doc_id == corpus["ids"][3]
    contributions = {c.term: c for c in result.hits[0].contributions}
    assert contributions["gardening"].df == 1
    assert contributions["gardening"].idf > math.log(2)


def test_phrase_query_requires_adjacent_terms(snapshot, corpus):
    match = search_index(snapshot, parse_query('"inverted index"'), ranking="bm25")
    assert match.total == 1
    assert match.hits[0].doc_id == corpus["ids"][0]

    no_match = search_index(snapshot, parse_query('"index inverted"'), ranking="bm25")
    assert no_match.total == 0


def test_phrase_query_spans_stopwords(snapshot, corpus):
    # "an inverted index" appears in title, description and body of doc 1.
    result = search_index(snapshot, parse_query('"an inverted index"'), ranking="bm25")
    assert result.total == 1
    assert result.hits[0].doc_id == corpus["ids"][0]


def test_phrase_matches_across_removed_word_boundaries(snapshot, corpus):
    # "ranking scores documents" is contiguous in doc 1 body: "BM25 ranking scores documents."
    result = search_index(snapshot, parse_query('"ranking scores documents"'), ranking="bm25")
    assert result.total == 1
    assert result.hits[0].doc_id == corpus["ids"][0]
    assert result.hits[0].matched_phrases == ["ranking scores documents"]
    assert result.hits[0].phrase_bonus > 0


def test_phrase_in_title_gets_larger_bonus():
    index = InMemoryIndex()
    positions_title = {"title": [0, 1], "body": [5, 6]}
    positions_body = {"body": [2, 3]}
    index.postings["search"] = [
        PostingEntry(doc_id=1, tf_title=1, tf_description=0, tf_body=1, positions=positions_title),
        PostingEntry(doc_id=2, tf_title=0, tf_description=0, tf_body=1, positions=positions_body),
    ]
    index.postings["engine"] = [
        PostingEntry(doc_id=1, tf_title=1, tf_description=0, tf_body=1, positions=positions_title),
        PostingEntry(doc_id=2, tf_title=0, tf_description=0, tf_body=1, positions=positions_body),
    ]
    index.doc_lengths = {1: 12.0, 2: 12.0}
    index.total_length = 24.0
    result = search_index(index, parse_query('"search engine"'), ranking="bm25")
    first, second = result.hits
    assert first.doc_id == 1
    assert first.phrase_bonus > second.phrase_bonus
    assert first.matched_phrases == ["search engine"]


def test_phrase_combined_with_a_word(snapshot, corpus):
    result = search_index(snapshot, parse_query('bm25 "ranking scores"'), ranking="bm25")
    assert result.total == 1
    assert result.hits[0].doc_id == corpus["ids"][0]


def test_excluded_terms_are_removed(snapshot, corpus):
    result = search_index(snapshot, parse_query("python -basics", mode="or"), ranking="bm25")
    assert result.total == 1
    assert result.hits[0].doc_id == corpus["ids"][0]

    result = search_index(snapshot, parse_query("python -basics", mode="or"), ranking="bm25")
    assert all(hit.doc_id != corpus["ids"][1] for hit in result.hits)


def test_excluded_phrase_is_removed(snapshot, corpus):
    result = search_index(
        snapshot, parse_query('python -"beginner guide"', mode="and"), ranking="bm25"
    )
    assert result.total == 1
    assert result.hits[0].doc_id == corpus["ids"][0]


def test_empty_query_returns_warning(snapshot):
    result = search_index(snapshot, parse_query("  "), ranking="bm25")
    assert result.total == 0
    assert result.warning == "empty_query"


def test_stopword_only_query_returns_warning(snapshot):
    result = search_index(snapshot, parse_query("the and of"), ranking="bm25")
    assert result.total == 0
    assert result.warning == "no_searchable_terms"


def test_pagination_slices_sorted_hits(snapshot, corpus):
    parsed = parse_query("python bm25 gardening", mode="or")
    full = search_index(snapshot, parsed, ranking="bm25", page=1, page_size=10)
    assert full.total == 4
    page1 = search_index(snapshot, parsed, ranking="bm25", page=1, page_size=2)
    page2 = search_index(snapshot, parsed, ranking="bm25", page=2, page_size=2)
    page3 = search_index(snapshot, parsed, ranking="bm25", page=3, page_size=2)
    assert [h.doc_id for h in page1.hits] == [h.doc_id for h in full.hits[:2]]
    assert [h.doc_id for h in page2.hits] == [h.doc_id for h in full.hits[2:4]]
    assert page3.hits == []
    assert page1.total == page2.total == 4
    scores = [hit.score for hit in full.hits]
    assert scores == sorted(scores, reverse=True)


def test_candidates_never_include_documents_without_query_terms(snapshot, corpus):
    parsed = parse_query("gardening", mode="or")
    result = search_index(snapshot, parsed, ranking="bm25")
    assert {hit.doc_id for hit in result.hits} == {corpus["ids"][3]}


def test_hybrid_ranking_combines_keyword_and_semantic_scores(snapshot, corpus):
    parsed = parse_query("ranking search")
    semantic_scores = dict.fromkeys(corpus["ids"], 0.0)
    semantic_scores[corpus["ids"][3]] = (
        0.9  # gardening doc is semantically "close" in this fake signal
    )
    result = search_hybrid(snapshot, parsed, semantic_scores, alpha=0.5, params=RankingParams())
    assert result.ranking == "hybrid"
    returned = {hit.doc_id for hit in result.hits}
    assert corpus["ids"][2] in returned  # keyword match
    assert corpus["ids"][3] in returned  # semantic match
    hybrid_hit = next(hit for hit in result.hits if hit.doc_id == corpus["ids"][3])
    assert hybrid_hit.semantic_score == 0.9
    assert hybrid_hit.score == pytest.approx(0.45)


def test_score_bm25_ignores_documents_outside_candidate_set(snapshot, corpus):
    from app.search.bm25 import candidate_doc_ids, term_doc_maps

    parsed = parse_query("python")
    maps = term_doc_maps(snapshot, parsed.terms)
    candidates = candidate_doc_ids(maps, "and")
    assert candidates == {corpus["ids"][0], corpus["ids"][1]}
    scored = score_bm25(snapshot, parsed.terms, RankingParams(), maps, candidates)
    assert {doc.doc_id for doc in scored} == candidates
    tfidf_scored = score_tfidf(snapshot, parsed.terms, RankingParams(), maps, candidates)
    assert {doc.doc_id for doc in tfidf_scored} == candidates
