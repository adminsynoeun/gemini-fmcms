"""Health check and system readiness endpoints."""

from typing import Any, Dict
from fastapi import APIRouter, Depends

from app.api.deps import get_agent_control_service, get_settings
from app.core.config import Settings
from app.schemas.agent import AgentState
from app.schemas.common import APIResponse
from app.services.agent_control_service import AgentControlService

router = APIRouter(tags=["Health & Status"])


@router.get("/health", response_model=APIResponse[Dict[str, Any]])
async def health_check(
    settings: Settings = Depends(get_settings),
    agent: AgentControlService = Depends(get_agent_control_service),
) -> APIResponse[Dict[str, Any]]:
    """Comprehensive health check verifying agent control service and Gemini readiness."""
    status: AgentState = agent.get_status()

    return APIResponse(
        success=True,
        message="Gemini FMCMS Agent Control Service is operational",
        data={
            "status": "healthy",
            "project": settings.PROJECT_NAME,
            "version": settings.APP_VERSION,
            "environment": settings.APP_ENV,
            "agent_id": status.agent_id,
            "agent_status": status.status,
            "model": settings.GEMINI_MODEL,
            "thinking_enabled": settings.GEMINI_INCLUDE_THOUGHTS,
            "gemini_api_configured": status.gemini_connected,
            "active_sessions": status.active_sessions,
            "uptime_seconds": status.uptime_seconds,
        },
    )
