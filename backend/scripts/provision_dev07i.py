"""Idempotent DEV-07I cloud provisioning script (authorized scope only).

Project: gen-lang-client-0089379284 (us-central1)
Resources:
  1. Firestore Native Mode database: (default) in us-central1
  2. Private GCS bucket: voxfuture-intake-docs-0089379284 in us-central1
     (Uniform Bucket-Level Access + Public Access Prevention enforced)
  3. Firebase project association
Never prints credentials or creates service account keys.
"""

from __future__ import annotations

import json
import time
import urllib.error
import urllib.request

import google.auth
from google.auth.transport.requests import Request

PROJECT = "gen-lang-client-0089379284"
REGION = "us-central1"
BUCKET = "voxfuture-intake-docs-0089379284"


def main() -> int:
    creds, _ = google.auth.default(
        scopes=["https://www.googleapis.com/auth/cloud-platform"]
    )
    creds.refresh(Request())
    headers = {
        "Authorization": f"Bearer {creds.token}",
        "Content-Type": "application/json",
        "Accept": "application/json",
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

    # 1. Firestore (default) Native Mode database in us-central1
    st, dbs = req("GET", f"https://firestore.googleapis.com/v1/projects/{PROJECT}/databases")
    existing_dbs = [d.get("name") for d in dbs.get("databases", [])] if st == 200 else []
    print("FIRESTORE_EXISTING:", existing_dbs, flush=True)
    if not existing_dbs:
        st, op = req(
            "POST",
            f"https://firestore.googleapis.com/v1/projects/{PROJECT}/databases?databaseId=(default)",
            {"type": "FIRESTORE_NATIVE", "locationId": REGION},
        )
        print("FIRESTORE_CREATE_HTTP:", st, flush=True)
        if st == 200 and "name" in op:
            op_name = op["name"]
            for _ in range(30):
                time.sleep(2)
                _, od = req("GET", f"https://firestore.googleapis.com/v1/{op_name}")
                if od.get("done"):
                    print("FIRESTORE_CREATE_DONE:", "error" not in od, od.get("error", ""), flush=True)
                    break
        else:
            print("FIRESTORE_CREATE_RESP:", str(op)[:400], flush=True)

    # 2. Private GCS bucket in us-central1 (UBLA + Public Access Prevention enforced)
    st, bcheck = req("GET", f"https://storage.googleapis.com/storage/v1/b/{BUCKET}")
    if st == 200:
        iam_cfg = bcheck.get("iamConfiguration", {})
        print(
            "GCS_BUCKET_REUSED:",
            BUCKET,
            "loc=", bcheck.get("location"),
            "ubla=", iam_cfg.get("uniformBucketLevelAccess", {}).get("enabled"),
            "pap=", iam_cfg.get("publicAccessPrevention"),
            flush=True,
        )
    else:
        st, bnew = req(
            "POST",
            f"https://storage.googleapis.com/storage/v1/b?project={PROJECT}",
            {
                "name": BUCKET,
                "location": REGION,
                "storageClass": "STANDARD",
                "iamConfiguration": {
                    "uniformBucketLevelAccess": {"enabled": True},
                    "publicAccessPrevention": "enforced",
                },
            },
        )
        iam_cfg = bnew.get("iamConfiguration", {})
        print(
            "GCS_BUCKET_CREATE_HTTP:",
            st,
            "name=", bnew.get("name"),
            "loc=", bnew.get("location"),
            "ubla=", iam_cfg.get("uniformBucketLevelAccess", {}).get("enabled"),
            "pap=", iam_cfg.get("publicAccessPrevention"),
            flush=True,
        )
        if st not in {200, 201}:
            print("GCS_ERR:", str(bnew)[:300], flush=True)

    # 3. Add Firebase to GCP project
    st, fb = req("GET", f"https://firebase.googleapis.com/v1beta1/projects/{PROJECT}")
    if st == 200:
        print("FIREBASE_REUSED:", fb.get("projectId"), fb.get("state"), flush=True)
    else:
        st, fop = req("POST", f"https://firebase.googleapis.com/v1beta1/projects/{PROJECT}:addFirebase", {})
        print("FIREBASE_ADD_HTTP:", st, flush=True)
        if st == 200 and "name" in fop:
            fop_name = fop["name"]
            for _ in range(30):
                time.sleep(2)
                _, od = req("GET", f"https://firebase.googleapis.com/v1beta1/{fop_name}")
                if od.get("done"):
                    print("FIREBASE_ADD_DONE:", "error" not in od, od.get("error", ""), flush=True)
                    break
        else:
            print("FIREBASE_ADD_RESP:", str(fop)[:400], flush=True)

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
