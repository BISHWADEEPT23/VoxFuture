# VoxFuture Development Tracker

**Target Deadline:** 13 December 2026, 11:59 PM IST  
**Current Phase:** DEV-08A Complete — **LIVE ON GOOGLE CLOUD RUN!** (`https://voxfuture-qogjq2v44a-uc.a.run.app`, `VFX-2026-90E57195`, real Firebase Auth + WSS + Firestore + private GCS)

## DEV-01 Environment Audit (2026-12-13)

| Item | Status | Observed Version / Details |
| --- | --- | --- |
| Workspace | Clean | `c:\Users\bethm\OneDrive\Desktop\VoxFuture` was empty; preserved cleanly |
| Python | Ready | `3.12.10` (`C:\Users\bethm\AppData\Local\Programs\Python\Python312\python.exe`) |
| Node.js | Ready | `v24.21.0` |
| npm | Ready | `11.19.0` (use `npm.cmd` due to PowerShell script execution policy) |
| Git | Ready | `2.55.0.windows.4` |
| Google Gen AI SDK | Ready | `google-genai 2.18.0` |
| Google ADK | Ready | `google-adk 2.6.3` |
| FastAPI / Uvicorn | Ready | `fastapi 0.141.1`, `uvicorn 0.52.3`, `pydantic 2.13.4` |
| Support Libs | Ready | `google-auth 2.56.3`, `httpx 0.28.1`, `websockets 15.0.1`, `python-dotenv 1.2.2`, `pytest 9.1.1` |
| `google-cloud-firestore` | Pending | Not yet installed in Python environment (listed in `backend/requirements.txt`) |
| `gcloud` CLI | Blocked | Not installed / not on PATH |
| `agy` CLI | Info | Not on PATH |
| GCP Auth / ADC | Blocked | `application_default_credentials.json` missing; no `GOOGLE_API_KEY` / `GEMINI_API_KEY` / `GOOGLE_CLOUD_PROJECT` env vars set |
| Billing / Enabled APIs | Blocked | Cannot verify until `gcloud` CLI is installed and authenticated |
| Cloud Run / Storage / Vertex / Firestore | Blocked | Cannot probe live GCP project until auth & project ID are configured |

## DEV-01 Checklist

- [x] Inspect workspace and preserve existing work
- [x] Check Python, Node.js, npm, Git, gcloud, Google Gen AI SDK, ADK, agy versions
- [x] Research official Google release notes & verify Gemini Live model IDs (`gemini-4-live`, `gemini-4-live-translate`, `gemini-3.8-live`, `gemini-live-2.5-flash-native-audio`)
- [x] Check Google Cloud auth, project, billing, and API availability (recorded blockers cleanly)
- [x] Select stable, compatible dependencies
- [x] Initialize React, TypeScript, FastAPI, and Firestore project structure
- [x] Create secure configuration (`.env.example`, `.gitignore`, `firestore.rules`), `README.md`, and `DEV_TRACKER.md`
- [x] Implement backend `/api/v1/health` endpoint and frontend connectivity test
- [x] Execute smoke tests (`pytest`: 2 passed; frontend `tsc -b && vite build`: succeeded in 4.94s)

## DEV-01 Smoke Test Results (2026-12-13)

- **Backend (`python -m pytest`):** `2 passed, 1 warning in 3.75s` (fixed `ModuleNotFoundError` guard in `firestore_client.py` when `google.cloud` is not installed).
- **Frontend (`npm.cmd run build`):** `tsc -b` passed cleanly; Vite production bundle built (`dist/assets/index-BTTQgJCY.js`, `227.19 kB`).

## DEV-02 Checkpoint Report (2026-12-13)

### Dependencies & Compatibility
- Retained `google-genai 2.18.0` and `google-adk 2.6.3` (no unnecessary upgrades).
- Confirmed `google-genai 2.18.0` exposes `LiveConnectConfig` (`response_modalities`, `speech_config`, `system_instruction`, `tools`, `input_audio_transcription`, `output_audio_transcription`, `realtime_input_config`, `session_resumption`, `context_window_compression`), `LiveClientRealtimeInput`, `LiveClientToolResponse`, `LiveClientContent`, `Blob`, and `AudioTranscriptionConfig`.
- `google-cloud-firestore` remains pending in `backend/requirements.txt` until live Firestore / emulator phase.
- Zero new npm packages added; frontend uses native Web Audio API (`AudioWorkletNode`, `AudioContext`).

### Files Created / Modified
- **Backend (new):**
  - `backend/app/models/intake.py` — Typed `CandidateIntakeDraft`, `IntakeDraftPatch`, `ConsentStatus`, `IntakeSession`, `LiveStatusResponse`.
  - `backend/app/services/intake_store.py` — Thread-safe in-memory session store, strict consent enforcement, idempotency deduplication, audit log.
  - `backend/app/services/live_tools.py` — Typed `FunctionDeclaration` schemas (`update_candidate_intake_draft`, `request_candidate_confirmation`), Hindi/English system instructions, executor.
  - `backend/app/services/voice_engine.py` — `GeminiLiveTransport` (`client.aio.live.connect`) and explicitly labelled `MockVoiceTransport` (`16 kHz` PCM16 mono in / `24 kHz` PCM16 mono out).
  - `backend/app/api/routes/live.py` — `/api/v1/live/status`, `/api/v1/sessions`, `/api/v1/sessions/{id}/draft`, `/api/v1/sessions/{id}/end`, and `WS /api/v1/live/ws/{id}`.
  - `backend/tests/test_live_dev02.py` — DEV-02 contract, consent, extraction, correction, idempotency, interruption, and termination tests.
- **Backend (modified):**
  - `backend/app/api/router.py` — Mounted `live_router` under `/api/v1`.
- **Frontend (new):**
  - `frontend/public/pcm-capture-processor.js` — `AudioWorkletProcessor` downsampling to `16 kHz` PCM16 mono + RMS VAD.
  - `frontend/src/types/intake.ts` — Typed intake & live status interfaces.
  - `frontend/src/utils/audio.ts` — Base64/PCM16 helpers, `Pcm24kPlayer` (24 kHz with `stopAndFlush()` cancellation), `MicCaptureController`.
  - `frontend/src/components/ConsentScreen.tsx` — Bilingual consent screen blocking interview initiation until explicit consent checkbox is checked.
  - `frontend/src/components/IntakePanel.tsx` — Editable candidate intake draft panel with source badges (`voice_agent` / `user_edit`).
  - `frontend/src/components/VoiceInterviewScreen.tsx` — Voice interview console with live/mock banner, state indicators, mic/VAD meter, interrupt button, live transcript, text fallback, session timer, reconnect, and end interview control.
