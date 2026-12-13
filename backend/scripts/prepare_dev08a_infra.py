"""DEV-08A infrastructure prep: enable deployment APIs, create least-privilege runtime SA,
and rotate synthetic judge demo account passwords into a private file OUTSIDE the repo.

Never prints passwords, tokens, or credentials. Never creates service account keys.
"""

from __future__ import annotations

import json
import secrets
import time
import urllib.error
import urllib.request
from pathlib import Path

import firebase_admin
import google.auth
from firebase_admin import auth as fb_auth
from google.auth.transport.requests import Request

PROJECT = "gen-lang-client-0089379284"
SA_NAME = "voxfuture-runner"
SA_EMAIL = f"{SA_NAME}@{PROJECT}.iam.gserviceaccount.com"
PRIVATE_CREDS_FILE = Path(
    r"C:\Users\bethm\.gemini\antigravity\brain\ba4a4c3f-328b-4817-8611-a333b9a9ca9b\scratch\judge_demo_credentials.txt"
)


def main() -> int:
    creds, _ = google.auth.default(
        scopes=["https://www.googleapis.com/auth/cloud-platform"]
    )
    creds.refresh(Request())
    headers = {
        "Authorization": f"Bearer {creds.token}",
        "Content-Type": "application/json",
        "Accept": "application/json",
        "x-goog-user-project": PROJECT,
    }

    def req(method: str, url: str, body: dict | None = None) -> tuple[int, dict]:
        data = json.dumps(body).encode("utf-8") if body is not None else None
        r = urllib.request.Request(url, data=data, headers=headers, method=method)
        try:
            with urllib.request.urlopen(r, timeout=30) as resp:
                return resp.status, json.loads(resp.read().decode("utf-8"))
        except urllib.error.HTTPError as e:
            raw = e.read().decode("utf-8", errors="ignore")
            try:
                return e.code, json.loads(raw)
            except Exception:
                return e.code, {"raw": raw[:300]}

    # 1. Enable ONLY required Cloud Run deployment APIs
    apis = [
        "run.googleapis.com",
        "cloudbuild.googleapis.com",
        "artifactregistry.googleapis.com",
    ]
    st, op = req(
        "POST",
        f"https://serviceusage.googleapis.com/v1/projects/{PROJECT}/services:batchEnable",
        {"serviceIds": apis},
    )
    print("ENABLE_APIS_HTTP:", st, flush=True)
    if st == 200 and "name" in op:
        op_name = op["name"]
        for _ in range(30):
            time.sleep(2.5)
            _, od = req("GET", f"https://serviceusage.googleapis.com/v1/{op_name}")
            if od.get("done"):
                print("ENABLE_APIS_DONE:", "error" not in od, od.get("error", ""), flush=True)
                break

    # 2. Create or reuse least-privilege runtime service account
    st, existing = req(
        "GET",
        f"https://iam.googleapis.com/v1/projects/{PROJECT}/serviceAccounts/{SA_EMAIL}",
    )
    if st == 200:
        print("RUNTIME_SA_REUSED:", SA_EMAIL, flush=True)
    else:
        st, created = req(
            "POST",
            f"https://iam.googleapis.com/v1/projects/{PROJECT}/serviceAccounts",
            {
                "accountId": SA_NAME,
                "serviceAccount": {
                    "displayName": "VoxFuture Cloud Run Runtime (Least Privilege)",
                    "description": "Runtime identity for VoxFuture Cloud Run service. No Editor/Owner.",
                },
            },
        )
        print("RUNTIME_SA_CREATE_HTTP:", st, created.get("email"), flush=True)
        time.sleep(3)

    # 3. Assign minimal IAM roles (Vertex AI, Firestore, GCS object user, Firebase Auth viewer)
    needed_roles = [
        "roles/aiplatform.user",
        "roles/datastore.user",
        "roles/storage.objectUser",
        "roles/firebaseauth.viewer",
    ]
    st, policy = req(
        "POST",
        f"https://cloudresourcemanager.googleapis.com/v1/projects/{PROJECT}:getIamPolicy",
        {},
    )
    if st == 200:
        bindings = policy.get("bindings", [])
        member = f"serviceAccount:{SA_EMAIL}"
        for role in needed_roles:
            found = next((b for b in bindings if b.get("role") == role), None)
            if found:
                if member not in found.setdefault("members", []):
                    found["members"].append(member)
            else:
                bindings.append({"role": role, "members": [member]})
        policy["bindings"] = bindings
        ust, _ = req(
            "POST",
            f"https://cloudresourcemanager.googleapis.com/v1/projects/{PROJECT}:setIamPolicy",
            {"policy": policy},
        )
        print("SET_IAM_POLICY_HTTP:", ust, "roles=", needed_roles, flush=True)
    else:
        print("GET_IAM_POLICY_ERR:", st, str(policy)[:240], flush=True)

    # 4. Rotate synthetic judge demo account passwords into private file OUTSIDE repo
    if not firebase_admin._apps:
        firebase_admin.initialize_app(options={"projectId": PROJECT})

    pw_cand = secrets.token_urlsafe(18)
    pw_off = secrets.token_urlsafe(18)
    for email, pw, claims in (
        ("candidate.demo@voxfuture.local", pw_cand, {"role": "candidate", "institution_id": "ITI-DEMO-01"}),
        ("officer.demo@voxfuture.local", pw_off, {"role": "officer", "institution_id": "ITI-DEMO-01"}),
    ):
        try:
            u = fb_auth.get_user_by_email(email)
            fb_auth.update_user(u.uid, password=pw)
        except fb_auth.UserNotFoundError:
            u = fb_auth.create_user(email=email, password=pw)
        fb_auth.set_custom_user_claims(u.uid, claims)

    PRIVATE_CREDS_FILE.parent.mkdir(parents=True, exist_ok=True)
    PRIVATE_CREDS_FILE.write_text(
        f"VoxFuture Synthetic Judge Demo Accounts (PRIVATE — DO NOT COMMIT OR SHARE PUBLICLY)\n"
        f"Project: {PROJECT}\n"
        f"Institution: ITI-DEMO-01\n\n"
        f"Candidate:\n  email: candidate.demo@voxfuture.local\n  password: {pw_cand}\n\n"
        f"Officer:\n  email: officer.demo@voxfuture.local\n  password: {pw_off}\n",
        encoding="utf-8",
    )
    print(f"JUDGE_DEMO_CREDS_SAVED_PRIVATELY=True ({PRIVATE_CREDS_FILE.name})", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
