"""Configure Firebase Email/Password auth & register VoxFuture Web App via ADC.

Writes public Firebase web config to frontend/.env (gitignored).
Never prints API keys, tokens, or passwords. Never creates service account keys.
"""

from __future__ import annotations

import json
import time
import urllib.error
import urllib.request
from pathlib import Path

import google.auth
from google.auth.transport.requests import Request

PROJECT = "gen-lang-client-0089379284"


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

    # 1. Enable Email/Password in Identity Toolkit
    st, cfg = req(
        "PATCH",
        f"https://identitytoolkit.googleapis.com/admin/v2/projects/{PROJECT}/config?updateMask=signIn.email",
        {"signIn": {"email": {"enabled": True, "passwordRequired": True}}},
    )
    print(
        "EMAIL_PASSWORD_ENABLE_HTTP:",
        st,
        "enabled=",
        cfg.get("signIn", {}).get("email", {}).get("enabled"),
        flush=True,
    )
    if st not in {200, 201}:
        print("EMAIL_ENABLE_DETAIL:", str(cfg)[:300], flush=True)

    # 2. Reuse or create Firebase Web App
    st, apps = req("GET", f"https://firebase.googleapis.com/v1beta1/projects/{PROJECT}/webApps")
    existing = apps.get("apps", []) if st == 200 else []
    app_id = None
    if existing:
        app_id = existing[0]["appId"]
        print("WEBAPP_REUSED:", existing[0].get("displayName"), app_id, flush=True)
    else:
        st, created = req(
            "POST",
            f"https://firebase.googleapis.com/v1beta1/projects/{PROJECT}/webApps",
            {"displayName": "VoxFuture Web"},
        )
        print("WEBAPP_CREATE_HTTP:", st, flush=True)
        if st == 200 and "name" in created:
            op_name = created["name"]
            for _ in range(20):
                time.sleep(1.5)
                _, od = req("GET", f"https://firebase.googleapis.com/v1beta1/{op_name}")
                if od.get("done"):
                    app_id = od.get("response", {}).get("appId")
                    print("WEBAPP_CREATED:", app_id, flush=True)
                    break
        else:
            print("WEBAPP_CREATE_RESP:", str(created)[:300], flush=True)

    if app_id:
        st, wcfg = req(
            "GET",
            f"https://firebase.googleapis.com/v1beta1/projects/{PROJECT}/webApps/{app_id}/config",
        )
        print("WEBAPP_CONFIG_HTTP:", st, flush=True)
        if st == 200:
            fe_env = Path(__file__).resolve().parents[2] / "frontend" / ".env"
            lines = [
                f"VITE_FIREBASE_API_KEY={wcfg.get('apiKey', '')}",
                f"VITE_FIREBASE_AUTH_DOMAIN={wcfg.get('authDomain', '')}",
                f"VITE_FIREBASE_PROJECT_ID={wcfg.get('projectId', PROJECT)}",
                f"VITE_FIREBASE_APP_ID={wcfg.get('appId', app_id)}",
            ]
            fe_env.write_text("\n".join(lines) + "\n", encoding="utf-8")
            print(f"WROTE {fe_env.name} (public Firebase web config; values redacted)", flush=True)

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
