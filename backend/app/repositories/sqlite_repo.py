"""SQLite persistent repository for VoxFuture DEV-04 local dev and testing.

Uses Python stdlib sqlite3 with WAL mode and BEGIN IMMEDIATE atomic transactions.
Persists all intake sessions, draft versions, officer decisions, committed cases,
idempotency keys, and append-only audit events across application restarts.
"""

from __future__ import annotations

import json
import sqlite3
import threading
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Optional

from app.models.validation import (
    CommittedCaseRecord,
    OfficerDecisionRecord,
    WorkflowState,
)
from app.repositories.base import IntakeRepository


def _utc_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


class SQLiteIntakeRepository(IntakeRepository):
    def __init__(self, db_path: str) -> None:
        self._db_path = db_path
        if db_path != ":memory:":
            Path(db_path).parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.RLock()
        self._init_schema()

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self._db_path, timeout=15.0, isolation_level=None)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA journal_mode=WAL;")
        conn.execute("PRAGMA foreign_keys=ON;")
        return conn

    def _init_schema(self) -> None:
        with self._lock:
            conn = self._connect()
            try:
                conn.executescript(
                    """
                    CREATE TABLE IF NOT EXISTS sessions (
                        session_id TEXT PRIMARY KEY,
                        workflow_state TEXT NOT NULL,
                        candidate_uid TEXT NOT NULL,
                        institution_id TEXT NOT NULL,
                        draft_revision INTEGER NOT NULL,
                        payload_json TEXT NOT NULL,
                        updated_at TEXT NOT NULL
                    );

                    CREATE TABLE IF NOT EXISTS draft_versions (
                        id INTEGER PRIMARY KEY AUTOINCREMENT,
                        session_id TEXT NOT NULL,
                        revision INTEGER NOT NULL,
                        draft_json TEXT NOT NULL,
                        validation_json TEXT,
                        routing_json TEXT,
                        created_at TEXT NOT NULL,
                        UNIQUE(session_id, revision)
                    );

                    CREATE TABLE IF NOT EXISTS officer_decisions (
                        decision_id TEXT PRIMARY KEY,
                        session_id TEXT NOT NULL,
                        officer_id TEXT NOT NULL,
                        institution_id TEXT NOT NULL,
                        decision TEXT NOT NULL,
                        draft_revision INTEGER NOT NULL,
                        policy_version TEXT NOT NULL,
                        reason TEXT,
                        decided_at TEXT NOT NULL
                    );

                    CREATE TABLE IF NOT EXISTS committed_cases (
                        case_id TEXT PRIMARY KEY,
                        session_id TEXT NOT NULL UNIQUE,
                        idempotency_key TEXT NOT NULL UNIQUE,
                        payload_json TEXT NOT NULL,
                        committed_at TEXT NOT NULL
                    );

                    CREATE TABLE IF NOT EXISTS audit_events (
                        event_id TEXT PRIMARY KEY,
                        session_id TEXT NOT NULL,
                        event_type TEXT NOT NULL,
                        actor_id TEXT NOT NULL,
                        actor_role TEXT NOT NULL,
                        detail_json TEXT NOT NULL,
                        timestamp TEXT NOT NULL
                    );

                    CREATE TABLE IF NOT EXISTS processed_events (
                        session_id TEXT NOT NULL,
                        event_id TEXT NOT NULL,
                        PRIMARY KEY(session_id, event_id)
                    );
                    """
                )
            finally:
                conn.close()

    def save_session(
        self,
        session_id: str,
        workflow_state: WorkflowState,
        candidate_uid: str,
        institution_id: str,
        draft_revision: int,
        payload: dict[str, Any],
    ) -> None:
        now = _utc_iso()
        with self._lock:
            conn = self._connect()
            try:
                conn.execute(
                    """
                    INSERT INTO sessions (
                        session_id, workflow_state, candidate_uid,
                        institution_id, draft_revision, payload_json, updated_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?)
                    ON CONFLICT(session_id) DO UPDATE SET
                        workflow_state=excluded.workflow_state,
                        candidate_uid=excluded.candidate_uid,
                        institution_id=excluded.institution_id,
                        draft_revision=excluded.draft_revision,
                        payload_json=excluded.payload_json,
                        updated_at=excluded.updated_at
                    """,
                    (
                        session_id,
                        workflow_state,
                        candidate_uid,
                        institution_id,
                        draft_revision,
                        json.dumps(payload),
                        now,
                    ),
                )
            finally:
                conn.close()

    def load_session(self, session_id: str) -> Optional[dict[str, Any]]:
        with self._lock:
            conn = self._connect()
            try:
                row = conn.execute(
                    "SELECT payload_json FROM sessions WHERE session_id = ?",
                    (session_id,),
                ).fetchone()
                if row is None:
                    return None
                return json.loads(row["payload_json"])
            finally:
                conn.close()

    def list_sessions_by_state(
        self,
        workflow_state: WorkflowState,
        institution_id: Optional[str] = None,
    ) -> list[dict[str, Any]]:
        with self._lock:
            conn = self._connect()
            try:
                if institution_id:
                    rows = conn.execute(
                        """
                        SELECT payload_json FROM sessions
                        WHERE workflow_state = ? AND institution_id = ?
                        ORDER BY updated_at DESC
                        """,
                        (workflow_state, institution_id),
                    ).fetchall()
                else:
                    rows = conn.execute(
                        """
                        SELECT payload_json FROM sessions
                        WHERE workflow_state = ?
                        ORDER BY updated_at DESC
                        """,
                        (workflow_state,),
                    ).fetchall()
                return [json.loads(r["payload_json"]) for r in rows]
            finally:
                conn.close()

    def save_draft_version(
        self,
        session_id: str,
        revision: int,
        draft_payload: dict[str, Any],
        validation_payload: Optional[dict[str, Any]] = None,
        routing_payload: Optional[dict[str, Any]] = None,
    ) -> None:
        now = _utc_iso()
        with self._lock:
            conn = self._connect()
            try:
                conn.execute(
                    """
                    INSERT INTO draft_versions (
                        session_id, revision, draft_json, validation_json, routing_json, created_at
                    ) VALUES (?, ?, ?, ?, ?, ?)
                    ON CONFLICT(session_id, revision) DO UPDATE SET
                        draft_json=excluded.draft_json,
                        validation_json=COALESCE(excluded.validation_json, draft_versions.validation_json),
                        routing_json=COALESCE(excluded.routing_json, draft_versions.routing_json)
                    """,
                    (
                        session_id,
                        revision,
                        json.dumps(draft_payload),
                        json.dumps(validation_payload) if validation_payload else None,
                        json.dumps(routing_payload) if routing_payload else None,
                        now,
                    ),
                )
            finally:
                conn.close()

    def save_officer_decision(self, decision: OfficerDecisionRecord) -> None:
        with self._lock:
            conn = self._connect()
            try:
                conn.execute(
                    """
                    INSERT INTO officer_decisions (
                        decision_id, session_id, officer_id, institution_id,
                        decision, draft_revision, policy_version, reason, decided_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        decision.decision_id,
                        decision.session_id,
                        decision.officer_id,
                        decision.institution_id,
                        decision.decision,
                        decision.draft_revision,
                        decision.policy_version,
                        decision.reason,
                        decision.decided_at.isoformat(),
                    ),
                )
            finally:
                conn.close()

    def list_officer_decisions(self, session_id: str) -> list[OfficerDecisionRecord]:
        with self._lock:
            conn = self._connect()
            try:
                rows = conn.execute(
                    """
                    SELECT * FROM officer_decisions
                    WHERE session_id = ?
                    ORDER BY decided_at DESC
                    """,
                    (session_id,),
                ).fetchall()
                return [
                    OfficerDecisionRecord(
                        decision_id=r["decision_id"],
                        session_id=r["session_id"],
                        officer_id=r["officer_id"],
                        institution_id=r["institution_id"],
                        decision=r["decision"],
                        draft_revision=r["draft_revision"],
                        policy_version=r["policy_version"],
                        reason=r["reason"],
                        decided_at=datetime.fromisoformat(r["decided_at"]),
                    )
                    for r in rows
                ]
            finally:
                conn.close()

    def commit_case_atomic(
        self,
        case: CommittedCaseRecord,
        session_payload_after_commit: dict[str, Any],
    ) -> tuple[CommittedCaseRecord, bool]:
        """Atomically insert committed case and transition session to CASE_VERIFIED.

        Uses BEGIN IMMEDIATE + UNIQUE(session_id) so duplicate or concurrent requests
        safely return the exact same existing case read back from SQLite.
        """
        with self._lock:
            conn = self._connect()
            try:
                conn.execute("BEGIN IMMEDIATE;")
                existing = conn.execute(
                    "SELECT payload_json FROM committed_cases WHERE session_id = ? OR idempotency_key = ?",
                    (case.session_id, case.idempotency_key),
                ).fetchone()
                if existing is not None:
                    conn.execute("ROLLBACK;")
                    return CommittedCaseRecord.model_validate_json(existing["payload_json"]), True

                verified_case = case.model_copy(
                    update={
                        "status": "CASE_VERIFIED",
                        "verified_at": datetime.now(timezone.utc),
                    }
                )
                now = _utc_iso()
                conn.execute(
                    """
                    INSERT INTO committed_cases (
                        case_id, session_id, idempotency_key, payload_json, committed_at
                    ) VALUES (?, ?, ?, ?, ?)
                    """,
                    (
                        verified_case.case_id,
                        verified_case.session_id,
                        verified_case.idempotency_key,
                        verified_case.model_dump_json(),
                        now,
                    ),
                )

                updated_session = dict(session_payload_after_commit)
                updated_session["workflow_state"] = "CASE_VERIFIED"
                updated_session["committed_case_id"] = verified_case.case_id
                conn.execute(
                    """
                    UPDATE sessions
                    SET workflow_state = ?, payload_json = ?, updated_at = ?
                    WHERE session_id = ?
                    """,
                    ("CASE_VERIFIED", json.dumps(updated_session), now, case.session_id),
                )
                conn.execute("COMMIT;")

                # Read back from storage before reporting success!
                readback = conn.execute(
                    "SELECT payload_json FROM committed_cases WHERE case_id = ?",
                    (verified_case.case_id,),
                ).fetchone()
                if readback is None:
                    raise RuntimeError("Committed case failed read-back verification.")
                return CommittedCaseRecord.model_validate_json(readback["payload_json"]), False
            except Exception:
                try:
                    conn.execute("ROLLBACK;")
                except Exception:
                    pass
                raise
            finally:
                conn.close()

    def get_case(self, case_id: str) -> Optional[CommittedCaseRecord]:
        with self._lock:
            conn = self._connect()
            try:
                row = conn.execute(
                    "SELECT payload_json FROM committed_cases WHERE case_id = ?",
                    (case_id,),
                ).fetchone()
                if row is None:
                    return None
                return CommittedCaseRecord.model_validate_json(row["payload_json"])
            finally:
                conn.close()

    def get_case_by_session(self, session_id: str) -> Optional[CommittedCaseRecord]:
        with self._lock:
            conn = self._connect()
            try:
                row = conn.execute(
                    "SELECT payload_json FROM committed_cases WHERE session_id = ?",
                    (session_id,),
                ).fetchone()
                if row is None:
                    return None
                return CommittedCaseRecord.model_validate_json(row["payload_json"])
            finally:
                conn.close()

    def append_audit_event(
        self,
        session_id: str,
        event_type: str,
        actor_id: str,
        actor_role: str,
        detail: dict[str, Any],
    ) -> None:
        with self._lock:
            conn = self._connect()
            try:
                conn.execute(
                    """
                    INSERT INTO audit_events (
                        event_id, session_id, event_type, actor_id, actor_role, detail_json, timestamp
                    ) VALUES (?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        f"aud-{uuid.uuid4().hex[:12]}",
                        session_id,
                        event_type,
                        actor_id,
                        actor_role,
                        json.dumps(detail),
                        _utc_iso(),
                    ),
                )
            finally:
                conn.close()

    def list_audit_events(self, session_id: str) -> list[dict[str, Any]]:
        with self._lock:
            conn = self._connect()
            try:
                rows = conn.execute(
                    """
                    SELECT event_id, session_id, event_type, actor_id, actor_role, detail_json, timestamp
                    FROM audit_events
                    WHERE session_id = ?
                    ORDER BY timestamp ASC
                    """,
                    (session_id,),
                ).fetchall()
                return [
                    {
                        "event_id": r["event_id"],
                        "session_id": r["session_id"],
                        "event_type": r["event_type"],
                        "actor_id": r["actor_id"],
                        "actor_role": r["actor_role"],
                        "detail": json.loads(r["detail_json"]),
                        "timestamp": r["timestamp"],
                    }
                    for r in rows
                ]
            finally:
                conn.close()

    def mark_event_seen(self, session_id: str, event_id: str) -> bool:
        with self._lock:
            conn = self._connect()
            try:
                cur = conn.execute(
                    """
                    INSERT OR IGNORE INTO processed_events (session_id, event_id)
                    VALUES (?, ?)
                    """,
                    (session_id, event_id),
                )
                return cur.rowcount == 0
            finally:
                conn.close()
