"""Comprehensive DEV-02 validation tests (mock transport & contract tests).

Explicitly verifies local/simulated behavior when Gemini credentials are unset.
Does NOT claim live Gemini API authentication succeeded.
"""

from __future__ import annotations

import base64
import struct

from fastapi.testclient import TestClient

from app.main import app

client = TestClient(app)


def test_live_status_never_leaks_credentials_and_labels_mock() -> None:
    response = client.get("/api/v1/live/status")
    assert response.status_code == 200
    body = response.json()
    assert body["transport_mode"] in {"mock", "gemini_live"}
    assert body["input_sample_rate_hz"] == 16000
    assert body["output_sample_rate_hz"] == 24000
    assert body["audio_format"] == "pcm_s16le_mono"
    # Ensure no key material appears anywhere in response text.
    raw = response.text.lower()
    assert "aiza" not in raw
    assert "bearer " not in raw


def test_consent_enforcement_blocks_websocket() -> None:
    created = client.post(
        "/api/v1/sessions",
        json={
            "consent_granted": False,
            "preferred_language": "en",
            "microphone_permission_granted": False,
        },
    )
    assert created.status_code == 201
    session = created.json()
    assert session["status"] == "pending_consent"

    with client.websocket_connect(f"/api/v1/live/ws/{session['session_id']}") as ws:
        err = ws.receive_json()
        assert err["type"] == "error"
        assert err["code"] == "consent_required"


def test_full_hindi_english_interview_extraction_correction_and_end(monkeypatch) -> None:
    """Explicitly run against MockVoiceTransport so unit tests never trigger billable calls."""
    from app.api.routes import live as live_routes
    from app.core.config import Settings

    mock_settings = Settings(
        app_env="development",
        voice_provider="mock",
        gemini_api_key_configured=False,
        use_vertex_ai=False,
        allow_mock_transport=True,
    )
    app.dependency_overrides[live_routes.get_settings] = lambda: mock_settings
    monkeypatch.setattr(live_routes, "get_settings", lambda: mock_settings)
    try:
        created = client.post(
            "/api/v1/sessions",
            json={
                "consent_granted": True,
                "preferred_language": "hi",
                "microphone_permission_granted": True,
            },
        )
        assert created.status_code == 201
        session_id = created.json()["session_id"]

        with client.websocket_connect(f"/api/v1/live/ws/{session_id}") as ws:
            ready = ws.receive_json()
            assert ready["type"] == "ready"
            assert ready["transport_mode"] == "mock"
            assert ready["input_sample_rate_hz"] == 16000
            assert ready["output_sample_rate_hz"] == 24000

            # Drain initial greeting events until at least one audio chunk arrives.
            saw_audio = False
            for _ in range(15):
                evt = ws.receive_json()
                if evt["type"] == "audio_chunk":
                    pcm = base64.b64decode(evt["data"])
                    assert len(pcm) > 0
                    assert len(pcm) % 2 == 0  # Valid PCM16 sample alignment
                    assert evt["sample_rate"] == 24000
                    saw_audio = True
                    break
            assert saw_audio

            # Send valid 16 kHz PCM16 mono silence/sine chunk from client.
            sample_chunk = struct.pack("<" + "h" * 160, *([0] * 160))
            ws.send_json(
                {
                    "type": "audio_chunk",
                    "data": base64.b64encode(sample_chunk).decode("ascii"),
                }
            )

            # Send Hindi/Hinglish mixed utterance.
            ws.send_json(
                {
                    "type": "text_input",
                    "text": "My name is Priya Sharma. Maine ITI Electrician course complete kiya hai 2024 mein. Certificate hai. Job placement chahiye.",
                    "client_event_id": "evt-1",
                }
            )

            # Duplicate event ID should be ignored (idempotency).
            ws.send_json(
                {
                    "type": "text_input",
                    "text": "My name is Wrong Duplicate",
                    "client_event_id": "evt-1",
                }
            )

            # Collect draft update from tool call.
            latest_draft = None
            for _ in range(40):
                evt = ws.receive_json()
                if evt["type"] == "draft_updated":
                    latest_draft = evt["draft"]
                    break
            assert latest_draft is not None
            assert latest_draft["candidate_name"] == "Priya Sharma"
            assert latest_draft["qualification"] == "ITI"
            assert latest_draft["trade_or_specialization"] == "Electrician"
            assert latest_draft["completion_year"] == 2024
            assert latest_draft["certificate_availability"] == "yes"
            assert latest_draft["requested_employment_service"] == "job_placement"

            # Test correction handling.
            ws.send_json(
                {
                    "type": "text_input",
                    "text": "Correction: actually Plumber trade",
                    "client_event_id": "evt-2",
                }
            )
            corrected_draft = None
            for _ in range(40):
                evt = ws.receive_json()
                if evt["type"] == "draft_updated":
                    corrected_draft = evt["draft"]
                    break
            assert corrected_draft is not None
            assert corrected_draft["trade_or_specialization"] == "Plumber"

            # Test interruption / playback cancellation event.
            ws.send_json({"type": "interrupt"})
            saw_interrupted = False
            for _ in range(30):
                evt = ws.receive_json()
                if evt["type"] == "interrupted":
                    saw_interrupted = True
                    break
            assert saw_interrupted

            # Test clean session termination.
            ws.send_json({"type": "end_session", "client_event_id": "evt-end"})
            saw_ended = False
            for _ in range(30):
                evt = ws.receive_json()
                if evt["type"] == "session_ended":
                    saw_ended = True
                    break
            assert saw_ended
    finally:
        app.dependency_overrides.pop(live_routes.get_settings, None)


def test_manual_draft_edit_and_end_endpoint() -> None:
    created = client.post(
        "/api/v1/sessions",
        json={"consent_granted": True, "preferred_language": "en"},
    )
    session_id = created.json()["session_id"]

    patched = client.patch(
        f"/api/v1/sessions/{session_id}/draft",
        json={"candidate_name": "Rohan Verma", "completion_year": 2025},
    )
    assert patched.status_code == 200
    assert patched.json()["draft"]["candidate_name"] == "Rohan Verma"
    assert patched.json()["draft"]["field_sources"]["candidate_name"] == "user_edit"

    ended = client.post(f"/api/v1/sessions/{session_id}/end")
    assert ended.status_code == 200
    assert ended.json()["status"] == "ended"


def test_production_never_falls_back_to_mock_mode() -> None:
    from app.core.config import Settings
    from app.services.voice_engine import AuthConfigurationError, resolve_transport_mode
    import pytest

    prod_settings = Settings(
        app_env="production",
        voice_provider="auto",
        gemini_api_key_configured=False,
        use_vertex_ai=False,
        allow_mock_transport=False,
    )
    with pytest.raises(AuthConfigurationError):
        resolve_transport_mode(prod_settings)

    dev_no_mock = Settings(
        app_env="development",
        voice_provider="auto",
        gemini_api_key_configured=False,
        use_vertex_ai=False,
        allow_mock_transport=False,
    )
    with pytest.raises(AuthConfigurationError):
        resolve_transport_mode(dev_no_mock)

    vertex_missing_project = Settings(
        app_env="production",
        voice_provider="vertex_ai",
        gemini_api_key_configured=False,
        use_vertex_ai=True,
        google_cloud_project=None,
        allow_mock_transport=True,
    )
    with pytest.raises(AuthConfigurationError):
        resolve_transport_mode(vertex_missing_project)
