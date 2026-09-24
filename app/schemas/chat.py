"""Chat and reasoning schemas for Gemini FMCMS."""

from datetime import datetime, timezone
from enum import Enum
from typing import Any, Dict, List, Optional
from pydantic import BaseModel, Field


def utc_now() -> datetime:
    """Return timezone-aware current UTC datetime."""
    return datetime.now(timezone.utc)


class MessageRole(str, Enum):
    """Role of the message author."""
    USER = "user"
    ASSISTANT = "assistant"
    SYSTEM = "system"
    THOUGHT = "thought"


class ThinkingStep(BaseModel):
    """Individual structured step within the model's reasoning/thinking cycle."""
    step_index: int = Field(description="Step index (1-based)")
    thought: str = Field(description="Reasoning or internal reflection content")
    timestamp: datetime = Field(default_factory=utc_now, description="Step timestamp")


class ChatMessage(BaseModel):
    """A message in a conversation thread."""
    role: MessageRole = Field(description="Role of the sender")
    content: str = Field(description="Textual content of the message")
    thoughts: Optional[str] = Field(default=None, description="Thinking process captured during generation")
    timestamp: datetime = Field(default_factory=utc_now, description="Creation timestamp")


class ChatRequest(BaseModel):
    """Request payload for chatting with the agent."""
    message: str = Field(..., min_length=1, description="User prompt or question to the agent")
    session_id: Optional[str] = Field(default=None, description="Session ID for ongoing conversation")
    system_prompt: Optional[str] = Field(default=None, description="Custom system prompt override")
    include_thinking: bool = Field(default=True, description="Whether to include thought process in reply")
    thinking_budget: Optional[int] = Field(default=None, description="Optional override for thinking token budget")


class ChatResponse(BaseModel):
    """Structured response containing final answer and thinking reasoning."""
    session_id: str = Field(description="Active session ID")
    role: MessageRole = Field(default=MessageRole.ASSISTANT, description="Sender role")
    content: str = Field(description="Final formulated answer/response to the user")
    thinking: Optional[str] = Field(default=None, description="Model's internal reasoning process")
    thinking_steps: List[ThinkingStep] = Field(default_factory=list, description="Structured breakdown of thinking steps")
    model: str = Field(description="Gemini model identifier used")
    duration_ms: float = Field(description="Execution latency in milliseconds")
    timestamp: datetime = Field(default_factory=utc_now, description="Response timestamp")
    metadata: Dict[str, Any] = Field(default_factory=dict, description="Additional model/run metadata")


class SessionDetail(BaseModel):
    """Conversation session metadata and full message history."""
    session_id: str = Field(description="Unique session identifier")
    created_at: datetime = Field(description="Session creation timestamp")
    updated_at: datetime = Field(description="Last update timestamp")
    message_count: int = Field(description="Number of messages in the session")
    history: List[ChatMessage] = Field(default_factory=list, description="Ordered conversation history")
