"""Environment-driven application configuration with safe defaults."""

from __future__ import annotations

import os
from functools import lru_cache
from pathlib import Path
from dotenv import load_dotenv
from pydantic import BaseModel, Field

# Load backend/.env or root .env if present (never overrides explicit env vars).
_BACKEND_DIR = Path(__file__).resolve().parents[2]
_ROOT_DIR = _BACKEND_DIR.parent
load_dotenv(_ROOT_DIR / ".env", override=False)
load_dotenv(_BACKEND_DIR / ".env", override=False)


def _parse_bool(value: str | None, default: bool = False) -> bool:
    if value is None:
        return default
    return value.strip().lower() in {"1", "true", "yes", "on"}


def _parse_origins(value: str | None) -> list[str]:
    if not value:
        return ["http://localhost:5173", "http://127.0.0.1:5173"]
    return [origin.strip() for origin in value.split(",") if origin.strip()]


class Settings(BaseModel):
    app_name: str = Field(default_factory=lambda: os.getenv("APP_NAME", "VoxFuture"))
    app_env: str = Field(default_factory=lambda: os.getenv("APP_ENV", "development"))
    app_version: str = Field(default_factory=lambda: os.getenv("APP_VERSION", "0.1.0"))

    voice_provider: str = Field(
        default_factory=lambda: os.getenv("VOICE_PROVIDER", "auto").strip().lower()
    )
    gemini_api_key_configured: bool = Field(
        default_factory=lambda: bool(os.getenv("GEMINI_API_KEY") or os.getenv("GOOGLE_API_KEY"))
    )
    use_vertex_ai: bool = Field(
        default_factory=lambda: _parse_bool(os.getenv("GOOGLE_GENAI_USE_VERTEXAI"), False)
    )
    google_cloud_project: str | None = Field(
        default_factory=lambda: os.getenv("GOOGLE_CLOUD_PROJECT") or None
    )
    google_cloud_location: str = Field(
        default_factory=lambda: os.getenv("GOOGLE_CLOUD_LOCATION", "us-central1")
    )
    gemini_live_model: str = Field(
        default_factory=lambda: os.getenv("GEMINI_LIVE_MODEL", "gemini-3.8-live")
    )

    firestore_enabled: bool = Field(
        default_factory=lambda: _parse_bool(os.getenv("FIRESTORE_ENABLED"), False)
    )
    firestore_database: str = Field(
        default_factory=lambda: os.getenv("FIRESTORE_DATABASE", "(default)")
    )
    firestore_emulator_host: str | None = Field(
        default_factory=lambda: os.getenv("FIRESTORE_EMULATOR_HOST") or None
    )

    # Storage & Auth modes (production strictly forbids sqlite/test-auth fallback).
    storage_mode: str = Field(
        default_factory=lambda: os.getenv("STORAGE_MODE", "sqlite").strip().lower()
    )
    sqlite_db_path: str = Field(
        default_factory=lambda: os.getenv(
            "SQLITE_DB_PATH",
            str(_BACKEND_DIR / "data" / "voxfuture.db"),
        )
    )
    allow_test_auth: bool = Field(
        default_factory=lambda: _parse_bool(
            os.getenv("ALLOW_TEST_AUTH"),
            default=os.getenv("APP_ENV", "development").strip().lower()
            not in {"production", "prod"},
        )
    )
    default_institution_id: str = Field(
        default_factory=lambda: os.getenv("DEFAULT_INSTITUTION_ID", "ITI-DEMO-01")
    )
    doc_storage_mode: str = Field(
        default_factory=lambda: os.getenv("DOC_STORAGE_MODE", "local").strip().lower()
    )
    gcs_bucket_name: str | None = Field(
        default_factory=lambda: os.getenv("GCS_BUCKET_NAME") or None
    )
    local_doc_dir: str = Field(
        default_factory=lambda: os.getenv(
            "LOCAL_DOC_DIR",
            str(_BACKEND_DIR / "data" / "documents"),
        )
    )

    allow_mock_transport: bool = Field(
        default_factory=lambda: _parse_bool(
            os.getenv("ALLOW_MOCK_TRANSPORT"),
            default=os.getenv("APP_ENV", "development").strip().lower()
            not in {"production", "prod"},
        )
    )

    cors_origins: list[str] = Field(
        default_factory=lambda: _parse_origins(os.getenv("CORS_ORIGINS"))
    )

    @property
    def is_production(self) -> bool:
        return self.app_env.strip().lower() in {"production", "prod"}


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    return Settings()
