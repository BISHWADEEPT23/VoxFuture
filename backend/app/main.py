"""FastAPI entrypoint for VoxFuture."""

from __future__ import annotations

from pathlib import Path

from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from app.api.router import api_router
from app.core.config import get_settings
from app.core.logging import configure_logging

configure_logging()
settings = get_settings()

app = FastAPI(
    title=f"{settings.app_name} API",
    version=settings.app_version,
    description=(
        "Multilingual, action-oriented voice intake API for vocational training "
        "institutes and placement centres."
    ),
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origins,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(api_router)


@app.get("/healthz", tags=["root"])
def healthz() -> dict[str, str]:
    return {"status": "ok", "service": settings.app_name, "version": settings.app_version}


# Single-service Cloud Run support: serve compiled React SPA when present.
_FRONTEND_DIST = Path(__file__).resolve().parents[2] / "frontend" / "dist"
if not _FRONTEND_DIST.exists():
    # Fallback container path (/app/static)
    _FRONTEND_DIST = Path(__file__).resolve().parents[1] / "static"

if _FRONTEND_DIST.exists():
    _assets_dir = _FRONTEND_DIST / "assets"
    if _assets_dir.exists():
        app.mount("/assets", StaticFiles(directory=str(_assets_dir)), name="assets")

    @app.get("/", include_in_schema=False)
    def serve_spa_root() -> FileResponse:
        return FileResponse(str(_FRONTEND_DIST / "index.html"))

    @app.get("/{full_path:path}", include_in_schema=False)
    def serve_spa_fallback(full_path: str) -> FileResponse:
        if full_path.startswith("api/"):
            raise HTTPException(status_code=404, detail="API route not found")
        candidate = (_FRONTEND_DIST / full_path).resolve()
        if (
            candidate.is_file()
            and str(candidate).startswith(str(_FRONTEND_DIST.resolve()))
        ):
            return FileResponse(str(candidate))
        return FileResponse(str(_FRONTEND_DIST / "index.html"))
else:
    @app.get("/", tags=["root"])
    def root() -> dict[str, str]:
        return {
            "service": settings.app_name,
            "version": settings.app_version,
            "health": "/api/v1/health",
        }
