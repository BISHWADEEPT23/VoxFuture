"""Comprehensive DEV-04 workflow, RBAC, persistence, concurrency, and security tests."""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.core.config import Settings
from app.main import app
from app.models.validation import POLICY_VERSION
from app.repositories.base import StorageConfigurationError
from app.repositories.factory import create_repository
from app.repositories.sqlite_repo import SQLiteIntakeRepository
from app.services.intake_store import IntakeSessionStore, intake_store

client = TestClient(app)


@pytest.fixture()
def isolated_repo(tmp_path: Path):
    db_file = tmp_path / "test_voxfuture.db"
    repo = SQLiteIntakeRepository(str(db_file))
    previous = intake_store._repo
    intake_store.set_repository(repo)
    try:
        yield db_file, repo
    finally:
        intake_store.set_repository(previous)  # type: ignore[arg-type]


def _create_ready_session(
    candidate_token: str = "dev-candidate-alice",
    institution_id: str = "ITI-DEMO-01",
    certificate_availability: str = "yes",
    completion_year: int | None = 2024,
    declared_conflicts: list[dict] | None = None,
) -> tuple[str, int]:
    created = client.post(
        "/api/v1/sessions",
        headers={"X-Dev-Token": candidate_token},
        json={
            "consent_granted": True,
            "preferred_language": "en",
            "institution_id": institution_id,
        },
    )
    assert created.status_code == 201
    session_id = created.json()["session_id"]

    patch_body: dict = {
        "candidate_name": "Priya Sharma",
        "qualification": "ITI",
        "trade_or_specialization": "Electrician",
        "certificate_availability": certificate_availability,
    }
    if completion_year is not None:
        patch_body["completion_year"] = completion_year
    if declared_conflicts:
        patch_body["declared_conflicts"] = declared_conflicts

    patched = client.patch(
        f"/api/v1/sessions/{session_id}/draft",
        headers={"X-Dev-Token": candidate_token},
        json=patch_body,
    )
    assert patched.status_code == 200
    rev = patched.json()["draft"]["revision"]

    confirmed = client.post(
        f"/api/v1/sessions/{session_id}/confirm",
        headers={"X-Dev-Token": candidate_token},
        json={"confirmed": True, "expected_revision": rev},
    )
    assert confirmed.status_code == 200

    req = client.post(
        f"/api/v1/sessions/{session_id}/request-review",
        headers={"X-Dev-Token": candidate_token},
    )
    assert req.status_code == 200
    return session_id, rev


def test_complete_workflow_idempotency_concurrency_and_restart_persistence(isolated_repo) -> None:
    db_file, _ = isolated_repo
    cand = "dev-candidate-alice"
    officer = "dev-officer-off1:ITI-DEMO-01"

    session_id, rev = _create_ready_session(candidate_token=cand)

    # Officer cannot commit before approval.
    premature = client.post(
        f"/api/v1/officer/reviews/{session_id}/commit",
        headers={"X-Dev-Token": officer},
    )
    assert premature.status_code == 409

    # Officer approves exact revision.
    dec = client.post(
        f"/api/v1/officer/reviews/{session_id}/decision",
        headers={"X-Dev-Token": officer},
        json={
            "decision": "approve",
            "expected_revision": rev,
            "policy_version": POLICY_VERSION,
        },
    )
    assert dec.status_code == 200

    # Concurrent & duplicate commitment requests must yield ONE identical case ID.
    def _do_commit(_: int):
        return client.post(
            f"/api/v1/officer/reviews/{session_id}/commit",
            headers={"X-Dev-Token": officer},
        )

    with ThreadPoolExecutor(max_workers=4) as pool:
        responses = list(pool.map(_do_commit, range(4)))
    assert all(r.status_code == 200 for r in responses)
    case_ids = {r.json()["case_id"] for r in responses}
    assert len(case_ids) == 1
    case_id = next(iter(case_ids))
    assert case_id.startswith("VFX-")
    assert responses[0].json()["status"] == "CASE_VERIFIED"

    # Restart persistence: open a brand-new repository & store pointing to same SQLite file.
    restarted_repo = SQLiteIntakeRepository(str(db_file))
    restarted_store = IntakeSessionStore(repository=restarted_repo)
    persisted_case = restarted_store.get_case(case_id)
    assert persisted_case is not None
    assert persisted_case.case_id == case_id
    assert persisted_case.service_route == "PLACEMENT_READINESS_ASSESSMENT"
    audit = restarted_store.list_audit_events(session_id)
    event_types = [e["event_type"] for e in audit]
    assert "SESSION_CREATED" in event_types
    assert "CANDIDATE_CONFIRMED" in event_types
    assert "OFFICER_APPROVE" in event_types
    assert "CASE_COMMITTED_AND_VERIFIED" in event_types


