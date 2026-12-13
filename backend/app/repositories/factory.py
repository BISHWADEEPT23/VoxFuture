"""Repository factory enforcing explicit storage mode without production fallback."""

from __future__ import annotations

from app.core.config import Settings
from app.repositories.base import IntakeRepository, StorageConfigurationError
from app.repositories.firestore_repo import FirestoreIntakeRepository
from app.repositories.sqlite_repo import SQLiteIntakeRepository


def create_repository(settings: Settings) -> IntakeRepository:
    mode = (settings.storage_mode or "sqlite").strip().lower()

    if settings.is_production and mode != "firestore":
        raise StorageConfigurationError(
            "Production strictly requires STORAGE_MODE=firestore (no local SQLite fallback allowed)."
        )

    if mode == "firestore":
        return FirestoreIntakeRepository(
            project_id=settings.google_cloud_project,
            database=settings.firestore_database,
        )

    if mode == "sqlite":
        return SQLiteIntakeRepository(db_path=settings.sqlite_db_path)

    raise StorageConfigurationError(f"Unsupported STORAGE_MODE: {mode}")
