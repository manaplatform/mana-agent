from __future__ import annotations

import json
import logging
import re
import uuid
from time import perf_counter
from typing import Any, Callable, Sequence

from mana_agent.llm.messages import AssistantMessage, UserMessage, SystemMessage, ToolResultMessage
from mana_agent.llm.prompts import MessageTemplate
from mana_agent.llm.engine import NativeLLMEngine, create_model

from mana_agent.multi_agent.runtime.prompts import (
    CONVERSATION_SYSTEM_PROMPT,
    HUMAN_TEMPLATE,
    SYSTEM_PROMPT,
)
from mana_agent.multi_agent.runtime.run_logger import LlmRunLogger
from mana_agent.spirit.adapter import apply_spirit_instruction
from mana_agent.spirit.self_model import compose_runtime_self
from mana_agent.utils.text import extract_model_text

logger = logging.getLogger(__name__)


class QnAChain:
    def __init__(
        self,
        api_key: str,
        model: str,
        base_url: str | None = None,
        *,
        provider: str | None = None,
        default_headers: dict[str, str] | None = None,
        model_configuration: dict[str, Any] | None = None,
    ) -> None:
        logger.debug("Initializing QnA chain with model=%s", model)
        self.llm = create_model(
            api_key=api_key,
            model=model,
            base_url=base_url,
            provider=provider,
            default_headers=default_headers,
            model_configuration=model_configuration,
        )
        self.model = model
        self.provider = str(provider or getattr(self.llm, "selected_provider", "") or "unknown")
        self.prompt = self._build_prompt()
        self.run_logger = LlmRunLogger()

    def _build_prompt(self) -> MessageTemplate:
        return MessageTemplate.from_messages(
            [
                (
                    "system",
                    apply_spirit_instruction(
                        SYSTEM_PROMPT,
                        compose_runtime_self(
                            agent_name="qna-agent",
                            agent_role="research",
                            provider=self.provider,
                            model=self.model,
                        ),
                    ),
                ),
                ("human", HUMAN_TEMPLATE),
            ]
        )

    def update_model_assignment(self, provider: str, model: str, *, settings: Any | None = None,
                                model_configuration: dict[str, Any] | None = None) -> None:
        from mana_agent.config.inference_provider import resolve_inference_connection
        from mana_agent.config.settings import Settings

        governor = getattr(self.llm, "context_cost_governor", None)
        connection = resolve_inference_connection(settings or Settings(), provider=provider)
        self.llm = create_model(
            api_key=connection.api_key,
            model=model,
            base_url=connection.base_url,
            provider=connection.provider,
            default_headers=connection.headers,
            model_configuration=model_configuration,
        )
        self.llm.context_cost_governor = governor
        self.model = model
        self.provider = connection.provider
        self.prompt = self._build_prompt()

    def run(self, question: str, context: str) -> str:
        logger.info("Invoking QnA chain")
        logger.debug("Prompt sizes: question_chars=%d context_chars=%d", len(question), len(context))
        rendered_prompt = self.prompt
        started = perf_counter()
        response = self.llm.generate_sync(rendered_prompt.render({"question": question, "context": context}))
        elapsed_ms = (perf_counter() - started) * 1000
        extracted_res = extract_model_text(getattr(response, "content", response))
        run_logger = getattr(self, "run_logger", None)
        if run_logger is not None:
            run_logger.log(
                {
                    "flow": "qna",
                    "model": getattr(self, "model", "unknown"),
                    "question_chars": len(question),
                    "context_chars": len(context),
                    "question": question,
                    "context": context,
                    "duration_ms": round(elapsed_ms, 3),
                    "response": extracted_res,
                }
            )
        logger.info("QnA chain completed in %.2fms", elapsed_ms)
        return extracted_res

    def chat(
        self,
        question: str,
        *,
        runtime_self: Any | None = None,
        context_tools: Sequence[Any] | None = None,
        recent_history: Sequence[Any] | None = None,
        multimodal_content: Any | None = None,
        on_answer_delta: Callable[[str], None] | None = None,
    ) -> str:
        """Answer from the session transcript after the routed Self is bound, executing bounded retrieval if needed."""
        current = runtime_self or compose_runtime_self(
            agent_name="conversation-agent",
            agent_role="conversation",
            provider=self.provider,
            model=self.model,
        )
        from pathlib import Path

        from mana_agent.services.activity_context import current_activity_context
        from mana_agent.tool_runtime.gateway import ToolCallGate, indexed_bindings

        activity = current_activity_context()
        tool_map = indexed_bindings(
            tool for tool in context_tools or ()
            if activity is not None or getattr(tool, "name", "") == "conversation_context_read"
        )
        tool_gate = None
        if tool_map:
            task_id = getattr(activity, "task_id", "") or f"conversation-{uuid.uuid4().hex}"
            tool_gate = ToolCallGate(root=Path.cwd(), tools=tool_map, task_id=task_id,
                                     repository_read_only=True, allow_local=activity is None)

        active_llm = self.llm
        if tool_map and callable(getattr(active_llm, "with_tools", None)):
            try:
                active_llm = active_llm.with_tools(list(tool_map.values()))
            except Exception:
                active_llm = self.llm

        def read_context(name, args, call_id):
            from mana_agent.context_cost.compression import normalize_permitted_result

            try:
                result = tool_gate.invoke(name, args, call_id=call_id)
            except (ValueError, PermissionError) as exc:
                result = json.dumps({"ok": False, "error": str(exc),
                                     "error_code": getattr(exc, "code", "TOOL_REJECTED")})
            governor = getattr(self.llm, "context_cost_governor", None)
            if governor is not None and getattr(governor, "enabled", False):
                return governor.prepare_tool_result(result, tool_name=name, tool_call_id=call_id, turn_id="qna_chat")
            normalized = normalize_permitted_result(result)
            return normalized if isinstance(normalized, str) else json.dumps(normalized, ensure_ascii=False, default=str)

        messages: list[Any] = [
            SystemMessage(
                content=apply_spirit_instruction(CONVERSATION_SYSTEM_PROMPT, current)
            ),
        ]
        if recent_history:
            from mana_agent.llm.messages import messages_from_records
            messages.extend(messages_from_records(recent_history))
        user_content = multimodal_content if multimodal_content is not None else question
        messages.append(UserMessage(content=user_content))

        profile = active_llm.profile() if isinstance(active_llm, NativeLLMEngine) else None
        can_stream = bool(
            on_answer_delta
            and profile is not None
            and profile.supports("streaming")
            and (not tool_map or profile.supports("tool_call_streaming"))
        )

        continuation = None
        max_retrieval_rounds = 2
        response = None
        for _ in range(max_retrieval_rounds + 1):
            if can_stream:
                from mana_agent.execution.manager import run_sync

                async def stream_answer():
                    final = None
                    async for event in active_llm.stream(messages, continuation=continuation):
                        if event.type == "text.delta" and event.delta:
                            on_answer_delta(event.delta)
                        elif event.type == "completed":
                            final = event.response
                    if final is None:
                        raise RuntimeError("The conversational response stream did not complete.")
                    return final

                response = run_sync(stream_answer())
            else:
                response = active_llm.generate_sync(messages, continuation=continuation)
            continuation = getattr(response, "continuation", None)

            # Check for structured tool calls first
            tool_calls = getattr(response, "tool_calls", None)
            if isinstance(tool_calls, list) and tool_calls and tool_map:
                if hasattr(response, "message") and response.message is not None:
                    messages.append(response.message)
                else:
                    messages.append(AssistantMessage(content=getattr(response, "content", "") or "", tool_calls=tool_calls))
                for tc in tool_calls:
                    fn_name = tc.get("name")
                    args = tc.get("args") or {}
                    call_id = tc.get("id") or f"call_{uuid.uuid4().hex[:8]}"
                    if fn_name in tool_map:
                        rendered_res = read_context(fn_name, args, call_id)
                        messages.append(ToolResultMessage(content=rendered_res, tool_call_id=call_id, caller=tc.get("caller")))
                continue

            content_text = extract_model_text(getattr(response, "content", response)).strip()
            # Older providers can emit an explicit text invocation for the single
            # bounded conversation lookup. Decode that wire format into the same
            # admitted call and keep the resulting data out of the user role.
            legacy_call = re.fullmatch(r"(?:\*\*)?\[Tool Call:\s*(conversation_context_read)\](?:\*\*)?", content_text)
            if legacy_call and legacy_call[1] in tool_map:
                name = legacy_call[1]
                call_id = f"call_{uuid.uuid4().hex[:8]}"
                arguments = {"query": question, "max_turns": 3}
                messages.append(AssistantMessage(content="", tool_calls=[
                    {"name": name, "args": arguments, "id": call_id},
                ]))
                messages.append(ToolResultMessage(content=read_context(name, arguments, call_id), tool_call_id=call_id))
                # The provider receipt describes the original text, so replay
                # the locally translated history without that receipt.
                continuation = None
                continue

            return content_text

        return extract_model_text(getattr(response, "content", response)).strip()
