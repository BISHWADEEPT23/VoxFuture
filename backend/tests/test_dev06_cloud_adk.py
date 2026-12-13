"""DEV-06 tests: local ADK read-only agent, authorization, and Cloud Run readiness."""

from __future__ import annotations

from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.core.auth import AuthenticatedActor
from app.main import app
from app.repositories.sqlite_repo import SQLiteIntakeRepository
from app.services.intake_store import intake_store
from app.services.officer_adk_agent import (
    ALLOWED_TOOL_NAMES,
    build_local_adk_officer_agent,
    get_candidate_case_summary_tool,
    get_evidence_conflicts_tool,
    get_service_policy_tool,
    list_pending_reviews_tool,
)

client = TestClient(app)


@pytest.fixture()
def isolated_repo(tmp_path: Path):
    repo = SQLiteIntakeRepository(str(tmp_path / "dev06.db"))
    previous = intake_store._repo
    intake_store.set_repository(repo)
    try:
        yield repo
    finally:
        intake_store.set_repository(previous)  # type: ignore[arg-type]


def test_healthz_readiness_endpoint() -> None:
    res = client.get("/healthz")
    assert res.status_code == 200
    assert res.json()["status"] == "ok"


def test_local_adk_agent_has_no_write_or_approval_tools() -> None:
    agent = build_local_adk_officer_agent()
    assert agent is not None
    assert agent.name == "voxfuture_officer_assistant_readonly"
    for tool_name in ALLOWED_TOOL_NAMES:
        lower = tool_name.lower()
        assert "approve" not in lower
        assert "reject" not in lower
        assert "commit" not in lower
        assert "delete" not in lower


def test_adk_officer_tools_enforce_rbac_and_institution_isolation(isolated_repo) -> None:
    cand = AuthenticatedActor(
        actor_id="alice",
        role="candidate",
        institution_id="ITI-DEMO-01",
        auth_mode="dev_test_auth",
    )
    ai = AuthenticatedActor(
        actor_id="gemini-live-agent",
        role="ai_agent",
        institution_id=None,
        auth_mode="dev_test_auth",
    )
    officer_a = AuthenticatedActor(
        actor_id="off1",
        role="officer",
        institution_id="ITI-DEMO-01",
        auth_mode="dev_test_auth",
    )
    officer_b = AuthenticatedActor(
        actor_id="off2",
        role="officer",
        institution_id="ITI-OTHER-99",
        auth_mode="dev_test_auth",
    )

    # Candidate and AI agent are strictly denied from officer tools.
    with pytest.raises(PermissionError):
        get_service_policy_tool(cand)
    with pytest.raises(PermissionError):
        list_pending_reviews_tool(ai)

    # Create a confirmed session in ITI-DEMO-01.
    created = client.post(
        "/api/v1/sessions",
        headers={"X-Dev-Token": "dev-candidate-alice"},
        json={"consent_granted": True, "preferred_language": "en", "institution_id": "ITI-DEMO-01"},
    )
    sid = created.json()["session_id"]

    # Authorized officer can read summary & conflicts.
    summary = get_candidate_case_summary_tool(sid, officer_a)
    assert summary["session_id"] == sid
    conflicts = get_evidence_conflicts_tool(sid, officer_a)
    assert conflicts["has_conflicts"] is False

    # Officer from another institution is denied.
    with pytest.raises(PermissionError):
        get_candidate_case_summary_tool(sid, officer_b)
    with pytest.raises(PermissionError):
        get_evidence_conflicts_tool(sid, officer_b)


def test_explicit_voice_provider_selection_and_no_silent_mock_fallback() -> None:
    from app.core.config import Settings
    from app.services.voice_engine import AuthConfigurationError, resolve_voice_provider

    # Explicit Vertex AI
    v_mode, v_prov, v_live, _ = resolve_voice_provider(
        Settings(
            app_env="development",
            voice_provider="vertex_ai",
            google_cloud_project="gen-lang-client-0089379284",
            google_cloud_location="us-central1",
            gemini_live_model="gemini-3.8-live",
            allow_mock_transport=False,
        )
    )
    assert (v_mode, v_prov, v_live) == ("gemini_live", "vertex_ai", True)

    # Explicit Developer API
    d_mode, d_prov, d_live, _ = resolve_voice_provider(
        Settings(
            app_env="development",
            voice_provider="developer_api",
            gemini_api_key_configured=True,
            allow_mock_transport=False,
        )
    )
    assert (d_mode, d_prov, d_live) == ("gemini_live", "developer_api", True)

    # Explicit mock allowed in dev, rejected in production
    m_mode, m_prov, m_live, _ = resolve_voice_provider(
        Settings(
            app_env="development",
            voice_provider="mock",
            allow_mock_transport=True,
        )
    )
    assert (m_mode, m_prov, m_live) == ("mock", "mock", False)

    with pytest.raises(AuthConfigurationError):
        resolve_voice_provider(
            Settings(
                app_env="production",
                voice_provider="mock",
                allow_mock_transport=True,
            )
        )

    # Missing project with vertex_ai never falls back to mock
    with pytest.raises(AuthConfigurationError):
        resolve_voice_provider(
            Settings(
                app_env="development",
                voice_provider="vertex_ai",
                google_cloud_project=None,
                allow_mock_transport=True,
            )
        )