- **Frontend (modified):**
  - `frontend/src/services/api.ts`, `frontend/src/App.tsx`, `frontend/src/index.css`.

### Live vs Simulated Functionality
- **Implemented for Live Gemini:** `GeminiLiveTransport` uses `google-genai` `client.aio.live.connect` with configurable `GEMINI_LIVE_MODEL` (default `gemini-4-live`), pauses audio during tool responses (avoids WS `1008`), forwards `input_audio_transcription` / `output_audio_transcription`, handles `interrupted`, and tracks first-audio latency & token usage.
- **Currently Active Locally:** `MockVoiceTransport` (explicitly labelled `MOCK MODE` in UI and API responses) because no `GEMINI_API_KEY`, `GOOGLE_API_KEY`, `GOOGLE_CLOUD_PROJECT`, or ADC credentials are configured in this environment.
- **Not Yet Verified Against Live Account:** Account-level access to `gemini-4-live` / Vertex AI `gemini-3.8-live`, real Gemini speech-to-speech latency, and live Firestore/Cloud Run/Storage/billing.

### Authentication & Cloud Blockers
- `GEMINI_API_KEY` / `GOOGLE_API_KEY`: **UNSET**
- `GOOGLE_CLOUD_PROJECT` / `GOOGLE_APPLICATION_CREDENTIALS` / `GOOGLE_GENAI_USE_VERTEXAI`: **UNSET**
- `gcloud` CLI: **Not installed / not on PATH**
- Windows setup for `gcloud`: install via Google Cloud SDK installer (`https://cloud.google.com/sdk/docs/install#windows`), then run `gcloud init` and `gcloud auth application-default login`.

### DEV-02 Test Results (2026-12-13)
- **Backend (`python -m pytest -v`):** `6 passed, 1 warning in 10.51s`
  - Consent enforcement (WS rejected with `consent_required` / `4403`) — **PASS**
  - Credential protection / mock labelling (`/api/v1/live/status`) — **PASS**
  - WebSocket connectivity & PCM16 24 kHz audio output decoding (`mock`) — **PASS**
  - PCM16 16 kHz audio input acceptance — **PASS**
  - Hindi/Hinglish & English structured extraction (`update_candidate_intake_draft`) — **PASS**
  - Duplicate event deduplication (`client_event_id`) — **PASS**
  - Correction handling (`Electrician` → `Plumber`) — **PASS**
  - Interruption / playback cancellation event (`interrupted`) — **PASS**
  - Manual draft edits (`PATCH /api/v1/sessions/{id}/draft`) & session termination — **PASS**
  - DEV-01 regression tests (`test_health.py`) — **PASS**
- **Frontend (`npm.cmd run build`):** `tsc -b` passed; Vite built cleanly (`35 modules`, `dist/assets/index-5YV2HNyd.js` `249.22 kB`, `11.09s`).
- **Live Gemini Live Auth Test:** **BLOCKED** (no credentials configured).

### Known Limitations & DEV-03 Readiness
- Local sessions are in-memory (DEV-02 scope; final Firestore case registration & human officer approval intentionally excluded until DEV-04/DEV-05).
- Real microphone AudioWorklet capture and barge-in cancellation should be interactively tested in a browser with a live microphone once `GEMINI_API_KEY` is added to local `backend/.env`.
- **Ready for DEV-03** (deterministic validation + service routing engine), while live Gemini testing runs as soon as `GEMINI_API_KEY` is configured locally.

## DEV-02B Live Authentication Check (2026-12-13)

- **Credential presence check (values never printed):**
  - `.env`, `backend/.env`, `frontend/.env`: **MISSING**
  - Process env vars (`GEMINI_API_KEY`, `GOOGLE_API_KEY`, `GOOGLE_CLOUD_PROJECT`, `GOOGLE_APPLICATION_CREDENTIALS`, `GOOGLE_GENAI_USE_VERTEXAI`): **UNSET**
- **Live Gemini Live steps (2–9):** **BLOCKED** pending valid Gemini API key or Vertex AI credentials. No live results fabricated.
- **Production mock-fallback guardrail (completed & verified):**
  - Added `allow_mock_transport` and `is_production` to `backend/app/core/config.py`.
  - Added `AuthConfigurationError` in `backend/app/services/voice_engine.py`: when `APP_ENV=production` or `ALLOW_MOCK_TRANSPORT=false`, missing credentials raise instead of silently switching to `MockVoiceTransport`.
  - Updated `backend/app/api/routes/live.py` to return HTTP `503` on `/live/status` and `/sessions`, and close WebSocket with code `4401` (`auth_configuration_required`) if unauthenticated in production.
  - Added ready-to-run live probe script `backend/scripts/verify_gemini_live.py` to test `gemini-4-live`, `gemini-live-2.5-flash-native-audio`, and `gemini-3.8-live` as soon as `backend/.env` is populated.
- **Regression test results (`python -m pytest -v`):** **`7 passed, 1 warning in 3.20s`** (including new `test_production_never_falls_back_to_mock_mode`).
- **DEV-03 status:** Held until live authentication is validated per DEV-02B instructions ("Once live authentication is validated, immediately proceed with DEV-03").

## DEV-02B Authentication Update (2026-12-13)

- **Gemini API Key Authentication:** **PASS** — API key authentication and model listing succeeded.
- **Gemini Live Billing Status:** **BLOCKED** — All three Live model probes returned `APIError 1011: prepayment credits depleted`. This is a **billing/credit blocker**, not an established SDK or model compatibility defect.
- **No paid services activated** and **no repeated billable probes executed**.
- **Separate Verified Official Live Model IDs:**
  - **Gemini Developer API (AI Studio):** `gemini-4-live`, `gemini-4-live-translate`
  - **Vertex AI (alternative):** `gemini-3.8-live`, `gemini-live-2.5-flash-native-audio`
- **Alternative Vertex AI Prep:** Updated `backend/.env.example` and `backend/scripts/verify_gemini_live.py` with clean separation between Developer API vs Vertex AI modes and early exit on `APIError 1011`.
- **Voice Engine:** All existing DEV-02 `GeminiLiveTransport` functionality preserved; explicitly labelled `MockVoiceTransport` retained for local development.

## DEV-03 Deterministic Validation & Service Routing (2026-12-13)

