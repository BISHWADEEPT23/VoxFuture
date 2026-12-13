# VoxFuture Cloud Setup Checklist (Do Not Activate Paid Services Without Approval)

## 1. Local Tooling & Auth (Verified 2026-12-13)
- [ ] Install **Google Cloud CLI** (`https://cloud.google.com/sdk/docs/install#windows`) — currently **MISSING**
- [ ] Install **Docker Desktop** (for local container smoke test) — currently **MISSING**
- [x] **GitHub CLI (`gh`)** found (`C:\Program Files\GitHub CLI\gh.exe`)
- [x] **Firebase CLI (`firebase.cmd`)** found (`C:\Users\bethm\AppData\Roaming\npm\firebase.ps1`)
- [x] **Git** found (`C:\Program Files\Git\cmd\git.exe`) — repo not initialized yet
- [ ] Run `gcloud init` and `gcloud auth application-default login` (ADC currently **MISSING**)
- [ ] Resolve project ID from known project number `546391720025`:
  ```powershell
  gcloud projects list --filter="projectNumber=546391720025" --format="value(projectId)"
  ```
- [ ] Verify billing account & promotional credit balance in Cloud Console

## 2. Gemini Live / Vertex AI
- [ ] Resolve AI Studio prepayment credit (`APIError 1011`) **OR** switch to Vertex AI:
  ```env
  GOOGLE_GENAI_USE_VERTEXAI=true
  GOOGLE_CLOUD_PROJECT=<project-id>
  GOOGLE_CLOUD_LOCATION=us-central1
  GEMINI_LIVE_MODEL=gemini-3.8-live
  ```
- [ ] Run `python backend/scripts/verify_gemini_live.py` once (stops early on `1011`)

## 3. Firestore & Firebase Auth (DEV-07I Updated)
- [x] Install `google-cloud-firestore 2.34.3`, `google-cloud-storage 3.18.1`, `firebase-admin`
- [x] Enable `firestore.googleapis.com`, `firebase.googleapis.com`, `identitytoolkit.googleapis.com`
- [x] Create `(default)` Firestore Native Mode DB in `us-central1`
- [x] Attach Firebase to `gen-lang-client-0089379284`
- [x] Verify live Firestore transactional commit & restart read-back (`VFX-2026-99EB2E5C`)
- [ ] Enable Email/Password provider & wire browser Firebase sign-in tokens for production UI
- [ ] Configure officer custom claims (`role: "officer"`, `institution_id: "<id>"`)

## 4. Cloud Storage (Private Documents — DEV-07I Completed)
- [x] Create private bucket `voxfuture-intake-docs-0089379284` in `us-central1` (`UBLA=True`, `publicAccessPrevention=enforced`)
- [x] Verify private upload & SHA-256 read-back via `GCSDocumentStorage` (`doc-6779e3f16d`, `919 bytes`)

## 5. Cloud Run Deployment
- [ ] Add backend `Dockerfile` & frontend static hosting config
- [ ] Deploy with `APP_ENV=production`, `ALLOW_MOCK_TRANSPORT=false`, `ALLOW_TEST_AUTH=false`, `STORAGE_MODE=firestore`, `DOC_STORAGE_MODE=gcs`
- [ ] Mount secrets via **Secret Manager** (never bake `.env` into images)

## 6. Gemini Enterprise Integration
- [ ] Verify account eligibility and scope a minimal read-only grounding or officer-assist connector after core Cloud Run deployment is live.
