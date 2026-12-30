"""Database engine, session factory and a small migration runner.

SQLite is the default and needs no external service. The same code runs on
PostgreSQL when ``ATLAS_DATABASE_URL`` points at a PostgreSQL server.
"""

from __future__ import annotations

import logging
from collections.abc import Iterator
from datetime import UTC, datetime
from pathlib import Path

from sqlalchemy import DateTime, Engine, Integer, String, create_engine, event, text
from sqlalchemy.orm import DeclarativeBase, Mapped, Session, mapped_column, sessionmaker

logger = logging.getLogger(__name__)


class Base(DeclarativeBase):
    """Declarative base for all ORM models."""


class SchemaMigration(Base):
    """Tracks which schema migrations have been applied to the database."""

    __tablename__ = "schema_migrations"

    version: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=False)
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    applied_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=lambda: datetime.now(UTC), nullable=False
    )


# Ordered list of (version, name, sql statements). The baseline version 1 is the
# schema created by ``Base.metadata.create_all``. Add new numbered entries here
# whenever a model changes, so existing databases move forward on startup.
MIGRATIONS: list[tuple[int, str, list[str]]] = [
    (1, "baseline schema", []),
]


def _sqlite_file_path(database_url: str) -> Path | None:
    prefix = "sqlite:///"
    if not database_url.startswith(prefix):
        return None
    raw = database_url[len(prefix) :].split("?", 1)[0]
    if not raw or raw == ":memory:" or raw.startswith("file:"):
        return None
    return Path(raw).expanduser()


def create_db_engine(database_url: str) -> Engine:
    """Create a configured SQLAlchemy engine for SQLite or PostgreSQL."""
    kwargs: dict = {"pool_pre_ping": True}
    if database_url.startswith("sqlite"):
        path = _sqlite_file_path(database_url)
        if path is not None:
            path.resolve().parent.mkdir(parents=True, exist_ok=True)
        kwargs["connect_args"] = {"check_same_thread": False, "timeout": 15}
    engine = create_engine(database_url, **kwargs)

    if engine.dialect.name == "sqlite":

        @event.listens_for(engine, "connect")
        def _set_sqlite_pragmas(dbapi_connection, _connection_record) -> None:
            cursor = dbapi_connection.cursor()
            try:
                cursor.execute("PRAGMA journal_mode=WAL")
                cursor.execute("PRAGMA foreign_keys=ON")
                cursor.execute("PRAGMA busy_timeout=15000")
                cursor.execute("PRAGMA synchronous=NORMAL")
            finally:
                cursor.close()

    return engine


def create_session_factory(engine: Engine) -> sessionmaker[Session]:
    return sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)


def _apply_migrations(engine: Engine) -> None:
    """Bring the database schema up to the latest migration version."""
    with engine.begin() as conn:
        conn.execute(text("SELECT 1"))  # connectivity check
    SchemaMigration.__table__.create(bind=engine, checkfirst=True)
    with Session(engine) as session:
        applied = {row.version for row in session.query(SchemaMigration).all()}
        for version, name, statements in MIGRATIONS:
            if version in applied:
                continue
            for statement in statements:
                session.execute(text(statement))
            session.add(SchemaMigration(version=version, name=name))
            session.commit()
            logger.info("applied database migration", extra={"migration": name, "version": version})


def init_db(engine: Engine) -> None:
    """Create tables if needed and apply pending migrations."""
    # Import models so they register with Base.metadata.
    from app import models  # noqa: F401

    Base.metadata.create_all(bind=engine)
    _apply_migrations(engine)


def session_scope(session_factory: sessionmaker[Session]) -> Iterator[Session]:
    """Yield a session and always close it (helper for scripts and services)."""
    session = session_factory()
    try:
        yield session
    finally:
        session.close()