### Files Created / Modified
- **Backend (new):**
  - `backend/app/models/validation.py` — `ValidationIssue`, `ValidationReport`, `RoutingDecision`, `SessionEvaluationResponse`, `ConfirmDraftRequest`.
  - `backend/app/services/validation_engine.py` — Pure deterministic validation (`dev03-v1.0`, zero LLM calls, bilingual EN/HI messages, consent hard gate, name/qualification/trade/year/certificate/service rules).
  - `backend/app/services/routing_engine.py` — Pure deterministic routing (`dev03-v1.0`, zero LLM calls, queue mapping, priority scoring, `document_verification_hold` for missing/pending certificates, required documents & next actions).
  - `backend/app/api/routes/routing.py` — `GET /api/v1/sessions/{id}/evaluate`, `POST .../validate`, `POST .../route`, and `POST .../confirm` (returns `422` until deterministic validation passes; resets confirmation on subsequent field edit).
  - `backend/tests/test_validation_routing_dev03.py` — 4 unit & API tests covering invalid/unconsented drafts, high-priority placement routing, pending certificate hold, confirmation gating, and confirmation reset on edit.
- **Backend (modified):**
  - `backend/app/api/router.py` — Mounted `routing_router`.
  - `backend/tests/test_live_dev02.py` — Explicitly isolated mock-transport test via `dependency_overrides` + `monkeypatch` so automated tests never trigger billable live Gemini calls when `backend/.env` contains a real key.
- **Frontend (new):**
  - `frontend/src/types/validation.ts` — Typed validation & routing interfaces.
  - `frontend/src/components/ValidationRoutingPanel.tsx` — Bilingual validation issues, primary/secondary routing queues, priority badge, required documents list, and gated **Confirm Validated Draft** button.
- **Frontend (modified):**
  - `frontend/src/services/api.ts`, `frontend/src/components/VoiceInterviewScreen.tsx`, `frontend/src/index.css`.

### Test Results (2026-12-13)
- **Backend (`python -m pytest -v`):** **`11 passed, 1 warning in 4.54s`** (`test_health.py` 2, `test_live_dev02.py` 5, `test_validation_routing_dev03.py` 4).
- **Frontend (`npm.cmd run build`):** **`tsc -b` passed; Vite built in `3.90s`** (`36 modules`, `dist/assets/index-BxTydH9w.js` `254.49 kB`).
- **Billable API calls made during tests:** **0**.

### Readiness for DEV-04
- Ready for **DEV-04**: Authenticated human placement officer approval console + explicit candidate-to-officer handoff (still gated before Firestore case registration in DEV-05).

## DEV-04 Persistent Workflow & Authenticated Human Approval (2026-12-13)

### DEV-03 Scope Deviations Corrected
- **Removed candidate priority scoring/ranking** from backend schemas, routing engine, and frontend UI.
- **Enforced exactly three service routes:**
  - `PLACEMENT_READINESS_ASSESSMENT`
  - `DOCUMENT_ASSISTANCE`
  - `CREDENTIAL_REVIEW`
- **Conflicting evidence takes precedence** over missing information (`detect_evidence_conflicts` → `CREDENTIAL_REVIEW`).
- **Missing/pending documents permit confirmation** for `DOCUMENT_ASSISTANCE` referral; only missing consent or essential identity fields (`candidate_name`, `qualification`, `trade_or_specialization`) block progression.
- **No certificate authenticity or hiring eligibility claims** anywhere in routing rationale or UI.

### Architecture & Files Created / Modified
- **Backend (new):**
  - `backend/app/core/auth.py` — Separate candidate, officer, admin, and `ai_agent` auth (`X-Dev-Token` in local dev only; Firebase ID token path in prod; rejects dev tokens in prod; AI agents strictly blocked from approval/commitment).
  - `backend/app/repositories/base.py` — `IntakeRepository` ABC & `StorageConfigurationError`.
  - `backend/app/repositories/sqlite_repo.py` — Persistent SQLite repository (WAL mode, `BEGIN IMMEDIATE` atomic commit, `UNIQUE(session_id)` & `idempotency_key`, read-back verification, draft versions, officer decisions, append-only audit events).
  - `backend/app/repositories/firestore_repo.py` — Production Firestore repository (`@firestore.transactional`, no silent fallback).
  - `backend/app/repositories/factory.py` — Explicit `STORAGE_MODE` factory rejecting SQLite in production.
  - `backend/app/services/workflow_state.py` — Server-enforced state machine (`CONSENT_REQUIRED` → `INTAKE_IN_PROGRESS` → `VALIDATED` → `SERVICE_ROUTED` → `CANDIDATE_CONFIRMED` → `PENDING_OFFICER_APPROVAL` → `OFFICER_APPROVED` → `CASE_COMMITTED` → `CASE_VERIFIED`, plus `CORRECTION_REQUIRED`, `OFFICER_REJECTED`, `CANCELLED`, `COMMIT_FAILED`).
  - `backend/app/api/routes/workflow.py` — `/request-review`, `/officer/reviews/pending`, `/officer/reviews/{id}`, `/officer/reviews/{id}/decision`, `/officer/reviews/{id}/commit`, `/cases/{case_id}`, `/sessions/{id}/audit`.
  - `backend/tests/test_workflow_dev04.py` — End-to-end workflow, idempotency, 4-thread concurrent commit, SQLite restart persistence, RBAC, AI approval block, reject/return with mandatory reason, stale approval, and production config rejection tests.
- **Backend (modified):**
  - `backend/app/core/config.py`, `backend/app/models/intake.py`, `backend/app/models/validation.py`, `backend/app/services/validation_engine.py`, `backend/app/services/routing_engine.py`, `backend/app/services/intake_store.py`, `backend/app/api/routes/live.py`, `backend/app/api/routes/routing.py`, `backend/app/api/router.py`, `backend/tests/test_validation_routing_dev03.py`.
- **Frontend (new):**
  - `frontend/src/components/OfficerConsoleScreen.tsx` — Pending review queue, evidence/routing view, Approve/Return/Reject with mandatory reason, atomic Commit Approved Case button showing verified `VFX-...` case ID, and audit history.
- **Frontend (modified):**
  - `frontend/src/types/validation.ts`, `frontend/src/services/api.ts`, `frontend/src/components/ValidationRoutingPanel.tsx`, `frontend/src/components/VoiceInterviewScreen.tsx`, `frontend/src/App.tsx`.

### Storage & Auth Modes
- **Local dev (currently active):** `STORAGE_MODE=sqlite` (`backend/data/voxfuture.db`) + `ALLOW_TEST_AUTH=true` (`X-Dev-Token`, explicitly labelled **DEV TEST AUTH** in UI) + `ALLOW_MOCK_TRANSPORT=true` (**MOCK MODE**).
- **Production (enforced by code & tested):** Strictly requires `STORAGE_MODE=firestore`, Firebase ID tokens (`ALLOW_TEST_AUTH=false`), and live Gemini/Vertex credentials (`ALLOW_MOCK_TRANSPORT=false`). Zero silent fallbacks.

