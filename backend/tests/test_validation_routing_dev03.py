"""DEV-03 corrected validation & 3-route service routing tests (no priority scoring)."""

from __future__ import annotations

from fastapi.testclient import TestClient

from app.main import app
from app.models.intake import CandidateIntakeDraft, ConsentStatus
from app.services.routing_engine import route_intake_draft
from app.services.validation_engine import validate_intake_draft

client = TestClient(app)


def test_validation_blocks_unconsented_and_missing_identity() -> None:
    draft = CandidateIntakeDraft(
        consent_status=ConsentStatus(granted=False),
        candidate_name="A",
        completion_year=2024,
    )
    report = validate_intake_draft(draft, current_year=2026)
    assert report.is_valid is False
    assert report.ready_for_confirmation is False
    codes = {i.code for i in report.issues}
    assert "CONSENT_REQUIRED" in codes
    assert "NAME_INVALID" in codes
    assert "QUALIFICATION_MISSING" in codes
    assert "TRADE_MISSING" in codes

    routing = route_intake_draft(draft, report)
    assert routing.eligible_for_routing is False


def test_complete_consistent_draft_routes_to_placement_readiness_without_priority() -> None:
    draft = CandidateIntakeDraft(
        consent_status=ConsentStatus(granted=True),
        candidate_name="Priya Sharma",
        preferred_language="hi",
        qualification="ITI",
        trade_or_specialization="Electrician",
        completion_year=2024,
        certificate_availability="yes",
        requested_employment_service="job_placement",
    )
    report = validate_intake_draft(draft, current_year=2026)
    assert report.is_valid is True
    assert report.ready_for_confirmation is True
    assert report.has_conflicts is False

    routing = route_intake_draft(draft, report)
    assert routing.eligible_for_routing is True
    assert routing.service_route == "PLACEMENT_READINESS_ASSESSMENT"
    assert not hasattr(routing, "priority")


def test_missing_documents_permit_document_assistance_confirmation() -> None:
    draft = CandidateIntakeDraft(
        consent_status=ConsentStatus(granted=True),
        candidate_name="Rohan Verma",
        preferred_language="en",
        qualification="Diploma",
        trade_or_specialization="Mechanical",
        completion_year=None,
        certificate_availability="pending",
        requested_employment_service="apprenticeship",
    )
    report = validate_intake_draft(draft, current_year=2026)
    assert report.is_valid is True
    assert report.ready_for_confirmation is True
    assert "certificate_availability" in report.missing_document_fields

    routing = route_intake_draft(draft, report)
    assert routing.eligible_for_routing is True
    assert routing.service_route == "DOCUMENT_ASSISTANCE"


def test_conflicting_evidence_takes_precedence_over_missing_documents() -> None:
    draft = CandidateIntakeDraft(
        consent_status=ConsentStatus(granted=True),
        candidate_name="Asha Kumari",
        preferred_language="en",
        qualification="ITI",
        trade_or_specialization="COPA",
        completion_year=2028,  # Future year while claiming certificate is available!
        certificate_availability="yes",
        requested_employment_service="job_placement",
        declared_conflicts=[
            {
                "field": "trade_or_specialization",
                "code": "VOICE_DOC_MISMATCH",
                "description": "Voice says COPA, uploaded note says Electrician.",
                "sources": ["voice_agent", "document"],
            }
        ],
    )
    report = validate_intake_draft(draft, current_year=2026)
    assert report.has_conflicts is True
    assert report.ready_for_confirmation is True

    routing = route_intake_draft(draft, report)
    assert routing.service_route == "CREDENTIAL_REVIEW"


def test_stale_confirmation_rejected_and_edit_resets_confirmation() -> None:
    created = client.post(
        "/api/v1/sessions",
        json={"consent_granted": True, "preferred_language": "en"},
    )
    session_id = created.json()["session_id"]

    patched = client.patch(
        f"/api/v1/sessions/{session_id}/draft",
        json={
            "candidate_name": "Asha Kumari",
            "qualification": "ITI",
            "trade_or_specialization": "COPA",
            "completion_year": 2025,
            "certificate_availability": "yes",
        },
    )
    rev = patched.json()["draft"]["revision"]

    stale = client.post(
        f"/api/v1/sessions/{session_id}/confirm",
        json={"confirmed": True, "expected_revision": rev - 1},
    )
    assert stale.status_code == 409

    ok = client.post(
        f"/api/v1/sessions/{session_id}/confirm",
        json={"confirmed": True, "expected_revision": rev},
    )
    assert ok.status_code == 200
    assert ok.json()["draft"]["candidate_confirmed"] is True

    edited = client.patch(
        f"/api/v1/sessions/{session_id}/draft",
        json={"trade_or_specialization": "Electrician"},
    )
    assert edited.status_code == 200
    assert edited.json()["draft"]["candidate_confirmed"] is False
