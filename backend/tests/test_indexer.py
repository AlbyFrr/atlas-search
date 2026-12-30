"""Inverted index construction, update, deletion and rebuild tests."""

from __future__ import annotations

from sqlalchemy import func, select

from app.indexing.indexer import (
    DocumentInput,
    get_index_version,
    index_document,
    rebuild_index,
    remove_document,
)
from app.indexing.tokenizer import analyze
from app.models import Document, IndexedTerm, Posting

TITLE = "Python Indexing"
DESCRIPTION = "Build an inverted index"
BODY = "Python powers the inverted index. Indexing is fun."


def make_input(url="https://example.com/a", title=TITLE, description=DESCRIPTION, content=BODY):
    return DocumentInput(
        url=url,
        domain="example.com",
        title=title,
        description=description,
        content_text=content,
        http_status=200,
    )


def postings_for(session, document_id):
    return {
        p.term: p
        for p in session.scalars(select(Posting).where(Posting.document_id == document_id))
    }


def test_index_document_creates_field_postings_and_positions(app):
    with app.state.sessionmaker() as session:
        outcome = index_document(session, make_input())
        session.commit()
        assert outcome.status == "indexed"
        postings = postings_for(session, outcome.document_id)

        assert postings["python"].tf_title == 1
        assert postings["python"].tf_description == 0
        assert postings["python"].tf_body == 1
        assert postings["python"].positions == {"title": [0], "body": [0]}

        assert postings["indexing"].tf_title == 1
        assert postings["indexing"].tf_body == 1
        assert postings["indexing"].positions == {"title": [1], "body": [5]}

        assert postings["inverted"].tf_description == 1
        assert postings["inverted"].tf_body == 1
        assert postings["inverted"].positions == {"description": [2], "body": [3]}

        # Stopwords ("the", "is") are not stored, but they keep their position slots.
        assert "the" not in postings
        assert "is" not in postings
        assert postings["fun"].positions == {"body": [7]}

        document = session.get(Document, outcome.document_id)
        assert (document.len_title, document.len_description, document.len_body) == (2, 3, 6)
        assert document.crawl_status == "indexed"
        assert document.indexed_at is not None


def test_df_and_term_rows_are_written(app):
    with app.state.sessionmaker() as session:
        index_document(session, make_input("https://example.com/a"))
        index_document(
            session,
            make_input(
                "https://example.com/b", title="Gardening", description="", content="Python again"
            ),
        )
        session.commit()
        terms = {row.term: row.df for row in session.scalars(select(IndexedTerm))}
        assert terms["python"] == 2
        assert terms["indexing"] == 1
        assert terms["gardening"] == 1
        assert "the" not in terms


def test_reindexing_same_content_is_unchanged(app):
    with app.state.sessionmaker() as session:
        first = index_document(session, make_input())
        session.commit()
        version_after_first = get_index_version(session)
        posting_count = session.scalar(select(func.count()).select_from(Posting))

    with app.state.sessionmaker() as session:
        second = index_document(
            session,
            make_input(
                title="  Python   Indexing ",
                content="Python powers the inverted index.\nIndexing is fun.",
            ),
        )
        session.commit()
        assert second.status == "unchanged"
        assert second.document_id == first.document_id
        assert session.scalar(select(func.count()).select_from(Posting)) == posting_count
        assert get_index_version(session) == version_after_first


def test_changed_content_replaces_postings_and_terms(app):
    with app.state.sessionmaker() as session:
        first = index_document(session, make_input())
        session.commit()
        version_before = get_index_version(session)

    with app.state.sessionmaker() as session:
        second = index_document(
            session,
            make_input(
                title="Gardening",
                description="Grow tomatoes",
                content="Water tomatoes daily. Compost helps.",
            ),
        )
        session.commit()
        assert second.status == "updated"
        assert second.document_id == first.document_id
        postings = postings_for(session, first.document_id)
        assert "indexing" not in postings
        assert "python" not in postings
        assert "tomatoes" in postings
        terms = {row.term for row in session.scalars(select(IndexedTerm))}
        assert "indexing" not in terms
        assert "tomatoes" in terms
        assert "python" not in terms
        assert get_index_version(session) > version_before


