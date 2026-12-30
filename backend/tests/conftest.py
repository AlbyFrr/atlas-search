"""Shared pytest fixtures: temporary databases, app and API client, seed helpers."""

from __future__ import annotations

from collections.abc import Iterable

import httpx
import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.config import Settings
from app.crawler.fetcher import Fetcher
from app.crawler.url_utils import site_domain
from app.indexing.indexer import DocumentInput, index_document
from app.main import create_app

ADMIN_USER = "admin"
ADMIN_PASSWORD = "test-admin-password"


def make_settings(tmp_path, **overrides) -> Settings:
    db_path = (tmp_path / "atlas-test.db").as_posix()
    values = {
        "env": "test",
        "database_url": f"sqlite:///{db_path}",
        "admin_username": ADMIN_USER,
        "admin_password": ADMIN_PASSWORD,
        "secret_key": "test-secret-key-that-is-long-enough-for-tests",
        "allowed_domains": "example.com,docs.example.org,www.iana.org",
        "crawler_allow_private_addresses": False,
        "crawler_requests_per_second": 0.0,
        "crawler_timeout_seconds": 2.0,
        "crawler_user_agent": "AtlasSearchBot/0.1 (test)",
        "analytics_enabled": True,
        "log_level": "WARNING",
        "semantic_enabled": False,
    }
    values.update(overrides)
    return Settings(_env_file=None, **values)


@pytest.fixture
def settings(tmp_path) -> Settings:
    return make_settings(tmp_path)


@pytest.fixture
def app(settings):
    application = create_app(settings)
    yield application
    application.state.engine.dispose()


@pytest.fixture
def client(app):
    with TestClient(app) as test_client:
        yield test_client


@pytest.fixture
def admin_headers(client) -> dict[str, str]:
    response = client.post(
        "/api/admin/login", json={"username": ADMIN_USER, "password": ADMIN_PASSWORD}
    )
    assert response.status_code == 200, response.text
    return {"Authorization": f"Bearer {response.json()['token']}"}


def seed_documents(app, documents: Iterable[dict]) -> list[int]:
    """Insert documents straight into the index. Each dict needs url, title, content."""
    ids: list[int] = []
    with app.state.sessionmaker() as session:
        for doc in documents:
            outcome = index_document(
                session,
                DocumentInput(
                    url=doc["url"],
                    domain=site_domain(doc["url"]),
                    title=doc.get("title", ""),
                    description=doc.get("description", ""),
                    content_text=doc.get("content", ""),
                    http_status=doc.get("http_status", 200),
                ),
            )
            ids.append(outcome.document_id)
        session.commit()
    return ids


def fake_dns_checker_factory():
    async def _check(_url: str) -> None:
        return None

    return _check


def mock_fetcher_factory(handler, settings):
    """Build a Fetcher that answers from an httpx.MockTransport handler, without real DNS."""

    def _factory() -> Fetcher:
        return Fetcher(
            settings,
            transport=httpx.MockTransport(handler),
            dns_checker=fake_dns_checker_factory(),
        )

    return _factory


def db_session(app) -> Session:
    return app.state.sessionmaker()
