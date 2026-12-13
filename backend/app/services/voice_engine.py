"""Bidirectional voice transport engine for VoxFuture DEV-02.

Provides two explicit transports behind one interface:
1. GeminiLiveTransport: real google-genai WebSocket via client.aio.live.connect
   when server-side Gemini API key or Vertex AI credentials are configured.
2. MockVoiceTransport: explicitly labelled local simulator used ONLY when no
   credentials are configured. Executes the exact same typed tool-calling
   pipeline and streams valid PCM16 24kHz mono audio chunks for local testing.
"""

from __future__ import annotations

import asyncio
import base64
import logging
import math
import re
import struct
import time
from abc import ABC, abstractmethod
from typing import Any, Awaitable, Callable, Optional

from google import genai
from google.genai import types

from app.core.config import Settings
from app.models.intake import SupportedLanguage, TransportMode, VoiceProvider
from app.services.intake_store import IntakeSessionStore
from app.services.live_tools import (
    build_system_instruction,
    execute_tool_call,
    get_gemini_live_tools,
)

logger = logging.getLogger(__name__)

INPUT_SAMPLE_RATE_HZ = 16000
OUTPUT_SAMPLE_RATE_HZ = 24000

EventSender = Callable[[dict[str, Any]], Awaitable[None]]


class AuthConfigurationError(RuntimeError):
    """Raised when live Gemini credentials are missing and mock fallback is disallowed."""


def resolve_voice_provider(
    settings: Settings,
) -> tuple[TransportMode, VoiceProvider, bool, str]:
    """Resolve active voice provider explicitly without exposing secrets.

    Supported VOICE_PROVIDER values:
    - vertex_ai: Vertex AI Gemini Live using ADC (never silently falls back to mock)
    - developer_api: Gemini Developer API using GEMINI_API_KEY (never silently falls back to mock)
    - mock: Explicitly labelled local simulator (strictly rejected in production)
    - auto: vertex_ai if GOOGLE_GENAI_USE_VERTEXAI=true, else developer_api if key set,
            else mock (dev only) or AuthConfigurationError (prod).
    """
    selected = (settings.voice_provider or "auto").strip().lower()

    if selected == "mock":
        if settings.is_production or not settings.allow_mock_transport:
            raise AuthConfigurationError(
                "VOICE_PROVIDER=mock is strictly disabled in production."
            )
        return (
            "mock",
            "mock",
            False,
            "Explicitly configured VOICE_PROVIDER=mock for local development testing only.",
        )

    if selected == "vertex_ai":
        if not settings.google_cloud_project:
            raise AuthConfigurationError(
                "VOICE_PROVIDER=vertex_ai requires GOOGLE_CLOUD_PROJECT to be set (mock fallback disabled)."
            )
        return (
            "gemini_live",
            "vertex_ai",
            True,
            (
                f"Vertex AI configured via ADC (project={settings.google_cloud_project}, "
                f"location={settings.google_cloud_location}, model={settings.gemini_live_model})."
            ),
        )

    if selected == "developer_api":
        if not settings.gemini_api_key_configured:
            raise AuthConfigurationError(
                "VOICE_PROVIDER=developer_api requires GEMINI_API_KEY to be set (mock fallback disabled)."
            )
        return (
            "gemini_live",
            "developer_api",
            True,
            f"Gemini Developer API configured server-side (model={settings.gemini_live_model}).",
        )

    if selected != "auto":
        raise AuthConfigurationError(
            f"Unsupported VOICE_PROVIDER='{selected}'. Use vertex_ai, developer_api, mock, or auto."
        )

    # Auto-resolution (backwards-compatible with DEV-02/DEV-06 tests)
    if settings.use_vertex_ai:
        if settings.google_cloud_project:
            return (
                "gemini_live",
                "vertex_ai",
                True,
                (
                    f"Vertex AI configured via ADC (project={settings.google_cloud_project}, "
                    f"location={settings.google_cloud_location}, model={settings.gemini_live_model})."
                ),
            )
        if settings.is_production or not settings.allow_mock_transport:
            raise AuthConfigurationError(
                "Vertex AI is enabled but GOOGLE_CLOUD_PROJECT is missing; mock fallback is disabled."
            )
        return (
            "mock",
            "mock",
            False,
            "GOOGLE_GENAI_USE_VERTEXAI=true but GOOGLE_CLOUD_PROJECT is missing; using explicit MOCK transport (dev only).",
        )

    if settings.gemini_api_key_configured:
        return (
            "gemini_live",
            "developer_api",
            True,
            f"GEMINI_API_KEY configured server-side (model={settings.gemini_live_model}). Live access will be verified on connection.",
        )

    if settings.is_production or not settings.allow_mock_transport:
        raise AuthConfigurationError(
            "Gemini credentials are required in production (mock fallback is strictly disabled)."
        )

    return (
        "mock",
        "mock",
        False,
        "No Gemini API key or Vertex AI project configured; using explicit MOCK transport for local dev testing only.",
    )


