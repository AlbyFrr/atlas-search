"""Inverted-index construction and maintenance on top of SQLAlchemy.

``Posting`` rows hold term frequencies per field and token positions.
``IndexedTerm`` rows hold the document frequency of each term. Search reads an
in-memory snapshot of these tables (see ``app.search.inverted_index``); this
module is the only writer.
"""

from __future__ import annotations

import logging
from collections import defaultdict
from dataclasses import dataclass, field
from datetime import UTC, datetime

from sqlalchemy import delete, func, insert, select, text, update
from sqlalchemy.orm import Session

from app.indexing.text import content_hash, normalize_document_text
from app.indexing.tokenizer import analyze
from app.models import AppSetting, Document, IndexedTerm, Posting

logger = logging.getLogger(__name__)

INDEX_VERSION_KEY = "index_version"
_FIELDS = ("title", "description", "body")
_IN_CHUNK = 500
_INSERT_CHUNK = 5000


def utcnow() -> datetime:
    return datetime.now(UTC)


class IndexErrorBase(Exception):
    """Base class for index maintenance errors."""


@dataclass
class DocumentInput:
    """Normalized page content ready to be stored and indexed."""

    url: str
    domain: str
    title: str
    description: str
    content_text: str
    canonical_url: str | None = None
    http_status: int | None = None
    language: str | None = None
    published_at: datetime | None = None
    modified_at: datetime | None = None
    crawl_job_id: int | None = None


@dataclass
class IndexOutcome:
    document_id: int
    status: str  # indexed | updated | unchanged | duplicate
    duplicate_of_id: int | None = None
    terms_indexed: int = 0


@dataclass
class RebuildReport:
    documents: int = 0
    indexed: int = 0
    duplicates: int = 0
    terms: int = 0
    postings: int = 0
    duration_ms: float = 0.0


@dataclass
class FieldAnalysis:
    """Per-term positions for one document, split by field."""

    positions: dict[str, dict[str, list[int]]] = field(default_factory=dict)
    len_title: int = 0
    len_description: int = 0
    len_body: int = 0


def analyze_fields(title: str, description: str, body: str) -> FieldAnalysis:
    """Analyze the three searchable fields of a document."""
    result = FieldAnalysis()
    for field_name, value in (("title", title), ("description", description), ("body", body)):
        pairs = analyze(value)
        setattr(result, f"len_{field_name}", len(pairs))
        for term, position in pairs:
            result.positions.setdefault(term, {}).setdefault(field_name, []).append(position)
    return result


def _posting_rows(document_id: int, analysis: FieldAnalysis) -> list[dict]:
    rows = []
    for term, by_field in analysis.positions.items():
        rows.append(
            {
                "term": term,
                "document_id": document_id,
                "tf_title": len(by_field.get("title", ())),
                "tf_description": len(by_field.get("description", ())),
                "tf_body": len(by_field.get("body", ())),
                "positions": {f: by_field[f] for f in _FIELDS if f in by_field},
            }
        )
    return rows


def _insert_postings(session: Session, rows: list[dict]) -> int:
    for start in range(0, len(rows), _INSERT_CHUNK):
        session.execute(insert(Posting), rows[start : start + _INSERT_CHUNK])
    return len(rows)


def _refresh_terms(session: Session, terms: set[str]) -> None:
    """Recompute document frequency for the given terms and upsert/clean rows."""
    term_list = sorted(terms)
    now = utcnow()
    for start in range(0, len(term_list), _IN_CHUNK):
        chunk = term_list[start : start + _IN_CHUNK]
        counts = dict(
            session.execute(
                select(Posting.term, func.count())
                .where(Posting.term.in_(chunk))
                .group_by(Posting.term)
            ).all()
        )
        existing = {
            row.term: row
            for row in session.scalars(select(IndexedTerm).where(IndexedTerm.term.in_(chunk)))
        }
        for term in chunk:
            df = int(counts.get(term, 0))
            if df == 0:
                if term in existing:
                    session.delete(existing[term])
            elif term in existing:
                existing[term].df = df
                existing[term].updated_at = now
            else:
                session.add(IndexedTerm(term=term, df=df, updated_at=now))


