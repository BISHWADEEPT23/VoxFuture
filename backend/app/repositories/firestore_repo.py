"""Firestore repository for production VoxFuture deployment (DEV-04).

Never silently falls back to SQLite or in-memory storage. Requires
google-cloud-firestore and valid GCP/emulator configuration.
"""

from __future__ import annotations

import uuid
from datetime import datetime, timezone
from typing import Any, Optional

from app.models.validation import (
    CommittedCaseRecord,
    OfficerDecisionRecord,
    WorkflowState,
)
from app.repositories.base import IntakeRepository, StorageConfigurationError


class FirestoreIntakeRepository(IntakeRepository):
    """Production Cloud Firestore repository with transactional case commitment."""

    def __init__(self, project_id: Optional[str], database: str = "(default)") -> None:
        try:
            from google.cloud import firestore  # type: ignore[import-untyped]
        except Exception as exc:
            raise StorageConfigurationError(
                "STORAGE_MODE=firestore requires google-cloud-firestore to be installed."
            ) from exc

        if not project_id:
            raise StorageConfigurationError(
                "STORAGE_MODE=firestore requires GOOGLE_CLOUD_PROJECT to be set."
            )
        self._firestore = firestore
        self._client = firestore.Client(project=project_id, database=database)

    def save_session(
        self,
        session_id: str,
        workflow_state: WorkflowState,
        candidate_uid: str,
        institution_id: str,
        draft_revision: int,
        payload: dict[str, Any],
    ) -> None:
        self._client.collection("intake_sessions").document(session_id).set(
            {
                "session_id": session_id,
                "workflow_state": workflow_state,
                "candidateUid": candidate_uid,
                "institution_id": institution_id,
                "draft_revision": draft_revision,
                "payload": payload,
                "updatedAt": datetime.now(timezone.utc),
            }
        )

    def load_session(self, session_id: str) -> Optional[dict[str, Any]]:
        doc = self._client.collection("intake_sessions").document(session_id).get()
        if not doc.exists:
            return None
        return doc.to_dict().get("payload")

    def list_sessions_by_state(
        self,
        workflow_state: WorkflowState,
        institution_id: Optional[str] = None,
    ) -> list[dict[str, Any]]:
        query = self._client.collection("intake_sessions").where(
            "workflow_state", "==", workflow_state
        )
        if institution_id:
            query = query.where("institution_id", "==", institution_id)
        return [doc.to_dict().get("payload") for doc in query.stream() if doc.to_dict().get("payload")]

    def save_draft_version(
        self,
        session_id: str,
        revision: int,
        draft_payload: dict[str, Any],
        validation_payload: Optional[dict[str, Any]] = None,
        routing_payload: Optional[dict[str, Any]] = None,
    ) -> None:
        (
            self._client.collection("intake_sessions")
            .document(session_id)
            .collection("draft_versions")
            .document(str(revision))
            .set(
                {
                    "revision": revision,
                    "draft": draft_payload,
                    "validation": validation_payload,
                    "routing": routing_payload,
                    "createdAt": datetime.now(timezone.utc),
                }
            )
        )

    def save_officer_decision(self, decision: OfficerDecisionRecord) -> None:
        (
            self._client.collection("intake_sessions")
            .document(decision.session_id)
            .collection("officer_decisions")
            .document(decision.decision_id)
            .set(decision.model_dump(mode="json"))
        )

    def list_officer_decisions(self, session_id: str) -> list[OfficerDecisionRecord]:
        docs = (
            self._client.collection("intake_sessions")
            .document(session_id)
            .collection("officer_decisions")
            .stream()
        )
        return [OfficerDecisionRecord.model_validate(d.to_dict()) for d in docs]

    def commit_case_atomic(
        self,
        case: CommittedCaseRecord,
        session_payload_after_commit: dict[str, Any],
    ) -> tuple[CommittedCaseRecord, bool]:
        session_ref = self._client.collection("intake_sessions").document(case.session_id)
        case_ref = self._client.collection("cases").document(case.case_id)
        lock_ref = self._client.collection("session_case_locks").document(case.session_id)

        transaction = self._client.transaction()

        @self._firestore.transactional
        def _run(txn):
            lock_snap = lock_ref.get(transaction=txn)
            if lock_snap.exists:
                existing_id = lock_snap.to_dict()["case_id"]
                existing_case = self._client.collection("cases").document(existing_id).get(transaction=txn)
                return CommittedCaseRecord.model_validate(existing_case.to_dict()), True

            verified = case.model_copy(
                update={
                    "status": "CASE_VERIFIED",
                    "verified_at": datetime.now(timezone.utc),
                }
            )
            txn.set(case_ref, verified.model_dump(mode="json"))
            txn.set(lock_ref, {"case_id": verified.case_id, "idempotency_key": verified.idempotency_key})
            updated = dict(session_payload_after_commit)
            updated["workflow_state"] = "CASE_VERIFIED"
            updated["committed_case_id"] = verified.case_id
            txn.update(session_ref, {"workflow_state": "CASE_VERIFIED", "payload": updated})
            return verified, False

        return _run(transaction)

    def get_case(self, case_id: str) -> Optional[CommittedCaseRecord]:
        doc = self._client.collection("cases").document(case_id).get()
        if not doc.exists:
            return None
        return CommittedCaseRecord.model_validate(doc.to_dict())

    def get_case_by_session(self, session_id: str) -> Optional[CommittedCaseRecord]:
        lock_doc = self._client.collection("session_case_locks").document(session_id).get()
        if not lock_doc.exists:
            return None
        return self.get_case(lock_doc.to_dict()["case_id"])

    def append_audit_event(
        self,
        session_id: str,
        event_type: str,
        actor_id: str,
        actor_role: str,
        detail: dict[str, Any],
    ) -> None:
        event_id = f"aud-{uuid.uuid4().hex[:12]}"
        self._client.collection("audit_logs").document(event_id).set(
            {
                "event_id": event_id,
                "session_id": session_id,
                "event_type": event_type,
                "actor_id": actor_id,
                "actor_role": actor_role,
                "detail": detail,
                "timestamp": datetime.now(timezone.utc).isoformat(),
            }
        )

    def list_audit_events(self, session_id: str) -> list[dict[str, Any]]:
        docs = (
            self._client.collection("audit_logs")
            .where("session_id", "==", session_id)
            .stream()
        )
        return [d.to_dict() for d in docs]

    def mark_event_seen(self, session_id: str, event_id: str) -> bool:
        ref = (
            self._client.collection("intake_sessions")
            .document(session_id)
            .collection("processed_events")
            .document(event_id)
        )
        if ref.get().exists:
            return True
        ref.set({"seen": True})
        return False
