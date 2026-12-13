"""Firestore readiness check and client factory."""

from __future__ import annotations

import importlib.util

from app.core.config import Settings
from app.models.schemas import ComponentStatus


def _is_firestore_sdk_installed() -> bool:
    try:
        return importlib.util.find_spec("google.cloud.firestore") is not None
    except ModuleNotFoundError:
        return False


def check_firestore_status(settings: Settings) -> ComponentStatus:
    """Report Firestore readiness without crashing when credentials are absent."""
    sdk_installed = _is_firestore_sdk_installed()

    if not settings.firestore_enabled:
        detail = (
            "Disabled in config (FIRESTORE_ENABLED=false); "
            f"google-cloud-firestore installed={sdk_installed}"
        )
        return ComponentStatus(status="not_configured", detail=detail)

    if not sdk_installed:
        return ComponentStatus(
            status="degraded",
            detail="FIRESTORE_ENABLED=true but google-cloud-firestore is not installed",
        )

    if settings.firestore_emulator_host:
        return ComponentStatus(
            status="ok",
            detail=f"Configured for emulator at {settings.firestore_emulator_host}",
        )

    if not settings.google_cloud_project:
        return ComponentStatus(
            status="degraded",
            detail="FIRESTORE_ENABLED=true but GOOGLE_CLOUD_PROJECT is missing",
        )

    return ComponentStatus(
        status="ok",
        detail=(
            f"Configured for project={settings.google_cloud_project} "
            f"database={settings.firestore_database}"
        ),
    )
