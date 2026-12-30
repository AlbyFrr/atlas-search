"""Text normalization, hashing and snippet tests."""

from __future__ import annotations

from app.indexing.text import (
    best_snippet,
    content_hash,
    doc_uid,
    normalize_document_text,
    normalize_whitespace,
)


def test_normalize_whitespace_collapses_runs():
    assert normalize_whitespace("  a \n\t b   c  ") == "a b c"


def test_normalize_document_text_removes_control_characters():
    assert normalize_document_text("hello\x00\x07 world\n\nagain") == "hello world again"


def test_content_hash_ignores_case_and_whitespace():
    assert content_hash("Hello   World") == content_hash("  hello world ")


def test_content_hash_detects_changes():
    assert content_hash("alpha") != content_hash("beta")


def test_doc_uid_is_stable_and_short():
    first = doc_uid("https://example.com/a")
    assert first == doc_uid("https://example.com/a")
    assert len(first) == 16
    assert first != doc_uid("https://example.com/b")


def test_snippet_centers_on_query_terms_with_ellipses():
    text = (
        ("filler words here " * 40)
        + ("The inverted index maps terms to documents and powers BM25 ranking.")
        + (" more trailing filler" * 40)
    )
    snippet = best_snippet(text, ["bm25", "ranking"], max_chars=140)
    assert "BM25" in snippet
    assert snippet.startswith("…")
    assert snippet.endswith("…")
    assert len(snippet) <= 150


def test_snippet_short_text_returned_whole():
    assert (
        best_snippet("Short text about indexing.", ["indexing"], 100)
        == "Short text about indexing."
    )


def test_snippet_without_terms_truncates():
    snippet = best_snippet("word " * 200, [], max_chars=60)
    assert len(snippet) <= 64
    assert snippet.endswith("…")


def test_snippet_without_match_returns_start_of_text():
    snippet = best_snippet("alpha beta gamma " * 40, ["zzz"], max_chars=80)
    assert snippet.startswith("alpha beta gamma")


def test_snippet_prefers_denser_window():
    text = (
        "ranking appears once near the start. "
        + ("noise " * 40)
        + "ranking ranking ranking at the end."
    )
    snippet = best_snippet(text, ["ranking"], max_chars=60)
    assert "ranking ranking ranking" in snippet
