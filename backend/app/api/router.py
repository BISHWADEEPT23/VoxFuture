"""Root API router."""

from fastapi import APIRouter

from app.api.routes.documents import router as documents_router
from app.api.routes.health import router as health_router
from app.api.routes.live import router as live_router
from app.api.routes.routing import router as routing_router
from app.api.routes.workflow import router as workflow_router

api_router = APIRouter(prefix="/api/v1")
api_router.include_router(health_router)
api_router.include_router(live_router)
api_router.include_router(routing_router)
api_router.include_router(workflow_router)
api_router.include_router(documents_router)
