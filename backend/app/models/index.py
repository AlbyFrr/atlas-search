"""Inverted index tables and key/value application settings."""

from __future__ import annotations

from datetime import datetime
from typing import Any

from sqlalchemy import JSON, DateTime, ForeignKey, Integer, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.database import Base
from app.models.document import utcnow


class IndexedTerm(Base):
    """One row per distinct term in the index, with its document frequency."""

    __tablename__ = "indexed_terms"

    term: Mapped[str] = mapped_column(String(64), primary_key=True)
    df: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow
    )


class Posting(Base):
    """A term-document pair: term frequencies per field and token positions.

    ``positions`` has the shape ``{"title": [0, 3], "description": [1], "body": [...]}``
    where each position is the index of the token in the field's token stream
    (stopwords keep their slots, so phrases across stopwords still match).
    """

    __tablename__ = "postings"
    __table_args__ = (UniqueConstraint("term", "document_id", name="uq_postings_term_document"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    term: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    document_id: Mapped[int] = mapped_column(
        ForeignKey("documents.id", ondelete="CASCADE"), nullable=False, index=True
    )
    tf_title: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    tf_description: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    tf_body: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    positions: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False, default=dict)


class AppSetting(Base):
    """Small key/value store (index version counter, index metadata)."""

    __tablename__ = "app_settings"

    key: Mapped[str] = mapped_column(String(64), primary_key=True)
    value: Mapped[str] = mapped_column(Text, nullable=False, default="")
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow
    )
