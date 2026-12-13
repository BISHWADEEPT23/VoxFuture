"""Server-verified authentication and RBAC for VoxFuture DEV-04.

- Production mode: verifies Firebase ID tokens only; test tokens are strictly rejected.
- Local development mode (ALLOW_TEST_AUTH=true, auto-disabled in production):
  accepts explicitly labelled synthetic dev tokens via `X-Dev-Token`:
    - `dev-candidate-<uid>` -> role=candidate, actor_id=<uid>
    - `dev-officer-<uid>-<institution>` -> role=officer, actor_id=<uid>, institution_id=<institution>
    - `dev-admin-<uid>` -> role=admin, actor_id=<uid>
    - `dev-ai-agent` -> role=ai_agent (explicitly blocked from officer approval/commit!)
  Never trusts raw frontend role flags.
"""

from __future__ import annotations

from typing import Literal, Optional

from fastapi import Depends, Header, HTTPException, status
from pydantic import BaseModel

from app.core.config import Settings, get_settings

ActorRole = Literal["candidate", "officer", "admin", "ai_agent"]


class AuthenticatedActor(BaseModel):
    actor_id: str
    role: ActorRole
    institution_id: Optional[str] = None
    auth_mode: Literal["firebase", "dev_test_auth"]


def parse_dev_token(token: str, default_institution: str) -> AuthenticatedActor:
    cleaned = token.strip()
    if cleaned == "dev-ai-agent":
        return AuthenticatedActor(
            actor_id="gemini-live-agent",
            role="ai_agent",
            institution_id=None,
            auth_mode="dev_test_auth",
        )
    if cleaned.startswith("dev-candidate-") and len(cleaned) > len("dev-candidate-"):
        uid = cleaned[len("dev-candidate-") :].strip()
        if uid:
            return AuthenticatedActor(
                actor_id=uid,
                role="candidate",
                institution_id=default_institution,
                auth_mode="dev_test_auth",
            )
    if cleaned.startswith("dev-officer-"):
        rest = cleaned[len("dev-officer-") :].strip()
        if ":" in rest:
            uid, inst = rest.split(":", 1)
        elif "__" in rest:
            uid, inst = rest.split("__", 1)
        else:
            uid, inst = rest, default_institution
        uid = uid.strip()
        inst = inst.strip() or default_institution
        if uid:
            return AuthenticatedActor(
                actor_id=uid,
                role="officer",
                institution_id=inst,
                auth_mode="dev_test_auth",
            )
    if cleaned.startswith("dev-admin-") and len(cleaned) > len("dev-admin-"):
        uid = cleaned[len("dev-admin-") :].strip()
        if uid:
            return AuthenticatedActor(
                actor_id=uid,
                role="admin",
                institution_id=None,
                auth_mode="dev_test_auth",
            )
    raise HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="Invalid development authentication token.",
    )


def _verify_firebase_token(bearer_token: str) -> AuthenticatedActor:
    """Verify a Firebase ID token in production using firebase_admin + ADC."""
    try:
        import firebase_admin  # type: ignore[import-untyped]
        import firebase_admin.auth as fb_auth  # type: ignore[import-untyped]

        settings = get_settings()
        if not firebase_admin._apps:
            options = (
                {"projectId": settings.google_cloud_project}
                if settings.google_cloud_project
                else None
            )
            firebase_admin.initialize_app(options=options)

        decoded = fb_auth.verify_id_token(bearer_token)
        uid = str(decoded.get("uid") or decoded.get("sub") or "")
        role = str(decoded.get("role") or "")
        if role not in {"candidate", "officer", "admin"}:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Account lacks an approved role claim.",
            )
        inst = decoded.get("institution_id")
        if not uid:
            raise ValueError("Missing uid in token")
        return AuthenticatedActor(
            actor_id=uid,
            role=role,  # type: ignore[arg-type]
            institution_id=str(inst) if inst else None,
            auth_mode="firebase",
        )
    except HTTPException:
        raise
    except Exception as exc:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Firebase ID token verification failed.",
        ) from exc


def get_current_actor(
    authorization: Optional[str] = Header(default=None),
    x_dev_token: Optional[str] = Header(default=None, alias="X-Dev-Token"),
    settings: Settings = Depends(get_settings),
) -> AuthenticatedActor:
    # 1. Production strictly rejects test auth headers.
    if x_dev_token is not None:
        if settings.is_production or not settings.allow_test_auth:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Development test credentials are strictly rejected in production.",
            )
        return parse_dev_token(x_dev_token, settings.default_institution_id)

    # 2. Bearer token path (Firebase Auth in production).
    if authorization and authorization.lower().startswith("bearer "):
        token = authorization[7:].strip()
        if not token:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Empty bearer token.",
            )
        if settings.is_production or not settings.allow_test_auth:
            return _verify_firebase_token(token)
        # Allow dev-* tokens via Bearer too when test auth is enabled in local dev.
        if token.startswith("dev-"):
            return parse_dev_token(token, settings.default_institution_id)
        return _verify_firebase_token(token)

    # 3. No auth header provided:
    if settings.is_production or not settings.allow_test_auth:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Authentication required.",
        )

    # Explicit local-dev default synthetic candidate ONLY when ALLOW_TEST_AUTH=true.
    return AuthenticatedActor(
        actor_id="demo-candidate",
        role="candidate",
        institution_id=settings.default_institution_id,
        auth_mode="dev_test_auth",
    )


def require_officer(
    actor: AuthenticatedActor = Depends(get_current_actor),
) -> AuthenticatedActor:
    if actor.role == "ai_agent":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="AI agents are strictly prohibited from officer approval or case commitment.",
        )
    if actor.role not in {"officer", "admin"}:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Authenticated human officer role is required.",
        )
    return actor
