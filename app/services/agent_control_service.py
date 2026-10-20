"""Agent Control Service orchestrating reasoning, chat, and lifecycle."""

import json
import time
from typing import AsyncGenerator, Dict, List, Optional

from app.core.config import Settings
from app.core.logging import get_logger
from app.schemas.agent import (
    AgentActionRequest,
    AgentActionResponse,
    AgentCapability,
    AgentState,
    AgentStatus,
)
from app.schemas.chat import (
    ChatMessage,
    ChatRequest,
    ChatResponse,
    MessageRole,
    ThinkingStep,
)
from app.services.gemini_service import GeminiService
from app.services.session_manager import SessionManager

logger = get_logger("agent_control_service")


class AgentControlService:
    """Core control service managing agent lifecycle, reasoning cycles, and session state."""

    def __init__(
        self,
        settings: Settings,
        gemini_service: GeminiService,
        session_manager: SessionManager,
        db_service: Optional[Any] = None,
    ):
        self.settings = settings
        self.gemini = gemini_service
        self.sessions = session_manager
        self.db = db_service
        self.status = AgentStatus.IDLE
        self.start_time = time.time()
        self.agent_id = f"fmcms-agent-{int(self.start_time)}"

    def get_capabilities(self) -> List[AgentCapability]:
        """Return list of agent capabilities."""
        return [
            AgentCapability(
                name="thinking_chat",
                description="Processes multi-turn queries with visible reasoning and thought extraction",
                enabled=True,
            ),
            AgentCapability(
                name="sse_streaming",
                description="Streams thoughts and final response tokens in real-time via Server-Sent Events",
                enabled=True,
            ),
            AgentCapability(
                name="session_management",
                description="Tracks multi-session state, conversation history, and context limits",
                enabled=True,
            ),
            AgentCapability(
                name="mission_control_actions",
                description="Executes control commands, system diagnostics, and contextual analysis",
                enabled=True,
            ),
            AgentCapability(
                name="fabric_control_database",
                description="Direct SQL Server integration (fc_enterprise) with 50 manufacturing tables and AI Text-to-SQL reasoning",
                enabled=True,
            ),
        ]

    def get_status(self) -> AgentState:
        """Get current operational state of the agent controller."""
        uptime = round(time.time() - self.start_time, 2)
        return AgentState(
            agent_id=self.agent_id,
            name=self.settings.AGENT_NAME,
            status=self.status,
            model=self.settings.GEMINI_MODEL,
            thinking_enabled=self.settings.GEMINI_INCLUDE_THOUGHTS,
            active_sessions=self.sessions.count(),
            uptime_seconds=uptime,
            capabilities=self.get_capabilities(),
            gemini_connected=self.gemini.is_configured,
        )

    async def ask(self, request: ChatRequest) -> ChatResponse:
        """
        Ask the agent a question or assign a command.
        The agent reasons through the input (thinking mode) and returns a structured response.
        """
        session_id = self.sessions.get_or_create_session(request.session_id)

        # 1. Record incoming user message
        self.sessions.add_message(
            session_id=session_id,
            role=MessageRole.USER,
            content=request.message,
        )

        # 2. Get history (excluding current message)
        history = self.sessions.get_history(session_id)[:-1]

        # 3. Transition status to THINKING
        self.status = AgentStatus.THINKING
        logger.info("Agent [%s] entering THINKING state for session [%s]", self.agent_id, session_id)

        try:
            content, thinking, thinking_steps, metadata = await self.gemini.generate_with_thinking(
                prompt=request.message,
                history=history,
                system_prompt=request.system_prompt,
                include_thinking=request.include_thinking,
                thinking_budget=request.thinking_budget,
            )

            # 4. Transition to RESPONDING
            self.status = AgentStatus.RESPONDING

            # 5. Record assistant message with thoughts
            self.sessions.add_message(
                session_id=session_id,
                role=MessageRole.ASSISTANT,
                content=content,
                thoughts=thinking,
            )

            # 6. Reset status to IDLE
            self.status = AgentStatus.IDLE

            return ChatResponse(
                session_id=session_id,
                role=MessageRole.ASSISTANT,
                content=content,
                thinking=thinking,
                thinking_steps=thinking_steps,
                model=metadata.get("model", self.settings.GEMINI_MODEL),
                duration_ms=metadata.get("duration_ms", 0.0),
                metadata=metadata,
            )

        except Exception as e:
            self.status = AgentStatus.ERROR
            logger.error("Error during agent reasoning cycle: %s", e)
            self.status = AgentStatus.IDLE
            raise e

    async def stream_ask(self, request: ChatRequest) -> AsyncGenerator[str, None]:
        """
        Stream the agent's thought process and response tokens via SSE.
        Yields raw SSE formatted lines (e.g. data: {...}\n\n).
        """
        session_id = self.sessions.get_or_create_session(request.session_id)

        # Record incoming message
        self.sessions.add_message(
            session_id=session_id,
            role=MessageRole.USER,
            content=request.message,
        )
        history = self.sessions.get_history(session_id)[:-1]

        self.status = AgentStatus.THINKING
        accumulated_thoughts: List[str] = []
        accumulated_answers: List[str] = []

        try:
            # Yield initial session event
            init_event = {
                "type": "init",
                "session_id": session_id,
                "agent_id": self.agent_id,
            }
            yield f"data: {json.dumps(init_event)}\n\n"

            stream_gen = self.gemini.generate_stream(
                prompt=request.message,
                history=history,
                system_prompt=request.system_prompt,
                include_thinking=request.include_thinking,
                thinking_budget=request.thinking_budget,
            )

            async for chunk in stream_gen:
                chunk_type = chunk.get("type")
                content = chunk.get("content", "")

                if chunk_type == "thought":
                    accumulated_thoughts.append(content)
                    event_data = {
                        "type": "thought",
                        "content": content,
                        "session_id": session_id,
                    }
                    yield f"data: {json.dumps(event_data)}\n\n"

                elif chunk_type == "answer":
                    self.status = AgentStatus.RESPONDING
                    accumulated_answers.append(content)
                    event_data = {
                        "type": "answer",
                        "content": content,
                        "session_id": session_id,
                    }
                    yield f"data: {json.dumps(event_data)}\n\n"

                elif chunk_type == "metadata":
                    event_data = {
                        "type": "metadata",
                        "metadata": chunk,
                        "session_id": session_id,
                    }
                    yield f"data: {json.dumps(event_data)}\n\n"

            # Save full conversation turn in session manager
            full_thinking = "".join(accumulated_thoughts).strip() or None
            full_answer = "".join(accumulated_answers).strip()
            self.sessions.add_message(
                session_id=session_id,
                role=MessageRole.ASSISTANT,
                content=full_answer,
                thoughts=full_thinking,
            )

            # Yield done event
            done_event = {
                "type": "done",
                "session_id": session_id,
                "thinking_length": len(full_thinking) if full_thinking else 0,
                "answer_length": len(full_answer),
            }
            yield f"data: {json.dumps(done_event)}\n\n"

        except Exception as e:
            self.status = AgentStatus.ERROR
            error_event = {"type": "error", "error": str(e), "session_id": session_id}
            yield f"data: {json.dumps(error_event)}\n\n"
        finally:
            self.status = AgentStatus.IDLE

    async def execute_action(self, request: AgentActionRequest) -> AgentActionResponse:
        """Execute a specialized agent action with explicit reasoning step."""
        start_time = time.perf_counter()
        self.status = AgentStatus.EXECUTING
        action = request.action.lower()

        logger.info("Executing agent action: %s", action)

        try:
            if action == "reset_session":
                session_id = request.session_id or ""
                existed = self.sessions.delete_session(session_id)
                duration_ms = (time.perf_counter() - start_time) * 1000.0
                return AgentActionResponse(
                    success=True,
                    action=action,
                    status=AgentStatus.IDLE,
                    thinking_process=f"Verified session '{session_id}'. Cleared cached conversation turns.",
                    result={"session_id": session_id, "cleared": existed},
                    message=f"Session {session_id} successfully cleared" if existed else "Session did not exist",
                    duration_ms=round(duration_ms, 2),
                )

            elif action == "summarize_session":
                session_id = request.session_id or ""
                history = self.sessions.get_history(session_id)
                if not history:
                    duration_ms = (time.perf_counter() - start_time) * 1000.0
                    return AgentActionResponse(
                        success=False,
                        action=action,
                        status=AgentStatus.IDLE,
                        thinking_process="Checked session history: no messages found to summarize.",
                        result=None,
                        message=f"Session {session_id} has no messages",
                        duration_ms=round(duration_ms, 2),
                    )

                prompt = (
                    "Summarize the key decisions, commands, and conclusions from the conversation above "
                    "in clean bullet points."
                )
                content, thinking, _, meta = await self.gemini.generate_with_thinking(
                    prompt=prompt,
                    history=history,
                    system_prompt="You are a precise executive summarizer for system operations.",
                )
                duration_ms = (time.perf_counter() - start_time) * 1000.0
                return AgentActionResponse(
                    success=True,
                    action=action,
                    status=AgentStatus.IDLE,
                    thinking_process=thinking or "Analyzed conversation history and condensed key points.",
                    result={"summary": content, "messages_summarized": len(history)},
                    message="Session summary generated successfully",
                    duration_ms=round(duration_ms, 2),
                )

            elif action == "diagnostics":
                status = self.get_status()
                duration_ms = (time.perf_counter() - start_time) * 1000.0
                return AgentActionResponse(
                    success=True,
                    action=action,
                    status=AgentStatus.IDLE,
                    thinking_process="Gathered runtime diagnostics, active sessions, and client connectivity.",
                    result=status.model_dump(),
                    message="System diagnostics retrieved",
                    duration_ms=round(duration_ms, 2),
                )

            elif action == "database_status":
                if not self.db:
                    raise ValueError("Database service is not configured on Agent Controller.")
                db_stat = self.db.check_status()
                duration_ms = (time.perf_counter() - start_time) * 1000.0
                return AgentActionResponse(
                    success=db_stat.connected,
                    action=action,
                    status=AgentStatus.IDLE,
                    thinking_process=f"Checked SQL Server connection to {self.settings.DB_DATABASE} at {db_stat.host}:{db_stat.port}.",
                    result=db_stat.model_dump(),
                    message="Database status retrieved successfully",
                    duration_ms=round(duration_ms, 2),
                )

            elif action == "query_database":
                if not self.db:
                    raise ValueError("Database service is not configured on Agent Controller.")
                sql = request.parameters.get("query") if request.parameters else None
                if not sql:
                    raise ValueError("Parameter 'query' is required for query_database action.")
                res = self.db.execute_safe_query(sql)
                duration_ms = (time.perf_counter() - start_time) * 1000.0
                return AgentActionResponse(
                    success=True,
                    action=action,
                    status=AgentStatus.IDLE,
                    thinking_process=f"Executed read-only SQL query: {sql} ({res.row_count} rows in {res.execution_time_ms}ms)",
                    result=res.model_dump(),
                    message=f"Query executed successfully, returned {res.row_count} rows",
                    duration_ms=round(duration_ms, 2),
                )

            else:
                # Custom prompt-driven action
                prompt = (
                    f"Perform action '{action}' with parameters: {json.dumps(request.parameters)}. "
                    f"Context intent: {request.reason or 'Unspecified'}."
                )
                content, thinking, _, meta = await self.gemini.generate_with_thinking(
                    prompt=prompt,
                    history=[],
                    system_prompt="You are an autonomous agent action controller executing operational commands.",
                )
                duration_ms = (time.perf_counter() - start_time) * 1000.0
                return AgentActionResponse(
                    success=True,
                    action=action,
                    status=AgentStatus.IDLE,
                    thinking_process=thinking,
                    result={"output": content, "parameters": request.parameters},
                    message=f"Action '{action}' executed successfully",
                    duration_ms=round(duration_ms, 2),
                )

        finally:
            self.status = AgentStatus.IDLE
