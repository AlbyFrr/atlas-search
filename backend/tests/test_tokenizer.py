"""Tokenizer and text processing tests."""

from __future__ import annotations

from app.indexing.tokenizer import STOPWORDS, analyze, normalize_token, tokenize


def test_tokenize_lowercases_and_splits_punctuation():
    assert tokenize("Hello, World! Hello.") == ["hello", "world", "hello"]


def test_stopwords_are_removed():
    assert tokenize("The quick brown fox is in the garden") == ["quick", "brown", "fox", "garden"]


def test_stopwords_kept_when_disabled():
    assert tokenize("the fox", remove_stopwords=False) == ["the", "fox"]


def test_positions_keep_stopword_slots():
    # "over" and "the" are stopwords: removed from the term list, slots kept.
    pairs = analyze("fox jumps over the lazy dog")
    assert pairs == [("fox", 0), ("jumps", 1), ("lazy", 4), ("dog", 5)]


def test_hyphenated_and_numeric_tokens():
    assert tokenize("Python 3.13 state-of-the-art") == ["python", "3", "13", "state", "art"]


def test_unicode_tokens_are_casefolded():
    assert tokenize("Über Café") == ["über", "café"]


def test_long_tokens_are_truncated():
    assert tokenize("a" * 100) == ["a" * 60]


def test_empty_text():
    assert tokenize("") == []
    assert analyze("") == []


def test_stopword_list_sanity():
    assert "the" in STOPWORDS
    assert "quick" not in STOPWORDS


def test_normalize_token():
    assert normalize_token("ABC") == "abc"
