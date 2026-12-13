"""Authenticated Gemini Live model probe script (DEV-02B).

Separates official Gemini Developer API (AI Studio) vs Vertex AI model IDs.
NOTE: Only run when billing/credits are ready — do NOT repeatedly call failing
billable endpoints (e.g., APIError 1011: prepayment credits depleted).

Usage (from backend/):
    python scripts/verify_gemini_live.py
"""

from __future__ import annotations

import asyncio
import os
import time

from dotenv import load_dotenv
from google import genai
from google.genai import types

DEVELOPER_API_LIVE_MODELS = [
    "gemini-4-live",
    "gemini-4-live-translate",
]

VERTEX_AI_LIVE_MODELS = [
    "gemini-3.8-live",
    "gemini-live-2.5-flash-native-audio",
]


async def probe_model(client: genai.Client, model_id: str) -> tuple[bool, str, float]:
    t0 = time.perf_counter()
    config = types.LiveConnectConfig(
        response_modalities=[types.Modality.AUDIO],
        system_instruction=types.Content(
            parts=[types.Part(text="Reply with a single short greeting.")]
        ),
    )
    try:
        async with client.aio.live.connect(model=model_id, config=config) as session:
            await session.send_client_content(
                turns=types.Content(role="user", parts=[types.Part(text="Hello")]),
                turn_complete=True,
            )
            async for response in session.receive():
                sc = getattr(response, "server_content", None)
                if sc and (getattr(sc, "model_turn", None) or getattr(sc, "turn_complete", False)):
                    ms = round((time.perf_counter() - t0) * 1000, 1)
                    return True, "Connected and received response", ms
        ms = round((time.perf_counter() - t0) * 1000, 1)
        return True, "Connected (stream ended cleanly)", ms
    except Exception as exc:
        ms = round((time.perf_counter() - t0) * 1000, 1)
        return False, f"{type(exc).__name__}: {exc}", ms


async def main() -> int:
    load_dotenv(".env", override=False)
    load_dotenv("../.env", override=False)

    use_vertex = os.getenv("GOOGLE_GENAI_USE_VERTEXAI", "").strip().lower() in {"1", "true", "yes"}
    has_key = bool(os.getenv("GEMINI_API_KEY") or os.getenv("GOOGLE_API_KEY"))
    project = os.getenv("GOOGLE_CLOUD_PROJECT")
    location = os.getenv("GOOGLE_CLOUD_LOCATION", "us-central1")
    configured = os.getenv("GEMINI_LIVE_MODEL")

    if use_vertex:
        if not project:
            print("BLOCKED: GOOGLE_GENAI_USE_VERTEXAI=true but GOOGLE_CLOUD_PROJECT is unset.")
            return 2
        client = genai.Client(vertexai=True, project=project, location=location)
        candidates = VERTEX_AI_LIVE_MODELS
        default_model = configured or "gemini-3.8-live"
        print(f"Auth mode: Vertex AI (project={project}, location={location})")
    elif has_key:
        client = genai.Client()
        candidates = DEVELOPER_API_LIVE_MODELS
        default_model = configured or "gemini-4-live"
        print("Auth mode: Gemini Developer API (key value redacted)")
    else:
        print("BLOCKED: Neither GEMINI_API_KEY nor Vertex AI project is configured in backend/.env.")
        return 2

    models_to_try = [default_model] + [m for m in candidates if m != default_model]
    for model_id in models_to_try:
        ok, detail, ms = await probe_model(client, model_id)
        status = "PASS" if ok else "FAIL"
        print(f"[{status}] model={model_id} latency_ms={ms} detail={detail}")
        if ok:
            print(f"Verified accessible Live model: {model_id}")
            return 0
        if "1011" in detail or "prepayment" in detail.lower():
            print("STOPPING EARLY: Billing/prepayment credit blocker detected (APIError 1011).")
            return 3

    print("ERROR: None of the candidate Live models were accessible with current credentials.")
    return 1


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
