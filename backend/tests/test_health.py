"""Smoke tests for VoxFuture backend endpoints."""

from fastapi.testclient import TestClient

from app.main import app

client = TestClient(app)


def test_root_endpoint() -> None:
    response = client.get("/")
    assert response.status_code == 200
    payload = response.json()
    assert payload["service"] == "VoxFuture"
    assert payload["health"] == "/api/v1/health"


def test_health_endpoint() -> None:
    response = client.get("/api/v1/health")
    assert response.status_code == 200
    payload = response.json()
    assert payload["service"] == "VoxFuture"
    assert payload["status"] in {"ok", "degraded"}
    assert len(payload["workflow_stages"]) == 9
    assert payload["workflow_stages"][0] == "candidate_consent"
    assert payload["workflow_stages"][-1] == "confirmed_case_id"
    assert "gemini" in payload
    assert "firestore" in payload
    assert payload["configured_live_model"]
