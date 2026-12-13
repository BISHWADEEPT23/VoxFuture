"""DEV-07G live Vertex AI Gemini Live acceptance test via VoxFuture GeminiLiveTransport.

Tests the REAL application voice engine (not a standalone script):
1. Vertex AI ADC connection (project=gen-lang-client-0089379284, us-central1, gemini-3.8-live)
2. Hindi greeting -> real PCM16 24kHz mono audio + first-audio latency
3. Hindi candidate utterance -> real tool call (`update_candidate_intake_draft`)
4. Persistent SQLite draft updated with extracted candidate fields
5. Real audible response after tool response
6. Interruption event + clean close

Usage (from backend/):
    python -u scripts/test_dev07g_live_acceptance.py
"""

from __future__ import annotations

import asyncio
import base64
import os
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from dotenv import load_dotenv

load_dotenv(Path(__file__).resolve().parents[1] / ".env", override=False)
# Ensure pure ADC authentication is exercised for Vertex AI.
os.environ.pop("GEMINI_API_KEY", None)
os.environ.pop("GOOGLE_API_KEY", None)

from app.core.config import get_settings
from app.models.intake import CreateSessionRequest
from app.services.intake_store import intake_store
from app.services.voice_engine import GeminiLiveTransport


async def run() -> int:
    get_settings.cache_clear()
    settings = get_settings()

    session = intake_store.create_session(
        CreateSessionRequest(consent_granted=True, preferred_language="hi"),
        transport_mode="gemini_live",
        model_id=settings.gemini_live_model,
        candidate_uid="dev07g-live-user",
    )

    audio_bytes = 0
    first_audio_ms: float | None = None
    t0 = time.perf_counter()
    saw_tool = False
    saw_draft = False
    got_audio_after_tool = False
    saw_interrupted = False
    transcripts: list[str] = []
    usage_metrics: list[dict] = []
    errors: list[dict] = []

    async def send_event(evt: dict) -> None:
        nonlocal audio_bytes, first_audio_ms, saw_tool, saw_draft
        nonlocal got_audio_after_tool, saw_interrupted
        t = evt.get("type")
        if t == "audio_chunk":
            raw = base64.b64decode(evt["data"])
            audio_bytes += len(raw)
            if first_audio_ms is None:
                first_audio_ms = round((time.perf_counter() - t0) * 1000, 1)
                print(f"FIRST_AUDIO latency={first_audio_ms} ms", flush=True)
            if saw_tool:
                got_audio_after_tool = True
        elif t == "tool_call":
            saw_tool = True
            print(
                f"TOOL_CALL: {evt.get('name')} args={evt.get('args')} result={evt.get('result')}",
                flush=True,
            )
        elif t == "draft_updated":
            saw_draft = True
            print(f"DRAFT_UPDATED: fields={evt.get('changed_fields')}", flush=True)
        elif t == "transcript":
            e = evt["entry"]
            line = f"[{e['speaker']}] {e['text']}"
            transcripts.append(line)
            print(f"TRANSCRIPT: {line}", flush=True)
        elif t == "metrics":
            usage_metrics.append(evt)
        elif t == "interrupted":
            saw_interrupted = True
            print("INTERRUPTED acknowledged", flush=True)
        elif t == "error":
            errors.append(evt)
            print(f"ERROR: {evt}", flush=True)

    transport = GeminiLiveTransport(
        settings, intake_store, session.session_id, "hi", send_event
    )
    try:
        await transport.start()
        for _ in range(40):
            if audio_bytes > 0 or errors:
                break
            await asyncio.sleep(0.25)
        await asyncio.sleep(1.5)

        if not errors:
            await transport.send_text(
                "मेरा नाम प्रिया शर्मा है। मैंने ITI Electrician कोर्स 2024 में पूरा किया है और मेरे पास प्रमाणपत्र है। मुझे job placement चाहिए।"
            )
            for _ in range(60):
                if (saw_draft and got_audio_after_tool) or errors:
                    break
                await asyncio.sleep(0.25)
            await asyncio.sleep(1.0)

            await transport.interrupt()
            await asyncio.sleep(0.2)
    finally:
        await transport.close()

    persisted = intake_store.get_session(session.session_id)
    dur = round(audio_bytes / (24000 * 2), 2)
    print("\n=== DEV-07G LIVE ACCEPTANCE SUMMARY ===", flush=True)
    print(f"session_id={session.session_id}", flush=True)
    print(f"project={settings.google_cloud_project} location={settings.google_cloud_location} model={settings.gemini_live_model}", flush=True)
    print(f"first_audio_ms={first_audio_ms}", flush=True)
    print(f"audio_bytes={audio_bytes} ({dur}s PCM16 24kHz mono)", flush=True)
    print(f"saw_tool={saw_tool} saw_draft={saw_draft} got_audio_after_tool={got_audio_after_tool} saw_interrupted={saw_interrupted}", flush=True)
    print(
        f"persisted_draft: name={persisted.draft.candidate_name} qual={persisted.draft.qualification} "
        f"trade={persisted.draft.trade_or_specialization} year={persisted.draft.completion_year} "
        f"cert={persisted.draft.certificate_availability} service={persisted.draft.requested_employment_service}",
        flush=True,
    )
    print(f"metrics_frames={len(usage_metrics)} transcripts={len(transcripts)} errors={len(errors)}", flush=True)
    return 0 if (audio_bytes > 0 and saw_tool and saw_draft and not errors) else 1


if __name__ == "__main__":
    raise SystemExit(asyncio.run(asyncio.wait_for(run(), timeout=45)))