def resolve_transport_mode(settings: Settings) -> tuple[TransportMode, bool, str]:
    """Backwards-compatible wrapper returning (transport_mode, is_live, detail)."""
    mode, _, is_live, detail = resolve_voice_provider(settings)
    return mode, is_live, detail


def _synthesize_pcm16_chime(
    duration_sec: float = 0.28,
    sample_rate: int = OUTPUT_SAMPLE_RATE_HZ,
    frequency_hz: float = 440.0,
    amplitude: float = 0.08,
) -> bytes:
    """Generate a gentle PCM16 little-endian mono tone burst for mock playback testing."""
    num_samples = max(1, int(duration_sec * sample_rate))
    buf = bytearray(num_samples * 2)
    for i in range(num_samples):
        t = i / sample_rate
        # Smooth fade-in and fade-out envelope to avoid clicks.
        env = math.sin(math.pi * i / num_samples)
        sample = amplitude * env * math.sin(2.0 * math.pi * frequency_hz * t)
        val = max(-32768, min(32767, int(sample * 32767)))
        struct.pack_into("<h", buf, i * 2, val)
    return bytes(buf)


def _chunk_bytes(data: bytes, chunk_size: int = 4800) -> list[bytes]:
    return [data[i : i + chunk_size] for i in range(0, len(data), chunk_size)]


class LiveVoiceTransport(ABC):
    mode: TransportMode

    @abstractmethod
    async def start(self) -> None: ...

    @abstractmethod
    async def send_audio(self, pcm16_bytes: bytes) -> None: ...

    @abstractmethod
    async def send_text(self, text: str) -> None: ...

    @abstractmethod
    async def interrupt(self) -> None: ...

    @abstractmethod
    async def set_language(self, language: SupportedLanguage) -> None: ...

    @abstractmethod
    async def close(self) -> None: ...


