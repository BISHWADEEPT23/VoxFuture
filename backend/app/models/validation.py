"""Typed schemas for DEV-03/DEV-04 deterministic validation, routing, and workflow.

Enforces EXACTLY three service routes with NO candidate priority scoring or ranking:
- PLACEMENT_READINESS_ASSESSMENT
- DOCUMENT_ASSISTANCE
- CREDENTIAL_REVIEW
"""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Literal, Optional

from pydantic import BaseModel, Field

from app.models.intake import CandidateIntakeDraft

POLICY_VERSION = "dev04-v1.0"

ValidationSeverity = Literal["error", "warning", "info"]
ServiceRoute = Literal[
    "PLACEMENT_READINESS_ASSESSMENT",
    "DOCUMENT_ASSISTANCE",
    "CREDENTIAL_REVIEW",
]
WorkflowState = Literal[
    "CONSENT_REQUIRED",
    "INTAKE_IN_PROGRESS",
    "VALIDATED",
    "SERVICE_ROUTED",
    "CANDIDATE_CONFIRMED",
    "PENDING_OFFICER_APPROVAL",
    "OFFICER_APPROVED",
    "CASE_COMMITTED",
    "CASE_VERIFIED",
    "CORRECTION_REQUIRED",
    "OFFICER_REJECTED",
    "CANCELLED",
    "COMMIT_FAILED",
]
OfficerDecisionType = Literal["approve", "reject", "return_for_correction"]


def utc_now() -> datetime:
    return datetime.now(timezone.utc)


class ValidationIssue(BaseModel):
    field: str
    code: str
    severity: ValidationSeverity
    message: str
    message_hi: str


class EvidenceConflict(BaseModel):
    field: str
    code: str
    description: str
    sources: list[str] = Field(default_factory=list)


class ValidationReport(BaseModel):
    is_valid: bool
    ready_for_confirmation: bool
    has_conflicts: bool = False
    missing_identity_fields: list[str] = Field(default_factory=list)
    missing_document_fields: list[str] = Field(default_factory=list)
    conflicts: list[EvidenceConflict] = Field(default_factory=list)
    issues: list[ValidationIssue] = Field(default_factory=list)
    rules_version: str = POLICY_VERSION
    checked_at: datetime = Field(default_factory=utc_now)


class RoutingDecision(BaseModel):
    eligible_for_routing: bool
    service_route: ServiceRoute
    required_documents: list[str] = Field(default_factory=list)
    next_actions: list[str] = Field(default_factory=list)
    rationale: str
    rationale_hi: str
    policy_version: str = POLICY_VERSION
    routed_at: datetime = Field(default_factory=utc_now)


class SessionEvaluationResponse(BaseModel):
    session_id: str
    workflow_state: WorkflowState
    revision: int
    draft: CandidateIntakeDraft
    validation: ValidationReport
    routing: RoutingDecision


class ConfirmDraftRequest(BaseModel):
    confirmed: bool = True
    expected_revision: Optional[int] = None
    note: Optional[str] = Field(default=None, max_length=240)


class OfficerDecisionRequest(BaseModel):
    decision: OfficerDecisionType
    expected_revision: int
    policy_version: str = POLICY_VERSION
    reason: Optional[str] = Field(default=None, max_length=500)


class OfficerDecisionRecord(BaseModel):
    decision_id: str
    session_id: str
    officer_id: str
    institution_id: str
    decision: OfficerDecisionType
    draft_revision: int
    policy_version: str
    reason: Optional[str] = None
    decided_at: datetime = Field(default_factory=utc_now)


class CommittedCaseRecord(BaseModel):
    case_id: str
    session_id: str
    candidate_uid: str
    institution_id: str
    service_route: ServiceRoute
    draft_revision: int
    policy_version: str
    officer_id: str
    officer_decision_id: str
    consent_timestamp: datetime
    candidate_confirmed_at: datetime
    status: Literal["CASE_COMMITTED", "CASE_VERIFIED"]
    idempotency_key: str
    committed_at: datetime = Field(default_factory=utc_now)
    verified_at: Optional[datetime] = None


class ReviewSummary(BaseModel):
    session_id: str
    workflow_state: WorkflowState
    institution_id: str
    candidate_uid: str
    candidate_name: Optional[str]
    qualification: Optional[str]
    trade_or_specialization: Optional[str]
    service_route: Optional[ServiceRoute]
    draft_revision: int
    has_conflicts: bool
    candidate_confirmed: bool
    updated_at: datetime