### Test Results (2026-12-13)
- **Backend (`python -m pytest -v`):** **`17 passed, 1 warning in 17.51s`**
  - `test_health.py`: 2 passed
  - `test_live_dev02.py`: 5 passed
  - `test_validation_routing_dev03.py`: 5 passed (3-route spec, conflict precedence, missing docs allow `DOCUMENT_ASSISTANCE`, stale confirmation `409`, edit resets confirmation)
  - `test_workflow_dev04.py`: 5 passed (full workflow + `VFX-...` verified case ID, 4x concurrent commit idempotency, SQLite restart persistence, document/conflict routes, RBAC & AI approval `403`, reject/return mandatory reason & stale approval `409`, production rejects SQLite & dev auth)
- **Frontend (`npm.cmd run build`):** **`tsc -b` passed; Vite built in `7.45s`** (`37 modules`, `dist/assets/index-CWVjyHke.js` `262.88 kB`).
- **Billable Gemini API calls made during tests:** **0**.

### Live vs Simulated & Remaining Blockers
- **Verified locally:** SQLite persistence across restarts, atomic transactions, idempotent `VFX-...` case IDs, server-side RBAC, state machine, bilingual UI, Officer Console.
- **Still simulated / blocked:** Live Gemini Live (`APIError 1011: prepayment credits depleted`), live Cloud Firestore / `gcloud` CLI / Firebase Auth production token verification (not yet connected to a live GCP project).

## DEV-05 Document Evidence & Multimodal Extraction (2026-12-13)

### Files Created / Modified
- **Backend (new):**
  - `backend/app/models/documents.py` — `DocumentEvidenceRecord`, `DocumentExtractedData`, `ExtractedFieldValue`, `EvidenceComparisonItem`, `ManualEvidenceEntryRequest`.
  - `backend/app/services/document_storage.py` — `DocumentStorage` ABC, `LocalDocumentStorage` (path-traversal safe, isolated dir), `GCSDocumentStorage` (private objects, no silent production fallback).
  - `backend/app/services/document_extractor.py` — PDF/PNG/JPEG validation (10 MB, 10 pages, magic-byte signature, encrypted PDF rejection, SHA-256), local deterministic PDF parser, honest `extraction_unavailable` status for images while Gemini billing is blocked, prompt-injection defense, and side-by-side conflict engine.
  - `backend/app/api/routes/documents.py` — `POST /sessions/{id}/documents`, `GET /sessions/{id}/documents`, `GET /sessions/{id}/documents/{doc_id}/content`, `PATCH .../evidence`, `DELETE .../{doc_id}` (consent, ownership, institution isolation, duplicate `409`, automatic approval invalidation on evidence change).
  - `backend/scripts/generate_demo_fixtures.py` & `backend/fixtures/`:
    - `demo_iti_electrician_match.pdf`
    - `demo_iti_electrician_year_conflict.pdf`
    - `demo_incomplete_missing_qualification.pdf`
  - `backend/tests/test_documents_dev05.py` — 4 tests covering matching PDF, duplicate SHA-256 rejection, year conflict invalidating approval & routing to `CREDENTIAL_REVIEW`, human correction resolving conflict, incomplete PDF, unauthorized access `403`, invalid/oversized/encrypted file rejection `400`, prompt-injection resistance, and production GCS guardrail.
- **Backend (modified):**
  - `backend/app/core/config.py`, `backend/app/models/intake.py`, `backend/app/api/router.py`, `backend/app/api/routes/workflow.py`.
- **Frontend (new):**
  - `frontend/src/types/documents.ts`
  - `frontend/src/components/DocumentEvidencePanel.tsx` — Bilingual upload, extraction provenance badges, side-by-side declaration vs document comparison, conflict highlights, prompt-injection alert, manual evidence entry/correction, remove button.
- **Frontend (modified):**
  - `frontend/src/services/api.ts`, `frontend/src/types/validation.ts`, `frontend/src/components/VoiceInterviewScreen.tsx`, `frontend/src/components/OfficerConsoleScreen.tsx`.
- **Cloud Checklist:** `CLOUD_SETUP_CHECKLIST.md` (gcloud, ADC, Vertex AI, Firestore, Firebase Auth, Cloud Storage, Cloud Run, Gemini Enterprise).

### Test Results (2026-12-13)
- **Backend (`python -m pytest -v`):** **`21 passed, 1 warning in 16.10s`** (`test_documents_dev05.py` 4, `test_health.py` 2, `test_live_dev02.py` 5, `test_validation_routing_dev03.py` 5, `test_workflow_dev04.py` 5).
- **Frontend (`npm.cmd run build`):** **`tsc -b` passed; Vite built in `2.75s`** (`38 modules`, `dist/assets/index-Copq0wpp.js` `270.86 kB`).
- **Billable Gemini API calls made during tests:** **0**.

### Local vs Live Integrations & Remaining Blockers
- **Locally validated:** Full voice-to-consent-to-document-evidence-to-routing-to-confirmation-to-officer-approval-to-atomic-SQLite-`VFX-...`-case workflow.
- **Still blocked / unverified:** Gemini Live billing (`APIError 1011: prepayment credits depleted`), Gemini multimodal image extraction (paused until billing is resolved), live Cloud Firestore / GCS / Firebase Auth / Cloud Run deployment / Gemini Enterprise integration.

## DEV-06 Cloud Integration & Deployment Readiness (2026-12-13)

### 1. Environment Discovery
- `gcloud`: **MISSING** | `docker`: **MISSING** | `ADC`: **MISSING**
- `gh`: **FOUND** | `firebase`: **FOUND** (use `firebase.cmd`) | `git`: **FOUND** (repo not initialized yet)
- `backend/.env`: contains `GEMINI_API_KEY=SET`, `GEMINI_LIVE_MODEL=SET` (values never printed)
- Python cloud libs: `google-genai 2.18.0`, `google-adk 2.6.3` installed; `google-cloud-firestore`, `google-cloud-storage`, `firebase-admin` **not yet installed**
- Known project number: `546391720025` (project ID cannot be resolved locally until `gcloud` is installed and authenticated)

### 2. Cloud Run Deployment Prep (Single-Service Architecture)
- Updated `backend/app/main.py` with `/healthz` readiness probe and same-origin React SPA fallback serving (`frontend/dist` or `/app/static`).
- Created `Dockerfile` (multi-stage Node 22 + Python 3.12 non-root image, `PORT=8080`, `0.0.0.0`, WebSockets enabled, production strict env defaults).
- Created `.dockerignore`, `deploy/cloudrun-service.yaml`, `deploy/deploy-cloudrun.ps1`, `deploy/DEPLOYMENT.md`.
- **Container build status:** Not executed locally because `docker` is missing.
- **No public deployment executed** (awaiting user authorization & cloud setup).

