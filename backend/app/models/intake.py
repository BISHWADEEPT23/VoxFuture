"""Typed candidate intake schemas for VoxFuture DEV-02.

Strictly limited to intake draft capture and candidate confirmation.
Final case registration and officer approval are intentionally excluded
until later phases (DEV-04 / DEV-05).
"""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Literal, Optional

from pydantic import BaseModel, Field, field_validator

SupportedLanguage = Literal["en", "hi"]
CertificateAvailability = Literal["yes", "no", "pending", "unknown"]
EmploymentServiceType = Literal[
    "job_placement",
    "apprenticeship",
    "skill_upgrade",
    "self_employment",
    "career_counseling",
    "undecided",
]
SessionStatus = Literal["pending_consent", "active", "completed", "ended"]
TransportMode = Literal["gemini_live", "mock"]
VoiceProvider = Literal["vertex_ai", "developer_api", "mock"]
FieldSource = Literal["voice_agent", "user_edit", "system"]

PRIVACY_NOTICE_VERSION = "v1.0-synthetic-demo"
REQUIRED_DRAFT_FIELDS = (
    "candidate_name",
    "preferred_language",
    "qualification",
    "trade_or_specialization",
    "completion_year",
    "certificate_availability",
    "requested_employment_service",
)


def utc_now() -> datetime:
    return datetime.now(timezone.utc)


class ConsentStatus(BaseModel):
    granted: bool = False
    timestamp: Optional[datetime] = None
    language: SupportedLanguage = "en"
    privacy_notice_version: str = PRIVACY_NOTICE_VERSION
    microphone_permission_granted: bool = False


class CandidateIntakeDraft(BaseModel):
    candidate_name: Optional[str] = Field(default=None, max_length=120)
    preferred_language: SupportedLanguage = "en"
    qualification: Optional[str] = Field(default=None, max_length=120)
    trade_or_specialization: Optional[str] = Field(default=None, max_length=120)
    completion_year: Optional[int] = Field(default=None)
    certificate_availability: CertificateAvailability = "unknown"
    requested_employment_service: EmploymentServiceType = "undecided"
    consent_status: ConsentStatus = Field(default_factory=ConsentStatus)
    candidate_confirmed: bool = False
    confirmed_revision: Optional[int] = None
    confirmed_at: Optional[datetime] = None
    evidence_conflict_flag: bool = False
    declared_conflicts: list[dict[str, object]] = Field(default_factory=list)
    field_sources: dict[str, FieldSource] = Field(default_factory=dict)
    revision: int = 1
    updated_at: datetime = Field(default_factory=utc_now)

    @field_validator("completion_year")
    @classmethod
    def validate_completion_year(cls, value: Optional[int]) -> Optional[int]:
        if value is not None and not (1970 <= value <= 2030):
            raise ValueError("completion_year must be between 1970 and 2030")
        return value

    def missing_fields(self) -> list[str]:
        missing: list[str] = []
        if not self.candidate_name:
            missing.append("candidate_name")
        if not self.qualification:
            missing.append("qualification")
        if not self.trade_or_specialization:
            missing.append("trade_or_specialization")
        if self.completion_year is None:
            missing.append("completion_year")
        if self.certificate_availability == "unknown":
            missing.append("certificate_availability")
        if self.requested_employment_service == "undecided":
            missing.append("requested_employment_service")
        return missing


class IntakeDraftPatch(BaseModel):
    """Partial update payload for both function calls and manual UI edits."""

    candidate_name: Optional[str] = Field(default=None, max_length=120)
    preferred_language: Optional[SupportedLanguage] = None
    qualification: Optional[str] = Field(default=None, max_length=120)
    trade_or_specialization: Optional[str] = Field(default=None, max_length=120)
    completion_year: Optional[int] = None
    certificate_availability: Optional[CertificateAvailability] = None
    requested_employment_service: Optional[EmploymentServiceType] = None
    candidate_confirmed: Optional[bool] = None
    evidence_conflict_flag: Optional[bool] = None
    declared_conflicts: Optional[list[dict[str, object]]] = None
    correction_note: Optional[str] = Field(default=None, max_length=240)
    client_event_id: Optional[str] = Field(default=None, max_length=100)

    @field_validator("candidate_name", "qualification", "trade_or_specialization")
    @classmethod
    def strip_strings(cls, value: Optional[str]) -> Optional[str]:
        if value is None:
            return None
        cleaned = value.strip()
        return cleaned or None

    @field_validator("completion_year")
    @classmethod
    def validate_completion_year(cls, value: Optional[int]) -> Optional[int]:
        if value is not None and not (1970 <= value <= 2030):
            raise ValueError("completion_year must be between 1970 and 2030")
        return value


class TranscriptEntry(BaseModel):
    id: str
    speaker: Literal["agent", "candidate", "system"]
    text: str
    language: SupportedLanguage
    timestamp: datetime = Field(default_factory=utc_now)
    is_partial: bool = False


class AuditEntry(BaseModel):
    timestamp: datetime = Field(default_factory=utc_now)
    source: FieldSource
    fields_changed: list[str]
    note: Optional[str] = None


class CreateSessionRequest(BaseModel):
    consent_granted: bool
    preferred_language: SupportedLanguage = "en"
    microphone_permission_granted: bool = False
    privacy_notice_version: str = PRIVACY_NOTICE_VERSION
    institution_id: Optional[str] = None


class IntakeSession(BaseModel):
    session_id: str
    status: SessionStatus
    workflow_state: str = "INTAKE_IN_PROGRESS"
    candidate_uid: str = "demo-candidate"
    institution_id: str = "ITI-DEMO-01"
    transport_mode: TransportMode
    model_id: str
    draft: CandidateIntakeDraft
    approved_revision: Optional[int] = None
    approved_decision_id: Optional[str] = None
    approved_policy_version: Optional[str] = None
    approved_officer_id: Optional[str] = None
    committed_case_id: Optional[str] = None
    documents: list[dict[str, object]] = Field(default_factory=list)
    transcript: list[TranscriptEntry] = Field(default_factory=list)
    audit_log: list[AuditEntry] = Field(default_factory=list)
    created_at: datetime = Field(default_factory=utc_now)
    ended_at: Optional[datetime] = None


class LiveStatusResponse(BaseModel):
    transport_mode: TransportMode
    provider: VoiceProvider = "mock"
    is_live_gemini_authenticated: bool
    configured_model: str
    input_sample_rate_hz: int = 16000
    output_sample_rate_hz: int = 24000
    audio_format: str = "pcm_s16le_mono"
    detail: str
