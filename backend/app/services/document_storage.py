"""Document storage abstraction (Local isolated dev storage & GCS production adapter).

Private objects by default. Zero silent fallback to local storage in production.
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from pathlib import Path
from typing import Literal

from app.core.config import Settings
from app.repositories.base import StorageConfigurationError


class DocumentStorage(ABC):
    mode: Literal["local", "gcs"]

    @abstractmethod
    def put_bytes(self, safe_filename: str, data: bytes, mime_type: str) -> str: ...

    @abstractmethod
    def get_bytes(self, safe_filename: str) -> bytes: ...

    @abstractmethod
    def delete(self, safe_filename: str) -> None: ...


class LocalDocumentStorage(DocumentStorage):
    """Isolated local filesystem storage for DEV-05 development and tests."""

    mode: Literal["local", "gcs"] = "local"

    def __init__(self, base_dir: str) -> None:
        self._base_dir = Path(base_dir).resolve()
        self._base_dir.mkdir(parents=True, exist_ok=True)

    def _safe_path(self, safe_filename: str) -> Path:
        # Prevent path traversal even if called with crafted filenames.
        candidate = (self._base_dir / Path(safe_filename).name).resolve()
        if candidate.parent != self._base_dir:
            raise ValueError("Invalid document storage path.")
        return candidate

    def put_bytes(self, safe_filename: str, data: bytes, mime_type: str) -> str:
        path = self._safe_path(safe_filename)
        path.write_bytes(data)
        return str(path.name)

    def get_bytes(self, safe_filename: str) -> bytes:
        path = self._safe_path(safe_filename)
        if not path.exists():
            raise FileNotFoundError(safe_filename)
        return path.read_bytes()

    def delete(self, safe_filename: str) -> None:
        path = self._safe_path(safe_filename)
        if path.exists():
            path.unlink()


class GCSDocumentStorage(DocumentStorage):
    """Production Google Cloud Storage adapter (private objects by default)."""

    mode: Literal["local", "gcs"] = "gcs"

    def __init__(self, bucket_name: str, project_id: str | None = None) -> None:
        try:
            from google.cloud import storage  # type: ignore[import-untyped]
        except Exception as exc:
            raise StorageConfigurationError(
                "DOC_STORAGE_MODE=gcs requires google-cloud-storage to be installed."
            ) from exc
        if not bucket_name:
            raise StorageConfigurationError(
                "DOC_STORAGE_MODE=gcs requires GCS_BUCKET_NAME to be configured."
            )
        self._client = storage.Client(project=project_id) if project_id else storage.Client()
        self._bucket = self._client.bucket(bucket_name)

    def put_bytes(self, safe_filename: str, data: bytes, mime_type: str) -> str:
        blob = self._bucket.blob(f"intake_documents/{Path(safe_filename).name}")
        blob.upload_from_string(data, content_type=mime_type)
        return blob.name

    def get_bytes(self, safe_filename: str) -> bytes:
        blob = self._bucket.blob(f"intake_documents/{Path(safe_filename).name}")
        return blob.download_as_bytes()

    def delete(self, safe_filename: str) -> None:
        blob = self._bucket.blob(f"intake_documents/{Path(safe_filename).name}")
        if blob.exists():
            blob.delete()


def create_document_storage(settings: Settings) -> DocumentStorage:
    mode = getattr(settings, "doc_storage_mode", "local").strip().lower()
    if settings.is_production and mode != "gcs":
        raise StorageConfigurationError(
            "Production strictly requires DOC_STORAGE_MODE=gcs (no local document storage fallback)."
        )
    if mode == "gcs":
        bucket = getattr(settings, "gcs_bucket_name", None) or ""
        return GCSDocumentStorage(
            bucket_name=bucket,
            project_id=getattr(settings, "google_cloud_project", None),
        )
    if mode == "local":
        base_dir = getattr(settings, "local_doc_dir", "data/documents")
        return LocalDocumentStorage(base_dir=base_dir)
    raise StorageConfigurationError(f"Unsupported DOC_STORAGE_MODE: {mode}")