### 3. Local Google ADK Officer-Assistance Agent (LOCAL ADK ONLY)
- Created `backend/app/services/officer_adk_agent.py` using installed `google-adk 2.6.3`.
- Exposes **read-only tools only**: `list_pending_reviews_tool`, `get_candidate_case_summary_tool`, `get_validation_results_tool`, `get_service_policy_tool`, `get_evidence_conflicts_tool`, `get_case_status_tool`.
- Enforces officer role & institution isolation; zero write/approve/reject/commit tools.
- Created `deploy/GEMINI_ENTERPRISE.md` registration guide. Clearly labelled **LOCAL ADK ONLY** (not deployed to Gemini Enterprise).

### 4. GitHub Hygiene & Secret Audit
- Hardened `.gitignore` (`backend/data/`, `*.db*`, `.env*` except `!.env.example`).
- Ran regex secret scan across all source/config/doc files (excluding `.env`, `node_modules`, `dist`, `data`, caches): **`SECRET_SCAN=CLEAN` (0 hardcoded keys/private keys)**.
- Rewrote `README.md` with full architecture, API reference, live-vs-simulated matrix, security limitations, test results, and MIT license recommendation.

### 5. Test & Build Results (2026-12-13)
- **Backend (`python -m pytest -v`):** **`24 passed, 5 warnings in 13.51s`** (0 billable Gemini calls).
  - `test_dev06_cloud_adk.py`: 3 passed (`/healthz`, ADK no-write-tool guarantee, RBAC + institution isolation)
  - `test_documents_dev05.py`: 4 passed
  - `test_health.py`: 2 passed
  - `test_live_dev02.py`: 5 passed
  - `test_validation_routing_dev03.py`: 5 passed
  - `test_workflow_dev04.py`: 5 passed
- **Frontend (`npm.cmd run build`):** **`tsc -b` passed; Vite built in `3.23s`** (`38 modules`, `dist/assets/index-Copq0wpp.js` `270.86 kB`).

### 6. Remaining Blockers & Manual Actions Required
1. Install **Google Cloud CLI** and authenticate (`gcloud init`, `gcloud auth application-default login`).
2. Resolve project ID for `546391720025` and confirm promotional credit coverage for Vertex AI.
3. Resolve **Gemini Live billing** (`APIError 1011: prepayment credits depleted`) OR authorize Vertex AI Live (`gemini-3.8-live`) on the credit-backed GCP project.
4. Install `google-cloud-firestore`, `google-cloud-storage`, `firebase-admin` when targeting live GCP.
5. Run `git init`, create public GitHub repo (via `gh`), and deploy to Cloud Run when authorized.

## DEV-07G Genuine Vertex AI Gemini Live Integration (2026-12-13)

### Configuration & Provider Architecture
- Explicit `VOICE_PROVIDER` selector (`vertex_ai` | `developer_api` | `mock` | `auto`) added to `backend/app/core/config.py`, `backend/app/models/intake.py`, `backend/app/services/voice_engine.py`, and `backend/app/api/routes/live.py`.
- Verified active config in `backend/.env` (values redacted in docs):
  - `VOICE_PROVIDER=vertex_ai`
  - `ALLOW_MOCK_TRANSPORT=false`
  - `GOOGLE_GENAI_USE_VERTEXAI=true`
  - `GOOGLE_CLOUD_PROJECT=gen-lang-client-0089379284`
  - `GOOGLE_CLOUD_LOCATION=us-central1`
  - `GEMINI_LIVE_MODEL=gemini-3.8-live`
  - Auth: Local **ADC** (`application_default_credentials.json`, never copied into repo).
- **No silent fallback to mock transport** when live connectivity fails or credentials are missing.
- Updated frontend provider badges in `App.tsx`, `ConsentScreen.tsx`, `VoiceInterviewScreen.tsx`, and `intake.ts`.
- Updated `.env.example` and `backend/.env.example`.

### Real Bug Caught & Fixed During Live Testing
- `GeminiLiveTransport._receive_loop()` originally iterated `async for response in self._session.receive():` only once, which exited after the first `turn_complete=True` frame from `gemini-3.8-live`. Wrapped it in `while not self._closed and self._session is not None:` so multi-turn audio, tool responses, and follow-up speech work reliably.

### Genuine Live Acceptance Test Results (`scripts/test_dev07g_live_acceptance.py`)
- **Provider / Model:** Vertex AI `gemini-3.8-live` (`gen-lang-client-0089379284`, `us-central1`) via ADC
- **Session ID:** `vf-06add8366746`
- **Audio received (PCM16 24 kHz mono):** **`169,924 bytes` (`3.54s`)**
- **First audio latency (from connect including ADC handshake):** **`7,569.2 ms`** *(external direct WebSocket benchmark: `0.81s`)*
- **English tool-call check (earlier probe):** `update_candidate_intake_draft` fired cleanly with all 5 English fields (`Connected in 3830.5 ms`).
- **Hindi end-to-end turn through `GeminiLiveTransport`:**
  - Live transcript: `नमस्ते! मैं VoxFuture हूँ, आपकी रोजगार...` / `धन्यवाद प्रिया शर्मा। आपकी...`
  - Tool call 1: `update_candidate_intake_draft` (`candidate_name='प्रिया शर्मा'`, `qualification='ITI'`, `trade_or_specialization='Electrician'`, `completion_year=2024`, `certificate_availability='yes'`, `requested_employment_service='job_placement'`) → `revision=2`
  - Tool call 2: `request_candidate_confirmation` (Hindi read-back summary!)
  - Persistent SQLite draft verified with all extracted fields.
  - Audible Hindi audio received **after** tool execution (`got_audio_after_tool=True`).
  - Interruption acknowledged (`saw_interrupted=True`).
  - `metrics_frames=5`, `transcripts=5`, `errors=0`.

### Regression Tests & Build
- **Backend (`python -m pytest -v`):** **`25 passed, 5 warnings in 14.30s`** (plus final re-check after `_receive_loop` fix).
- **Frontend (`npm.cmd run build`):** **`tsc -b` passed; Vite built in `2.69s`** (`38 modules`, `dist/assets/index-CI_YWlKo.js` `271.22 kB`).

### Known Limitations & Remaining Blockers
- Live browser microphone → WebSocket → Vertex AI audio round-trip should be interactively tested once in the browser UI before recording the final demo video.
- Cloud Firestore, GCS, Firebase Auth production tokens, and public Cloud Run deployment remain pending user authorization & setup.