class GeminiLiveTransport(LiveVoiceTransport):
    """Real Gemini Live bidirectional WebSocket transport using google-genai."""

    mode: TransportMode = "gemini_live"

    def __init__(
        self,
        settings: Settings,
        store: IntakeSessionStore,
        session_id: str,
        language: SupportedLanguage,
        send_event: EventSender,
    ) -> None:
        self._settings = settings
        self._store = store
        self._session_id = session_id
        self._language = language
        self._send_event = send_event
        self._client: Optional[genai.Client] = None
        self._session_cm: Any = None
        self._session: Any = None
        self._receive_task: Optional[asyncio.Task[None]] = None
        self._tool_call_in_flight = False
        self._closed = False
        self._last_input_ts: Optional[float] = None

    async def start(self) -> None:
        selected = (self._settings.voice_provider or "auto").strip().lower()
        use_vertex = selected == "vertex_ai" or (selected == "auto" and self._settings.use_vertex_ai)
        if use_vertex:
            self._client = genai.Client(
                vertexai=True,
                project=self._settings.google_cloud_project,
                location=self._settings.google_cloud_location,
            )
        else:
            self._client = genai.Client()

        config = types.LiveConnectConfig(
            response_modalities=[types.Modality.AUDIO],
            speech_config=types.SpeechConfig(
                voice_config=types.VoiceConfig(
                    prebuilt_voice_config=types.PrebuiltVoiceConfig(
                        voice_name="Aoede" if self._language == "hi" else "Puck"
                    )
                )
            ),
            system_instruction=types.Content(
                parts=[types.Part(text=build_system_instruction(self._language))]
            ),
            tools=get_gemini_live_tools(),
            input_audio_transcription=types.AudioTranscriptionConfig(),
            output_audio_transcription=types.AudioTranscriptionConfig(),
        )

        self._session_cm = self._client.aio.live.connect(
            model=self._settings.gemini_live_model,
            config=config,
        )
        self._session = await self._session_cm.__aenter__()
        self._receive_task = asyncio.create_task(self._receive_loop())
        await self._send_event({"type": "state", "state": "listening"})

        # Trigger initial greeting in the selected language.
        greeting_prompt = (
            "नमस्ते! कृपया एक संक्षिप्त परिचय दें और उम्मीदवार का नाम पूछें।"
            if self._language == "hi"
            else "Greet the candidate warmly in one short sentence and ask for their name."
        )
        await self.send_text(greeting_prompt)

    async def _receive_loop(self) -> None:
        try:
            while not self._closed and self._session is not None:
                async for response in self._session.receive():
                    if self._closed:
                        return

                    # Handle server tool calls first (pause audio input during tool response).
                    tool_call = getattr(response, "tool_call", None)
                    if tool_call and getattr(tool_call, "function_calls", None):
                        self._tool_call_in_flight = True
                        try:
                            await self._send_event({"type": "state", "state": "processing"})
                            fn_responses: list[types.FunctionResponse] = []
                            for fc in tool_call.function_calls:
                                fc_id = getattr(fc, "id", "") or ""
                                fc_name = getattr(fc, "name", "") or ""
                                fc_args = dict(getattr(fc, "args", {}) or {})
                                result, changed_fields = execute_tool_call(
                                    self._store, self._session_id, fc_name, fc_args
                                )
                                await self._send_event(
                                    {
                                        "type": "tool_call",
                                        "name": fc_name,
                                        "args": fc_args,
                                        "result": result,
                                    }
                                )
                                if changed_fields:
                                    updated = self._store.get_session(self._session_id)
                                    await self._send_event(
                                        {
                                            "type": "draft_updated",
                                            "draft": updated.draft.model_dump(mode="json"),
                                            "changed_fields": changed_fields,
                                        }
                                    )
                                fn_responses.append(
                                    types.FunctionResponse(
                                        id=fc_id,
                                        name=fc_name,
                                        response=result,
                                    )
                                )
                            await self._session.send_tool_response(
                                function_responses=fn_responses
                            )
                        finally:
                            self._tool_call_in_flight = False

                    server_content = getattr(response, "server_content", None)
                    if server_content:
                        if getattr(server_content, "interrupted", False):
                            await self._send_event({"type": "interrupted"})
                            await self._send_event({"type": "state", "state": "listening"})
                            continue

                        in_tx = getattr(server_content, "input_transcription", None)
                        if in_tx and getattr(in_tx, "text", None):
                            entry = self._store.append_transcript(
                                self._session_id, "candidate", in_tx.text, self._language
                            )
                            await self._send_event(
                                {
                                    "type": "transcript",
                                    "entry": entry.model_dump(mode="json"),
                                }
                            )

                        out_tx = getattr(server_content, "output_transcription", None)
                        if out_tx and getattr(out_tx, "text", None):
                            entry = self._store.append_transcript(
                                self._session_id, "agent", out_tx.text, self._language
                            )
                            await self._send_event(
                                {
                                    "type": "transcript",
                                    "entry": entry.model_dump(mode="json"),
                                }
                            )

                        model_turn = getattr(server_content, "model_turn", None)
                        if model_turn and getattr(model_turn, "parts", None):
                            await self._send_event({"type": "state", "state": "speaking"})
                            if self._last_input_ts is not None:
                                latency_ms = round(
                                    (time.perf_counter() - self._last_input_ts) * 1000, 1
                                )
                                self._last_input_ts = None
                                await self._send_event(
                                    {
                                        "type": "metrics",
                                        "first_audio_latency_ms": latency_ms,
                                        "transport_mode": self.mode,
                                    }
                                )
                            for part in model_turn.parts:
                                inline = getattr(part, "inline_data", None)
                                if inline and getattr(inline, "data", None):
                                    raw_bytes = inline.data
                                    if isinstance(raw_bytes, str):
                                        b64 = raw_bytes
                                    else:
                                        b64 = base64.b64encode(raw_bytes).decode("ascii")
                                    await self._send_event(
                                        {
                                            "type": "audio_chunk",
                                            "data": b64,
                                            "sample_rate": OUTPUT_SAMPLE_RATE_HZ,
                                            "mime_type": "audio/pcm;rate=24000",
                                        }
                                    )

                        if getattr(server_content, "turn_complete", False):
                            await self._send_event({"type": "state", "state": "listening"})

                    usage = getattr(response, "usage_metadata", None)
                    if usage:
                        await self._send_event(
                            {
                                "type": "metrics",
                                "transport_mode": self.mode,
                                "total_tokens": getattr(usage, "total_token_count", None),
                            }
                        )
        except asyncio.CancelledError:
            pass
        except Exception as exc:
            logger.warning("Gemini Live receive loop stopped: %s", type(exc).__name__)
            await self._send_event(
                {
                    "type": "error",
                    "code": "gemini_live_error",
                    "message": "Gemini Live connection interrupted. Verify credentials and model access.",
                }
            )

    async def send_audio(self, pcm16_bytes: bytes) -> None:
        if self._closed or self._session is None or self._tool_call_in_flight:
            return
        if self._last_input_ts is None:
            self._last_input_ts = time.perf_counter()
        await self._session.send_realtime_input(
            audio=types.Blob(data=pcm16_bytes, mime_type="audio/pcm;rate=16000")
        )

    async def send_text(self, text: str) -> None:
        if self._closed or self._session is None:
            return
        self._last_input_ts = time.perf_counter()
        await self._send_event({"type": "state", "state": "processing"})
        await self._session.send_client_content(
            turns=types.Content(role="user", parts=[types.Part(text=text)]),
            turn_complete=True,
        )

    async def interrupt(self) -> None:
        await self._send_event({"type": "interrupted"})
        await self._send_event({"type": "state", "state": "listening"})

    async def set_language(self, language: SupportedLanguage) -> None:
        self._language = language
        await self.send_text(
            "Please continue the interview in Hindi."
            if language == "hi"
            else "Please continue the interview in English."
        )

    async def close(self) -> None:
        self._closed = True
        if self._receive_task is not None:
            self._receive_task.cancel()
            try:
                await self._receive_task
            except asyncio.CancelledError:
                pass
            self._receive_task = None
        if self._session_cm is not None:
            try:
                await self._session_cm.__aexit__(None, None, None)
            except Exception:
                pass
            self._session_cm = None
            self._session = None


