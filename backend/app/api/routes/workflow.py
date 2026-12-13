"""DEV-04 Human Officer Approval, Atomic Case Commitment, and Audit Endpoints."""

from __future__ import annotations

import uuid
from datetime import datetime, timezone
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, status

from app.core.auth import AuthenticatedActor, get_current_actor, require_officer
from app.models.validation import (
    POLICY_VERSION,
    CommittedCaseRecord,
    OfficerDecisionRecord,
    OfficerDecisionRequest,
    ReviewSummary,
    SessionEvaluationResponse,
)
from app.services.intake_store import SessionNotFoundError, intake_store
from app.services.routing_engine import route_intake_draft
from app.services.validation_engine import validate_intake_draft
from app.services.workflow_state import InvalidStateTransitionError, ensure_transition

router = APIRouter(tags=["officer-workflow"])


def _ensure_officer_institution(session, officer: AuthenticatedActor) -> None:
    if officer.role == "admin":
        return
    if session.institution_id != officer.institution_id:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Officer is not authorized to access cases from another institution.",
        )


def _generate_case_id() -> str:
    year = datetime.now(timezone.utc).year
    return f"VFX-{year}-{uuid.uuid4().hex[:8].upper()}"


@router.post(
    "/sessions/{session_id}/request-review",
    response_model=SessionEvaluationResponse,
)
def request_officer_review(
    session_id: str,
    actor: AuthenticatedActor = Depends(get_current_actor),
) -> SessionEvaluationResponse:
    """Submit a candidate-confirmed draft into the institutional officer review queue."""
    if actor.role == "ai_agent":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="AI agents cannot submit officer review requests directly.",
        )
    try:
        session = intake_store.get_session(session_id)
    except SessionNotFoundError as exc:
        raise HTTPException(status_code=404, detail="Session not found") from exc

    if actor.role == "candidate" and session.candidate_uid != actor.actor_id:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Candidates can only submit their own intake session.",
        )

    if not session.draft.consent_status.granted:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="Candidate consent is required.",
        )
    if (
        not session.draft.candidate_confirmed
        or session.draft.confirmed_revision != session.draft.revision
    ):
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Candidate confirmation for the current draft revision is required before officer review.",
        )

    try:
        ensure_transition(session.workflow_state, "PENDING_OFFICER_APPROVAL")  # type: ignore[arg-type]
    except InvalidStateTransitionError as exc:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc)) from exc

    validation = validate_intake_draft(
        session.draft, declared_conflicts=session.draft.declared_conflicts
    )
    routing = route_intake_draft(session.draft, validation)

    session.workflow_state = "PENDING_OFFICER_APPROVAL"
    saved = intake_store.save_session_state(
        session=session,
        actor_id=actor.actor_id,
        actor_role=actor.role,
        event_type="OFFICER_REVIEW_REQUESTED",
        detail={
            "revision": session.draft.revision,
            "service_route": routing.service_route,
            "institution_id": session.institution_id,
        },
    )
    return SessionEvaluationResponse(
        session_id=saved.session_id,
        workflow_state=saved.workflow_state,  # type: ignore[arg-type]
        revision=saved.draft.revision,
        draft=saved.draft,
        validation=validation,
        routing=routing,
    )


@router.get("/officer/reviews/pending", response_model=list[ReviewSummary])
def list_pending_reviews(
    officer: AuthenticatedActor = Depends(require_officer),
) -> list[ReviewSummary]:
    institution_filter = None if officer.role == "admin" else officer.institution_id
    sessions = intake_store.list_pending_reviews(institution_id=institution_filter)
    summaries: list[ReviewSummary] = []
    for s in sessions:
        val = validate_intake_draft(s.draft, declared_conflicts=s.draft.declared_conflicts)
        route = route_intake_draft(s.draft, val)
        summaries.append(
            ReviewSummary(
                session_id=s.session_id,
                workflow_state=s.workflow_state,  # type: ignore[arg-type]
                institution_id=s.institution_id,
                candidate_uid=s.candidate_uid,
                candidate_name=s.draft.candidate_name,
                qualification=s.draft.qualification,
                trade_or_specialization=s.draft.trade_or_specialization,
                service_route=route.service_route,
                draft_revision=s.draft.revision,
                has_conflicts=val.has_conflicts,
                candidate_confirmed=s.draft.candidate_confirmed,
                updated_at=s.draft.updated_at,
            )
        )
    return summaries


