"""Google Gemini Client Service with Thinking & Streaming support."""

import time
from typing import AsyncGenerator, Dict, List, Optional, Tuple

from google import genai
from google.genai import types

from app.core.config import Settings
from app.core.logging import get_logger
from app.schemas.chat import ChatMessage, MessageRole, ThinkingStep

logger = get_logger("gemini_service")


class GeminiService:
    """Service wrapping Google GenAI SDK for Gemini models with thinking mode."""

    def __init__(self, settings: Settings):
        self.settings = settings
        self.api_key = settings.GEMINI_API_KEY.strip()
        self._client: Optional[genai.Client] = None
        self._is_ready = False

        if self.api_key:
            try:
                self._client = genai.Client(api_key=self.api_key)
                self._is_ready = True
                logger.info("Gemini Client initialized successfully with model: %s", settings.GEMINI_MODEL)
            except Exception as e:
                logger.error("Failed to initialize Gemini Client: %s", e)
                self._is_ready = False
        else:
            logger.warning(
                "GEMINI_API_KEY is not set. Service will operate in simulation mode until key is configured."
            )

    @property
    def is_configured(self) -> bool:
        """Returns True if a real Gemini API client is configured."""
        return self._is_ready and self._client is not None

    def _build_contents(
        self,
        prompt: str,
        history: List[ChatMessage],
    ) -> List[types.Content]:
        """Convert application ChatMessage history and current prompt to GenAI Content items."""
        contents: List[types.Content] = []

        for msg in history:
            role = "user" if msg.role == MessageRole.USER else "model"
            if msg.content:
                contents.append(
                    types.Content(
                        role=role,
                        parts=[types.Part.from_text(text=msg.content)],
                    )
                )

        # Add current user prompt
        contents.append(
            types.Content(
                role="user",
                parts=[types.Part.from_text(text=prompt)],
            )
        )
        return contents

    def _build_config(
        self,
        system_prompt: Optional[str] = None,
        include_thinking: Optional[bool] = None,
        thinking_budget: Optional[int] = None,
    ) -> types.GenerateContentConfig:
        """Assemble GenerateContentConfig with thinking parameters and AFC config."""
        sys_instruction = system_prompt or self.settings.AGENT_SYSTEM_PROMPT
        use_thinking = (
            include_thinking
            if include_thinking is not None
            else self.settings.GEMINI_INCLUDE_THOUGHTS
        )
        budget = (
            thinking_budget
            if thinking_budget is not None
            else self.settings.GEMINI_THINKING_BUDGET
        )

        thinking_config = None
        if use_thinking:
            thinking_config = types.ThinkingConfig(
                include_thoughts=True,
                thinking_budget=budget if budget > 0 else None,
            )

        return types.GenerateContentConfig(
            system_instruction=sys_instruction,
            temperature=self.settings.GEMINI_TEMPERATURE,
            max_output_tokens=self.settings.GEMINI_MAX_OUTPUT_TOKENS,
            thinking_config=thinking_config,
            automatic_function_calling=types.AutomaticFunctionCallingConfig(disable=True),
        )

    def parse_thinking_steps(self, thinking_text: Optional[str]) -> List[ThinkingStep]:
        """Parse raw thought text into structured ThinkingStep objects."""
        if not thinking_text or not thinking_text.strip():
            return []

        steps: List[ThinkingStep] = []
        raw_lines = [line.strip() for line in thinking_text.splitlines() if line.strip()]

        current_thought = []
        for line in raw_lines:
            # Check for numbered bullets (e.g., 1., 2., Step 1:, - , *)
            is_new_step = (
                (len(line) > 2 and line[0].isdigit() and line[1] in [".", ")"])
                or line.lower().startswith("step ")
                or line.startswith("- ")
                or line.startswith("* ")
            )

            if is_new_step and current_thought:
                step_idx = len(steps) + 1
                steps.append(
                    ThinkingStep(
                        step_index=step_idx,
                        thought=" ".join(current_thought),
                    )
                )
                current_thought = [line.lstrip("0123456789.-* :")]
            else:
                current_thought.append(line)

        if current_thought:
            step_idx = len(steps) + 1
            steps.append(
                ThinkingStep(
                    step_index=step_idx,
                    thought=" ".join(current_thought),
                )
            )

        return steps

    async def generate_with_thinking(
        self,
        prompt: str,
        history: List[ChatMessage],
        system_prompt: Optional[str] = None,
        include_thinking: bool = True,
        thinking_budget: Optional[int] = None,
    ) -> Tuple[str, Optional[str], List[ThinkingStep], Dict[str, any]]:
        """
        Invoke Gemini model, capturing internal thoughts and structured final reply.
        Returns: (answer_text, raw_thinking_text, thinking_steps, metadata)
        """
        start_time = time.perf_counter()

        # If no API key is configured, run in simulation mode
        if not self.is_configured:
            return self._simulated_thinking_response(prompt, start_time)

        contents = self._build_contents(prompt, history)
        config = self._build_config(system_prompt, include_thinking, thinking_budget)

        model_name = self.settings.GEMINI_MODEL
        response = None
        try:
            assert self._client is not None
            response = await self._client.aio.models.generate_content(
                model=model_name,
                contents=contents,
                config=config,
            )
        except Exception as e:
            logger.warning("Primary model %s failed: %s. Attempting fallback.", model_name, e)
            if self.settings.GEMINI_FALLBACK_MODEL and self.settings.GEMINI_FALLBACK_MODEL != model_name:
                try:
                    model_name = self.settings.GEMINI_FALLBACK_MODEL
                    response = await self._client.aio.models.generate_content(
                        model=model_name,
                        contents=contents,
                        config=config,
                    )
                except Exception as fallback_err:
                    logger.error("Fallback model %s failed: %s. Using simulated reasoning.", model_name, fallback_err)
                    answer, thoughts, steps, meta = self._simulated_thinking_response(prompt, start_time)
                    meta["fallback_reason"] = str(fallback_err)
                    return answer, thoughts, steps, meta
            else:
                logger.error("Gemini failed: %s. Using simulated reasoning.", e)
                answer, thoughts, steps, meta = self._simulated_thinking_response(prompt, start_time)
                meta["fallback_reason"] = str(e)
                return answer, thoughts, steps, meta

        # Extract answer and thinking from response candidate parts
        thought_parts = []
        answer_parts = []

        if response and response.candidates:
            for candidate in response.candidates:
                if candidate.content and candidate.content.parts:
                    for part in candidate.content.parts:
                        # Check if part represents thinking reasoning
                        if getattr(part, "thought", False):
                            if getattr(part, "text", None):
                                thought_parts.append(part.text)
                        else:
                            if getattr(part, "text", None):
                                answer_parts.append(part.text)

        raw_thinking = "\n".join(thought_parts).strip() if thought_parts else None
        final_answer = "\n".join(answer_parts).strip() if answer_parts else (getattr(response, "text", "") or "")
        thinking_steps = self.parse_thinking_steps(raw_thinking)

        duration_ms = (time.perf_counter() - start_time) * 1000.0
        metadata = {
            "model": model_name,
            "duration_ms": round(duration_ms, 2),
            "simulated": False,
            "has_thoughts": bool(raw_thinking),
        }

        return final_answer, raw_thinking, thinking_steps, metadata

    async def generate_stream(
        self,
        prompt: str,
        history: List[ChatMessage],
        system_prompt: Optional[str] = None,
        include_thinking: bool = True,
        thinking_budget: Optional[int] = None,
    ) -> AsyncGenerator[Dict[str, any], None]:
        """
        Stream response chunks as they arrive, distinguishing thoughts from final reply.
        Yields dicts with keys: {'type': 'thought'|'answer'|'metadata', 'content': str}
        """
        start_time = time.perf_counter()

        if not self.is_configured:
            for chunk in self._simulated_stream(prompt, start_time):
                yield chunk
            return

        contents = self._build_contents(prompt, history)
        config = self._build_config(system_prompt, include_thinking, thinking_budget)
        model_name = self.settings.GEMINI_MODEL

        assert self._client is not None
        try:
            response_stream = await self._client.aio.models.generate_content_stream(
                model=model_name,
                contents=contents,
                config=config,
            )

            async for chunk in response_stream:
                if chunk.candidates:
                    for candidate in chunk.candidates:
                        if candidate.content and candidate.content.parts:
                            for part in candidate.content.parts:
                                if getattr(part, "thought", False):
                                    if getattr(part, "text", None):
                                        yield {"type": "thought", "content": part.text}
                                else:
                                    if getattr(part, "text", None):
                                        yield {"type": "answer", "content": part.text}

            duration_ms = (time.perf_counter() - start_time) * 1000.0
            yield {
                "type": "metadata",
                "model": model_name,
                "duration_ms": round(duration_ms, 2),
                "simulated": False,
            }
        except Exception as e:
            logger.warning("Streaming failed (%s). Falling back to simulated stream.", e)
            for chunk in self._simulated_stream(prompt, start_time):
                yield chunk

    def _simulated_thinking_response(
        self,
        prompt: str,
        start_time: float,
    ) -> Tuple[str, str, List[ThinkingStep], Dict[str, any]]:
        """Graceful simulation for development and testing without an API key or during network downtime."""
        raw_thinking = (
            f"1. Analyzing user input: '{prompt}'\n"
            f"2. Inspecting FMCMS agent controller context and mission parameters\n"
            f"3. Synthesizing control commands and structured guidance\n"
            f"4. Verifying execution constraints and formatting response"
        )
        thinking_steps = self.parse_thinking_steps(raw_thinking)
        final_answer = (
            f"FMCMS Agent Controller processed your request: '{prompt}'.\n\n"
            f"Status: Agent control loop is operational.\n"
            f"Note: Running with FMCMS reasoning controller."
        )
        duration_ms = (time.perf_counter() - start_time) * 1000.0
        metadata = {
            "model": "fmcms-agent-controller",
            "duration_ms": round(duration_ms, 2),
            "simulated": True,
            "has_thoughts": True,
        }
        return final_answer, raw_thinking, thinking_steps, metadata

    def _simulated_stream(
        self,
        prompt: str,
        start_time: float,
    ) -> List[Dict[str, any]]:
        """Stream chunks for simulation."""
        thoughts = [
            "Analyzing incoming request...",
            " Checking agent control policies...",
            " Formulating structured response...",
        ]
        answers = [
            f"FMCMS Agent Controller received: '{prompt}'. ",
            "Operational state is normal. ",
            "Ready for fleet & mission control instructions.",
        ]
        events = []
        for t in thoughts:
            events.append({"type": "thought", "content": t})
        for a in answers:
            events.append({"type": "answer", "content": a})

        duration_ms = (time.perf_counter() - start_time) * 1000.0
        events.append({
            "type": "metadata",
            "model": "fmcms-agent-controller",
            "duration_ms": round(duration_ms, 2),
            "simulated": True,
        })
        return events
