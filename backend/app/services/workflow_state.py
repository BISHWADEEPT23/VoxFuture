"""Server-enforced workflow state machine for VoxFuture DEV-04."""

from __future__ import annotations

from app.models.validation import WorkflowState


class InvalidStateTransitionError(ValueError):
    """Raised when an operation attempts an illegal workflow state transition."""


ALLOWED_TRANSITIONS: dict[WorkflowState, set[WorkflowState]] = {
    "CONSENT_REQUIRED": {"INTAKE_IN_PROGRESS", "CANCELLED"},
    "INTAKE_IN_PROGRESS": {"VALIDATED", "INTAKE_IN_PROGRESS", "CORRECTION_REQUIRED", "CANCELLED"},
    "VALIDATED": {"SERVICE_ROUTED", "INTAKE_IN_PROGRESS", "CORRECTION_REQUIRED", "CANCELLED"},
    "SERVICE_ROUTED": {"CANDIDATE_CONFIRMED", "INTAKE_IN_PROGRESS", "CORRECTION_REQUIRED", "CANCELLED"},
    "CANDIDATE_CONFIRMED": {"PENDING_OFFICER_APPROVAL", "INTAKE_IN_PROGRESS", "CORRECTION_REQUIRED", "CANCELLED"},
    "PENDING_OFFICER_APPROVAL": {"OFFICER_APPROVED", "OFFICER_REJECTED", "CORRECTION_REQUIRED", "CANCELLED"},
    "OFFICER_APPROVED": {"CASE_COMMITTED", "COMMIT_FAILED", "INTAKE_IN_PROGRESS", "CORRECTION_REQUIRED", "CANCELLED"},
    "CASE_COMMITTED": {"CASE_VERIFIED"},
    "CASE_VERIFIED": set(),
    "CORRECTION_REQUIRED": {"INTAKE_IN_PROGRESS", "VALIDATED", "CANCELLED"},
    "OFFICER_REJECTED": {"CANCELLED"},
    "CANCELLED": set(),
    "COMMIT_FAILED": {"OFFICER_APPROVED", "CASE_COMMITTED", "CANCELLED"},
}


def ensure_transition(current: WorkflowState, target: WorkflowState) -> None:
    """Assert that transitioning from current -> target is legal."""
    allowed = ALLOWED_TRANSITIONS.get(current, set())
    if target not in allowed:
        raise InvalidStateTransitionError(
            f"Illegal workflow transition: {current} -> {target}"
        )