## DEV-07H Interactive Browser Acceptance (2026-12-13)

### Automated & Browser UI Checks (Completed)
- **Servers running:** FastAPI (`http://127.0.0.1:8000`) & Vite (`http://127.0.0.1:5173`)
- **Live status (`/api/v1/live/status`):** `transport_mode="gemini_live"`, `provider="vertex_ai"`, `is_live_gemini_authenticated=true`, `configured_model="gemini-3.8-live"`, `input_sample_rate_hz=16000`, `output_sample_rate_hz=24000`, `audio_format="pcm_s16le_mono"`
- **Browser UI (`http://127.0.0.1:5173`):**
  - 0 console errors, 27/27 network requests HTTP 200
  - Verified `VERTEX AI • gemini-3.8-live` and `API v0.1.0` header badges (no `MOCK MODE`)
  - Verified `English` / `हिन्दी` toggle, unchecked consent checkbox, `Start Interview` disabled until checked
  - Verified `Officer Console` tab renders `DEV TEST AUTH ACTIVE` and review queue cleanly
- **Automated HTTP E2E workflow (against running server + SQLite):**
  - Session: `vf-340eb001e3a4`
  - Verified Case ID: **`VFX-2026-2258EC0D`** (`CASE_VERIFIED`, read back from SQLite)
  - Service Route: **`PLACEMENT_READINESS_ASSESSMENT`**
  - Audit Events: `SESSION_CREATED`, `DRAFT_UPDATED`, `CANDIDATE_CONFIRMED`, `OFFICER_REVIEW_REQUESTED`, `OFFICER_APPROVE`, `CASE_COMMITTED_AND_VERIFIED`
  - Automated workflow duration: **`591.5 ms`**

### Manual Tests Pending User Execution (NOT Claimed Passed)
- Real human microphone capture (`AudioWorkletNode` → `16 kHz` PCM16 mono) → Vertex AI `gemini-3.8-live`
- Audible browser playback (`24 kHz` PCM16 mono) & manual barge-in playback cancellation timing
- Real spoken English & Hindi turn completion → first audio latency measurement

## DEV-07I Infrastructure Discovery & Pre-Creation Proposal (2026-12-13)

### Read-Only Discovery Results (`gen-lang-client-0089379284`, via ADC)
- **ADC Status:** Valid (`default_project=None`, token acquired successfully).
- **Enabled APIs (2 total):** `aiplatform.googleapis.com` (enabled).
- **Firestore API (`firestore.googleapis.com`):** **DISABLED** (`HTTP 403`).
- **Existing Firestore databases:** None.
- **Existing GCS buckets:** **`[]`** (0 buckets exist; GCS API answered `HTTP 200`).
- **Firebase project status:** **Not added** (`HTTP 404`).
- **Missing Python packages:** `google-cloud-firestore`, `google-cloud-storage`, `firebase-admin` (not yet installed).

### Proposed Resources & Estimated Costs (Awaiting Approval)
| Resource | Proposed Name / Setting | Location | Est. Hackathon Cost |
| --- | --- | --- | --- |
| Enable APIs | `firestore.googleapis.com`, `firebase.googleapis.com`, `identitytoolkit.googleapis.com` | project-wide | \$0 to enable |
| Firestore Native DB | `(default)` | `us-central1` | \$0 within free tier (1 GiB, 50k reads/day, 20k writes/day) |
| Private GCS Bucket | `voxfuture-intake-docs-0089379284` (UBLA + Public Access Prevention) | `us-central1` | \$0 within free tier (5 GB-month Standard) |
| Firebase Auth | Enable Email/Password + custom claims (`role`, `institution_id`) | project-wide | \$0 within Spark/free tier |
| Python SDKs | `google-cloud-firestore`, `google-cloud-storage`, `firebase-admin` | local env | \$0 |

### Code Fix Applied
- `backend/app/services/document_storage.py`: Pass `project_id` to `storage.Client(project=project_id)` because local ADC has `default_project=None`.

### Gate
- **Zero cloud resources created and zero APIs enabled** pending explicit user authorization per DEV-07I rules.

## DEV-UI-01E Officer Console & Case Registration Redesign (2026-12-13)

### Modified Files (Presentation Layer Only — Zero Backend/API Changes)
- `frontend/src/components/OfficerConsoleScreen.tsx`: Redesigned with Human-Centric Elevated Material 3 cards, accessible `aria-pressed` pending review queue (loading/empty/error states, no fabricated metrics), structured Candidate Profile `<dl>`, Service Recommendation & Validation section, Document Evidence section with non-authenticity notice, Trust Blue **Approve** / Amber outlined **Return for Correction** / Red outlined **Reject** controls with mandatory reason enforcement, separate **Commit Approved Case** section showing **`VFX-...`** Case ID in **Roboto Mono** on a green verified surface, and chronological Audit Trail timeline. Preserved `DEV TEST AUTH ACTIVE` banner.
- `frontend/src/index.css`: Added `.vf-officer-layout`, `.vf-queue-row`, `.vf-queue-row-selected`, `.vf-dl`, `.vf-btn-amber-outlined`, `.vf-btn-red-outlined`, `.vf-timeline*`.

### Build & Verification Results
- **Frontend (`npm.cmd run build`):** **`tsc -b` passed; Vite built in `10.37s`** (`41 modules`, `dist/assets/index-DahoKavU.css` `26.52 kB`, `dist/assets/index-DyXf7mN2.js` `279.91 kB`).
- **Pending Queue API check:** `GET /api/v1/officer/reviews/pending` returned **`1` record in `172.7 ms`** (`vf-c10554ad05d3`, `Priya Sharma`, `PENDING_OFFICER_APPROVAL`, `PLACEMENT_READINESS_ASSESSMENT`).
- **Browser subagent note:** Automated webview timed out (`1m0s`) after switching to the Officer Console tab (`AUIT webview` hang — not a backend or React loop; `loadQueue` runs once via `useCallback(..., [])`). Initial Candidate Intake screenshot verified (`final_step_2.png`). Live interactive approval/commit of `vf-c10554ad05d3` is ready in your normal browser at `http://127.0.0.1:5173`.

## DEV-UI-01F Final Regression, Accessibility & UI Freeze (2026-12-13)

