"""Query parser tests."""

from __future__ import annotations

import pytest

from app.search.query import QueryError, parse_query


def test_plain_words_become_terms():
    parsed = parse_query("Python Inverted Index")
    assert parsed.terms == ["python", "inverted", "index"]
    assert parsed.mode == "and"
    assert parsed.phrases == []
    assert parsed.highlight_terms == ["python", "inverted", "index"]


def test_stopwords_are_dropped_and_counted():
    parsed = parse_query("the art of search")
    assert parsed.terms == ["art", "search"]
    assert parsed.skipped_stopwords == 2


def test_phrase_keeps_offsets_across_stopwords():
    parsed = parse_query('"fox jumps over the lazy dog"')
    assert len(parsed.phrases) == 1
    phrase = parsed.phrases[0]
    assert phrase.terms == ("fox", "jumps", "lazy", "dog")
    assert phrase.offsets == (0, 1, 4, 5)
    assert parsed.terms == ["fox", "jumps", "lazy", "dog"]


def test_exclusions_and_excluded_phrases():
    parsed = parse_query('python -basics -"beginner guide"')
    assert parsed.terms == ["python"]
    assert "basics" in parsed.excluded_terms
    assert "beginner" in parsed.excluded_terms
    assert "guide" in parsed.excluded_terms
    assert parsed.excluded_phrases[0].text == "beginner guide"


def test_or_keyword_switches_mode():
    assert parse_query("python OR gardening").mode == "or"
    assert parse_query("python AND gardening").mode == "and"
    assert parse_query("python gardening", mode="or").mode == "or"


def test_plus_prefix_is_treated_as_required_word():
    parsed = parse_query("+python search")
    assert parsed.terms == ["python", "search"]


def test_empty_query():
    parsed = parse_query("   ")
    assert parsed.is_blank
    assert not parsed.has_searchable_terms


def test_stopword_only_query_has_no_searchable_terms():
    parsed = parse_query("the and of")
    assert not parsed.is_blank
    assert not parsed.has_searchable_terms


@pytest.mark.parametrize("bad", ['"unbalanced phrase', 'one "two three', 'trailing "'])
def test_unbalanced_quotes_raise(bad):
    with pytest.raises(QueryError, match="Unbalanced quotes"):
        parse_query(bad)


def test_too_long_query_raises():
    with pytest.raises(QueryError, match="too long"):
        parse_query("word " * 60, max_length=100)


def test_too_many_terms_raises():
    with pytest.raises(QueryError, match="too many terms"):
        parse_query(" ".join(f"term{i}" for i in range(10)), max_terms=5)


def test_invalid_mode_raises():
    with pytest.raises(QueryError):
        parse_query("python", mode="xor")
