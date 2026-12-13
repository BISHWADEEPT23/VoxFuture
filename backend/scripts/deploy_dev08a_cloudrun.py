"""DEV-08A automated Cloud Build + Cloud Run deployment via ADC (no gcloud CLI needed).

Project: gen-lang-client-0089379284
Region:  us-central1
Service: voxfuture
Runtime SA: voxfuture-runner@gen-lang-client-0089379284.iam.gserviceaccount.com

Strictly excludes private .env files, ADC credentials, SQLite DBs, uploads, and node_modules.
"""

from __future__ import annotations

import io
import json
import tarfile
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

import google.auth
from google.auth.transport.requests import Request
from google.cloud import storage

PROJECT = "gen-lang-client-0089379284"
REGION = "us-central1"
SERVICE = "voxfuture"
BUCKET = "voxfuture-intake-docs-0089379284"
AR_REPO = "voxfuture"
IMAGE_URI = f"{REGION}-docker.pkg.dev/{PROJECT}/{AR_REPO}/{SERVICE}:dev08a-r2"
SA_EMAIL = f"voxfuture-runner@{PROJECT}.iam.gserviceaccount.com"
ROOT = Path(__file__).resolve().parents[2]


def _load_public_firebase_env() -> dict[str, str]:
    env_path = ROOT / "frontend" / ".env"
    wanted = {
        "VITE_FIREBASE_API_KEY",
        "VITE_FIREBASE_AUTH_DOMAIN",
        "VITE_FIREBASE_PROJECT_ID",
        "VITE_FIREBASE_APP_ID",
    }
    out: dict[str, str] = {}
    for line in env_path.read_text(encoding="utf-8").splitlines():
        s = line.strip()
        if s and not s.startswith("#") and "=" in s:
            k, v = s.split("=", 1)
            k = k.strip()
            if k in wanted:
                out[k] = v.strip()
    missing = wanted - set(out.keys())
    if missing:
        raise RuntimeError(f"Missing public Firebase config keys: {sorted(missing)}")
    return out


def _build_source_tarball() -> bytes:
    buf = io.BytesIO()
    exclude_dirs = {
        "node_modules", "dist", "__pycache__", ".pytest_cache", ".venv", "venv",
        ".git", ".github", ".vscode", ".idea", "data", "tests", "scripts", "deploy",
    }
    with tarfile.open(fileobj=buf, mode="w:gz") as tar:
        for path in ROOT.rglob("*"):
            if not path.is_file():
                continue
            rel = path.relative_to(ROOT)
            parts = set(rel.parts[:-1])
            if parts & exclude_dirs:
                continue
            name = path.name
            if name.startswith(".env") and name != ".env.example":
                continue
            if name.endswith((".db", ".db-wal", ".db-shm", ".log", ".pem", ".key", ".pyc", ".md")):
                continue
            if "service-account" in name or "credentials" in name:
                continue
            tar.add(path, arcname=rel.as_posix())
    return buf.getvalue()