### Automated Verification Results
- **Backend (`python -m pytest -v`):** **`25 passed, 5 warnings in 11.40s`**
  - `test_dev06_cloud_adk.py`: 4 passed (`/healthz`, ADK no-write-tool guarantee, RBAC + institution isolation, explicit `voice_provider` + no silent mock fallback)
  - `test_documents_dev05.py`: 4 passed (PDF ingestion, duplicate `409`, conflict invalidation + `CREDENTIAL_REVIEW`, human fix, prompt-injection defense, production GCS guardrail)
  - `test_health.py`: 2 passed
  - `test_live_dev02.py`: 5 passed (consent `4403`, mock-labelled status, PCM16 16k/24k, Hindi/English extraction, deduplication, interruption, production no-mock guardrail)
  - `test_validation_routing_dev03.py`: 5 passed (3-route spec, conflict precedence, missing docs permit `DOCUMENT_ASSISTANCE`, stale confirmation `409`, edit resets confirmation)
  - `test_workflow_dev04.py`: 5 passed (full workflow + `VFX-...` case ID, 4-thread concurrent commit idempotency, SQLite restart persistence, RBAC + AI approval `403`, reject/return mandatory reason, production rejects SQLite & dev auth)
- **Frontend (`npm.cmd run build`):** **`tsc -b` passed; Vite built in `1.63s`** (`41 modules`, `dist/assets/index-DahoKavU.css` `26.52 kB`, `dist/assets/index-DyXf7mN2.js` `279.91 kB`).
- **Frontend Source & Compiled `dist/` Secret Scan:** **`SECRET_SCAN=CLEAN`** (0 secrets in `frontend/src` or `frontend/dist`).
- **Vite WebSocket Proxy Probe:** `ws://127.0.0.1:5173/api/v1/live/ws/probe-ui01f` forwarded cleanly to FastAPI → `{"type":"error","code":"session_not_found"}` (close code `4404`).
- **Production Guardrails Verified:** No silent fallback to mock voice, SQLite, local doc storage, or dev auth in production.
- **Static A11y Checks:** `prefers-reduced-motion`, `:focus-visible`, `--vf-target-min: 48px`, `--vf-leading-hindi: 1.75`, and 17/17 WCAG 2.2 AA contrast pairs verified earlier. *(Note: full manual WCAG audit with screen readers is not claimed from automated checks alone.)*

### UI Freeze & Rollback
- **UI is now FROZEN.** Apply only release-blocking fixes going forward.
- **Rollback Checkpoint Preserved:** `C:\Users\bethm\.gemini\antigravity\brain\ba4a4c3f-328b-4817-8611-a333b9a9ca9b\scratch\frontend_rollback_ui01`.

### Readiness for DEV-07I & DEV-08
- **Ready to proceed** with user authorization for:
  1. Enabling `firestore.googleapis.com`, `firebase.googleapis.com`, `identitytoolkit.googleapis.com` on `gen-lang-client-0089379284`
  2. Creating `(default)` Firestore Native DB (`us-central1`) & private GCS bucket `voxfuture-intake-docs-0089379284`
  3. Installing `google-cloud-firestore`, `google-cloud-storage`, `firebase-admin`
  4. Initializing Git / GitHub repo (`gh`) & deploying to Cloud Run (DEV-08).

## DEV-07I Authorized Cloud Provisioning & Live Acceptance Results (2026-12-13)

### APIs Enabled & Resources Provisioned (`gen-lang-client-0089379284`, `us-central1`)
- **Billing verified:** `enabled=True`.
- **APIs enabled:** `firestore.googleapis.com`, `firebase.googleapis.com`, `identitytoolkit.googleapis.com` *(in addition to existing `aiplatform.googleapis.com` and `storage.googleapis.com`)*.
- **Firestore Native DB:** `(default)` created in **`us-central1`** (`FIRESTORE_NATIVE`).
- **Private GCS Bucket:** **`voxfuture-intake-docs-0089379284`** created in **`US-CENTRAL1`** (`STANDARD`, `uniformBucketLevelAccess=True`, `publicAccessPrevention=enforced`).
- **Firebase:** Attached to `gen-lang-client-0089379284` (`FIREBASE_ADD_DONE: True`).
- **Python SDKs installed & pinned** in `backend/requirements.txt`: `google-cloud-firestore 2.34.3`, `google-cloud-storage 3.18.1`, `firebase-admin`, `opentelemetry-api==1.42.1`.
- **Firestore Security Rules:** `firestore.rules` compiled and **released to Cloud Firestore** via `firebase.cmd deploy --only firestore:rules --project gen-lang-client-0089379284`.

### Live Cloud Acceptance Test Results (`scripts/test_dev07i_cloud_acceptance.py`)
- **Session created in Cloud Firestore:** `vf-dba930986b04`
- **Private GCS upload & SHA-256 read-back:** `doc-6779e3f16d` (`919 bytes`, exact SHA-256 match)
- **Deterministic routing:** `PLACEMENT_READINESS_ASSESSMENT`
- **RBAC rejections verified:** cross-candidate `403`, cross-institution `403`, AI agent approval `403`
- **Atomic Firestore transactional commit & idempotency:** **`VFX-2026-99EB2E5C`** (`CASE_VERIFIED`)
- **Restart read-back from fresh `FirestoreIntakeRepository`:** **`case=VFX-2026-99EB2E5C`**, **`audit_events=7`**

### Regression & Build
- **Backend (`python -m pytest -v`):** **`25 passed, 5 warnings in 9.29s`**
- **Frontend (`npm.cmd run build`):** **`tsc -b` passed; Vite built in `2.24s`** (`41 modules`)

### Remaining Items for DEV-08 (Cloud Run & GitHub)
- Firebase Email/Password sign-in UI & real Firebase ID token minting in browser (currently backend verifies Firebase ID tokens in production via `firebase_admin.auth.verify_id_token`; synthetic `X-Dev-Token` used for automated acceptance tests only).
- Enable Cloud Run / Artifact Registry / Cloud Build APIs & deploy publicly when authorized (DEV-08).
- Initialize Git, verify secret scan, and publish GitHub repository via `gh` (DEV-08).

## DEV-07I-B Firebase Production Authentication (2026-12-13)

### Configuration & Resources
- **Firebase Auth initialized** & **Email/Password enabled** on `gen-lang-client-0089379284` (`INIT_AUTH_HTTP: 200`, `enabled=True`).
- **Firebase Web App registered:** `VoxFuture Web` (`1:546391720025:web:baf960f9c3fe20eced7148`). Public web config written to gitignored `frontend/.env` (values redacted).
- **Synthetic accounts provisioned** with server-managed custom claims (ephemeral in-memory passwords never printed/saved):
  - `candidate.demo@voxfuture.local` (`role: "candidate"`, `institution_id: "ITI-DEMO-01"`)
  - `officer.demo@voxfuture.local` (`role: "officer"`, `institution_id: "ITI-DEMO-01"`)
  - `officer.other@voxfuture.local` (`role: "officer"`, `institution_id: "ITI-OTHER-99"`)
