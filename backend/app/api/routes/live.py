"""DEV-02 session, consent, and Gemini Live WebSocket endpoints."""

from __future__ import annotations

import base64
import json
import logging
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, WebSocket, WebSocketDisconnect, status

from app.core.auth import (
    AuthenticatedActor,
    _verify_firebase_token,
    get_current_actor,
    parse_dev_token,
)
from app.core.config import Settings, get_settings
from app.models.intake import (
    CreateSessionRequest,
    IntakeDraftPatch,
    IntakeSession,
    LiveStatusResponse,
    SupportedLanguage,
)
from app.services.intake_store import (
    ConsentRequiredError,
    SessionNotFoundError,
    intake_store,
)
from app.services.voice_engine import (
    INPUT_SAMPLE_RATE_HZ,
    OUTPUT_SAMPLE_RATE_HZ,
    AuthConfigurationError,
    create_voice_transport,
    resolve_transport_mode,
    resolve_voice_provider,
)

logger = logging.getLogger(__name__)
router = APIRouter(tags=["live-intake"])


@router.get("/live/status", response_model=LiveStatusResponse)
def get_live_status(settings: Settings = Depends(get_settings)) -> LiveStatusResponse:
    try:
        mode, provider, is_live, detail = resolve_voice_provider(settings)
    except AuthConfigurationError as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=str(exc),
        ) from exc
    return LiveStatusResponse(
        transport_mode=mode,
        provider=provider,
        is_live_gemini_authenticated=is_live,
        configured_model=settings.gemini_live_model,
        input_sample_rate_hz=INPUT_SAMPLE_RATE_HZ,
        output_sample_rate_hz=OUTPUT_SAMPLE_RATE_HZ,
        detail=detail,
    )


def _check_session_access(session, actor: AuthenticatedActor) -> None:
    if actor.role == "admin":
        return
    if actor.role == "candidate":
        if session.candidate_uid != actor.actor_id:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Candidates can only access their own intake sessions.",
            )
        return
    if actor.role == "officer":
        if session.institution_id != actor.institution_id:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Officers can only access sessions assigned to their institution.",
            )
        return


@router.post(
    "/sessions",
    response_model=IntakeSession,
    status_code=status.HTTP_201_CREATED,
)
def create_intake_session(
    payload: CreateSessionRequest,
    settings: Settings = Depends(get_settings),
    actor: AuthenticatedActor = Depends(get_current_actor),
) -> IntakeSession:
    try:
        mode, _, _ = resolve_transport_mode(settings)
    except AuthConfigurationError as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=str(exc),
        ) from exc
    return intake_store.create_session(
        request=payload,
        transport_mode=mode,
        model_id=settings.gemini_live_model,
        candidate_uid=actor.actor_id,
        institution_id=payload.institution_id or actor.institution_id or settings.default_institution_id,
    )


@router.get("/sessions/{session_id}", response_model=IntakeSession)
def get_intake_session(
    session_id: str,
    actor: AuthenticatedActor = Depends(get_current_actor),
) -> IntakeSession:
    try:
        session = intake_store.get_session(session_id)
    except SessionNotFoundError as exc:
        raise HTTPException(status_code=404, detail="Session not found") from exc
    _check_session_access(session, actor)
    return session


@router.patch("/sessions/{session_id}/draft", response_model=IntakeSession)
def update_intake_draft(
    session_id: str,
    patch: IntakeDraftPatch,
    actor: AuthenticatedActor = Depends(get_current_actor),
) -> IntakeSession:
    try:
        existing = intake_store.get_session(session_id)
    except SessionNotFoundError as exc:
        raise HTTPException(status_code=404, detail="Session not found") from exc
    _check_session_access(existing, actor)
    updated, _, _ = intake_store.apply_patch(
        session_id=session_id,
        patch=patch,
        source="user_edit",
        actor_id=actor.actor_id,
        actor_role=actor.role,
    )
    return updated


@router.post("/sessions/{session_id}/end", response_model=IntakeSession)
def end_intake_session(
    session_id: str,
    actor: AuthenticatedActor = Depends(get_current_actor),
) -> IntakeSession:
    try:
        existing = intake_store.get_session(session_id)
    except SessionNotFoundError as exc:
        raise HTTPException(status_code=404, detail="Session not found") from exc
    _check_session_access(existing, actor)
    return intake_store.end_session(session_id)


