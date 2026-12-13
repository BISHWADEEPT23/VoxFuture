# Gemini Enterprise Registration Guide (Pending Enterprise Access)

> **Current Status (DEV-07J, 2026-12-13):** **`LOCAL ADK ONLY — Gemini Enterprise Blocked (API Disabled / Licensing Not Enabled)`**.  
> - `discoveryengine.googleapis.com` returned `HTTP 403` (disabled on `gen-lang-client-0089379284`). Per scope restrictions, it was **not** enabled and no Enterprise subscription was purchased.  
> - `us-central1-aiplatform.googleapis.com/.../reasoningEngines` returned `HTTP 200 {}` (Vertex AI Agent Engine API is reachable, 0 engines deployed).  
> - Existing `officer_adk_agent.py` (6 read-only tools, zero write tools) is **live-verified against Cloud Firestore case `VFX-2026-90E57195`** with cross-institution access strictly blocked (`PermissionError`).

## Integration Scope
The officer-assistance agent exposes **read-only tools only**:
- `list_pending_reviews_tool`
- `get_candidate_case_summary_tool`
- `get_validation_results_tool`
- `get_service_policy_tool`
- `get_evidence_conflicts_tool`
- `get_case_status_tool`

All final decisions (`approve`, `reject`, `return_for_correction`, `commit`) remain exclusively inside the authenticated human Officer Console.

## Registration Steps (Once Gemini Enterprise Access Is Available)
1. Deploy the VoxFuture Cloud Run service with HTTPS and IAM authentication enabled.
2. Expose scoped read-only endpoints backed by the officer bearer token (forwarded audience claim).
3. Register the agent manifest / ADK runtime inside Gemini Enterprise Agent Gallery using the Cloud Run endpoint and OAuth/OIDC scopes.
4. Confirm in testing that:
   - Cross-institution queries are denied (`403`).
   - Non-officer tokens are denied (`403`).
   - No write/approve/commit action is reachable through the agent.
