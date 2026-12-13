# VoxFuture

**Multilingual, Action-Oriented Voice Agent for Employment Service Intake**  
*Build with Google Gemini Hackathon Submission*

- **Live Prototype URL:** [https://voxfuture-qogjq2v44a-uc.a.run.app](https://voxfuture-qogjq2v44a-uc.a.run.app)
- **Cloud Run Revision:** `voxfuture-00002-trv` (`us-central1`)
- **Verified Production Case Evidence:** `VFX-2026-90E57195` (`CASE_VERIFIED`)

## Problem Statement
Vocational training institutes and placement centres serve candidates who speak Hindi, English, and mixed regional languages. Manual intake forms create bottlenecks, incomplete records, and inconsistent documentation checks. VoxFuture streamlines intake into a guided, multilingual voice interview backed by deterministic policy validation, document evidence comparison, and mandatory human officer approval.

## Target Users & Mandatory Workflow
- **Candidates** (vocational graduates & trainees using English or हिन्दी)
- **Human Placement Officers** (authenticated institutional reviewers)

```text
Candidate Consent
  → Gemini Live Voice Interview (Vertex AI gemini-3.8-live, EN / HI)
  → Structured Information Extraction (Function Calling)
  → Document Evidence Upload & Conflict Detection (PDF / PNG / JPEG)
  → Deterministic Validation & 3-Route Service Routing
  → Version-Bound Candidate Confirmation
  → Authenticated Human Officer Approval (Approve / Return / Reject)
  → Transactional Firestore Case Registration
  → Verified Case ID (VFX-YYYY-XXXXXXXX) + Audit Trail
```

### Core Policy Principles
- **No candidate priority scoring or ranking.**
- **Exactly three service routes:**
  - `PLACEMENT_READINESS_ASSESSMENT`
  - `DOCUMENT_ASSISTANCE` (permitted when supporting documents are missing or pending)
  - `CREDENTIAL_REVIEW` (takes precedence whenever conflicting evidence exists)
- **Human-in-the-loop enforced server-side:** AI tools and agents cannot confirm, approve, reject, return, or commit cases.
- **No certificate authenticity or hiring eligibility claims.**

## Architecture & Google Cloud Integrations
- **Single-Service Cloud Run (`voxfuture`):** Serves both the compiled React/TypeScript Material 3 SPA and the FastAPI REST/WebSocket backend under one HTTPS/WSS origin, attached to least-privilege runtime service account `voxfuture-runner@gen-lang-client-0089379284.iam.gserviceaccount.com` (zero service account keys).
- **Vertex AI Gemini Live (`gemini-3.8-live`):** Bidirectional native audio streaming over `BidiGenerateContent` WebSocket using Application Default Credentials (ADC) — `16 kHz` PCM16 mono input via browser `AudioWorkletNode`, `24 kHz` PCM16 mono streaming playback with instant interruption cancellation (`stopAndFlush()`), live transcription, and typed function calls (`update_candidate_intake_draft`, `request_candidate_confirmation`).
- **Cloud Firestore Native Mode (`(default)`, `us-central1`):** Transactional, idempotent case commitment (`@firestore.transactional` + `session_case_locks`), draft revision history, and append-only audit logs. Least-privilege [firestore.rules](firestore.rules) deployed (default-deny; direct client writes blocked).
- **Private Cloud Storage (`voxfuture-intake-docs-0089379284`, `us-central1`):** Uniform Bucket-Level Access and Public Access Prevention enforced. Validates MIME type, magic bytes, encrypted PDF rejection, 10 MB / 10-page limits, and SHA-256 duplicate detection.
- **Firebase Authentication:** Email/Password sign-in with server-managed custom claims (`role`, `institution_id`). Frontend attaches `Authorization: Bearer <idToken>` to HTTP requests and sends a first-frame `{"type":"auth","token":"..."}` JSON payload over WSS (never in URL query parameters or logs).
- **Google ADK Officer Assistant (`LOCAL ADK ONLY`):** [officer_adk_agent.py](backend/app/services/officer_adk_agent.py) exposes 6 read-only officer-assistance tools enforcing role & institution isolation with zero write/approval tools. Live-verified against Firestore case `VFX-2026-90E57195`.

## Gemini Enterprise Status (Honest Disclosure)
`discoveryengine.googleapis.com` is disabled / not entitled (`HTTP 403`) on project `gen-lang-client-0089379284`. VoxFuture does **not** claim a live Gemini Enterprise deployment; the read-only ADK officer agent is preserved locally with registration instructions in [deploy/GEMINI_ENTERPRISE.md](deploy/GEMINI_ENTERPRISE.md).

## Verified Test & Production Results (2026-12-13)
- **Backend regression suite (`python -m pytest -v`):** **`25 passed, 5 warnings`**
  - Covers health, consent gating (`4403`), PCM16 audio framing, Hindi/English extraction, deduplication, interruption, explicit provider selection & no silent mock fallback, 3-route deterministic policy, conflict precedence, stale confirmation/approval (`409`), RBAC & AI approval blocking (`403`), concurrent atomic commit idempotency, SQLite restart persistence, PDF extraction, prompt-injection defense, ADK read-only isolation, and production guardrails.
- **Frontend production build (`npm.cmd run build`):** `tsc -b` + Vite build passed (`54 modules`).
- **Live Cloud Run production verification:**
  - `GET /` (`200 text/html`), `GET /api/v1/live/status` (`200 vertex_ai / gemini-3.8-live`)
  - Unauthenticated & `X-Dev-Token` requests rejected (`401`)
  - Real Firebase Auth → Firestore → Approve → Commit → Read-back: **`VFX-2026-90E57195` (`CASE_VERIFIED`)**
  - Production WSS first-frame auth: `type: ready`, `provider: vertex_ai`, `model: gemini-3.8-live`

## Local Setup

### Prerequisites
- Python `3.12+`, Node.js `22+` / `npm`
- Google Cloud ADC (`gcloud auth application-default login`) for live Vertex AI / Firestore / GCS

### Backend
```powershell
cd backend
python -m pip install -r requirements.txt -r requirements-dev.txt
copy .env.example .env
python -m uvicorn app.main:app --host 127.0.0.1 --port 8000 --reload
```

### Frontend
```powershell
cd frontend
npm.cmd install
copy .env.example .env
npm.cmd run dev
```

### Run Automated Tests
```powershell
cd backend
python -m pytest -v
```

## Security Architecture & Known Limitations
- **Production fail-closed guardrails:** When `APP_ENV=production`, VoxFuture strictly rejects mock Gemini transport, `X-Dev-Token` test auth, SQLite fallback, and local document storage fallback.
- **Credentials & demo accounts:** No API keys, service account keys, ADC files, or demo account passwords are committed to this repository. Synthetic judge demo credentials are shared privately outside source control.
- **Document evidence:** Machine-readable synthetic PDFs use the local deterministic parser; image-based extraction returns explicit `extraction_unavailable` until multimodal image extraction is explicitly enabled. Filtering suspicious document text is defense-in-depth, not complete prompt-injection immunity.
- **Single-instance prototype scaling:** Cloud Run is configured with `maxScale=1` because active WebSocket voice session state is held in-process.
- **Note on `/healthz`:** Cloud Run's front-end proxy reserves `/healthz`; use `/api/v1/health` for public health checks.
- **Demo data notice:** All fixtures in `backend/fixtures/` are marked `SYNTHETIC DEMO - NOT A REAL CERTIFICATE`.

## Deployment & Docs
- [Dockerfile](Dockerfile) & [Cloud Run Deployment Guide](deploy/DEPLOYMENT.md)
- [Cloud Setup Checklist](CLOUD_SETUP_CHECKLIST.md)
- [Development Tracker](DEV_TRACKER.md)
- [Gemini Enterprise Guide](deploy/GEMINI_ENTERPRISE.md)

## License
No license file has been added pending repository owner approval.
