"""Abstract repository interface for VoxFuture persistent storage (DEV-04)."""

from __future__ import annotations

from abc import ABC, abstractmethod
from typing import Any, Optional

from app.models.validation import (
    CommittedCaseRecord,
    OfficerDecisionRecord,
    WorkflowState,
)


class RepositoryError(RuntimeError):
    """Base error for repository operations."""


class StorageConfigurationError(RepositoryError):
    """Raised when storage configuration is invalid or disallowed in production."""


class DuplicateCaseConflictError(RepositoryError):
    """Raised when a race condition attempts to create a duplicate case."""


class IntakeRepository(ABC):
    @abstractmethod
    def save_session(
        self,
        session_id: str,
        workflow_state: WorkflowState,
        candidate_uid: str,
        institution_id: str,
        draft_revision: int,
        payload: dict[str, Any],
    ) -> None: ...

    @abstractmethod
    def load_session(self, session_id: str) -> Optional[dict[str, Any]]: ...

    @abstractmethod
    def list_sessions_by_state(
        self,
        workflow_state: WorkflowState,
        institution_id: Optional[str] = None,
    ) -> list[dict[str, Any]]: ...

    @abstractmethod
    def save_draft_version(
        self,
        session_id: str,
        revision: int,
        draft_payload: dict[str, Any],
        validation_payload: Optional[dict[str, Any]] = None,
        routing_payload: Optional[dict[str, Any]] = None,
    ) -> None: ...

    @abstractmethod
    def save_officer_decision(self, decision: OfficerDecisionRecord) -> None: ...

    @abstractmethod
    def list_officer_decisions(self, session_id: str) -> list[OfficerDecisionRecord]: ...

    @abstractmethod
    def commit_case_atomic(
        self,
        case: CommittedCaseRecord,
        session_payload_after_commit: dict[str, Any],
    ) -> tuple[CommittedCaseRecord, bool]:
        """Atomically commit a case and update session state.

        Returns (case_record_read_back_from_storage, was_existing_duplicate).
        """

    @abstractmethod
    def get_case(self, case_id: str) -> Optional[CommittedCaseRecord]: ...

    @abstractmethod
    def get_case_by_session(self, session_id: str) -> Optional[CommittedCaseRecord]: ...

    @abstractmethod
    def append_audit_event(
        self,
        session_id: str,
        event_type: str,
        actor_id: str,
        actor_role: str,
        detail: dict[str, Any],
    ) -> None: ...

    @abstractmethod
    def list_audit_events(self, session_id: str) -> list[dict[str, Any]]: ...

    @abstractmethod
    def mark_event_seen(self, session_id: str, event_id: str) -> bool:
        """Persist idempotency key; return True if already seen."""
