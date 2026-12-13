"""Health and readiness endpoints for VoxFuture."""

from __future__ import annotations

from datetime import datetime, timezone

from fastapi import APIRouter, Depends

from app.core.config import Settings, get_settings
from app.models.schemas import ComponentStatus, HealthResponse
from app.services.firestore_client import check_firestore_status

router = APIRouter(tags=["health"])


def _check_gemini_status(settings: Settings) -> ComponentStatus:
    if settings.use_vertex_ai:
        if settings.google_cloud_project:
            return ComponentStatus(
                status="ok",
                detail=(
                    f"Vertex AI mode configured (project={settings.google_cloud_project}, "
                    f"location={settings.google_cloud_location}, "
                    f"model={settings.gemini_live_model})"
                ),
            )
        return ComponentStatus(
            status="degraded",
            detail="GOOGLE_GENAI_USE_VERTEXAI=true but GOOGLE_CLOUD_PROJECT is missing",
        )

    if settings.gemini_api_key_configured:
        return ComponentStatus(
            status="ok",
            detail=f"Gemini API key detected (model={settings.gemini_live_model})",
        )

    return ComponentStatus(
        status="not_configured",
        detail=(
            "GEMINI_API_KEY not set and Vertex AI disabled; "
            "set GEMINI_API_KEY or GOOGLE_GENAI_USE_VERTEXAI=true"
        ),
    )


@router.get("/health", response_model=HealthResponse, summary="Service health check")
def get_health(settings: Settings = Depends(get_settings)) -> HealthResponse:
    gemini = _check_gemini_status(settings)
    firestore = check_firestore_status(settings)

    overall_status = (
        "degraded"
        if gemini.status == "degraded" or firestore.status == "degraded"
        else "ok"
    )

    return HealthResponse(
        service=settings.app_name,
        version=settings.app_version,
        environment=settings.app_env,
        status=overall_status,
        timestamp=datetime.now(timezone.utc),
        gemini=gemini,
        firestore=firestore,
        configured_live_model=settings.gemini_live_model,
    )
