"""DEV-07I live cloud acceptance tests through actual VoxFuture FastAPI app paths.

Exercises:
  - Real Cloud Firestore Native Mode ((default), us-central1) via FirestoreIntakeRepository
  - Real Private Cloud Storage bucket (voxfuture-intake-docs-0089379284, us-central1) via GCSDocumentStorage
  - Full candidate -> document upload/retrieval -> validation/routing -> confirmation
    -> officer review -> officer approval -> transactional case commit -> read-back
    -> simulated restart persistence -> idempotency -> RBAC rejections.

Usage (from backend/):
    python -u scripts/test_dev07i_cloud_acceptance.py
"""

from __future__ import annotations

import hashlib
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

# Configure real cloud persistence BEFORE importing app singletons.
os.environ["STORAGE_MODE"] = "firestore"
os.environ["DOC_STORAGE_MODE"] = "gcs"
os.environ["GOOGLE_CLOUD_PROJECT"] = "gen-lang-client-0089379284"
os.environ["GOOGLE_CLOUD_LOCATION"] = "us-central1"
os.environ["GCS_BUCKET_NAME"] = "voxfuture-intake-docs-0089379284"
os.environ["ALLOW_TEST_AUTH"] = "true"  # Used only for synthetic test roles in this acceptance run

from fastapi.testclient import TestClient

from app.core.config import get_settings
from app.main import app
from app.models.validation import POLICY_VERSION
from app.repositories.firestore_repo import FirestoreIntakeRepository
from app.services.intake_store import IntakeSessionStore, intake_store

PROJECT = "gen-lang-client-0089379284"
BUCKET = "voxfuture-intake-docs-0089379284"
FIXTURE = Path(__file__).resolve().parents[1] / "fixtures" / "demo_iti_electrician_match.pdf"


