"""Agent lifecycle control and action execution endpoints."""

from fastapi import APIRouter, Depends, HTTPException, status

from app.api.deps import get_agent_control_service
from app.schemas.agent import (
    AgentActionRequest,
    AgentActionResponse,
    AgentState,
)
from app.schemas.common import APIResponse
from app.services.agent_control_service import AgentControlService

router = APIRouter(prefix="/agent", tags=["Agent Control Service"])


@router.get("/status", response_model=APIResponse[AgentState], summary="Get agent operational status")
async def get_agent_status(
    agent: AgentControlService = Depends(get_agent_control_service),
) -> APIResponse[AgentState]:
    """Inspect current agent controller state, active sessions, and model parameters."""
    state = agent.get_status()
    return APIResponse(
        success=True,
        message="Agent controller state retrieved",
        data=state,
    )


@router.post("/action", response_model=AgentActionResponse, summary="Execute agent control action")
async def execute_agent_action(
    request: AgentActionRequest,
    agent: AgentControlService = Depends(get_agent_control_service),
) -> AgentActionResponse:
    """
    Trigger an agent control action (e.g. summarize_session, diagnostics, reset_session, custom).
    Includes the agent's internal reasoning trace leading to the outcome.
    """
    try:
        response = await agent.execute_action(request)
        return response
    except Exception as e:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Agent action execution failed: {str(e)}",
        )
