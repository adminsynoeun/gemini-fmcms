"""Agent control and management schemas."""

from datetime import datetime, timezone
from enum import Enum
from typing import Any, Dict, List, Optional
from pydantic import BaseModel, Field


def utc_now() -> datetime:
    """Return timezone-aware current UTC datetime."""
    return datetime.now(timezone.utc)


class AgentStatus(str, Enum):
    """Operational status of the Agent Control Service."""
    IDLE = "idle"
    THINKING = "thinking"
    EXECUTING = "executing"
    RESPONDING = "responding"
    ERROR = "error"


class AgentCapability(BaseModel):
    """Specific functional capability exposed by the agent."""
    name: str = Field(description="Capability identifier")
    description: str = Field(description="Human-readable description of what this capability does")
    enabled: bool = Field(default=True, description="Whether capability is active")


class AgentState(BaseModel):
    """Comprehensive snapshot of the agent's current runtime status."""
    agent_id: str = Field(description="Unique agent service instance ID")
    name: str = Field(description="Agent display name")
    status: AgentStatus = Field(description="Current agent execution state")
    model: str = Field(description="Configured Gemini model")
    thinking_enabled: bool = Field(description="Whether thinking reasoning mode is active")
    active_sessions: int = Field(description="Count of currently tracked active conversation sessions")
    uptime_seconds: float = Field(description="Seconds since service initialization")
    capabilities: List[AgentCapability] = Field(default_factory=list, description="Available agent capabilities")
    gemini_connected: bool = Field(description="Whether a valid Gemini API key is configured and ready")


class AgentActionRequest(BaseModel):
    """Request to trigger an agent-controlled command/action."""
    action: str = Field(..., description="Action name (e.g., summarize_session, analyze, diagnostics, reset_session)")
    parameters: Dict[str, Any] = Field(default_factory=dict, description="Parameters specific to the action")
    session_id: Optional[str] = Field(default=None, description="Target session if applicable")
    reason: Optional[str] = Field(default=None, description="Optional intent or reason for action execution")


class AgentActionResponse(BaseModel):
    """Result of an executed agent action with reasoning trace."""
    success: bool = Field(description="Whether action executed successfully")
    action: str = Field(description="The action that was executed")
    status: AgentStatus = Field(description="Agent status after completion")
    thinking_process: Optional[str] = Field(default=None, description="Reasoning trace leading to the action outcome")
    result: Any = Field(default=None, description="Resulting data or payload")
    message: str = Field(description="Human-readable status summary")
    duration_ms: float = Field(description="Time taken to process action in ms")
    timestamp: datetime = Field(default_factory=utc_now, description="Completion timestamp")
