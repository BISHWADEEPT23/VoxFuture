"""DEV-07I-B genuine production-mode Firebase Authentication acceptance test.

Uses REAL Firebase ID tokens (NOT X-Dev-Token) against:
  - APP_ENV=production
  - ALLOW_TEST_AUTH=false
  - STORAGE_MODE=firestore ((default), us-central1)
  - DOC_STORAGE_MODE=gcs (voxfuture-intake-docs-0089379284, us-central1)

Passwords are generated ephemerally in memory and NEVER printed, logged, or saved.
"""

from __future__ import annotations

import json
import os
import secrets
import sys
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

os.environ["APP_ENV"] = "production"
os.environ["ALLOW_TEST_AUTH"] = "false"
os.environ["ALLOW_MOCK_TRANSPORT"] = "false"
os.environ["STORAGE_MODE"] = "firestore"
os.environ["DOC_STORAGE_MODE"] = "gcs"
os.environ["GOOGLE_CLOUD_PROJECT"] = "gen-lang-client-0089379284"
os.environ["GOOGLE_CLOUD_LOCATION"] = "us-central1"
os.environ["GCS_BUCKET_NAME"] = "voxfuture-intake-docs-0089379284"

import firebase_admin
from firebase_admin import auth as fb_auth
from fastapi.testclient import TestClient

from app.core.config import get_settings
from app.main import app
from app.models.validation import POLICY_VERSION
from app.repositories.firestore_repo import FirestoreIntakeRepository
from app.services.intake_store import IntakeSessionStore, intake_store

PROJECT = "gen-lang-client-0089379284"


def _load_public_web_api_key() -> str:
    env_path = Path(__file__).resolve().parents[2] / "frontend" / ".env"
    for line in env_path.read_text(encoding="utf-8").splitlines():
        if line.startswith("VITE_FIREBASE_API_KEY="):
            return line.split("=", 1)[1].strip()
    raise RuntimeError("VITE_FIREBASE_API_KEY missing from frontend/.env")


def _ensure_user(email: str, password: str, claims: dict) -> str:
    try:
        user = fb_auth.get_user_by_email(email)
        fb_auth.update_user(user.uid, password=password)
    except fb_auth.UserNotFoundError:
        user = fb_auth.create_user(email=email, password=password)
    fb_auth.set_custom_user_claims(user.uid, claims)
    return user.uid


def _sign_in_for_id_token(web_api_key: str, email: str, password: str) -> str:
    url = f"https://identitytoolkit.googleapis.com/v1/accounts:signInWithPassword?key={web_api_key}"
    payload = json.dumps(
        {"email": email, "password": password, "returnSecureToken": True}
    ).encode("utf-8")
    req = urllib.request.Request(
        url, data=payload, headers={"Content-Type": "application/json"}, method="POST"
    )
    with urllib.request.urlopen(req, timeout=20) as resp:
        return json.loads(resp.read().decode("utf-8"))["idToken"]