def main() -> int:
    creds, _ = google.auth.default(scopes=["https://www.googleapis.com/auth/cloud-platform"])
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
            with urllib.request.urlopen(r, timeout=60) as resp:
                txt = resp.read().decode("utf-8")
                return resp.status, json.loads(txt) if txt else {}
        except urllib.error.HTTPError as e:
            raw = e.read().decode("utf-8", errors="ignore")
            try:
                return e.code, json.loads(raw)
            except Exception:
                return e.code, {"raw": raw[:400]}

    # 1. Ensure Artifact Registry Docker repository exists
    ar_base = f"https://artifactregistry.googleapis.com/v1/projects/{PROJECT}/locations/{REGION}/repositories"
    st, _ = req("GET", f"{ar_base}/{AR_REPO}")
    if st == 200:
        print(f"AR_REPO_REUSED: {AR_REPO}", flush=True)
    else:
        st, op = req("POST", f"{ar_base}?repositoryId={AR_REPO}", {
            "format": "DOCKER",
            "description": "VoxFuture container images",
        })
        print(f"AR_REPO_CREATE_HTTP: {st}", flush=True)
        if st == 200 and "name" in op:
            for _ in range(20):
                time.sleep(2)
                _, od = req("GET", f"https://artifactregistry.googleapis.com/v1/{op['name']}")
                if od.get("done"):
                    break

    # 2. Pack & upload sanitized source tarball to private GCS
    tar_bytes = _build_source_tarball()
    gcs_object = "cloudbuild/voxfuture-src.tar.gz"
    sc = storage.Client(project=PROJECT)
    bucket = sc.bucket(BUCKET)
    blob = bucket.blob(gcs_object)
    blob.upload_from_string(tar_bytes, content_type="application/gzip")
    print(f"SOURCE_TARBALL_UPLOADED: {len(tar_bytes)} bytes -> gs://{BUCKET}/{gcs_object}", flush=True)

    # 3. Submit Cloud Build with public Firebase Web build args
    fb = _load_public_firebase_env()
    build_body = {
        "source": {"storageSource": {"bucket": BUCKET, "object": gcs_object}},
        "steps": [
            {
                "name": "gcr.io/cloud-builders/docker",
                "args": [
                    "build",
                    "--build-arg", f"VITE_FIREBASE_API_KEY={fb['VITE_FIREBASE_API_KEY']}",
                    "--build-arg", f"VITE_FIREBASE_AUTH_DOMAIN={fb['VITE_FIREBASE_AUTH_DOMAIN']}",
                    "--build-arg", f"VITE_FIREBASE_PROJECT_ID={fb['VITE_FIREBASE_PROJECT_ID']}",
                    "--build-arg", f"VITE_FIREBASE_APP_ID={fb['VITE_FIREBASE_APP_ID']}",
                    "-t", IMAGE_URI,
                    ".",
                ],
            }
        ],
        "images": [IMAGE_URI],
        "timeout": "600s",
    }
    st, bop = req("POST", f"https://cloudbuild.googleapis.com/v1/projects/{PROJECT}/builds", build_body)
    print(f"CLOUDBUILD_SUBMIT_HTTP: {st}", flush=True)
    if st != 200:
        print("CLOUDBUILD_ERR:", str(bop)[:500], flush=True)
        return 1

    build_id = bop.get("metadata", {}).get("build", {}).get("id")
    print(f"CLOUDBUILD_ID: {build_id}", flush=True)
    for _ in range(90):
        time.sleep(5)
        creds.refresh(Request())
        headers["Authorization"] = f"Bearer {creds.token}"
        _, bstat = req("GET", f"https://cloudbuild.googleapis.com/v1/projects/{PROJECT}/builds/{build_id}")
        status_str = bstat.get("status")
        if status_str in {"SUCCESS", "FAILURE", "INTERNAL_ERROR", "TIMEOUT", "CANCELLED"}:
            print(f"CLOUDBUILD_STATUS: {status_str}", flush=True)
            if status_str != "SUCCESS":
                print("BUILD_LOG_URL:", bstat.get("logUrl"), flush=True)
                return 1
            break

    # Cleanup source tarball from GCS
    try:
        blob.delete()
        print("SOURCE_TARBALL_CLEANED: True", flush=True)
    except Exception:
        pass

    # 4. Create or update Cloud Run service (maxScale=1 for in-process WebSocket sessions)
    cr_base = f"https://run.googleapis.com/v2/projects/{PROJECT}/locations/{REGION}/services"
    env_list = [
        {"name": "APP_ENV", "value": "production"},
        {"name": "ALLOW_TEST_AUTH", "value": "false"},
        {"name": "ALLOW_MOCK_TRANSPORT", "value": "false"},
        {"name": "VOICE_PROVIDER", "value": "vertex_ai"},
        {"name": "GOOGLE_GENAI_USE_VERTEXAI", "value": "true"},
        {"name": "GOOGLE_CLOUD_PROJECT", "value": PROJECT},
        {"name": "GOOGLE_CLOUD_LOCATION", "value": REGION},
        {"name": "GEMINI_LIVE_MODEL", "value": "gemini-3.8-live"},
        {"name": "STORAGE_MODE", "value": "firestore"},
        {"name": "DOC_STORAGE_MODE", "value": "gcs"},
        {"name": "GCS_BUCKET_NAME", "value": BUCKET},
        {"name": "FIRESTORE_DATABASE", "value": "(default)"},
        {"name": "DEFAULT_INSTITUTION_ID", "value": "ITI-DEMO-01"},
    ]
    service_spec = {
        "ingress": "INGRESS_TRAFFIC_ALL",
        "template": {
            "serviceAccount": SA_EMAIL,
            "timeout": "900s",
            "maxInstanceRequestConcurrency": 10,
            "scaling": {"minInstanceCount": 0, "maxInstanceCount": 1},
            "containers": [
                {
                    "image": IMAGE_URI,
                    "ports": [{"containerPort": 8080}],
                    "env": env_list,
                    "resources": {"limits": {"cpu": "1", "memory": "1Gi"}},
                }
            ],
        },
    }

    st, existing = req("GET", f"{cr_base}/{SERVICE}")
    if st == 200:
        st, cop = req("PATCH", f"{cr_base}/{SERVICE}", service_spec)
        print(f"CLOUDRUN_UPDATE_HTTP: {st}", flush=True)
    else:
        st, cop = req("POST", f"{cr_base}?serviceId={SERVICE}", service_spec)
        print(f"CLOUDRUN_CREATE_HTTP: {st}", flush=True)

    if st not in {200, 201}:
        print("CLOUDRUN_ERR:", str(cop)[:500], flush=True)
        return 1

    op_name = cop.get("name")
    service_url = None
    if op_name:
        for _ in range(40):
            time.sleep(3)
            _, od = req("GET", f"https://run.googleapis.com/v2/{op_name}")
            if od.get("done"):
                if "error" in od:
                    print("CLOUDRUN_DEPLOY_ERROR:", od["error"], flush=True)
                    return 1
                service_url = od.get("response", {}).get("uri")
                print(f"CLOUDRUN_DEPLOYED_URL: {service_url}", flush=True)
                print(f"CLOUDRUN_REVISION: {od.get('response', {}).get('latestReadyRevision')}", flush=True)
                break

    if not service_url:
        _, svc = req("GET", f"{cr_base}/{SERVICE}")
        service_url = svc.get("uri")
        print(f"CLOUDRUN_URL: {service_url}", flush=True)

    # 5. Allow public HTTPS access to the application shell (protected APIs enforce Firebase Auth)
    iam_url = f"{cr_base}/{SERVICE}:setIamPolicy"
    st, _ = req("POST", iam_url, {
        "policy": {
            "bindings": [{"role": "roles/run.invoker", "members": ["allUsers"]}]
        }
    })
    print(f"CLOUDRUN_PUBLIC_SHELL_IAM_HTTP: {st}", flush=True)

    # 6. Add Cloud Run hostname to Firebase Authorized Domains
    if service_url:
        hostname = urllib.parse.urlparse(service_url).hostname
        st, fcfg = req("GET", f"https://identitytoolkit.googleapis.com/admin/v2/projects/{PROJECT}/config")
        if st == 200 and hostname:
            domains = list(fcfg.get("authorizedDomains", []))
            if hostname not in domains:
                domains.append(hostname)
                dst, _ = req(
                    "PATCH",
                    f"https://identitytoolkit.googleapis.com/admin/v2/projects/{PROJECT}/config?updateMask=authorizedDomains",
                    {"authorizedDomains": domains},
                )
                print(f"FIREBASE_AUTH_DOMAIN_ADDED: {hostname} (HTTP {dst})", flush=True)
            else:
                print(f"FIREBASE_AUTH_DOMAIN_EXISTS: {hostname}", flush=True)

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