@router.get("/officer/reviews/{session_id}")
def get_review_detail(
    session_id: str,
    officer: AuthenticatedActor = Depends(require_officer),
) -> dict[str, Any]:
    try:
        session = intake_store.get_session(session_id)
    except SessionNotFoundError as exc:
        raise HTTPException(status_code=404, detail="Session not found") from exc
    _ensure_officer_institution(session, officer)

    val = validate_intake_draft(
        session.draft, declared_conflicts=session.draft.declared_conflicts
    )
    route = route_intake_draft(session.draft, val)
    decisions = intake_store.list_officer_decisions(session_id)
    existing_case = intake_store.get_case_by_session(session_id)
    audit = intake_store.list_audit_events(session_id)

    return {
        "session": session.model_dump(mode="json"),
        "validation": val.model_dump(mode="json"),
        "routing": route.model_dump(mode="json"),
        "decisions": [d.model_dump(mode="json") for d in decisions],
        "documents": session.documents,
        "committed_case": existing_case.model_dump(mode="json") if existing_case else None,
        "audit_events": audit,
    }


@router.post("/officer/reviews/{session_id}/decision", response_model=OfficerDecisionRecord)
def submit_officer_decision(
    session_id: str,
    payload: OfficerDecisionRequest,
    officer: AuthenticatedActor = Depends(require_officer),
) -> OfficerDecisionRecord:
    try:
        session = intake_store.get_session(session_id)
    except SessionNotFoundError as exc:
        raise HTTPException(status_code=404, detail="Session not found") from exc
    _ensure_officer_institution(session, officer)

    if payload.expected_revision != session.draft.revision:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=(
                f"Stale approval rejected: expected revision {payload.expected_revision}, "
                f"current revision is {session.draft.revision}."
            ),
        )
    if payload.policy_version != POLICY_VERSION:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=(
                f"Outdated policy version: submitted {payload.policy_version}, "
                f"required {POLICY_VERSION}."
            ),
        )
    if payload.decision in {"reject", "return_for_correction"} and not (
        payload.reason and payload.reason.strip()
    ):
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="A mandatory reason is required when rejecting or returning a draft.",
        )

    target_state_map = {
        "approve": "OFFICER_APPROVED",
        "reject": "OFFICER_REJECTED",
        "return_for_correction": "CORRECTION_REQUIRED",
    }
    target_state = target_state_map[payload.decision]
    try:
        ensure_transition(session.workflow_state, target_state)  # type: ignore[arg-type]
    except InvalidStateTransitionError as exc:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc)) from exc

    decision = OfficerDecisionRecord(
        decision_id=f"dec-{uuid.uuid4().hex[:10]}",
        session_id=session_id,
        officer_id=officer.actor_id,
        institution_id=session.institution_id,
        decision=payload.decision,
        draft_revision=session.draft.revision,
        policy_version=payload.policy_version,
        reason=(payload.reason or "").strip() or None,
    )
    intake_store.save_officer_decision(decision)

    session.workflow_state = target_state
    if payload.decision == "approve":
        session.approved_revision = session.draft.revision
        session.approved_decision_id = decision.decision_id
        session.approved_policy_version = payload.policy_version
        session.approved_officer_id = officer.actor_id
    else:
        session.approved_revision = None
        session.approved_decision_id = None
        session.approved_policy_version = None
        session.approved_officer_id = None
        if payload.decision == "return_for_correction":
            session.draft.candidate_confirmed = False
            session.draft.confirmed_revision = None
            session.draft.confirmed_at = None

    intake_store.save_session_state(
        session=session,
        actor_id=officer.actor_id,
        actor_role=officer.role,
        event_type=f"OFFICER_{payload.decision.upper()}",
        detail={
            "decision_id": decision.decision_id,
            "revision": session.draft.revision,
            "reason": decision.reason,
            "workflow_state": session.workflow_state,
        },
    )
    return decision