def main() -> int:
    get_settings.cache_clear()
    if not firebase_admin._apps:
        firebase_admin.initialize_app(options={"projectId": PROJECT})

    web_api_key = _load_public_web_api_key()

    # Ephemeral passwords generated in memory only (never printed/stored).
    pw_cand = secrets.token_urlsafe(20)
    pw_off = secrets.token_urlsafe(20)
    pw_other = secrets.token_urlsafe(20)

    cand_email = "candidate.demo@voxfuture.local"
    off_email = "officer.demo@voxfuture.local"
    other_email = "officer.other@voxfuture.local"

    cand_uid = _ensure_user(cand_email, pw_cand, {"role": "candidate", "institution_id": "ITI-DEMO-01"})
    off_uid = _ensure_user(off_email, pw_off, {"role": "officer", "institution_id": "ITI-DEMO-01"})
    other_uid = _ensure_user(other_email, pw_other, {"role": "officer", "institution_id": "ITI-OTHER-99"})
    print(f"[PASS] Synthetic Firebase accounts ready (candidate={cand_uid[:6]}..., officer={off_uid[:6]}..., other={other_uid[:6]}...)", flush=True)

    cand_token = _sign_in_for_id_token(web_api_key, cand_email, pw_cand)
    off_token = _sign_in_for_id_token(web_api_key, off_email, pw_off)
    other_token = _sign_in_for_id_token(web_api_key, other_email, pw_other)
    print("[PASS] Real Firebase ID tokens issued via Identity Toolkit", flush=True)

    fs_repo = FirestoreIntakeRepository(project_id=PROJECT, database="(default)")
    intake_store.set_repository(fs_repo)
    client = TestClient(app)

    cand_h = {"Authorization": f"Bearer {cand_token}"}
    off_h = {"Authorization": f"Bearer {off_token}"}
    other_h = {"Authorization": f"Bearer {other_token}"}

    # Production MUST reject X-Dev-Token and invalid/missing tokens (401)
    assert client.get("/api/v1/officer/reviews/pending", headers={"X-Dev-Token": "dev-officer-off:ITI-DEMO-01"}).status_code == 401
    assert client.get("/api/v1/officer/reviews/pending", headers={"Authorization": "Bearer invalid.jwt.token"}).status_code == 401
    assert client.get("/api/v1/officer/reviews/pending").status_code == 401
    print("[PASS] Production rejected X-Dev-Token, invalid Bearer, and missing auth (401)", flush=True)

    # 1. Candidate creates session with real Firebase ID token
    created = client.post(
        "/api/v1/sessions",
        headers=cand_h,
        json={"consent_granted": True, "preferred_language": "en", "institution_id": "ITI-DEMO-01"},
    )
    assert created.status_code == 201, created.text
    sid = created.json()["session_id"]

    patched = client.patch(
        f"/api/v1/sessions/{sid}/draft",
        headers=cand_h,
        json={
            "candidate_name": "Priya Sharma",
            "qualification": "ITI",
            "trade_or_specialization": "Electrician",
            "completion_year": 2024,
            "certificate_availability": "yes",
            "requested_employment_service": "job_placement",
        },
    )
    assert patched.status_code == 200
    rev = patched.json()["draft"]["revision"]

    conf = client.post(
        f"/api/v1/sessions/{sid}/confirm",
        headers=cand_h,
        json={"confirmed": True, "expected_revision": rev},
    )
    assert conf.status_code == 200
    rr = client.post(f"/api/v1/sessions/{sid}/request-review", headers=cand_h)
    assert rr.status_code == 200
    print(f"[PASS] Candidate Firebase token workflow completed: session={sid}", flush=True)

    # Candidate & cross-institution officer rejected (403)
    assert client.post(
        f"/api/v1/officer/reviews/{sid}/decision",
        headers=cand_h,
        json={"decision": "approve", "expected_revision": rev, "policy_version": POLICY_VERSION},
    ).status_code == 403
    assert client.get(f"/api/v1/officer/reviews/{sid}", headers=other_h).status_code == 403
    print("[PASS] RBAC verified with real Firebase ID tokens (candidate approve 403, cross-institution 403)", flush=True)

    # Officer approves & commits atomically in Cloud Firestore
    dec = client.post(
        f"/api/v1/officer/reviews/{sid}/decision",
        headers=off_h,
        json={
            "decision": "approve",
            "expected_revision": rev,
            "policy_version": POLICY_VERSION,
            "reason": "DEV-07I-B Firebase Auth acceptance approval",
        },
    )
    assert dec.status_code == 200, dec.text

    committed = client.post(f"/api/v1/officer/reviews/{sid}/commit", headers=off_h)
    assert committed.status_code == 200, committed.text
    case_id = committed.json()["case_id"]
    assert case_id.startswith("VFX-")

    # Read back from fresh repository instance
    restarted_store = IntakeSessionStore(
        repository=FirestoreIntakeRepository(project_id=PROJECT, database="(default)")
    )
    persisted = restarted_store.get_case(case_id)
    assert persisted is not None and persisted.case_id == case_id
    print(f"[PASS] Real Firebase Auth -> Firestore committed & verified case ID: {case_id}", flush=True)
    print("\n=== DEV-07I-B FIREBASE PRODUCTION AUTH: ALL PASSED ===", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
