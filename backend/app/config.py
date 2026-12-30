"""Application configuration, loaded from environment variables and .env files."""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict

BACKEND_DIR = Path(__file__).resolve().parent.parent
PROJECT_ROOT = BACKEND_DIR.parent

DEFAULT_ADMIN_PASSWORD = "atlas-local-admin"
DEFAULT_SECRET_KEY = "change-me-to-a-long-random-string-for-production"


class Settings(BaseSettings):
    """All runtime settings. Every field maps to an ``ATLAS_*`` env variable."""

    model_config = SettingsConfigDict(
        env_prefix="ATLAS_",
        env_file=(str(PROJECT_ROOT / ".env"), str(BACKEND_DIR / ".env")),
        env_file_encoding="utf-8",
        extra="ignore",
        case_sensitive=False,
    )

    # --- General ---
    env: str = "development"
    log_level: str = "INFO"
    database_url: str = "sqlite:///./data/atlas.db"
    cors_origins: str = (
        "http://localhost:3000,http://127.0.0.1:3000,http://localhost:5173,http://127.0.0.1:5173"
    )
    frontend_dist: str = str(PROJECT_ROOT / "frontend" / "dist")

    # --- Administration ---
    admin_username: str = "admin"
    admin_password: str = DEFAULT_ADMIN_PASSWORD
    secret_key: str = DEFAULT_SECRET_KEY
    admin_token_ttl_seconds: int = 12 * 3600

    # --- Crawler ---
    allowed_domains: str = "example.com,www.example.com,docs.python.org,www.iana.org,iana.org"
    crawler_user_agent: str = (
        "AtlasSearchBot/0.1 (+https://github.com/AlbyFrr/atlas-search; "
        "independent research crawler)"
    )
    crawler_timeout_seconds: float = 10.0
    crawler_max_concurrency: int = 4
    crawler_requests_per_second: float = 1.0
    crawler_max_pages_limit: int = 200
    crawler_max_depth_limit: int = 4
    crawler_max_page_bytes: int = 2_000_000
    crawler_allow_private_addresses: bool = False

    # --- Ranking ---
    bm25_k1: float = 1.5
    bm25_b: float = 0.75
    title_boost: float = 2.5
    description_boost: float = 1.5

    # --- Search limits ---
    max_query_length: int = 256
    max_query_terms: int = 16
    default_page_size: int = 10
    max_page_size: int = 50
    snippet_length: int = 240

    # --- Reliability / security ---
    rate_limit_per_minute: int = 240
    max_request_body_bytes: int = 65536
    analytics_enabled: bool = True

    # --- Semantic search (optional) ---
    semantic_enabled: bool = True
    semantic_model: str = "sentence-transformers/all-MiniLM-L6-v2"
    semantic_hybrid_alpha: float = 0.5

    # ------------------------------------------------------------------ helpers
    @property
    def is_production(self) -> bool:
        return self.env.lower() in {"production", "prod"}

    @property
    def cors_origin_list(self) -> list[str]:
        return [o.strip() for o in self.cors_origins.split(",") if o.strip()]

    @property
    def allowed_domain_list(self) -> list[str]:
        seen: list[str] = []
        for raw in self.allowed_domains.split(","):
            host = raw.strip().lower().rstrip(".")
            if host and host not in seen:
                seen.append(host)
        return seen

    @property
    def frontend_dist_path(self) -> Path:
        return Path(self.frontend_dist)

    def validate_for_startup(self) -> None:
        """Refuse to start with unsafe defaults when running in production."""
        if self.is_production:
            if self.admin_password == DEFAULT_ADMIN_PASSWORD:
                raise RuntimeError(
                    "ATLAS_ADMIN_PASSWORD still has its default value. Set a real password."
                )
            if self.secret_key == DEFAULT_SECRET_KEY or len(self.secret_key) < 24:
                raise RuntimeError("ATLAS_SECRET_KEY must be a long random value in production.")
            if self.crawler_allow_private_addresses:
                raise RuntimeError(
                    "ATLAS_CRAWLER_ALLOW_PRIVATE_ADDRESSES must be false in production."
                )
        if self.bm25_k1 <= 0 or self.bm25_b < 0 or self.bm25_b > 1:
            raise RuntimeError("BM25 parameters out of range: need k1 > 0 and 0 <= b <= 1.")


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    return Settings()
