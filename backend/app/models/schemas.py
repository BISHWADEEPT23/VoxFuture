"""Shared response schemas for VoxFuture DEV-01."""

from __future__ import annotations

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field


class ComponentStatus(BaseModel):
    status: Literal["ok", "degraded", "not_configured"]
    detail: str


class HealthResponse(BaseModel):
    service: str
    version: str
    environment: str
    status: Literal["ok", "degraded"]
    timestamp: datetime
    workflow_stages: list[str] = Field(
        default_factory=lambda: [
            "candidate_consent",
            "gemini_live_voice_interview",
            "structured_extraction",
            "deterministic_validation",
            "service_routing",
            "candidate_confirmation",
            "human_officer_approval",
            "firestore_case_registration",
            "confirmed_case_id",
        ]
    )
    gemini: ComponentStatus
    firestore: ComponentStatus
    configured_live_model: str