def _delete_postings(session: Session, document_id: int) -> set[str]:
    terms = set(
        session.scalars(select(Posting.term).where(Posting.document_id == document_id)).all()
    )
    if terms:
        session.execute(delete(Posting).where(Posting.document_id == document_id))
    return terms


def get_index_version(session: Session) -> int:
    row = session.get(AppSetting, INDEX_VERSION_KEY)
    if row is None:
        return 0
    try:
        return int(row.value)
    except ValueError:
        return 0


def bump_index_version(session: Session) -> int:
    """Atomically increment the index version so readers reload their snapshot."""
    now = utcnow()
    result = session.execute(
        text(
            "UPDATE app_settings SET value = CAST(CAST(value AS INTEGER) + 1 AS TEXT), "
            "updated_at = :now WHERE key = :key"
        ),
        {"now": now, "key": INDEX_VERSION_KEY},
    )
    if result.rowcount == 0:
        session.add(AppSetting(key=INDEX_VERSION_KEY, value="1", updated_at=now))
        return 1
    return get_index_version(session)


def _find_primary_by_hash(session: Session, content_hash_value: str, exclude_id: int | None = None):
    stmt = (
        select(Document)
        .where(Document.content_hash == content_hash_value, Document.crawl_status == "indexed")
        .order_by(Document.id)
        .limit(1)
    )
    if exclude_id is not None:
        stmt = stmt.where(Document.id != exclude_id)
    return session.scalar(stmt)


def _store_new_postings(session: Session, document: Document, analysis: FieldAnalysis) -> int:
    session.flush()  # ensure document.id exists
    rows = _posting_rows(document.id, analysis)
    session.execute(delete(Posting).where(Posting.document_id == document.id))
    return _insert_postings(session, rows)


def _apply_content(
    document: Document, doc: DocumentInput, digest: str, analysis: FieldAnalysis
) -> None:
    document.canonical_url = doc.canonical_url
    document.title = doc.title
    document.description = doc.description
    document.content_text = doc.content_text
    document.content_hash = digest
    document.http_status = doc.http_status
    document.language = doc.language
    document.published_at = doc.published_at
    document.modified_at = doc.modified_at
    document.len_title = analysis.len_title
    document.len_description = analysis.len_description
    document.len_body = analysis.len_body
    if doc.crawl_job_id is not None:
        document.crawl_job_id = doc.crawl_job_id
    document.last_crawled_at = utcnow()
    document.updated_at = utcnow()


