"""In-memory snapshot of the inverted index.

The database is the source of truth (``postings`` and ``indexed_terms`` tables).
At query time the engine reads this snapshot, which maps each term to its
posting list, so a query only touches the posting lists of its own terms and
never scans every document.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import Document, Posting


@dataclass(frozen=True, slots=True)
class PostingEntry:
    doc_id: int
    tf_title: int
    tf_description: int
    tf_body: int
    positions: dict[str, list[int]]


@dataclass
class InMemoryIndex:
    version: int = 0
    postings: dict[str, list[PostingEntry]] = field(default_factory=dict)
    doc_lengths: dict[int, float] = field(default_factory=dict)
    total_length: float = 0.0

    @property
    def doc_count(self) -> int:
        return len(self.doc_lengths)

    @property
    def avgdl(self) -> float:
        return self.total_length / self.doc_count if self.doc_count else 0.0

    def df(self, term: str) -> int:
        return len(self.postings.get(term, ()))

    def doc_length(self, doc_id: int) -> float:
        return self.doc_lengths.get(doc_id, 0.0)

    def weighted_tf(
        self, entry: PostingEntry, title_boost: float, description_boost: float
    ) -> float:
        """Field-weighted term frequency: title, description and body counts combined."""
        return (
            title_boost * entry.tf_title + description_boost * entry.tf_description + entry.tf_body
        )


def load_index(
    session: Session,
    *,
    version: int = 0,
    title_boost: float = 2.5,
    description_boost: float = 1.5,
) -> InMemoryIndex:
    """Load all postings from the database into a fresh snapshot."""
    index = InMemoryIndex(version=version)
    rows = session.execute(
        select(
            Posting.document_id,
            Posting.term,
            Posting.tf_title,
            Posting.tf_description,
            Posting.tf_body,
            Posting.positions,
            Document.len_title,
            Document.len_description,
            Document.len_body,
        ).join(Document, Document.id == Posting.document_id)
    ).all()
    for (
        doc_id,
        term,
        tf_title,
        tf_description,
        tf_body,
        positions,
        len_title,
        len_description,
        len_body,
    ) in rows:
        entry = PostingEntry(
            doc_id=doc_id,
            tf_title=tf_title,
            tf_description=tf_description,
            tf_body=tf_body,
            positions=positions or {},
        )
        index.postings.setdefault(term, []).append(entry)
        if doc_id not in index.doc_lengths:
            length = title_boost * len_title + description_boost * len_description + len_body
            index.doc_lengths[doc_id] = float(length)
            index.total_length += length
    return index