@router.websocket("/live/ws/{session_id}")
async def live_voice_websocket(websocket: WebSocket, session_id: str) -> None:
    await websocket.accept()
    settings = get_settings()

    # Enforce explicit candidate consent BEFORE initializing voice transport.
    try:
        session = intake_store.require_consented_session(session_id)
    except SessionNotFoundError:
        await websocket.send_json(
            {
                "type": "error",
                "code": "session_not_found",
                "message": "Intake session was not found.",
            }
        )
        await websocket.close(code=4404, reason="Session not found")
        return
    except ConsentRequiredError as exc:
        await websocket.send_json(
            {
                "type": "error",
                "code": "consent_required",
                "message": str(exc),
            }
        )
        await websocket.close(code=4403, reason="Consent required")
        return

    # Secure WebSocket authentication (token sent as first JSON frame, NEVER in URL query string).
    if settings.is_production or not settings.allow_test_auth:
        try:
            raw_auth = await websocket.receive_text()
            auth_msg = json.loads(raw_auth)
            if auth_msg.get("type") != "auth" or not isinstance(auth_msg.get("token"), str):
                raise ValueError("Missing auth frame")
            ws_actor = _verify_firebase_token(auth_msg["token"])
        except Exception:
            await websocket.send_json(
                {
                    "type": "error",
                    "code": "auth_required",
                    "message": "Valid Firebase authentication frame is required.",
                }
            )
            await websocket.close(code=4401, reason="Authentication required")
            return

        if ws_actor.role == "candidate" and session.candidate_uid != ws_actor.actor_id:
            await websocket.send_json(
                {
                    "type": "error",
                    "code": "forbidden",
                    "message": "Candidates may only connect to their own intake session.",
                }
            )
            await websocket.close(code=4403, reason="Forbidden")
            return
        if ws_actor.role == "officer" and session.institution_id != ws_actor.institution_id:
            await websocket.send_json(
                {
                    "type": "error",
                    "code": "forbidden",
                    "message": "Cross-institution WebSocket access denied.",
                }
            )
            await websocket.close(code=4403, reason="Forbidden")
            return

    async def send_event(event: dict[str, Any]) -> None:
        await websocket.send_json(event)

    try:
        transport = create_voice_transport(
            settings=settings,
            store=intake_store,
            session_id=session_id,
            language=session.draft.preferred_language,
            send_event=send_event,
        )
    except AuthConfigurationError as exc:
        await send_event(
            {
                "type": "error",
                "code": "auth_configuration_required",
                "message": str(exc),
            }
        )
        await websocket.close(code=4401, reason="Authentication required")
        return

    try:
        _, provider, _, _ = resolve_voice_provider(settings)
        await send_event(
            {
                "type": "ready",
                "session_id": session_id,
                "transport_mode": transport.mode,
                "provider": provider,
                "model_id": settings.gemini_live_model,
                "input_sample_rate_hz": INPUT_SAMPLE_RATE_HZ,
                "output_sample_rate_hz": OUTPUT_SAMPLE_RATE_HZ,
                "draft": session.draft.model_dump(mode="json"),
            }
        )
        await transport.start()

        while True:
            raw = await websocket.receive_text()
            try:
                message = json.loads(raw)
            except json.JSONDecodeError:
                await send_event(
                    {
                        "type": "error",
                        "code": "invalid_json",
                        "message": "Message must be valid JSON.",
                    }
                )
                continue

            msg_type = message.get("type")
            if msg_type == "auth":
                # Accept optional auth frame in dev mode without logging token contents.
                if isinstance(message.get("token"), str) and message["token"].startswith("dev-"):
                    parse_dev_token(message["token"], settings.default_institution_id)
                continue
            event_id = message.get("client_event_id")
            if msg_type in {"text_input", "set_language", "end_session"}:
                if intake_store.mark_event_seen(session_id, event_id):
                    continue

            if msg_type == "audio_chunk":
                b64_data = message.get("data")
                if isinstance(b64_data, str) and b64_data:
                    try:
                        pcm_bytes = base64.b64decode(b64_data)
                        await transport.send_audio(pcm_bytes)
                    except Exception:
                        await send_event(
                            {
                                "type": "error",
                                "code": "invalid_audio_chunk",
                                "message": "Failed to decode base64 PCM16 audio chunk.",
                            }
                        )
            elif msg_type == "text_input":
                text = (message.get("text") or "").strip()
                if text:
                    await transport.send_text(text)
            elif msg_type == "interrupt":
                await transport.interrupt()
            elif msg_type == "set_language":
                lang: SupportedLanguage = (
                    "hi" if message.get("language") == "hi" else "en"
                )
                await transport.set_language(lang)
            elif msg_type == "ping":
                await send_event({"type": "pong", "ts": message.get("ts")})
            elif msg_type == "end_session":
                ended = intake_store.end_session(session_id)
                await send_event(
                    {
                        "type": "session_ended",
                        "session_id": session_id,
                        "status": ended.status,
                    }
                )
                break
            else:
                await send_event(
                    {
                        "type": "error",
                        "code": "unsupported_message_type",
                        "message": f"Unsupported message type: {msg_type}",
                    }
                )
    except WebSocketDisconnect:
        logger.info("WebSocket disconnected for session=%s", session_id)
    except Exception as exc:
        logger.warning(
            "WebSocket session error for session=%s: %s",
            session_id,
            type(exc).__name__,
        )
        try:
            await send_event(
                {
                    "type": "error",
                    "code": "transport_error",
                    "message": "Voice transport encountered an error.",
                }
            )
        except Exception:
            pass
    finally:
        await transport.close()