def index_document(session: Session, doc: DocumentInput) -> IndexOutcome:
    """Insert or update one document in the index. Does not commit."""
    title = normalize_document_text(doc.title)
    description = normalize_document_text(doc.description)
    body = normalize_document_text(doc.content_text)
    digest = content_hash(f"{title}\n{description}\n{body}")
    now = utcnow()
    existing = session.scalar(select(Document).where(Document.url == doc.url))

    if existing is not None and existing.content_hash == digest:
        # Same content as before: refresh crawl metadata only, never re-index.
        existing.http_status = doc.http_status
        existing.last_crawled_at = now
        if doc.crawl_job_id is not None:
            existing.crawl_job_id = doc.crawl_job_id
        if existing.crawl_status == "indexed":
            return IndexOutcome(document_id=existing.id, status="unchanged")
        if existing.crawl_status == "duplicate":
            primary = _find_primary_by_hash(session, digest, exclude_id=existing.id)
            if primary is not None:
                existing.duplicate_of_id = primary.id
                return IndexOutcome(
                    document_id=existing.id, status="duplicate", duplicate_of_id=primary.id
                )
        # A previously duplicate URL whose primary was deleted: re-check below.

    analysis = analyze_fields(title, description, body)
    primary = _find_primary_by_hash(session, digest, exclude_id=existing.id if existing else None)

    if primary is not None:
        # Another URL already holds this content: store the URL, skip indexing.
        old_terms: set[str] = set()
        if existing is None:
            document = Document(
                url=doc.url,
                domain=doc.domain,
                title=title,
                description=description,
                content_text=body,
                content_hash=digest,
                crawl_status="duplicate",
                duplicate_of_id=primary.id,
                indexed_at=None,
                last_crawled_at=now,
                created_at=now,
                updated_at=now,
                len_title=0,
                len_description=0,
                len_body=0,
            )
            _apply_content(document, doc, digest, analysis)
            session.add(document)
            session.flush()
            return IndexOutcome(
                document_id=document.id, status="duplicate", duplicate_of_id=primary.id
            )
        old_terms = _delete_postings(session, existing.id)
        _apply_content(existing, doc, digest, analysis)
        existing.crawl_status = "duplicate"
        existing.duplicate_of_id = primary.id
        existing.indexed_at = None
        if old_terms:
            _refresh_terms(session, old_terms)
            bump_index_version(session)
        return IndexOutcome(document_id=existing.id, status="duplicate", duplicate_of_id=primary.id)

    if existing is None:
        document = Document(
            url=doc.url,
            domain=doc.domain,
            crawl_status="indexed",
            indexed_at=now,
            last_crawled_at=now,
            created_at=now,
            updated_at=now,
            title=title,
            description=description,
            content_text=body,
            content_hash=digest,
        )
        _apply_content(document, doc, digest, analysis)
        session.add(document)
        inserted = _store_new_postings(session, document, analysis)
        _refresh_terms(session, set(analysis.positions))
        bump_index_version(session)
        return IndexOutcome(document_id=document.id, status="indexed", terms_indexed=inserted)

    # Existing URL with changed content (or a former duplicate that is now unique).
    old_terms = _delete_postings(session, existing.id)
    _apply_content(existing, doc, digest, analysis)
    existing.crawl_status = "indexed"
    existing.duplicate_of_id = None
    existing.indexed_at = now
    inserted = _store_new_postings(session, existing, analysis)
    _refresh_terms(session, old_terms | set(analysis.positions))
    bump_index_version(session)
    return IndexOutcome(document_id=existing.id, status="updated", terms_indexed=inserted)


def remove_document(session: Session, document_id: int) -> bool:
    """Delete a document and its postings. Does not commit."""
    document = session.get(Document, document_id)
    if document is None:
        return False
    terms = _delete_postings(session, document.id)
    session.execute(
        update(Document).where(Document.duplicate_of_id == document.id).values(duplicate_of_id=None)
    )
    session.delete(document)
    session.flush()
    if terms:
        _refresh_terms(session, terms)
    bump_index_version(session)
    return True


def rebuild_index(session: Session) -> RebuildReport:
    """Rebuild the whole inverted index from stored documents. Does not commit."""
    from time import perf_counter

    started = perf_counter()
    report = RebuildReport()
    session.execute(delete(Posting))
    session.execute(delete(IndexedTerm))
    session.flush()

    documents = list(session.scalars(select(Document).order_by(Document.id)))
    seen_hashes: dict[str, int] = {}
    new_term_rows: list[dict] = []
    touched_terms: set[str] = set()
    now = utcnow()
    report.documents = len(documents)

    for document in documents:
        digest = content_hash(f"{document.title}\n{document.description}\n{document.content_text}")
        document.content_hash = digest
        if digest in seen_hashes:
            document.crawl_status = "duplicate"
            document.duplicate_of_id = seen_hashes[digest]
            document.indexed_at = None
            report.duplicates += 1
            continue
        seen_hashes[digest] = document.id
        document.crawl_status = "indexed"
        document.duplicate_of_id = None
        if document.indexed_at is None:
            document.indexed_at = now
        analysis = analyze_fields(document.title, document.description, document.content_text)
        document.len_title = analysis.len_title
        document.len_description = analysis.len_description
        document.len_body = analysis.len_body
        new_term_rows.extend(_posting_rows(document.id, analysis))
        touched_terms.update(analysis.positions)
        report.indexed += 1

    _insert_postings(session, new_term_rows)
    df_counts: dict[str, int] = defaultdict(int)
    for row in new_term_rows:
        df_counts[row["term"]] += 1
    session.add_all(
        [IndexedTerm(term=term, df=df, updated_at=now) for term, df in df_counts.items() if df > 0]
    )
    bump_index_version(session)
    session.flush()
    report.postings = len(new_term_rows)
    report.terms = len(df_counts)
    report.duration_ms = round((perf_counter() - started) * 1000, 2)
    return report