- **Backend verification:** Updated `backend/app/core/auth.py` to initialize `firebase_admin` via **ADC** (`projectId` option, zero service account keys) and verify ID tokens + strict `role` claim enforcement.
- **Frontend integration:** Installed official `firebase` JS SDK; added `frontend/src/config/firebase.ts`, `frontend/src/components/AuthSignInCard.tsx` (preserving frozen M3 design), and Bearer token attachment in `frontend/src/services/api.ts`.

### Production-Mode Acceptance Test Results (`scripts/test_dev07ib_firebase_acceptance.py`)
Run with `APP_ENV=production`, `ALLOW_TEST_AUTH=false`, `ALLOW_MOCK_TRANSPORT=false`, `STORAGE_MODE=firestore`, `DOC_STORAGE_MODE=gcs`:
- **Rejected `X-Dev-Token`, invalid Bearer, and missing auth:** **`401 Unauthorized`**
- **Candidate real Firebase ID token workflow:** `session=vf-debfafab751a` (`201`/`200`)
- **RBAC with real Firebase ID tokens:** candidate approve **`403`**, cross-institution officer **`403`**
- **Officer real Firebase ID token approve → atomic Firestore commit → fresh restart read-back:** **`VFX-2026-2998355F`**

### Build & Regression
- **Frontend (`npm.cmd run build`):** **`tsc -b` passed; Vite built in `6.45s`** (`53 modules`).
- **Backend (`python -m pytest -v`):** **`25 passed, 5 warnings in 11.10s`**.

### Ready for DEV-08
- **All 4 Google Cloud pillars are live-verified:**
  1. Vertex AI `gemini-3.8-live` (real Hindi/English speech + tool calling)
  2. Cloud Firestore Native Mode (`(default)`, `us-central1`, rules deployed, atomic `VFX-2026-2998355F`)
  3. Private Cloud Storage (`voxfuture-intake-docs-0089379284`, `UBLA=True`, `PAP=enforced`)
  4. Firebase Authentication (Email/Password, real ID tokens, server-managed custom claims)

## DEV-08A Production Deployment to Google Cloud Run (2026-12-13)

- **Public HTTPS Prototype URL:** **`https://voxfuture-qogjq2v44a-uc.a.run.app`**
- **Cloud Run Service / Revision:** `voxfuture` / `voxfuture-00002-trv` (`us-central1`, `1 vCPU`, `1 GiB`, `min=0`, `max=1` for in-process WS sessions, `concurrency=10`, `timeout=900s`)
- **Cloud Build ID:** `4a927e72-c1af-4784-8e86-ccbb8d62a3a7` (`SUCCESS`; fixed `/app/static` path in `main.py`; source tarball cleaned from GCS after build)
- **APIs Enabled:** `run.googleapis.com`, `cloudbuild.googleapis.com`, `artifactregistry.googleapis.com` *(plus prior `aiplatform`, `firestore`, `firebase`, `identitytoolkit`, `storage`)*
- **Runtime Service Account (Least Privilege, No Keys):** `voxfuture-runner@gen-lang-client-0089379284.iam.gserviceaccount.com` (`roles/aiplatform.user`, `roles/datastore.user`, `roles/storage.objectUser`, `roles/firebaseauth.viewer`)
- **Firebase Authorized Domain Added:** `voxfuture-qogjq2v44a-uc.a.run.app` (`HTTP 200`)
- **Private Judge Demo Accounts:** Stored outside repo at `<artifact-dir>/scratch/judge_demo_credentials.txt` (never committed or printed).
- **Authenticated Browser & WebSocket Changes:** Mounted `AuthSignInCard` in `App.tsx`, role-gated Officer Console nav, added Sign Out & Bearer headers across all API calls, and implemented secure first-frame WebSocket auth (`{"type":"auth","token":"..."}` — never in URL query strings).

### Live HTTPS Production Acceptance Results
- `GET /` (SPA shell): **`200`**
- `GET /api/v1/live/status`: **`200`** (`provider="vertex_ai"`, `configured_model="gemini-3.8-live"`, `transport_mode="gemini_live"`)
- Unauth `/api/v1/officer/reviews/pending`: **`401`**
- `X-Dev-Token` `/api/v1/officer/reviews/pending`: **`401`**
- Real Firebase candidate → confirm → request-review → officer approve → atomic commit → read-back: **`VFX-2026-90E57195` (`CASE_VERIFIED`)**
- Production `wss://voxfuture-qogjq2v44a-uc.a.run.app/api/v1/live/ws/vf-f801812c76f0` first-frame auth: **`type: ready`, `provider: vertex_ai`, `model: gemini-3.8-live`**
- Note: Google Cloud Run's front-end proxy reserves `/healthz` (`404`); use `/api/v1/health` publicly.

### Regression & Build
- **Backend (`python -m pytest -v`):** **`25 passed, 5 warnings in 8.04s`**
- **Frontend (`npm.cmd run build`):** **`tsc -b` passed; Vite built in `2.55s`** (`54 modules`)

## DEV-07J Gemini Enterprise Integration Assessment (2026-12-13)

- **Status:** **`LOCAL ADK ONLY`** — Gemini Enterprise (`discoveryengine.googleapis.com`) is **disabled / not entitled** (`HTTP 403`) on `gen-lang-client-0089379284`. Not enabled and no paid subscription activated per restrictions.
- **Vertex AI Agent Engine check:** `us-central1-aiplatform.googleapis.com/.../reasoningEngines` returned `HTTP 200 {}` (0 engines deployed).
- **Existing `officer_adk_agent.py` live-verified against Cloud Firestore (`VFX-2026-90E57195`):**
  - All 6 read-only tools preserved; zero approve/reject/return/commit tools.
  - `get_case_status_tool`: `VFX-2026-90E57195 CASE_VERIFIED PLACEMENT_READINESS_ASSESSMENT`
  - `get_service_policy_tool`: `dev04-v1.0` (3 routes)
  - `get_validation_results_tool`: `valid=True route=PLACEMENT_READINESS_ASSESSMENT`
  - Cross-institution isolation (`ITI-OTHER-99`): **blocked (`PermissionError`)**.
- **No Cloud Run redeploy, no UI change, no paid subscription.**
- **Updated:** `deploy/GEMINI_ENTERPRISE.md` and `DEV_TRACKER.md`.

## Upcoming Phases

- **DEV-03:** Structured Extraction + Deterministic Validation + Service Routing Engine
- **DEV-04:** Candidate Confirmation + Authenticated Human Officer Approval Console
- **DEV-05:** Firestore Case Registration + Confirmed Case ID + Audit Logs
- **DEV-06:** End-to-End Testing, Cloud Run Deployment, Demo Polish & Submission