def test_document_assistance_and_credential_review_routes(isolated_repo) -> None:
    doc_session, _ = _create_ready_session(
        candidate_token="dev-candidate-bob",
        certificate_availability="no",
        completion_year=None,
    )
    ev_doc = client.get(
        f"/api/v1/sessions/{doc_session}/evaluate",
        headers={"X-Dev-Token": "dev-candidate-bob"},
    )
    assert ev_doc.json()["routing"]["service_route"] == "DOCUMENT_ASSISTANCE"

    conflict_session, _ = _create_ready_session(
        candidate_token="dev-candidate-carol",
        certificate_availability="yes",
        completion_year=2028,
        declared_conflicts=[
            {
                "field": "trade_or_specialization",
                "code": "DOC_MISMATCH",
                "description": "Conflicting trade evidence.",
                "sources": ["voice_agent", "document"],
            }
        ],
    )
    ev_conf = client.get(
        f"/api/v1/sessions/{conflict_session}/evaluate",
        headers={"X-Dev-Token": "dev-candidate-carol"},
    )
    assert ev_conf.json()["routing"]["service_route"] == "CREDENTIAL_REVIEW"


def test_rbac_unauthorized_access_and_ai_approval_blocked(isolated_repo) -> None:
    session_id, rev = _create_ready_session(
        candidate_token="dev-candidate-alice",
        institution_id="ITI-DEMO-01",
    )

    # Another candidate cannot read Alice's session.
    other_cand = client.get(
        f"/api/v1/sessions/{session_id}",
        headers={"X-Dev-Token": "dev-candidate-mallory"},
    )
    assert other_cand.status_code == 403

    # Officer from a different institution cannot access or decide.
    other_inst = client.get(
        f"/api/v1/officer/reviews/{session_id}",
        headers={"X-Dev-Token": "dev-officer-off2:ITI-OTHER-99"},
    )
    assert other_inst.status_code == 403

    # AI agent cannot approve or commit cases.
    ai_approve = client.post(
        f"/api/v1/officer/reviews/{session_id}/decision",
        headers={"X-Dev-Token": "dev-ai-agent"},
        json={
            "decision": "approve",
            "expected_revision": rev,
            "policy_version": POLICY_VERSION,
        },
    )
    assert ai_approve.status_code == 403

    ai_commit = client.post(
        f"/api/v1/officer/reviews/{session_id}/commit",
        headers={"X-Dev-Token": "dev-ai-agent"},
    )
    assert ai_commit.status_code == 403


def test_reject_return_for_correction_and_stale_approval(isolated_repo) -> None:
    officer = "dev-officer-off1:ITI-DEMO-01"
    s1, rev1 = _create_ready_session(candidate_token="dev-candidate-r1")

    # Reject without reason must fail validation (422).
    no_reason = client.post(
        f"/api/v1/officer/reviews/{s1}/decision",
        headers={"X-Dev-Token": officer},
        json={"decision": "reject", "expected_revision": rev1, "policy_version": POLICY_VERSION},
    )
    assert no_reason.status_code == 422

    # Reject with reason succeeds.
    rejected = client.post(
        f"/api/v1/officer/reviews/{s1}/decision",
        headers={"X-Dev-Token": officer},
        json={
            "decision": "reject",
            "expected_revision": rev1,
            "policy_version": POLICY_VERSION,
            "reason": "Synthetic demo rejection test",
        },
    )
    assert rejected.status_code == 200
    detail = client.get(
        f"/api/v1/officer/reviews/{s1}", headers={"X-Dev-Token": officer}
    ).json()
    assert detail["session"]["workflow_state"] == "OFFICER_REJECTED"

    # Return for correction resets confirmation and invalidates stale approval.
    s2, rev2 = _create_ready_session(candidate_token="dev-candidate-r2")
    stale_dec = client.post(
        f"/api/v1/officer/reviews/{s2}/decision",
        headers={"X-Dev-Token": officer},
        json={
            "decision": "approve",
            "expected_revision": rev2 - 1,
            "policy_version": POLICY_VERSION,
        },
    )
    assert stale_dec.status_code == 409

    returned = client.post(
        f"/api/v1/officer/reviews/{s2}/decision",
        headers={"X-Dev-Token": officer},
        json={
            "decision": "return_for_correction",
            "expected_revision": rev2,
            "policy_version": POLICY_VERSION,
            "reason": "Please verify completion year",
        },
    )
    assert returned.status_code == 200
    s2_detail = client.get(
        f"/api/v1/officer/reviews/{s2}", headers={"X-Dev-Token": officer}
    ).json()
    assert s2_detail["session"]["workflow_state"] == "CORRECTION_REQUIRED"
    assert s2_detail["session"]["draft"]["candidate_confirmed"] is False


def test_production_rejects_sqlite_storage_and_dev_auth() -> None:
    prod_settings = Settings(
        app_env="production",
        storage_mode="sqlite",
        allow_test_auth=False,
        allow_mock_transport=False,
    )
    with pytest.raises(StorageConfigurationError):
        create_repository(prod_settings)

    # Override settings to simulate production auth check on FastAPI endpoint.
    from app.core import auth as auth_mod

    app.dependency_overrides[auth_mod.get_settings] = lambda: prod_settings
    try:
        res = client.get(
            "/api/v1/officer/reviews/pending",
            headers={"X-Dev-Token": "dev-officer-off1:ITI-DEMO-01"},
        )
        assert res.status_code == 401
    finally:
        app.dependency_overrides.pop(auth_mod.get_settings, None)