def test_changed_content_removes_orphan_terms(app):
    with app.state.sessionmaker() as session:
        index_document(session, make_input())
        session.commit()
    with app.state.sessionmaker() as session:
        index_document(
            session,
            make_input(
                title="Fresh Start", description="", content="Completely different words now"
            ),
        )
        session.commit()
        terms = {row.term for row in session.scalars(select(IndexedTerm))}
        assert "python" not in terms
        assert "indexing" not in terms
        assert "inverted" not in terms
        assert "completely" in terms


def test_duplicate_content_is_detected_and_not_indexed(app):
    with app.state.sessionmaker() as session:
        first = index_document(session, make_input("https://example.com/a"))
        second = index_document(session, make_input("https://example.com/copy"))
        session.commit()
        assert first.status == "indexed"
        assert second.status == "duplicate"
        assert second.duplicate_of_id == first.document_id
        duplicate_doc = session.get(Document, second.document_id)
        assert duplicate_doc.crawl_status == "duplicate"
        assert duplicate_doc.indexed_at is None
        assert postings_for(session, second.document_id) == {}
        terms = {row.term: row.df for row in session.scalars(select(IndexedTerm))}
        assert terms["python"] == 1


def test_updating_a_document_into_a_duplicate_removes_its_postings(app):
    with app.state.sessionmaker() as session:
        first = index_document(session, make_input("https://example.com/a"))
        second = index_document(
            session,
            make_input(
                "https://example.com/b", title="Beta", description="", content="Beta content here"
            ),
        )
        session.commit()
        assert second.status == "indexed"

    with app.state.sessionmaker() as session:
        updated = index_document(session, make_input("https://example.com/b"))
        session.commit()
        assert updated.status == "duplicate"
        assert updated.duplicate_of_id == first.document_id
        assert postings_for(session, second.document_id) == {}
        terms = {row.term for row in session.scalars(select(IndexedTerm))}
        assert "beta" not in terms


def test_remove_document_deletes_postings_and_terms(app):
    with app.state.sessionmaker() as session:
        outcome = index_document(session, make_input())
        session.commit()
        version_before = get_index_version(session)

    with app.state.sessionmaker() as session:
        assert remove_document(session, outcome.document_id) is True
        session.commit()
        assert session.get(Document, outcome.document_id) is None
        assert session.scalar(select(func.count()).select_from(Posting)) == 0
        assert session.scalar(select(func.count()).select_from(IndexedTerm)) == 0
        assert get_index_version(session) > version_before
        assert remove_document(session, outcome.document_id) is False


def test_rebuild_index_restores_postings_and_duplicates(app):
    with app.state.sessionmaker() as session:
        first = index_document(session, make_input("https://example.com/a"))
        duplicate = index_document(session, make_input("https://example.com/copy"))
        other = index_document(
            session,
            make_input(
                "https://example.com/b",
                title="Other page",
                description="",
                content="Different text",
            ),
        )
        session.commit()

    with app.state.sessionmaker() as session:
        # Damage the derived tables and the duplicate flags on purpose.
        for posting in session.scalars(select(Posting)):
            session.delete(posting)
        for term in session.scalars(select(IndexedTerm)):
            session.delete(term)
        session.flush()
        for document in session.scalars(select(Document)):
            document.crawl_status = "indexed"
            document.duplicate_of_id = None
        session.commit()

    with app.state.sessionmaker() as session:
        report = rebuild_index(session)
        session.commit()
        assert report.documents == 3
        assert report.indexed == 2
        assert report.duplicates == 1
        assert report.postings > 0
        assert report.terms > 0
        assert session.scalar(select(func.count()).select_from(Posting)) == report.postings
        assert session.scalar(select(func.count()).select_from(IndexedTerm)) == report.terms

        rebuilt_duplicate = session.get(Document, duplicate.document_id)
        assert rebuilt_duplicate.crawl_status == "duplicate"
        assert rebuilt_duplicate.duplicate_of_id == first.document_id
        assert postings_for(session, duplicate.document_id) == {}
        assert postings_for(session, other.document_id)
        df = {row.term: row.df for row in session.scalars(select(IndexedTerm))}
        assert df["python"] == 1


def test_positions_match_analyzer_output(app):
    with app.state.sessionmaker() as session:
        outcome = index_document(session, make_input())
        session.commit()
        postings = postings_for(session, outcome.document_id)
        expected = {}
        for term, position in analyze(BODY):
            expected.setdefault(term, []).append(position)
        for term, positions in expected.items():
            assert postings[term].positions["body"] == positions
