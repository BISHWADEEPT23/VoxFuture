"""Persistent session store backed by IntakeRepository (SQLite or Firestore).

Enforces:
- Explicit candidate consent before starting voice intake.
- Draft version tracking and invalidation of prior confirmation/approval on edit.
- Server-enforced workflow state transitions.
- Append-only audit events and idempotency keys.
"""

from __future__ import annotations

import threading
import uuid
from typing import Any, Optional

from app.core.config import get_settings
from app.models.intake import (
    AuditEntry,
    CandidateIntakeDraft,
    ConsentStatus,
    CreateSessionRequest,
    FieldSource,
    IntakeDraftPatch,
    IntakeSession,
    SupportedLanguage,
    TranscriptEntry,
    TransportMode,
    utc_now,
)
from app.models.validation import (
    CommittedCaseRecord,
    OfficerDecisionRecord,
    WorkflowState,
)
from app.repositories.base import IntakeRepository
from app.repositories.factory import create_repository
from app.services.workflow_state import ensure_transition


class ConsentRequiredError(PermissionError):
    """Raised when an operation attempts to start voice intake without consent."""


class SessionNotFoundError(KeyError):
    """Raised when a session ID does not exist."""


class IntakeSessionStore:
    def __init__(self, repository: Optional[IntakeRepository] = None) -> None:
        self._lock = threading.RLock()
        self._repo: Optional[IntakeRepository] = repository

    @property
    def repo(self) -> IntakeRepository:
        with self._lock:
            if self._repo is None:
                self._repo = create_repository(get_settings())
            return self._repo

    def set_repository(self, repository: IntakeRepository) -> None:
        with self._lock:
            self._repo = repository

    def _persist(self, session: IntakeSession) -> None:
        self.repo.save_session(
            session_id=session.session_id,
            workflow_state=session.workflow_state,  # type: ignore[arg-type]
            candidate_uid=session.candidate_uid,
            institution_id=session.institution_id,
            draft_revision=session.draft.revision,
            payload=session.model_dump(mode="json"),
        )

    def create_session(
        self,
        request: CreateSessionRequest,
        transport_mode: TransportMode,
        model_id: str,
        candidate_uid: str = "demo-candidate",
        institution_id: str = "ITI-DEMO-01",
    ) -> IntakeSession:
        session_id = f"vf-{uuid.uuid4().hex[:12]}"
        now = utc_now()
        consent = ConsentStatus(
            granted=request.consent_granted,
            timestamp=now if request.consent_granted else None,
            language=request.preferred_language,
            privacy_notice_version=request.privacy_notice_version,
            microphone_permission_granted=request.microphone_permission_granted,
        )
        draft = CandidateIntakeDraft(
            preferred_language=request.preferred_language,
            consent_status=consent,
            field_sources={"preferred_language": "system", "consent_status": "system"},
            updated_at=now,
        )
        workflow_state: WorkflowState = (
            "INTAKE_IN_PROGRESS" if request.consent_granted else "CONSENT_REQUIRED"
        )
        session = IntakeSession(
            session_id=session_id,
            status="active" if request.consent_granted else "pending_consent",
            workflow_state=workflow_state,
            candidate_uid=candidate_uid,
            institution_id=request.institution_id or institution_id,
            transport_mode=transport_mode,
            model_id=model_id,
            draft=draft,
            audit_log=[
                AuditEntry(
                    timestamp=now,
                    source="system",
                    fields_changed=["consent_status", "preferred_language"],
                    note=(
                        "Explicit candidate consent granted"
                        if request.consent_granted
                        else "Session created pending consent"
                    ),
                )
            ],
            created_at=now,
        )
        with self._lock:
            self._persist(session)
            self.repo.save_draft_version(
                session_id=session_id,
                revision=draft.revision,
                draft_payload=draft.model_dump(mode="json"),
            )
            self.repo.append_audit_event(
                session_id=session_id,
                event_type="SESSION_CREATED",
                actor_id=candidate_uid,
                actor_role="candidate",
                detail={
                    "consent_granted": request.consent_granted,
                    "workflow_state": workflow_state,
                    "institution_id": session.institution_id,
                },
            )
        return session.model_copy(deep=True)

    def get_session(self, session_id: str) -> IntakeSession:
        with self._lock:
            raw = self.repo.load_session(session_id)
            if raw is None:
                raise SessionNotFoundError(session_id)
            return IntakeSession.model_validate(raw)

    def save_session_state(
        self,
        session: IntakeSession,
        actor_id: str,
        actor_role: str,
        event_type: str,
        detail: dict[str, Any],
    ) -> IntakeSession:
        with self._lock:
            self._persist(session)
            self.repo.append_audit_event(
                session_id=session.session_id,
                event_type=event_type,
                actor_id=actor_id,
                actor_role=actor_role,
                detail=detail,
            )
        return session.model_copy(deep=True)

    def require_consented_session(self, session_id: str) -> IntakeSession:
        session = self.get_session(session_id)
        if not session.draft.consent_status.granted:
            raise ConsentRequiredError(
                "Candidate consent must be explicitly granted before starting voice intake."
            )
        if session.status == "ended" or session.workflow_state == "CANCELLED":
            raise ConsentRequiredError("This session has already ended.")
        return session

    def apply_patch(
        self,
        session_id: str,
        patch: IntakeDraftPatch,
        source: FieldSource,
        actor_id: str = "system",
        actor_role: str = "system",
    ) -> tuple[IntakeSession, list[str], bool]:
        """Apply a partial draft update with idempotency, invalidation, and persistence."""
        with self._lock:
            session = self.get_session(session_id)

            if session.workflow_state in {"CASE_COMMITTED", "CASE_VERIFIED"}:
                return session.model_copy(deep=True), [], False

            if patch.client_event_id and self.repo.mark_event_seen(session_id, patch.client_event_id):
                return session.model_copy(deep=True), [], True

            update_data = patch.model_dump(
                exclude_unset=True,
                exclude_none=True,
                exclude={"correction_note", "client_event_id"},
            )
            changed_fields: list[str] = []
            for key, new_val in update_data.items():
                current_val = getattr(session.draft, key)
                if current_val != new_val:
                    setattr(session.draft, key, new_val)
                    session.draft.field_sources[key] = source
                    changed_fields.append(key)

            # ANY candidate data edit before commitment invalidates prior confirmation & approval!
            non_confirm_changes = [f for f in changed_fields if f != "candidate_confirmed"]
            if non_confirm_changes:
                if session.draft.candidate_confirmed and "candidate_confirmed" not in update_data:
                    session.draft.candidate_confirmed = False
                    session.draft.confirmed_revision = None
                    session.draft.confirmed_at = None
                    changed_fields.append("candidate_confirmed")
                if session.approved_decision_id is not None:
                    session.approved_revision = None
                    session.approved_decision_id = None
                    session.approved_policy_version = None
                    session.approved_officer_id = None
                if session.workflow_state in {
                    "VALIDATED",
                    "SERVICE_ROUTED",
                    "CANDIDATE_CONFIRMED",
                    "PENDING_OFFICER_APPROVAL",
                    "OFFICER_APPROVED",
                    "CORRECTION_REQUIRED",
                }:
                    ensure_transition(session.workflow_state, "INTAKE_IN_PROGRESS")  # type: ignore[arg-type]
                    session.workflow_state = "INTAKE_IN_PROGRESS"

            if changed_fields:
                session.draft.revision += 1
                session.draft.updated_at = utc_now()
                session.audit_log.append(
                    AuditEntry(
                        source=source,
                        fields_changed=changed_fields,
                        note=patch.correction_note,
                    )
                )
                self._persist(session)
                self.repo.save_draft_version(
                    session_id=session_id,
                    revision=session.draft.revision,
                    draft_payload=session.draft.model_dump(mode="json"),
                )
                self.repo.append_audit_event(
                    session_id=session_id,
                    event_type="DRAFT_UPDATED",
                    actor_id=actor_id,
                    actor_role=actor_role,
                    detail={
                        "revision": session.draft.revision,
                        "changed_fields": changed_fields,
                        "workflow_state": session.workflow_state,
                        "note": patch.correction_note,
                    },
                )

            return session.model_copy(deep=True), changed_fields, False

    def append_transcript(
        self,
        session_id: str,
        speaker: str,
        text: str,
        language: SupportedLanguage,
        is_partial: bool = False,
    ) -> TranscriptEntry:
        entry = TranscriptEntry(
            id=f"tr-{uuid.uuid4().hex[:8]}",
            speaker=speaker,  # type: ignore[arg-type]
            text=text,
            language=language,
            is_partial=is_partial,
        )
        with self._lock:
            session = self.get_session(session_id)
            if not is_partial:
                session.transcript.append(entry)
                self._persist(session)
        return entry

    def mark_event_seen(self, session_id: str, event_id: Optional[str]) -> bool:
        if not event_id:
            return False
        with self._lock:
            return self.repo.mark_event_seen(session_id, event_id)

    def list_pending_reviews(self, institution_id: Optional[str] = None) -> list[IntakeSession]:
        rows = self.repo.list_sessions_by_state("PENDING_OFFICER_APPROVAL", institution_id)
        approved_rows = self.repo.list_sessions_by_state("OFFICER_APPROVED", institution_id)
        return [IntakeSession.model_validate(r) for r in rows + approved_rows]

    def save_officer_decision(self, decision: OfficerDecisionRecord) -> None:
        self.repo.save_officer_decision(decision)

    def list_officer_decisions(self, session_id: str) -> list[OfficerDecisionRecord]:
        return self.repo.list_officer_decisions(session_id)

    def commit_case_atomic(
        self,
        case: CommittedCaseRecord,
        session: IntakeSession,
    ) -> tuple[CommittedCaseRecord, bool]:
        return self.repo.commit_case_atomic(case, session.model_dump(mode="json"))

    def get_case(self, case_id: str) -> Optional[CommittedCaseRecord]:
        return self.repo.get_case(case_id)

    def get_case_by_session(self, session_id: str) -> Optional[CommittedCaseRecord]:
        return self.repo.get_case_by_session(session_id)

    def list_audit_events(self, session_id: str) -> list[dict[str, Any]]:
        return self.repo.list_audit_events(session_id)

    def end_session(self, session_id: str) -> IntakeSession:
        with self._lock:
            session = self.get_session(session_id)
            if session.status != "ended":
                session.status = "completed" if session.draft.candidate_confirmed else "ended"
                session.ended_at = utc_now()
                if session.workflow_state not in {"CASE_COMMITTED", "CASE_VERIFIED", "OFFICER_REJECTED"}:
                    session.workflow_state = "CANCELLED"
                session.audit_log.append(
                    AuditEntry(
                        source="system",
                        fields_changed=["status"],
                        note=f"Session terminated with status={session.status}",
                    )
                )
                self._persist(session)
                self.repo.append_audit_event(
                    session_id=session_id,
                    event_type="SESSION_ENDED",
                    actor_id="system",
                    actor_role="system",
                    detail={"status": session.status, "workflow_state": session.workflow_state},
                )
            return session.model_copy(deep=True)


# Singleton store (reads STORAGE_MODE dynamically via create_repository).
intake_store = IntakeSessionStore()
