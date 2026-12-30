"""Database setup and migration tests."""

from __future__ import annotations

from sqlalchemy import inspect, select

from app.database import (
    MIGRATIONS,
    SchemaMigration,
    create_db_engine,
    create_session_factory,
    init_db,
)
from app.indexing.indexer import bump_index_version, get_index_version
from app.models import AppSetting


def test_init_db_creates_all_tables_and_is_idempotent(tmp_path):
    engine = create_db_engine(f"sqlite:///{(tmp_path / 'db.sqlite').as_posix()}")
    init_db(engine)
    init_db(engine)
    tables = set(inspect(engine).get_table_names())
    expected = {
        "documents",
        "crawl_jobs",
        "crawl_errors",
        "indexed_terms",
        "postings",
        "app_settings",
        "search_query_logs",
        "schema_migrations",
    }
    assert expected <= tables
    with create_session_factory(engine)() as session:
        applied = [row.version for row in session.scalars(select(SchemaMigration))]
        assert applied == [version for version, _, _ in MIGRATIONS]
    engine.dispose()


def test_bump_index_version_is_monotonic(tmp_path):
    engine = create_db_engine(f"sqlite:///{(tmp_path / 'db.sqlite').as_posix()}")
    init_db(engine)
    session_factory = create_session_factory(engine)
    with session_factory() as session:
        assert get_index_version(session) == 0
        assert bump_index_version(session) == 1
        session.commit()
        assert bump_index_version(session) == 2
        session.commit()
        stored = session.get(AppSetting, "index_version")
        assert stored is not None and stored.value == "2"
    engine.dispose()