class MockVoiceTransport(LiveVoiceTransport):
    """Explicitly labelled local mock transport for credential-free DEV-02 validation.

    Reuses the exact same typed function-calling executor and streams valid PCM16
    24kHz audio chunks so frontend AudioContext decoding & interruption can be tested.
    """

    mode: TransportMode = "mock"

    def __init__(
        self,
        store: IntakeSessionStore,
        session_id: str,
        language: SupportedLanguage,
        send_event: EventSender,
    ) -> None:
        self._store = store
        self._session_id = session_id
        self._language = language
        self._send_event = send_event
        self._closed = False
        self._playback_task: Optional[asyncio.Task[None]] = None
        self._speech_frames_since_prompt = 0
        self._audio_threshold_frames = 0

    async def start(self) -> None:
        greeting = (
            "नमस्ते! (MOCK मोड) मैं VoxFuture हूँ। आपका नाम क्या है?"
            if self._language == "hi"
            else "Namaste! (MOCK mode — no live Gemini key configured.) What is your full name?"
        )
        await self._respond_with_audio(greeting, frequency_hz=523.25)

    def _extract_patch_from_text(self, text: str) -> tuple[dict[str, Any], Optional[str]]:
        lower = text.lower()
        patch: dict[str, Any] = {}
        note: Optional[str] = None

        is_correction = any(
            kw in lower for kw in ("correction", "actually", "sorry", "change", "नहीं", "गलत", "बदलो")
        )
        if is_correction:
            note = "Correction detected from candidate utterance"

        # Name patterns
        name_match = re.search(
            r"(?:my name is|i am|name:?|मेरा नाम)\s+([a-zA-Z\u0900-\u097F]+(?:\s+[a-zA-Z\u0900-\u097F]+)?)",
            text,
            re.IGNORECASE,
        )
        if name_match:
            candidate = name_match.group(1).strip()
            candidate = re.sub(r"\s+(है|hai|hoon|and)$", "", candidate, flags=re.IGNORECASE)
            if len(candidate) >= 2:
                patch["candidate_name"] = candidate.title() if candidate.isascii() else candidate

        # Qualification
        for qual_kw, label in (
            ("iti", "ITI"),
            ("diploma", "Diploma"),
            ("b.tech", "B.Tech"),
            ("graduate", "Graduate"),
            ("12th", "12th Pass"),
            ("10th", "10th Pass"),
            ("high school", "10th Pass"),
        ):
            if qual_kw in lower:
                patch["qualification"] = label
                break

        # Trade / specialization
        for trade_kw, label in (
            ("electrician", "Electrician"),
            ("fitter", "Fitter"),
            ("welder", "Welder"),
            ("plumber", "Plumber"),
            ("copa", "COPA"),
            ("carpenter", "Carpenter"),
            ("mechanic", "Mechanic"),
            ("machinist", "Machinist"),
            ("electronics", "Electronics"),
            ("beautician", "Beautician"),
            ("tailor", "Tailoring"),
            ("इलेक्ट्रीशियन", "Electrician"),
            ("फिटर", "Fitter"),
            ("वेल्डर", "Welder"),
            ("प्लंबर", "Plumber"),
        ):
            if trade_kw in lower:
                patch["trade_or_specialization"] = label
                break

        # Completion year
        year_match = re.search(r"\b(19[7-9]\d|20[0-2]\d|2030)\b", text)
        if year_match:
            patch["completion_year"] = int(year_match.group(1))

        # Certificate availability
        if any(kw in lower for kw in ("pending", "waiting", "awaiting", "आना बाकी", "पेंडिंग")):
            patch["certificate_availability"] = "pending"
        elif any(kw in lower for kw in ("no certificate", "don't have", "do not have", "नहीं है")):
            patch["certificate_availability"] = "no"
        elif any(kw in lower for kw in ("certificate yes", "have certificate", "have my certificate", "certificate hai", "प्रमाणपत्र है", "certificate available")):
            patch["certificate_availability"] = "yes"
        elif re.fullmatch(r"\s*(yes|haan|हाँ|हां|available)\s*", lower):
            session = self._store.get_session(self._session_id)
            if session.draft.certificate_availability == "unknown" and session.draft.completion_year is not None:
                patch["certificate_availability"] = "yes"

        # Requested employment service
        if any(kw in lower for kw in ("apprentice", "अप्रेंटिस")):
            patch["requested_employment_service"] = "apprenticeship"
        elif any(kw in lower for kw in ("self employ", "business", "स्वरोजगार")):
            patch["requested_employment_service"] = "self_employment"
        elif any(kw in lower for kw in ("skill upgrad", "upskill", "training", "कोर्स")):
            patch["requested_employment_service"] = "skill_upgrade"
        elif any(kw in lower for kw in ("counsel", "guidance", "परामर्श")):
            patch["requested_employment_service"] = "career_counseling"
        elif any(kw in lower for kw in ("job", "placement", "नौकरी", "प्लेसमेंट")):
            patch["requested_employment_service"] = "job_placement"

        # Explicit confirmation
        if any(kw in lower for kw in ("confirm", "confirmed", "correct", "पुष्टि", "सही है")):
            session = self._store.get_session(self._session_id)
            if not session.draft.missing_fields():
                patch["candidate_confirmed"] = True

        # Language hint
        if "hindi" in lower or "हिन्दी" in text or "हिंदी" in text:
            patch["preferred_language"] = "hi"
        elif "english" in lower:
            patch["preferred_language"] = "en"

        if note and patch:
            patch["correction_note"] = note

        return patch, note

    def _next_question(self, missing: list[str], confirmed: bool) -> str:
        if confirmed:
            return (
                "धन्यवाद! आपका ड्राफ्ट पुष्टि के साथ तैयार है। अगले चरण में एक मानव प्लेसमेंट अधिकारी इसकी समीक्षा करेंगे।"
                if self._language == "hi"
                else "Thank you! Your intake draft is confirmed for review. A human placement officer will review and approve it in the next phase."
            )
        if not missing:
            session = self._store.get_session(self._session_id)
            d = session.draft
            if self._language == "hi":
                return (
                    f"कृपया पुष्टि करें: नाम {d.candidate_name}, योग्यता {d.qualification}, "
                    f"ट्रेड {d.trade_or_specialization}, वर्ष {d.completion_year}, "
                    f"प्रमाणपत्र {d.certificate_availability}, सेवा {d.requested_employment_service}। क्या यह सही है?"
                )
            return (
                f"Please confirm your details: Name {d.candidate_name}, "
                f"Qualification {d.qualification}, Trade {d.trade_or_specialization}, "
                f"Year {d.completion_year}, Certificate {d.certificate_availability}, "
                f"Service {d.requested_employment_service}. Is everything correct?"
            )

        first = missing[0]
        questions_hi = {
            "candidate_name": "कृपया अपना पूरा नाम बताएं।",
            "qualification": "आपने कौन सा कोर्स या योग्यता पूरी की है? (जैसे ITI, Diploma, 12th)",
            "trade_or_specialization": "आपका ट्रेड या स्पेशलाइज़ेशन क्या है? (जैसे Electrician, Fitter)",
            "completion_year": "आपने यह कोर्स किस वर्ष पूरा किया था?",
            "certificate_availability": "क्या आपके पास कोर्स का प्रमाणपत्र उपलब्ध है? (हाँ / नहीं / पेंडिंग)",
            "requested_employment_service": "आपको किस रोजगार सेवा की आवश्यकता है? (Job Placement, Apprenticeship, Skill Upgrade, या Counseling)",
        }
        questions_en = {
            "candidate_name": "Could you please tell me your name?",
            "qualification": "Which vocational training qualification have you completed? (e.g., ITI, Diploma, 12th Pass)",
            "trade_or_specialization": "What is your trade or specialization? (e.g., Electrician, Fitter, COPA)",
            "completion_year": "In which year did you complete this course?",
            "certificate_availability": "Do you currently have your course certificate? (Yes, No, or Pending)",
            "requested_employment_service": "Which employment service are you looking for? (Job placement, apprenticeship, skill upgrade, or career counseling)",
        }
        table = questions_hi if self._language == "hi" else questions_en
        return table.get(first, "Please share your next detail.")

    async def _respond_with_audio(self, text: str, frequency_hz: float = 440.0) -> None:
        if self._closed:
            return
        if self._playback_task and not self._playback_task.done():
            self._playback_task.cancel()

        entry = self._store.append_transcript(
            self._session_id, "agent", text, self._language
        )
        await self._send_event(
            {"type": "transcript", "entry": entry.model_dump(mode="json")}
        )

        async def stream_chime() -> None:
            try:
                await self._send_event({"type": "state", "state": "speaking"})
                pcm = _synthesize_pcm16_chime(
                    duration_sec=0.35,
                    sample_rate=OUTPUT_SAMPLE_RATE_HZ,
                    frequency_hz=frequency_hz,
                )
                for chunk in _chunk_bytes(pcm, 4800):
                    if self._closed:
                        return
                    await self._send_event(
                        {
                            "type": "audio_chunk",
                            "data": base64.b64encode(chunk).decode("ascii"),
                            "sample_rate": OUTPUT_SAMPLE_RATE_HZ,
                            "mime_type": "audio/pcm;rate=24000",
                        }
                    )
                    await asyncio.sleep(0.05)
                if not self._closed:
                    await self._send_event({"type": "state", "state": "listening"})
            except asyncio.CancelledError:
                pass

        self._playback_task = asyncio.create_task(stream_chime())

    async def send_audio(self, pcm16_bytes: bytes) -> None:
        if self._closed:
            return
        # Track non-silent frames to show activity cleanly without fabricating transcripts.
        self._speech_frames_since_prompt += 1
        if len(pcm16_bytes) >= 2:
            self._audio_threshold_frames += 1

    async def send_text(self, text: str) -> None:
        if self._closed:
            return
        started = time.perf_counter()
        await self._send_event({"type": "state", "state": "processing"})

        entry = self._store.append_transcript(
            self._session_id, "candidate", text, self._language
        )
        await self._send_event(
            {"type": "transcript", "entry": entry.model_dump(mode="json")}
        )

        patch, _ = self._extract_patch_from_text(text)
        if patch:
            result, changed_fields = execute_tool_call(
                self._store,
                self._session_id,
                "update_candidate_intake_draft",
                patch,
            )
            await self._send_event(
                {
                    "type": "tool_call",
                    "name": "update_candidate_intake_draft",
                    "args": patch,
                    "result": result,
                }
            )
            if changed_fields:
                updated = self._store.get_session(self._session_id)
                if "preferred_language" in changed_fields:
                    self._language = updated.draft.preferred_language
                await self._send_event(
                    {
                        "type": "draft_updated",
                        "draft": updated.draft.model_dump(mode="json"),
                        "changed_fields": changed_fields,
                    }
                )

        session = self._store.get_session(self._session_id)
        missing = session.draft.missing_fields()
        reply = self._next_question(missing, session.draft.candidate_confirmed)

        if not missing and not session.draft.candidate_confirmed:
            confirm_result, _ = execute_tool_call(
                self._store,
                self._session_id,
                "request_candidate_confirmation",
                {"summary_text": reply},
            )
            await self._send_event(
                {
                    "type": "tool_call",
                    "name": "request_candidate_confirmation",
                    "args": {"summary_text": reply},
                    "result": confirm_result,
                }
            )

        latency_ms = round((time.perf_counter() - started) * 1000, 1)
        await self._send_event(
            {
                "type": "metrics",
                "first_audio_latency_ms": latency_ms,
                "transport_mode": self.mode,
            }
        )
        await self._respond_with_audio(reply)

    async def interrupt(self) -> None:
        if self._playback_task and not self._playback_task.done():
            self._playback_task.cancel()
        await self._send_event({"type": "interrupted"})
        await self._send_event({"type": "state", "state": "listening"})

    async def set_language(self, language: SupportedLanguage) -> None:
        self._language = language
        session, changed, _ = self._store.apply_patch(
            self._session_id,
            patch=__import__("app.models.intake", fromlist=["IntakeDraftPatch"]).IntakeDraftPatch(
                preferred_language=language
            ),
            source="user_edit",
        )
        if changed:
            await self._send_event(
                {
                    "type": "draft_updated",
                    "draft": session.draft.model_dump(mode="json"),
                    "changed_fields": changed,
                }
            )
        msg = (
            "भाषा हिन्दी चुनी गई है।"
            if language == "hi"
            else "Language switched to English."
        )
        await self._respond_with_audio(msg)

    async def close(self) -> None:
        self._closed = True
        if self._playback_task and not self._playback_task.done():
            self._playback_task.cancel()
            try:
                await self._playback_task
            except asyncio.CancelledError:
                pass


def create_voice_transport(
    settings: Settings,
    store: IntakeSessionStore,
    session_id: str,
    language: SupportedLanguage,
    send_event: EventSender,
) -> LiveVoiceTransport:
    mode, _, _ = resolve_transport_mode(settings)
    if mode == "gemini_live":
        return GeminiLiveTransport(settings, store, session_id, language, send_event)
    return MockVoiceTransport(store, session_id, language, send_event)
