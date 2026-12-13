"""Local Google ADK read-only officer-assistance agent for VoxFuture (DEV-06).

STATUS: LOCAL ADK ONLY — NOT a deployed Gemini Enterprise agent.

STRICT SAFETY CONTRACT:
- Exposes ONLY read-only officer-assistance tools.
- Every tool enforces authenticated officer role and institution isolation.
- Contains ZERO tools to approve, reject, return, modify, or commit cases.
- All final decisions MUST happen in the authenticated human officer console.
"""

from __future__ import annotations

from typing import Any, Optional

from app.core.auth import AuthenticatedActor
from app.models.validation import POLICY_VERSION
from app.services.intake_store import SessionNotFoundError, intake_store
from app.services.routing_engine import route_intake_draft
from app.services.validation_engine import validate_intake_draft

READ_ONLY_POLICY_SUMMARY = {
    "policy_version": POLICY_VERSION,
    "service_routes": [
        "PLACEMENT_READINESS_ASSESSMENT",
        "DOCUMENT_ASSISTANCE",
        "CREDENTIAL_REVIEW",
    ],
    "rules": [
        "Candidate priority scoring and ranking are prohibited.",
        "Conflicting evidence takes precedence over missing documents -> CREDENTIAL_REVIEW.",
        "Missing/pending documents permit DOCUMENT_ASSISTANCE after candidate confirmation.",
        "Missing consent or essential identity fields block progression.",
        "AI agents cannot approve, reject, return, or commit cases.",
    ],
}


def _require_authorized_officer(actor: AuthenticatedActor) -> None:
    if actor.role not in {"officer", "admin"}:
        raise PermissionError(
            "Officer-assistance tools require an authenticated human officer or admin role."
        )


def _check_institution(session_institution: str, actor: AuthenticatedActor) -> None:
    if actor.role != "admin" and session_institution != actor.institution_id:
        raise PermissionError(
            "Cross-institution access denied by officer-assistance tool."
        )


def list_pending_reviews_tool(actor: AuthenticatedActor) -> list[dict[str, Any]]:
    """Read-only: retrieve pending reviews scoped to the officer's institution."""
    _require_authorized_officer(actor)
    inst = None if actor.role == "admin" else actor.institution_id
    sessions = intake_store.list_pending_reviews(institution_id=inst)
    return [
        {
            "session_id": s.session_id,
            "workflow_state": s.workflow_state,
            "institution_id": s.institution_id,
            "candidate_name": s.draft.candidate_name,
            "qualification": s.draft.qualification,
            "trade_or_specialization": s.draft.trade_or_specialization,
            "draft_revision": s.draft.revision,
        }
        for s in sessions
    ]


def get_candidate_case_summary_tool(
    session_id: str,
    actor: AuthenticatedActor,
) -> dict[str, Any]:
    """Read-only: retrieve a candidate intake summary for authorized officer review."""
    _require_authorized_officer(actor)
    try:
        session = intake_store.get_session(session_id)
    except SessionNotFoundError as exc:
        raise LookupError(f"Session {session_id} not found") from exc
    _check_institution(session.institution_id, actor)
    return {
        "session_id": session.session_id,
        "workflow_state": session.workflow_state,
        "institution_id": session.institution_id,
        "draft_revision": session.draft.revision,
        "candidate_name": session.draft.candidate_name,
        "preferred_language": session.draft.preferred_language,
        "qualification": session.draft.qualification,
        "trade_or_specialization": session.draft.trade_or_specialization,
        "completion_year": session.draft.completion_year,
        "certificate_availability": session.draft.certificate_availability,
        "candidate_confirmed": session.draft.candidate_confirmed,
        "document_count": len(session.documents),
        "committed_case_id": session.committed_case_id,
    }


def get_validation_results_tool(
    session_id: str,
    actor: AuthenticatedActor,
) -> dict[str, Any]:
    """Read-only: retrieve deterministic validation & 3-route recommendation."""
    _require_authorized_officer(actor)
    session = intake_store.get_session(session_id)
    _check_institution(session.institution_id, actor)
    val = validate_intake_draft(
        session.draft, declared_conflicts=session.draft.declared_conflicts
    )
    route = route_intake_draft(session.draft, val)
    return {
        "validation": val.model_dump(mode="json"),
        "routing": route.model_dump(mode="json"),
    }


def get_service_policy_tool(actor: AuthenticatedActor) -> dict[str, Any]:
    """Read-only: retrieve the current VoxFuture routing & approval policy."""
    _require_authorized_officer(actor)
    return dict(READ_ONLY_POLICY_SUMMARY)


def get_evidence_conflicts_tool(
    session_id: str,
    actor: AuthenticatedActor,
) -> dict[str, Any]:
    """Read-only: retrieve detected evidence conflicts for a session."""
    _require_authorized_officer(actor)
    session = intake_store.get_session(session_id)
    _check_institution(session.institution_id, actor)
    val = validate_intake_draft(
        session.draft, declared_conflicts=session.draft.declared_conflicts
    )
    return {
        "session_id": session_id,
        "has_conflicts": val.has_conflicts,
        "conflicts": [c.model_dump(mode="json") for c in val.conflicts],
    }


def get_case_status_tool(
    case_id: str,
    actor: AuthenticatedActor,
) -> dict[str, Any]:
    """Read-only: retrieve status of a committed service case."""
    _require_authorized_officer(actor)
    case = intake_store.get_case(case_id)
    if case is None:
        raise LookupError(f"Case {case_id} not found")
    _check_institution(case.institution_id, actor)
    return case.model_dump(mode="json")


ALLOWED_TOOL_NAMES = (
    "list_pending_reviews_tool",
    "get_candidate_case_summary_tool",
    "get_validation_results_tool",
    "get_service_policy_tool",
    "get_evidence_conflicts_tool",
    "get_case_status_tool",
)


def build_local_adk_officer_agent(model: str = "gemini-2.5-flash") -> Optional[Any]:
    """Instantiate the read-only local Google ADK Agent (no write tools registered)."""
    from google.adk.agents import Agent  # type: ignore[import-untyped]

    return Agent(
        name="voxfuture_officer_assistant_readonly",
        model=model,
        description=(
            "Local ADK read-only officer-assistance agent for VoxFuture. "
            "Summarizes pending reviews, validation results, evidence conflicts, "
            "and policy. Cannot approve, reject, return, or commit cases."
        ),
        instruction=(
            "You are a read-only assistant for authenticated human placement officers. "
            "Never claim a certificate is authentic or determine hiring eligibility. "
            "Never approve, reject, return, or commit cases; remind officers to act "
            "through the authenticated VoxFuture Officer Console."
        ),
        tools=[
            get_service_policy_tool,
        ],
    )
