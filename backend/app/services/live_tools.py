"""Typed Gemini Live function-calling declarations and tool executor."""

from __future__ import annotations

from typing import Any

from google.genai import types
from pydantic import ValidationError

from app.models.intake import IntakeDraftPatch, SupportedLanguage
from app.services.intake_store import IntakeSessionStore


def build_system_instruction(language: SupportedLanguage) -> str:
    lang_guidance = (
        "Respond primarily in clear, natural Hindi (Devanagari script for transcripts), "
        "mixing common vocational English terms like ITI, Electrician, Fitter, or Apprenticeship naturally."
        if language == "hi"
        else "Respond in clear, warm, simple English suitable for vocational training candidates."
    )
    return (
        "You are VoxFuture, a multilingual employment service intake assistant for "
        "vocational training institutes and placement centres.\n"
        f"{lang_guidance}\n"
        "STRICT RULES:\n"
        "1. Ask ONLY ONE relevant question at a time.\n"
        "2. Collect these fields: candidate_name, preferred_language, qualification, "
        "trade_or_specialization, completion_year, certificate_availability, "
        "requested_employment_service.\n"
        "3. Immediately call `update_candidate_intake_draft` whenever the candidate "
        "provides or corrects any field.\n"
        "4. Accept corrections gracefully and overwrite only the corrected field(s).\n"
        "5. NEVER invent, guess, or fabricate missing information.\n"
        "6. Use synthetic demonstration data only; do not ask for Aadhaar, bank, or sensitive IDs.\n"
        "7. Once all required fields are collected, read back a concise summary and call "
        "`request_candidate_confirmation` to ask the candidate to confirm accuracy.\n"
        "8. Do NOT claim the case is registered or approved; explain that a human placement "
        "officer will review and approve it in the next step."
    )


def get_gemini_live_tools() -> list[types.Tool]:
    """Return typed FunctionDeclarations compatible with google-genai 2.18.0."""
    update_draft_decl = types.FunctionDeclaration(
        name="update_candidate_intake_draft",
        description=(
            "Update or correct one or more fields in the candidate's employment "
            "service intake draft. Only pass fields explicitly stated by the candidate."
        ),
        parameters=types.Schema(
            type=types.Type.OBJECT,
            properties={
                "candidate_name": types.Schema(
                    type=types.Type.STRING,
                    description="Candidate full or preferred name (synthetic demo data).",
                ),
                "preferred_language": types.Schema(
                    type=types.Type.STRING,
                    enum=["en", "hi"],
                    description="Preferred language code: 'en' (English) or 'hi' (Hindi).",
                ),
                "qualification": types.Schema(
                    type=types.Type.STRING,
                    description="Highest vocational/academic qualification (e.g., ITI, Diploma, 12th Pass).",
                ),
                "trade_or_specialization": types.Schema(
                    type=types.Type.STRING,
                    description="Trade or specialization (e.g., Electrician, Fitter, COPA, Welder).",
                ),
                "completion_year": types.Schema(
                    type=types.Type.INTEGER,
                    description="Year course was completed (1970-2030).",
                ),
                "certificate_availability": types.Schema(
                    type=types.Type.STRING,
                    enum=["yes", "no", "pending", "unknown"],
                    description="Whether the candidate currently has their course certificate.",
                ),
                "requested_employment_service": types.Schema(
                    type=types.Type.STRING,
                    enum=[
                        "job_placement",
                        "apprenticeship",
                        "skill_upgrade",
                        "self_employment",
                        "career_counseling",
                        "undecided",
                    ],
                    description="Primary employment service requested by the candidate.",
                ),
                "candidate_confirmed": types.Schema(
                    type=types.Type.BOOLEAN,
                    description="True only after the candidate explicitly confirms the read-back summary.",
                ),
                "correction_note": types.Schema(
                    type=types.Type.STRING,
                    description="Short note if the candidate corrected a previously stated field.",
                ),
            },
        ),
    )

    confirm_decl = types.FunctionDeclaration(
        name="request_candidate_confirmation",
        description=(
            "Signal that the intake draft is complete and you are requesting explicit "
            "candidate confirmation of the summary before human officer review."
        ),
        parameters=types.Schema(
            type=types.Type.OBJECT,
            properties={
                "summary_text": types.Schema(
                    type=types.Type.STRING,
                    description="Concise summary read back to the candidate for confirmation.",
                )
            },
            required=["summary_text"],
        ),
    )

    return [types.Tool(function_declarations=[update_draft_decl, confirm_decl])]


def execute_tool_call(
    store: IntakeSessionStore,
    session_id: str,
    name: str,
    args: dict[str, Any],
) -> tuple[dict[str, Any], list[str]]:
    """Execute a live tool call against the intake store and return JSON result."""
    if name == "update_candidate_intake_draft":
        try:
            patch = IntakeDraftPatch(**args)
        except ValidationError as exc:
            return (
                {
                    "ok": False,
                    "error": "validation_failed",
                    "details": exc.errors(include_url=False),
                },
                [],
            )

        session, changed_fields, _ = store.apply_patch(
            session_id=session_id,
            patch=patch,
            source="voice_agent",
        )
        return (
            {
                "ok": True,
                "changed_fields": changed_fields,
                "missing_fields": session.draft.missing_fields(),
                "revision": session.draft.revision,
            },
            changed_fields,
        )

    if name == "request_candidate_confirmation":
        session = store.get_session(session_id)
        missing = session.draft.missing_fields()
        return (
            {
                "ok": len(missing) == 0,
                "missing_fields": missing,
                "summary_received": bool(args.get("summary_text")),
                "candidate_confirmed": session.draft.candidate_confirmed,
            },
            [],
        )

    return (
        {
            "ok": False,
            "error": f"unknown_tool:{name}",
        },
        [],
    )
