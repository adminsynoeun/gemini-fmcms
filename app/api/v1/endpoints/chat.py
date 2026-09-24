"""Chat and reasoning endpoints for agent interaction."""

from typing import List
from fastapi import APIRouter, Depends, HTTPException, status
from fastapi.responses import StreamingResponse

from app.api.deps import get_agent_control_service, get_session_manager
from app.schemas.chat import (
    ChatRequest,
    ChatResponse,
    SessionDetail,
)
from app.schemas.common import APIResponse
from app.services.agent_control_service import AgentControlService
from app.services.session_manager import SessionManager

router = APIRouter(prefix="/chat", tags=["Agent Chat & Thinking"])


@router.post("", response_model=ChatResponse, summary="Ask agent with structured thinking reply")
async def chat_with_agent(
    request: ChatRequest,
    agent: AgentControlService = Depends(get_agent_control_service),
) -> ChatResponse:
    """
    Send a message/task to the FMCMS Agent Controller.
    The agent undergoes an internal thinking/reasoning cycle using Gemini thinking mode,
    extracts structured thinking steps, and outputs a complete response.
    """
    try:
        response = await agent.ask(request)
        return response
    except Exception as e:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Agent reasoning failed: {str(e)}",
        )


@router.post("/stream", summary="Stream agent reasoning and answer via SSE")
async def stream_chat_with_agent(
    request: ChatRequest,
    agent: AgentControlService = Depends(get_agent_control_service),
):
    """
    Stream the agent's thought process and response tokens in real-time
    using Server-Sent Events (SSE).

    Event types yielded in stream:
    - `init`: session and agent metadata
    - `thought`: incremental thinking/reasoning chunks
    - `answer`: incremental final response chunks
    - `metadata`: performance and model diagnostics
    - `done`: completion marker
    """
    return StreamingResponse(
        agent.stream_ask(request),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",
        },
    )


@router.get("/sessions", response_model=APIResponse[List[SessionDetail]], summary="List all active sessions")
async def list_sessions(
    sessions: SessionManager = Depends(get_session_manager),
) -> APIResponse[List[SessionDetail]]:
    """Retrieve metadata and history count for all active conversation sessions."""
    active_sessions = sessions.list_sessions()
    return APIResponse(
        success=True,
        message=f"Retrieved {len(active_sessions)} session(s)",
        data=active_sessions,
    )


@router.get("/sessions/{session_id}", response_model=APIResponse[SessionDetail], summary="Get session history")
async def get_session(
    session_id: str,
    sessions: SessionManager = Depends(get_session_manager),
) -> APIResponse[SessionDetail]:
    """Retrieve full conversation history, thoughts, and metadata for a specific session."""
    detail = sessions.get_session_detail(session_id)
    if not detail:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Session '{session_id}' not found",
        )
    return APIResponse(
        success=True,
        message=f"Session '{session_id}' history retrieved",
        data=detail,
    )


@router.delete("/sessions/{session_id}", response_model=APIResponse[dict], summary="Delete/clear session")
async def delete_session(
    session_id: str,
    sessions: SessionManager = Depends(get_session_manager),
) -> APIResponse[dict]:
    """Delete a conversation session and clear its context memory."""
    deleted = sessions.delete_session(session_id)
    if not deleted:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Session '{session_id}' not found",
        )
    return APIResponse(
        success=True,
        message=f"Session '{session_id}' deleted successfully",
        data={"session_id": session_id, "deleted": True},
    )