def main() -> int:
    get_settings.cache_clear()
    fs_repo = FirestoreIntakeRepository(project_id=PROJECT, database="(default)")
    intake_store.set_repository(fs_repo)

    client = TestClient(app)
    cand = "dev-candidate-cloud-priya"
    other_cand = "dev-candidate-cloud-mallory"
    officer = "dev-officer-off01:ITI-DEMO-01"
    other_officer = "dev-officer-off02:ITI-OTHER-99"
    ai_agent = "dev-ai-agent"

    # 1. Create candidate intake session in real Firestore
    created = client.post(
        "/api/v1/sessions",
        headers={"X-Dev-Token": cand},
        json={"consent_granted": True, "preferred_language": "en", "institution_id": "ITI-DEMO-01"},
    )
    assert created.status_code == 201, created.text
    session_id = created.json()["session_id"]
    print(f"[PASS] Firestore session created: {session_id}", flush=True)

    # 2. Populate synthetic candidate intake
    patched = client.patch(
        f"/api/v1/sessions/{session_id}/draft",
        headers={"X-Dev-Token": cand},
        json={
            "candidate_name": "Priya Sharma",
            "qualification": "ITI",
            "trade_or_specialization": "Electrician",
            "completion_year": 2024,
            "certificate_availability": "yes",
            "requested_employment_service": "job_placement",
        },
    )
    assert patched.status_code == 200, patched.text
    rev = patched.json()["draft"]["revision"]

    # 3. Upload & retrieve synthetic PDF via real private GCS bucket
    pdf_bytes = FIXTURE.read_bytes()
    expected_sha = hashlib.sha256(pdf_bytes).hexdigest()
    up = client.post(
        f"/api/v1/sessions/{session_id}/documents",
        headers={"X-Dev-Token": cand},
        files={"file": ("demo_iti_electrician_match.pdf", pdf_bytes, "application/pdf")},
    )
    assert up.status_code == 201, up.text
    doc = up.json()
    assert doc["storage_mode"] == "gcs", doc
    assert doc["sha256_hash"] == expected_sha
    doc_id = doc["doc_id"]
    rev = client.get(
        f"/api/v1/sessions/{session_id}", headers={"X-Dev-Token": cand}
    ).json()["draft"]["revision"]

    dl = client.get(
        f"/api/v1/sessions/{session_id}/documents/{doc_id}/content",
        headers={"X-Dev-Token": cand},
    )
    assert dl.status_code == 200
    assert hashlib.sha256(dl.content).hexdigest() == expected_sha
    print(f"[PASS] Private GCS upload & SHA-256 read-back verified: {doc_id} ({len(dl.content)} bytes)", flush=True)

    # 4. Validate & route
    ev = client.get(
        f"/api/v1/sessions/{session_id}/evaluate",
        headers={"X-Dev-Token": cand},
    )
    assert ev.status_code == 200
    assert ev.json()["routing"]["service_route"] == "PLACEMENT_READINESS_ASSESSMENT"
    print("[PASS] Deterministic routing verified: PLACEMENT_READINESS_ASSESSMENT", flush=True)

    # 5. Candidate confirmation + 6. Request officer review
    conf = client.post(
        f"/api/v1/sessions/{session_id}/confirm",
        headers={"X-Dev-Token": cand},
        json={"confirmed": True, "expected_revision": rev},
    )
    assert conf.status_code == 200, conf.text
    rr = client.post(
        f"/api/v1/sessions/{session_id}/request-review",
        headers={"X-Dev-Token": cand},
    )
    assert rr.status_code == 200, rr.text

    # 7. RBAC rejections (cross-candidate, cross-institution, AI agent)
    assert client.get(f"/api/v1/sessions/{session_id}", headers={"X-Dev-Token": other_cand}).status_code == 403
    assert client.get(f"/api/v1/officer/reviews/{session_id}", headers={"X-Dev-Token": other_officer}).status_code == 403
    assert client.post(
        f"/api/v1/officer/reviews/{session_id}/decision",
        headers={"X-Dev-Token": ai_agent},
        json={"decision": "approve", "expected_revision": rev, "policy_version": POLICY_VERSION},
    ).status_code == 403
    print("[PASS] RBAC rejections verified (cross-candidate 403, cross-institution 403, AI agent 403)", flush=True)

    # 8. Officer approves
    dec = client.post(
        f"/api/v1/officer/reviews/{session_id}/decision",
        headers={"X-Dev-Token": officer},
        json={
            "decision": "approve",
            "expected_revision": rev,
            "policy_version": POLICY_VERSION,
            "reason": "DEV-07I synthetic cloud acceptance approval",
        },
    )
    assert dec.status_code == 200, dec.text

    # 9. Atomic Firestore transactional case commit + read-back
    c1 = client.post(
        f"/api/v1/officer/reviews/{session_id}/commit",
        headers={"X-Dev-Token": officer},
    )
    assert c1.status_code == 200, c1.text
    case_id = c1.json()["case_id"]
    assert case_id.startswith("VFX-")
    assert c1.json()["status"] == "CASE_VERIFIED"

    # 10. Idempotency check (repeat commit returns exact same case_id)
    c2 = client.post(
        f"/api/v1/officer/reviews/{session_id}/commit",
        headers={"X-Dev-Token": officer},
    )
    assert c2.status_code == 200
    assert c2.json()["case_id"] == case_id
    print(f"[PASS] Transactional Firestore commit & idempotency verified: {case_id}", flush=True)

    # 11. Simulated restart persistence (fresh repository & store instances)
    restarted_repo = FirestoreIntakeRepository(project_id=PROJECT, database="(default)")
    restarted_store = IntakeSessionStore(repository=restarted_repo)
    persisted_case = restarted_store.get_case(case_id)
    assert persisted_case is not None
    assert persisted_case.case_id == case_id
    assert persisted_case.service_route == "PLACEMENT_READINESS_ASSESSMENT"
    audit_events = restarted_store.list_audit_events(session_id)
    assert len(audit_events) >= 5
    print(
        f"[PASS] Restart read-back verified from Cloud Firestore: case={case_id} audit_events={len(audit_events)}",
        flush=True,
    )
    print("\n=== DEV-07I CLOUD ACCEPTANCE: ALL PASSED ===", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
