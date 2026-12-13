"""DEV-03/DEV-04 deterministic validation, 3-route service routing, and confirmation."""

from __future__ import annotations

from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, status

from app.core.auth import AuthenticatedActor, get_current_actor
from app.models.validation import (
    ConfirmDraftRequest,
    RoutingDecision,
    SessionEvaluationResponse,
    ValidationReport,
)
from app.services.intake_store import SessionNotFoundError, intake_store
from app.services.routing_engine import route_intake_draft
from app.services.validation_engine import validate_intake_draft

router = APIRouter(tags=["validation-routing"])


def _authorize(session, actor: AuthenticatedActor) -> None:
    if actor.role == "admin":
        return
    if actor.role == "candidate" and session.candidate_uid != actor.actor_id:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Candidates can only access their own intake sessions.",
        )
    if actor.role == "officer" and session.institution_id != actor.institution_id:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Officers can only access sessions assigned to their institution.",
        )


@router.get(
    "/sessions/{session_id}/evaluate",
    response_model=SessionEvaluationResponse,
)
def evaluate_session(
    session_id: str,
    actor: AuthenticatedActor = Depends(get_current_actor),
) -> SessionEvaluationResponse:
    try:
        session = intake_store.get_session(session_id)
    except SessionNotFoundError as exc:
        raise HTTPException(status_code=404, detail="Session not found") from exc
    _authorize(session, actor)

    validation = validate_intake_draft(
        session.draft,
        declared_conflicts=session.draft.declared_conflicts,
    )
    routing = route_intake_draft(session.draft, validation)
    return SessionEvaluationResponse(
        session_id=session.session_id,
        workflow_state=session.workflow_state,  # type: ignore[arg-type]
        revision=session.draft.revision,
        draft=session.draft,
        validation=validation,
        routing=routing,
    )


@router.post(
    "/sessions/{session_id}/validate",
    response_model=ValidationReport,
)
def validate_session(
    session_id: str,
    actor: AuthenticatedActor = Depends(get_current_actor),
) -> ValidationReport:
    try:
        session = intake_store.get_session(session_id)
    except SessionNotFoundError as exc:
        raise HTTPException(status_code=404, detail="Session not found") from exc
    _authorize(session, actor)
    return validate_intake_draft(
        session.draft,
        declared_conflicts=session.draft.declared_conflicts,
    )


@router.post(
    "/sessions/{session_id}/route",
    response_model=RoutingDecision,
)
def route_session(
    session_id: str,
    actor: AuthenticatedActor = Depends(get_current_actor),
) -> RoutingDecision:
    try:
        session = intake_store.get_session(session_id)
    except SessionNotFoundError as exc:
        raise HTTPException(status_code=404, detail="Session not found") from exc
    _authorize(session, actor)
    validation = validate_intake_draft(
        session.draft,
        declared_conflicts=session.draft.declared_conflicts,
    )
    return route_intake_draft(session.draft, validation)


@router.post(
    "/sessions/{session_id}/confirm",
    response_model=SessionEvaluationResponse,
)
def confirm_candidate_draft(
    session_id: str,
    payload: ConfirmDraftRequest,
    actor: AuthenticatedActor = Depends(get_current_actor),
) -> SessionEvaluationResponse:
    """Record version-bound candidate confirmation after deterministic validation passes."""
    if actor.role == "ai_agent":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="AI agents cannot confirm intake drafts on behalf of a candidate.",
        )
    try:
        session = intake_store.get_session(session_id)
    except SessionNotFoundError as exc:
        raise HTTPException(status_code=404, detail="Session not found") from exc
    _authorize(session, actor)

    # Stale confirmation protection: expected_revision must match current revision.
    if (
        payload.expected_revision is not None
        and payload.expected_revision != session.draft.revision
    ):
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=(
                f"Stale draft revision: expected {payload.expected_revision}, "
                f"current revision is {session.draft.revision}."
            ),
        )

    validation = validate_intake_draft(
        session.draft,
        declared_conflicts=session.draft.declared_conflicts,
    )
    if payload.confirmed and not validation.ready_for_confirmation:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail={
                "error": "validation_failed",
                "message": "Essential identity fields and consent are required before confirmation.",
                "missing_identity_fields": validation.missing_identity_fields,
                "issues": [issue.model_dump(mode="json") for issue in validation.issues],
            },
        )

    routing = route_intake_draft(session.draft, validation)

    if payload.confirmed:
        now = datetime.now(timezone.utc)
        session.draft.candidate_confirmed = True
        session.draft.confirmed_revision = session.draft.revision
        session.draft.confirmed_at = now
        session.workflow_state = "CANDIDATE_CONFIRMED"
    else:
        session.draft.candidate_confirmed = False
        session.draft.confirmed_revision = None
        session.draft.confirmed_at = None
        session.workflow_state = "INTAKE_IN_PROGRESS"

    saved = intake_store.save_session_state(
        session=session,
        actor_id=actor.actor_id,
        actor_role=actor.role,
        event_type="CANDIDATE_CONFIRMED" if payload.confirmed else "CANDIDATE_UNCONFIRMED",
        detail={
            "revision": session.draft.revision,
            "service_route": routing.service_route,
            "workflow_state": session.workflow_state,
            "note": payload.note,
        },
    )
    intake_store.repo.save_draft_version(
        session_id=session.session_id,
        revision=saved.draft.revision,
        draft_payload=saved.draft.model_dump(mode="json"),
        validation_payload=validation.model_dump(mode="json"),
        routing_payload=routing.model_dump(mode="json"),
    )

    return SessionEvaluationResponse(
        session_id=saved.session_id,
        workflow_state=saved.workflow_state,  # type: ignore[arg-type]
        revision=saved.draft.revision,
        draft=saved.draft,
        validation=validation,
        routing=routing,
    )