@router.post("/officer/reviews/{session_id}/commit", response_model=CommittedCaseRecord)
def commit_approved_case(
    session_id: str,
    officer: AuthenticatedActor = Depends(require_officer),
) -> CommittedCaseRecord:
    """Atomically commit an approved case and read it back before reporting success."""
    try:
        session = intake_store.get_session(session_id)
    except SessionNotFoundError as exc:
        raise HTTPException(status_code=404, detail="Session not found") from exc
    _ensure_officer_institution(session, officer)

    # Idempotent fast-path: if already committed/verified, return existing case.
    existing = intake_store.get_case_by_session(session_id)
    if existing is not None:
        return existing

    # Exhaustive server-side commitment checks.
    if not session.draft.consent_status.granted or session.draft.consent_status.timestamp is None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Cannot commit without valid candidate consent timestamp.",
        )
    if (
        not session.draft.candidate_confirmed
        or session.draft.confirmed_revision != session.draft.revision
        or session.draft.confirmed_at is None
    ):
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Cannot commit without valid candidate confirmation matching current draft revision.",
        )
    if (
        session.workflow_state != "OFFICER_APPROVED"
        or session.approved_decision_id is None
        or session.approved_revision != session.draft.revision
        or session.approved_policy_version != POLICY_VERSION
    ):
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Cannot commit without current, valid authenticated officer approval.",
        )

    validation = validate_intake_draft(
        session.draft, declared_conflicts=session.draft.declared_conflicts
    )
    routing = route_intake_draft(session.draft, validation)

    case = CommittedCaseRecord(
        case_id=_generate_case_id(),
        session_id=session.session_id,
        candidate_uid=session.candidate_uid,
        institution_id=session.institution_id,
        service_route=routing.service_route,
        draft_revision=session.draft.revision,
        policy_version=POLICY_VERSION,
        officer_id=session.approved_officer_id or officer.actor_id,
        officer_decision_id=session.approved_decision_id,
        consent_timestamp=session.draft.consent_status.timestamp,
        candidate_confirmed_at=session.draft.confirmed_at,
        status="CASE_COMMITTED",
        idempotency_key=f"commit:{session.session_id}:rev:{session.draft.revision}",
    )

    try:
        verified_case, was_duplicate = intake_store.commit_case_atomic(case, session)
    except Exception as exc:
        session.workflow_state = "COMMIT_FAILED"
        intake_store.save_session_state(
            session=session,
            actor_id=officer.actor_id,
            actor_role=officer.role,
            event_type="CASE_COMMIT_FAILED",
            detail={"error": type(exc).__name__},
        )
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Atomic case commitment failed; state marked COMMIT_FAILED.",
        ) from exc

    if not was_duplicate:
        intake_store.repo.append_audit_event(
            session_id=session.session_id,
            event_type="CASE_COMMITTED_AND_VERIFIED",
            actor_id=officer.actor_id,
            actor_role=officer.role,
            detail={
                "case_id": verified_case.case_id,
                "service_route": verified_case.service_route,
                "draft_revision": verified_case.draft_revision,
            },
        )
    return verified_case


@router.get("/cases/{case_id}", response_model=CommittedCaseRecord)
def get_committed_case(
    case_id: str,
    actor: AuthenticatedActor = Depends(get_current_actor),
) -> CommittedCaseRecord:
    case = intake_store.get_case(case_id)
    if case is None:
        raise HTTPException(status_code=404, detail="Case not found")
    if actor.role == "candidate" and case.candidate_uid != actor.actor_id:
        raise HTTPException(status_code=403, detail="Unauthorized case access.")
    if actor.role == "officer" and case.institution_id != actor.institution_id:
        raise HTTPException(status_code=403, detail="Cross-institution case access denied.")
    return case


@router.get("/sessions/{session_id}/audit")
def get_session_audit_history(
    session_id: str,
    actor: AuthenticatedActor = Depends(get_current_actor),
) -> dict[str, Any]:
    try:
        session = intake_store.get_session(session_id)
    except SessionNotFoundError as exc:
        raise HTTPException(status_code=404, detail="Session not found") from exc
    if actor.role == "candidate" and session.candidate_uid != actor.actor_id:
        raise HTTPException(status_code=403, detail="Unauthorized audit access.")
    if actor.role == "officer" and session.institution_id != actor.institution_id:
        raise HTTPException(status_code=403, detail="Cross-institution audit access denied.")
    return {
        "session_id": session_id,
        "workflow_state": session.workflow_state,
        "events": intake_store.list_audit_events(session_id),
    }
