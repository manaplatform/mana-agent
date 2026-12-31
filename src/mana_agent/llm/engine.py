"""Native inference execution. No tools, routes, tasks or agent loops execute here."""
from __future__ import annotations

import asyncio
import copy
import hashlib
import json
import time
import uuid
from collections.abc import AsyncIterator, Callable
from contextlib import AsyncExitStack, asynccontextmanager
from threading import Event
from typing import TYPE_CHECKING, Any
from pydantic import BaseModel, ValidationError
from mana_agent.config.model_catalog import is_qwen_token_plan
from mana_agent.llm.capabilities import ModelProfile
from mana_agent.observability.events import emit
from mana_agent.llm.errors import (
    CapabilityError, InvalidResponseError, InferenceCancelledError, InferenceTimeoutError, ProviderContextDeficit,
    ProviderRequestError,
    StructuredOutputError, classify_sdk_http_failure, describe_decision_validation,
)
if TYPE_CHECKING:
    from mana_agent.context_cost.selection import RealtimeCodingContext
from mana_agent.llm.messages import ToolCall, messages_from_records, validate_conversation
from mana_agent.llm.registry import resolve_profile
from mana_agent.llm.tools import tool_specification
from mana_agent.llm.types import ContinuationState, DecisionResponseEvidence, InferenceRequest, ModelResponse, StreamEvent


def _conversation_fingerprint(messages: list) -> str:
    records = [message.model_dump(mode="json") for message in messages]
    return hashlib.sha256(json.dumps(records, sort_keys=True, separators=(",", ":")).encode()).hexdigest()


def _emit_inference_activity(event_type: str, **fields: Any) -> None:
    from mana_agent.services.activity_context import current_activity_context, emit_activity
    context = current_activity_context()
    if context is not None and context.execution_lane == "coding":
        fields["backend"] = "internal"
    if context is not None and context.model_slot:
        metadata = {**fields.get("metadata", {}), "model_slot": context.model_slot}
        if context.model_review_id:
            metadata.update(review_id=context.model_review_id, review_phase=context.model_review_phase)
        fields["metadata"] = metadata
        if event_type == "model.started" and context.model_slot.startswith("coding-"):
            fields["title"] = "Waiting for Coding provider"
    metrics = fields.pop("telemetry", {})
    if event_type in {"model.started", "model.completed", "model.failed"}:
        emit(event_type, **fields, **metrics)
    emit_activity(event_type, **fields)


class NativeLLMEngine:
    def __init__(self, *, provider: str, model: str, api_key: str, base_url: str,
                 endpoint: str = "", headers: dict[str, str] | None = None,
                 query: dict[str, str] | None = None, parameters: dict[str, Any] | None = None,
                 timeout: float = 600, max_attempts: int = 2, adapter: Any = None):
        if not provider or not model:
            raise ValueError("Inference requires an explicitly configured provider and model")
        import math
        if not math.isfinite(timeout) or timeout <= 0 or not 1 <= max_attempts <= 3:
            raise ValueError("Inference requires a finite positive timeout and one to three transport attempts")
        self.provider, self.model, self.api_key, self.base_url = provider, model, api_key, base_url
        self.metadata_discovery = None
        self.selected_provider, self.model_name = provider, model
        self.endpoint, self.headers, self.query = endpoint or base_url, headers or {}, query or {}
        self.parameters, self.timeout, self.max_attempts = parameters or {}, timeout, max_attempts
        self.adapter = adapter
        self.tools: list[dict[str, Any]] = []
        self.tool_choice: str | dict[str, Any] | None = None
        self._tool_argument_validators: dict[str, Callable[[dict[str, Any]], None]] = {}
        self.context_cost_governor = None
        self._volatile_continuations: dict[str, tuple[float, list[dict[str, Any]]]] = {}

    def with_tools(
        self, tools: list[Any], *, tool_choice: Any = None,
        argument_validators: dict[str, Callable[[dict[str, Any]], None]] | None = None,
    ) -> NativeLLMEngine:
        """Bind provider schemas and optional host-side argument contracts."""
        selected = copy.copy(self)
        selected.tools = [tool_specification(tool) for tool in tools]
        selected.tool_choice = tool_choice
        selected._tool_argument_validators = dict(argument_validators or {})
        names = {tool["name"] for tool in selected.tools if "name" in tool and "parameters" in tool}
        if selected._tool_argument_validators.keys() - names:
            raise ValueError("Argument validators must belong to offered function tools")
        if not all(callable(validator) for validator in selected._tool_argument_validators.values()):
            raise TypeError("Tool argument validators must be callable")
        return selected

    def update_model_assignment(self, provider: str, model: str, *, settings: Any,
                                model_configuration: dict[str, Any] | None = None) -> None:
        from mana_agent.config.inference_provider import resolve_inference_connection
        connection = resolve_inference_connection(settings, provider=provider)
        updated = create_model(provider=connection.provider, model=model, api_key=connection.api_key,
            base_url=connection.base_url, default_headers=connection.headers, model_configuration=model_configuration,
            timeout=self.timeout, max_retries=self.max_attempts - 1)
        updated.context_cost_governor = self.context_cost_governor
        updated.metadata_discovery = self.metadata_discovery
        self.__dict__.update(updated.__dict__)

    def profile(self, parameters: dict[str, Any] | None = None, *, observed_only: bool = False):
        scoped_parameters = dict(self.parameters if parameters is None else parameters)
        if parameters is not None:
            for name in ("stream", "max_output_tokens", "max_tokens", "max_completion_tokens"):
                scoped_parameters.pop(name, None)
                if name in self.parameters:
                    scoped_parameters[name] = self.parameters[name]
        return resolve_profile(self.provider, self.model, endpoint=self.base_url,
            api_version=str(self.headers.get("anthropic-version") or self.query.get("api-version") or ""),
            transport=self.endpoint, configuration={"parameters": scoped_parameters,
                "headers_revision": hashlib.sha256(json.dumps(self.headers, sort_keys=True).encode()).hexdigest(),
                "query_revision": hashlib.sha256(json.dumps(self.query, sort_keys=True).encode()).hexdigest()},
            credential_revision=hashlib.sha256(self.api_key.encode()).hexdigest(), observed_only=observed_only)

    def _request(self, messages: Any, *, schema: Any = None, continuation: Any = None,
                 realtime_context: RealtimeCodingContext | None = None, **options: Any) -> InferenceRequest:
        options.pop("config", None)
        options.pop("callbacks", None)
        output_fields = ("max_tokens", "max_output_tokens", "max_completion_tokens")
        parameters = dict(self.parameters)
        if any(options.get(name) is not None for name in output_fields):
            for name in output_fields:
                parameters.pop(name, None)
        parameters.update(options)
        reserved = {"model", "messages", "input", "tools", "tool_choice", "response_format", "text", "previous_response_id", "conversation"}
        if reserved & parameters.keys():
            raise CapabilityError("Model identity, messages, tools, schemas and continuation must use native request fields")
        extra = parameters.get("extra_body") or {}
        if not isinstance(extra, dict) or (reserved | {"max_tokens", "max_output_tokens", "max_completion_tokens", "stream"}) & extra.keys():
            raise CapabilityError("extra_body cannot override native identity, history, tools, schema, stream or output-budget fields")
        native = messages_from_records(messages)
        validate_conversation(native)
        profile = self.profile(parameters)
        if continuation is not None:
            continuation = ContinuationState.model_validate(continuation)
            if (continuation.provider, continuation.model, continuation.endpoint) != (self.provider, self.model, self.endpoint):
                raise InvalidResponseError("Continuation belongs to a different provider/model/endpoint; reconcile before continuing")
            if continuation.message_count > len(native):
                raise InvalidResponseError("Continuation history is incomplete; reconcile its checkpoint")
            if not continuation.message_fingerprint or _conversation_fingerprint(native[:continuation.message_count]) != continuation.message_fingerprint:
                raise InvalidResponseError("Continuation history changed; reconcile the checkpoint before continuing")
            if continuation.configuration_fingerprint and continuation.configuration_fingerprint != profile.configuration_fingerprint:
                raise InvalidResponseError("Continuation configuration changed; reconcile the checkpoint before continuing")
        required = ["input_text"]
        if not parameters.get("modalities"):
            required.append("output_text")
        if self.tools:
            required.append("tool_calling")
            if any(tool.get("type") == "programmatic_tool_calling" for tool in self.tools):
                required.append("programmatic_tool_calling")
        if self.tool_choice is not None:
            if not self.tools:
                raise CapabilityError("A tool choice requires registered tools")
            required.append("tool_choice")
            mode = self.tool_choice if isinstance(self.tool_choice, str) else "function"
            if mode == "function":
                choice = self.tool_choice
                if not isinstance(choice, dict) or choice.get("type") != "function":
                    raise CapabilityError("A named tool choice must specify a registered function")
                function = choice.get("function")
                name = choice.get("name") or (function.get("name") if isinstance(function, dict) else None)
                if not any(tool.get("name") == name and name for tool in self.tools):
                    raise CapabilityError("The named tool choice is outside the registered tool set")
            elif mode not in {"auto", "required", "none"}:
                raise CapabilityError("Choose auto, required, none, or a registered function")
            if not profile.supports_value("tool_choice", mode):
                raise CapabilityError(f"Tool-choice mode {mode} lacks current evidence. Choose a model with verified support or supply an explicit capability override.")
        if schema is not None:
            required.append("native_structured_output")
        if parameters.get("reasoning_effort") is not None:
            required.extend(["reasoning", "reasoning_effort"])
            if not profile.supports_value("reasoning_effort", parameters["reasoning_effort"]):
                raise CapabilityError("Requested reasoning effort is absent from the selected model's capability evidence")
        reasoning = parameters.get("reasoning") or extra.get("reasoning")
        if reasoning is not None:
            required.append("reasoning")
            if not isinstance(reasoning, dict):
                raise CapabilityError("Reasoning configuration must be an explicit object")
            if reasoning.get("effort") is not None and not profile.supports_value("reasoning_effort", reasoning["effort"]):
                raise CapabilityError("Requested reasoning effort lacks current evidence")
            if reasoning.get("summary") is not None:
                required.append("public_reasoning_summaries")
        if parameters.get("thinking") is not None or extra.get("thinking") is not None:
            required.extend(["reasoning", "thinking_control"])
        if parameters.get("parallel_tool_calls") is not None or extra.get("parallel_tool_calls") is not None:
            required.append("parallel_tool_calls")
        modalities = parameters.get("modalities") or extra.get("modalities") or []
        if not isinstance(modalities, list) or any(not isinstance(value, str) for value in modalities):
            raise CapabilityError("Requested output modalities must be a list of names")
        for modality in modalities:
            required.append(f"output_{modality}")
        for message in native:
            if isinstance(message.content, list):
                for block in message.content:
                    kind = block.get("type")
                    capability = {"text": "input_text", "input_text": "input_text", "image_url": "input_image", "input_image": "input_image", "image": "input_image", "input_audio": "input_audio", "audio": "input_audio", "file": "input_pdf", "input_file": "input_pdf", "document": "input_pdf", "video": "input_video"}.get(kind)
                    if capability is None:
                        raise CapabilityError(f"Unrecognized input modality {kind}")
                    required.append(capability)
        limits = [parameters[name] for name in output_fields if parameters.get(name) is not None]
        output = limits[0] if limits else 0
        if self.adapter is None:
            profile.require(*required)
        else:
            non_text_required = [c for c in required if c not in {"input_text", "output_text"}]
            if non_text_required:
                profile.require(*non_text_required)
            if not profile.supports("output_text") and not profile.supports("input_text"):
                profile.require(*required)
        if self.adapter is None:
            profile.require("context_window")
            if type(profile.context_window) is not int or profile.context_window <= 0:
                raise CapabilityError("The context limit must be an explicitly configured positive integer")
            profile.require("max_output_tokens")
            if profile.max_output_tokens is None:
                raise CapabilityError("Output limit evidence must contain a positive integer")
            if not any(parameters.get(name) is not None for name in output_fields):
                from mana_agent.config.settings import Settings
                ratio = Settings().mana_context_default_output_ratio
                parameters["max_output_tokens"] = max(1, int(profile.max_output_tokens * ratio))
            limits = [parameters[name] for name in output_fields if parameters.get(name) is not None]
            if not limits or any(type(value) is not int or value < 1 for value in limits):
                raise CapabilityError("Output limits must be explicitly supported positive integers")
            if len(limits) != 1:
                raise CapabilityError("Specify one output-limit parameter for the selected transport")
            output = limits[0]
            if output > profile.max_output_tokens:
                raise CapabilityError("Requested output budget exceeds the discovered model limit")
        elif profile.max_output_tokens is not None and not any(parameters.get(name) is not None for name in output_fields):
            parameters["max_output_tokens"] = profile.max_output_tokens
            output = profile.max_output_tokens
        from mana_agent.context_cost.estimator import estimate_value_tokens
        serialized = [message.model_dump(mode="json") for message in native]
        if continuation is not None and continuation.mode == "stateless":
            serialized = [*continuation.items, *serialized[continuation.message_count:]]
        response_schema = schema.model_json_schema() if isinstance(schema, type) and issubclass(schema, BaseModel) else schema
        fixed_tokens = estimate_value_tokens(self.tools)
        if response_schema:
            fixed_tokens += estimate_value_tokens(response_schema)
        tokens = estimate_value_tokens(serialized) + fixed_tokens
        input_limit = profile.value("max_input_tokens")
        if realtime_context is not None:
            from mana_agent.context_cost.selection import select_context, utility_weights

            window = profile.context_window
            if type(window) is not int or window <= 0:
                raise CapabilityError("The context limit must be an explicitly configured positive integer")
            if output >= window and native:
                raise ProviderContextDeficit()
            settings = getattr(self.context_cost_governor, "settings", None)
            prefix = continuation.message_count if continuation else 0
            realtime_context.prior_call_ids = realtime_context.settled_call_ids | {
                call.id for message in native for call in message.tool_calls
            }
            # Stateful transports still consume capacity for their accepted prefix.
            if continuation is not None and continuation.mode == "stateless":
                fixed_tokens += estimate_value_tokens(continuation.items)
                accepted_ids = {id(message) for message in native[:prefix]}
            else:
                accepted_ids = set()
            margin = float(getattr(settings, "mana_context_estimation_safety_margin_ratio", 0.05))
            trigger = float(getattr(settings, "mana_context_compact_ratio", 0.80))
            target = min(window - output, input_limit if type(input_limit) is int else window)
            budget = max(0, min(target - int(window * margin), int(window * trigger) - output))
            previous = realtime_context.selected
            estimates = {}

            def count(message):
                key = id(message)
                if key in accepted_ids:
                    return 0
                if key not in estimates:
                    estimates[key] = (message, estimate_value_tokens(message.model_dump(mode="json")))
                return estimates[key][1]

            selection = select_context(
                native, context=realtime_context, prefix=prefix, budget=budget, fixed_tokens=fixed_tokens,
                count=count,
                weights=utility_weights(getattr(settings, "mana_context_utility_weights", {})),
                estimated_before=tokens,
            )
            if realtime_context.mandatory_only and previous is not None and selection.messages == previous.messages:
                raise ProviderContextDeficit()
            realtime_context.selected = selection
            if selection.messages is not native:
                native = selection.messages
                validate_conversation(native)
        elif profile.context_window is not None and type(profile.context_window) is int and profile.context_window > 0:
            if tokens + output > profile.context_window or (type(input_limit) is int and tokens > input_limit):
                raise CapabilityError("Request exceeds the selected model context budget; compact context before inference")
        elif type(input_limit) is int and tokens > input_limit:
            raise CapabilityError("Request exceeds the selected model context budget; compact context before inference")
        if parameters.get("n", 1) not in (None, 1):
            raise CapabilityError("Native inference requires one response choice")
        from mana_agent.services.activity_context import current_activity_context
        activity = current_activity_context()
        return InferenceRequest(provider=self.provider, model=self.model, messages=native, tools=self.tools,
            tool_choice=self.tool_choice, response_schema=response_schema,
            parameters=parameters, continuation=continuation, request_id=uuid.uuid4().hex,
            configuration_fingerprint=profile.configuration_fingerprint,
            task_id=str(getattr(activity, "task_id", "") or ""), attempt_id=str(getattr(activity, "attempt_id", "") or ""))

    def _adapter(self):
        if self.adapter is not None:
            return self.adapter
        from mana_agent.llm.providers.openai import OpenAIProvider
        from mana_agent.llm.providers.anthropic import AnthropicProvider
        adapter = {"responses": OpenAIProvider, "chat_completions": OpenAIProvider, "anthropic_messages": AnthropicProvider}.get(self.endpoint)
        if adapter is None:
            raise CapabilityError(f"No native adapter registered for protocol {self.endpoint}")
        options = dict(provider=self.provider, api_key=self.api_key, base_url=self.base_url,
            endpoint=self.endpoint, headers=self.headers, query=self.query, timeout=self.timeout)
        if self.endpoint == "anthropic_messages":
            options["volatile_continuations"] = self._volatile_continuations
        return adapter(**options)

    def _transport_name(self) -> str:
        if self.endpoint in {"responses", "chat_completions", "anthropic_messages"}:
            return self.endpoint
        return "injected" if self.adapter is not None else "unknown"

    def _reserve(self, request: InferenceRequest, *, realtime_context: RealtimeCodingContext | None = None) -> str:
        governor = self.context_cost_governor
        if governor is None or not governor.enabled:
            return ""
        from mana_agent.context_cost.models import ContextSegment
        from mana_agent.context_cost.estimator import estimate_value_tokens
        segments = []
        message_start = 0
        if realtime_context is not None and request.continuation and request.continuation.mode == "stateless":
            message_start = request.continuation.message_count
            items = request.continuation.items
            segments.append(ContextSegment(kind="history", content=items, token_estimate=estimate_value_tokens(items),
                                           protected=True, source_id="accepted-provider-items"))
        for index, message in enumerate(request.messages[message_start:], message_start):
            kind = {"system": "system", "developer": "system", "user": "user", "tool": "tool_result"}.get(
                message.role, "history",
            )
            record = message.model_dump(mode="json")
            segments.append(ContextSegment(kind=kind, content=record, token_estimate=estimate_value_tokens(record),
                                           protected=True, source_id=f"message:{index}"))
        segments.extend(ContextSegment(kind="schema", content=tool, token_estimate=estimate_value_tokens(tool), protected=True, source_id=f"tool:{index}") for index, tool in enumerate(request.tools))
        if request.response_schema:
            segments.append(ContextSegment(kind="schema", content=request.response_schema,
                token_estimate=estimate_value_tokens(request.response_schema), protected=True, source_id="response-schema"))
        identity, _ = governor.before_model_call(segments, provider=request.provider, model=request.model,
            task_id=request.task_id, observation_boundary="native_inference",
            realtime_coding=realtime_context is not None,
            expected_output_tokens=next((int(request.parameters[k]) for k in ("max_output_tokens", "max_tokens", "max_completion_tokens") if request.parameters.get(k)), None))
        return identity

    @staticmethod
    def _report_context(request: InferenceRequest, context: RealtimeCodingContext | None) -> None:
        if context is None or (selection := context.selected) is None:
            return
        metadata = {
            "estimated_input_before": selection.before, "estimated_input_after": selection.after,
            "selection_target_tokens": selection.capacity, "protected_groups": selection.protected,
            "retained_optional_groups": selection.retained_optional, "selection_reasons": selection.reasons,
            "selection_duration_ms": selection.latency_ms, "artifacts_written": selection.artifact_writes,
            "source_cache_hits": selection.source_cache_hits,
            "task_id": request.task_id, "attempt_id": request.attempt_id,
        }
        from mana_agent.evals.recorder import record_current
        record_current("context.selection", {"request_id": request.request_id, **metadata})
        _emit_inference_activity("context.selection", title="Coding context selected", status="success",
                                 operation_id=f"{request.request_id}:context", metadata=metadata)

    def _observe_routing_call(
        self, request: InferenceRequest, usage: dict[str, Any] | None, *, retries: int,
        provider_failed: bool = False, invalid: bool = False,
    ) -> None:
        observer = getattr(self.context_cost_governor, "routing_call_observer", None)
        if not callable(observer) or not request.task_id or not request.attempt_id:
            return
        from mana_agent.model_routing.outcomes import CallObservation

        usage = usage or {}
        observer(request.task_id, request.attempt_id, request.request_id, CallObservation(
            provider=request.provider, model=request.model, input_tokens=usage.get("input_tokens"),
            output_tokens=usage.get("output_tokens"), cost=usage.get("billed_cost_usd"),
            retries=retries, provider_failures=retries + int(provider_failed), invalid_decisions=int(invalid),
        ))

    def _complete(self, request: InferenceRequest, response: ModelResponse, reservation: str, started: float,
                  *, realtime_context: RealtimeCodingContext | None = None, retries: int = 0,
                  first_response_ms: int | None = None, first_token_ms: int | None = None,
                  first_finalized_tool_ms: int | None = None) -> None:
        if response.refusal:
            detail = "Selected provider refused the request"
            error = InvalidResponseError(detail, public_detail=detail)
            error.provider_usage, error.response_accepted = response.usage.model_dump(exclude_unset=True), True
            raise error
        try:
            from mana_agent.multi_agent.tools.operation_policy import validate_arguments
            offered = {tool["name"]: tool["parameters"] for tool in request.tools if tool.get("name") and "parameters" in tool}
            if offered.keys() == {"record_decision"} and "record_decision" in self._tool_argument_validators:
                calls = response.tool_calls
                if len(calls) != 1 or calls[0].name != "record_decision":
                    detail = "Return exactly one record_decision call."
                    raise StructuredOutputError(detail, public_detail=detail)
            if not response.content and not response.tool_calls and not response.protocol_pending:
                raise InvalidResponseError("Empty inference output is not completion evidence",
                                           public_detail="The provider returned an empty response.", reason_code="empty_response")
            seen = {call.id for message in request.messages for call in message.tool_calls}
            if realtime_context is not None:
                seen.update(realtime_context.prior_call_ids)
            for call in response.tool_calls:
                if call.id in seen:
                    detail = "The provider reused a tool call ID."
                    raise InvalidResponseError(detail, public_detail=detail, reason_code="tool_call_id_reused")
                if call.name not in offered:
                    detail = "The provider called a tool outside the offered set."
                    error = InvalidResponseError(detail, public_detail=detail, reason_code="tool_not_offered")
                    error.tool_name = call.name
                    error.selection_identity = hashlib.sha256(call.name.encode()).hexdigest()
                    raise error
                validator = self._tool_argument_validators.get(call.name)
                try:
                    if validator is not None:
                        validator(call.args)
                    else:
                        validate_arguments(call.args, offered[call.name], redact_keys=True)
                except StructuredOutputError:
                    raise
                except ValueError as exc:
                    detail = f"Provider tool arguments violate the registered schema for {call.name}"
                    if validator is None:
                        detail += f" ({exc})"
                    error = StructuredOutputError(detail, public_detail=detail, reason_code="tool_arguments_invalid")
                    error.tool_name = call.name
                    error.selection_identity = hashlib.sha256(
                        json.dumps(call.args, sort_keys=True, default=str).encode()
                    ).hexdigest()
                    raise error from None
                seen.add(call.id)
        except InvalidResponseError as exc:
            exc.provider_usage, exc.response_accepted = response.usage.model_dump(exclude_unset=True), True
            raise
        self._observe_routing_call(request, response.usage.model_dump(exclude_unset=True), retries=retries)
        response._decision_configuration = request.configuration_fingerprint
        if reservation:
            self.context_cost_governor.record_model_call(reservation, usage=response.usage.model_dump(),
                provider=request.provider, model=request.model, task_id=request.task_id,
                estimated_input=[m.content for m in request.messages])
        if response.continuation is not None:
            # Output-budget defaults are not caller configuration changes.
            response.continuation.configuration_fingerprint = request.configuration_fingerprint
            response.continuation.message_fingerprint = _conversation_fingerprint([*request.messages, response.message])
        from mana_agent.evals.recorder import record_current
        record_current("model.call", {"boundary": "native_inference", "provider": request.provider,
            "model": request.model, "task_id": request.task_id, "request_id": request.request_id,
            "usage": response.usage.model_dump(), "latency_seconds": time.perf_counter() - started})
        observation_ids = list(dict.fromkeys(
            message.message_id.removeprefix("shared-observation:")
            for message in request.messages if (message.message_id or "").startswith("shared-observation:")
        ))[-32:]
        observation_metadata = {"shared_observation_ids": observation_ids} if observation_ids else {}
        _emit_inference_activity("model.completed", title="Model responded", status="success", operation_id=request.request_id,
                      telemetry={
                          "usage": response.usage.model_dump(exclude_unset=True),
                          "task_id": request.task_id,
                          "prompt_fingerprint": _conversation_fingerprint([
                              message for message in request.messages if message.role in {"system", "developer"}
                          ]),
                          "tools_fingerprint": hashlib.sha256(json.dumps(
                              request.tools, sort_keys=True, default=str,
                          ).encode()).hexdigest(),
                      },
                      duration_ms=int((time.perf_counter() - started) * 1000),
                      metadata={"provider": request.provider, "model": request.model, **observation_metadata,
                                "duration_ms": int((time.perf_counter() - started) * 1000),
                                "first_response_ms": first_response_ms, "first_token_ms": first_token_ms,
                                "first_finalized_tool_ms": first_finalized_tool_ms})
        if response.public_summaries and self.profile().supports("public_reasoning_summaries"):
            for index, summary in enumerate(response.public_summaries):
                _emit_inference_activity("agent.summary", title="Reasoning summary", summary=summary, status="success",
                    event_id=f"summary-{response.id}-{index}", operation_id=request.request_id,
                    metadata={"summary_source": "provider", "summary_trusted": True, "summary_complete": True,
                        "provider": self.provider, "transport": "direct_responses" if self.endpoint == "responses" else self.endpoint})

    def _failed(
        self, request: InferenceRequest, reservation: str, exc: BaseException, started: float,
        *, decision_correction_available: bool = False, realtime_context: RealtimeCodingContext | None = None,
        retries: int = 0,
    ) -> ProviderRequestError | ProviderContextDeficit | None:
        if reservation:
            if getattr(exc, "response_accepted", False):
                self.context_cost_governor.record_model_call(reservation, usage=getattr(exc, "provider_usage", None),
                    provider=request.provider, model=request.model, task_id=request.task_id,
                    estimated_input=[message.content for message in request.messages])
            else:
                self.context_cost_governor.release_reservation(reservation, reason=f"Inference failed: {type(exc).__name__}")
        request_error = None
        status_code = getattr(exc, "status_code", None)
        if not isinstance(exc, ProviderRequestError) and type(status_code) is int and 400 <= status_code < 600:
            failure = classify_sdk_http_failure(
                exc, status_code, provider=request.provider, model=request.model, endpoint=self.endpoint,
            )
            request_error = ProviderRequestError(failure.safe_message, provider=request.provider,
                status_code=status_code, failure=failure)
            request_error.response_accepted = bool(getattr(exc, "response_accepted", False))
        error = request_error or exc
        if not isinstance(error, (asyncio.CancelledError, GeneratorExit)):
            import httpx

            self._observe_routing_call(
                request, getattr(error, "provider_usage", None) or getattr(exc, "provider_usage", None),
                retries=retries,
                provider_failed=isinstance(error, (ProviderRequestError, asyncio.TimeoutError, httpx.TransportError))
                or isinstance(error.__cause__, httpx.TransportError),
                invalid=isinstance(error, InvalidResponseError) and bool(getattr(error, "response_accepted", False)),
            )
        metadata = {"provider": request.provider, "model": request.model, "transport": self.endpoint,
                    "error_type": type(error).__name__,
                    "duration_ms": int((time.perf_counter() - started) * 1000)}
        title, status = "Model request failed", "failed"
        summary = error.public_detail if isinstance(error, (InvalidResponseError, ProviderRequestError)) else ""
        if isinstance(error, StructuredOutputError) and getattr(error, "response_accepted", False):
            title = "Model response failed validation"
            metadata["reason_code"] = error.reason_code or "response_schema_invalid"
            if decision_correction_available:
                title, status = "Decision needs correction", "rejected"
        elif isinstance(error, InvalidResponseError):
            if getattr(error, "response_accepted", False):
                title = "Model response rejected"
                metadata["reason_code"] = error.reason_code or "provider_response_invalid"
            elif error.reason_code:
                metadata["reason_code"] = error.reason_code
        elif isinstance(error, asyncio.TimeoutError):
            title = "Model request timed out"
            summary = f"The provider response did not complete within the {self.timeout:g}-second request deadline."
            metadata["reason_code"] = "inference_timeout"
        elif isinstance(error, asyncio.CancelledError):
            title, status = "Model request cancelled", "cancelled"
        if isinstance(error, ProviderRequestError) and error.failure is not None:
            metadata["reason_code"] = error.failure.error_code
            metadata["provider_request_id"] = error.failure.provider_request_id
            metadata["http_status"] = error.failure.http_status
            metadata["input_message_count"] = len(request.messages)
            metadata["offered_tool_count"] = len(request.tools)
            metadata["continuation_mode"] = request.continuation.mode if request.continuation else ""
            metadata["tool_output_bytes"] = sum(
                len(message.content.encode("utf-8")) for message in request.messages
                if message.role == "tool" and isinstance(message.content, str)
            )
        _emit_inference_activity("model.failed", title=title, status=status,
            operation_id=request.request_id, duration_ms=metadata["duration_ms"], metadata=metadata, summary=summary)
        if (realtime_context is not None and realtime_context.mandatory_only
                and isinstance(error, ProviderRequestError) and error.failure is not None
                and error.failure.error_code == "context_length_exceeded"
                and not getattr(error, "response_accepted", False)):
            return ProviderContextDeficit()
        return request_error

    async def _refresh_metadata(
        self, parameters: dict[str, Any] | None = None, *, required_capabilities: tuple[str, ...] = (),
    ) -> ModelProfile:
        selected = self.profile(parameters)
        required = ("input_text", "output_text", "context_window", "max_output_tokens", *required_capabilities)
        if self.adapter is not None or all(selected.supports(name) for name in required):
            return selected
        from mana_agent.llm.discovery import ModelDiscoveryService
        if self.metadata_discovery is None:
            self.metadata_discovery = ModelDiscoveryService()
        operation_id = uuid.uuid4().hex
        metadata = {"provider": self.provider, "model": self.model}
        title = "Checking model capabilities"
        started = time.perf_counter()
        _emit_inference_activity("model.metadata", title=title, status="running",
                                 operation_id=operation_id, metadata=metadata)
        status = "failed"
        try:
            await self.metadata_discovery.refresh_metadata(
                provider=self.provider, base_url=self.base_url, api_key=self.api_key, model_id=self.model,
                default_headers=self.headers, query_params=self.query,
            )
            selected = self.profile(parameters)
            missing = tuple(name for name in required if not selected.supports(name))
            if not missing:
                status = "success"
                return selected
            detail = ", ".join(f"{name}={selected.fact(name).state.value}" for name in missing)
            catalog_error = str(getattr(self.metadata_discovery, "last_catalog_error", "") or "").strip()
            extra = " Automatic metadata refresh did not renew this evidence"
            if catalog_error:
                extra += f" ({catalog_error})"
            raise CapabilityError(
                f"{self.provider}/{self.model}: {detail}.{extra}. "
                "Check the provider connection or choose another model in settings."
            )
        except asyncio.CancelledError:
            status = "cancelled"
            raise
        except (TimeoutError, asyncio.TimeoutError) as exc:
            detail = str(exc).strip() or "Model metadata refresh timed out"
            raise CapabilityError(
                f"{self.provider}/{self.model}: {detail}. "
                "Check the provider connection or choose another model in settings."
            ) from exc
        finally:
            _emit_inference_activity("model.metadata", title=title, status=status, operation_id=operation_id,
                                     duration_ms=int((time.perf_counter() - started) * 1000), metadata=metadata)

    async def generate(
        self, messages: Any, *, schema: Any = None, continuation: Any = None,
        _decision_correction_available: bool = False, realtime_context: RealtimeCodingContext | None = None,
        _on_finalized_tool: Callable[[ToolCall], Any] | None = None,
        **options: Any,
    ) -> ModelResponse:
        configured_stream = options.get("stream", self.parameters.get("stream"))
        if configured_stream is None and _on_finalized_tool is not None:
            profile = self.profile()
            configured_stream = all(profile.supports(key) for key in ("streaming", "tool_call_streaming"))
        if configured_stream:
            result = None
            async for event in self.stream(
                messages, schema=schema, continuation=continuation,
                _decision_correction_available=_decision_correction_available, realtime_context=realtime_context, **options,
            ):
                if event.type == "tool.finalized" and event.tool_call is not None and _on_finalized_tool is not None:
                    await _on_finalized_tool(event.tool_call)
                if event.type == "completed":
                    result = event.response
            if result is None:
                raise InvalidResponseError("Stream did not return a completed response")
            return result
        preparing = time.perf_counter()
        await self._refresh_metadata()
        metadata_ms = round((time.perf_counter() - preparing) * 1000)
        preparing = time.perf_counter()
        request = self._request(messages, schema=schema, continuation=continuation, realtime_context=realtime_context, **options)
        self._report_context(request, realtime_context)
        reservation, started = self._reserve(request, realtime_context=realtime_context), time.perf_counter()
        context_ms = round((started - preparing) * 1000)
        attempt = 0
        try:
            for attempt in range(self.max_attempts):
                try:
                    async with self._provider_permit(request) as admission_ms:
                        adapter = self._adapter()
                        started = time.perf_counter()
                        _emit_inference_activity("model.started", title="Waiting for model", status="running",
                            operation_id=request.request_id,
                            metadata={"provider": request.provider, "model": request.model, "timeout_seconds": self.timeout,
                                      "capability_prepare_ms": metadata_ms, "context_preparation_ms": context_ms,
                                      "model_admission_ms": admission_ms, "retry": attempt,
                                      "endpoint_type": self._transport_name()})
                        try:
                            response = await asyncio.wait_for(adapter.generate(request), timeout=self.timeout)
                        finally:
                            if self.adapter is None:
                                await adapter.close()
                    self._complete(request, response, reservation, started, realtime_context=realtime_context, retries=attempt)
                    return response
                except Exception as exc:
                    # Only a connection failure before provider acceptance is safe to retry.
                    import httpx
                    cause = exc.__cause__ or exc
                    safe = isinstance(cause, (httpx.ConnectError, httpx.ConnectTimeout))
                    if not safe or request.tools and any(t.get("type") for t in request.tools) or attempt + 1 >= self.max_attempts:
                        raise
                    await asyncio.sleep(min(.25 * 2 ** attempt, 2))
        except BaseException as exc:
            request_error = self._failed(request, reservation, exc, started,
                                         decision_correction_available=_decision_correction_available,
                                         realtime_context=realtime_context, retries=attempt)
            if request_error is not None:
                raise request_error from None
            if isinstance(exc, asyncio.TimeoutError):
                raise InferenceTimeoutError("Selected inference request timed out; no alternate action was attempted") from exc
            raise
        raise InvalidResponseError("Inference attempt budget is empty")

    @asynccontextmanager
    async def _provider_permit(self, request: InferenceRequest):
        from mana_agent.services.activity_context import current_activity_context

        context = current_activity_context()
        admission = context.model_admission if context else None
        if admission is None:
            yield 0
            return
        async with admission.permit(
            request.provider, request.model, slot=context.model_slot,
            advisory_stop=context.model_advisory_stop, required_review=context.required_model_review,
        ) as delay:
            # The request may have waited across cancellation or lease expiry.
            with context.publication():
                pass
            yield delay

    def generate_sync(self, messages: Any, **options: Any) -> ModelResponse:
        try:
            asyncio.get_running_loop()
        except RuntimeError:
            return asyncio.run(self.generate(messages, **options))
        # Legacy synchronous controllers can be called by an async host. Keep
        # that boundary synchronous while the provider uses its own event loop.
        # Context variables carry activity, accounting and authorization identity.
        import contextvars
        from concurrent.futures import ThreadPoolExecutor
        context = contextvars.copy_context()
        with ThreadPoolExecutor(max_workers=1, thread_name_prefix="mana-inference-sync") as pool:
            return pool.submit(context.run, lambda: asyncio.run(self.generate(messages, **options))).result()

    async def decide(
        self, messages: Any, schema: type[BaseModel] | dict[str, Any], *,
        repair_decision: bool = False, validation_context: dict[str, Any] | None = None,
        complex_schema: bool = False, correction_hint: str | Callable[[ValueError], str] = "",
        on_decision_rejected: Callable[[int, Exception, bool], None] | None = None,
        on_decision_accepted: Callable[[DecisionResponseEvidence], None] | None = None, **options: Any,
    ) -> BaseModel | dict[str, Any]:
        from mana_agent.llm.messages import UserMessage
        from mana_agent.multi_agent.tools.operation_policy import validate_arguments

        require_native = options.pop("require_native_structured_output", False)
        # Select the client function before inference for complex decisions.
        # The full application schema still gates dispatch on both transports.
        use_tool = complex_schema and not require_native and (
            (self.provider == "openrouter" and self.endpoint == "anthropic_messages")
            or (self.endpoint == "chat_completions" and is_qwen_token_plan(self.provider, self.base_url))
        )
        required = ("native_structured_output",) if require_native else ("tool_calling",) if use_tool else ()
        # Refresh capability evidence before choosing or validating the request format.
        prof = await self._refresh_metadata(options.get("parameters"), required_capabilities=required)
        prof.require(*required)
        schema_dict = schema if isinstance(schema, dict) else schema.model_json_schema()
        decision_messages = messages_from_records(messages)
        native = not use_tool and prof.supports("native_structured_output")
        tool_based = not native and prof.supports("tool_calling")
        model = self
        if tool_based:
            def validate_decision_arguments(arguments: dict[str, Any]) -> None:
                try:
                    validate_arguments(arguments, schema_dict, redact_keys=True)
                except ValueError as exc:
                    diagnostic = str(exc)
                    typed_detail = ""
                    if isinstance(schema, type) and issubclass(schema, BaseModel):
                        try:
                            schema.model_validate_json(json.dumps(arguments), strict=True, context=validation_context)
                        except ValidationError as error:
                            typed_detail = describe_decision_validation(error, schema_dict)
                    if typed_detail and diagnostic.endswith(": no unambiguous registered schema"):
                        # A nullable object can fail its object and null branches for different reasons.
                        # The typed contract identifies the rejected field within the selected object shape.
                        diagnostic, typed_detail = typed_detail, ""
                    detail = f"Provider tool arguments violate the registered schema for record_decision ({diagnostic})"
                    if typed_detail:
                        detail += f". {typed_detail}"
                    raise StructuredOutputError(detail, public_detail=detail) from None

            record_tool = {
                "name": "record_decision",
                "description": "Submit the complete decision in the tool arguments.",
                "parameters": schema_dict,
            }
            choice = {"type": "function", "name": "record_decision"} if prof.supports_value("tool_choice", "function") else None
            model = self.with_tools([record_tool], tool_choice=choice,
                                    argument_validators={"record_decision": validate_decision_arguments})
            instruction = "Return exactly one record_decision call with the complete decision in its arguments."
            required_fields = schema_dict.get("required", [])
            if required_fields:
                instruction += f" Required top-level fields are {', '.join(required_fields)}."
                if schema_dict.get("additionalProperties") is False and set(required_fields) == set(schema_dict.get("properties", {})):
                    instruction += " Use only those top-level fields."
            decision_messages.append(UserMessage(instruction))
        if not native and not tool_based:
            if not (prof.supports("output_text") or prof.supports("input_text") or prof.supports("text_generation")):
                prof.require("output_text")
            decision_messages.append(UserMessage(
                "Return only a JSON object matching this schema.\n" + json.dumps(schema_dict, indent=2)
            ))

        attempts = 2 if repair_decision or (not native and not tool_based) else 1
        for attempt in range(attempts):
            try:
                response = await model.generate(
                    decision_messages, schema=schema if native else None,
                    _decision_correction_available=attempt + 1 < attempts, **options,
                )
            except StructuredOutputError as exc:
                failure = exc
            except Exception as exc:
                if attempt and on_decision_rejected is not None:
                    on_decision_rejected(attempt, exc, True)
                raise
            else:
                try:
                    if tool_based:
                        content = json.dumps(response.tool_calls[0].args)
                    else:
                        content = response.content.strip() if isinstance(response.content, str) else ""
                        if not native and content.startswith("```"):
                            lines = content.splitlines()
                            if len(lines) >= 2 and lines[-1].strip() == "```":
                                content = "\n".join(lines[1:-1]).strip()
                            elif lines[0].startswith("```"):
                                content = "\n".join(lines[1:]).strip()
                    if isinstance(schema, dict):
                        decision = json.loads(content)
                        validate_arguments(decision, schema_dict)
                    else:
                        # Strict Python validation would reject JSON arrays for typed tuples.
                        decision = schema.model_validate_json(content, strict=True, context=validation_context)
                except ValueError as exc:
                    failure = exc
                else:
                    if on_decision_accepted is not None:
                        served_model = response.configuration_observation.get("served_model")
                        on_decision_accepted(DecisionResponseEvidence(
                            provider=model.provider, requested_model=model.model,
                            served_model=served_model if isinstance(served_model, str) else "",
                            transport=model.endpoint,
                            strategy="native_schema" if native else "tool_call" if tool_based else "text_json",
                            configuration=response._decision_configuration, repaired=attempt > 0,
                        ))
                    return decision

            final = attempt + 1 >= attempts
            if on_decision_rejected is not None:
                on_decision_rejected(attempt, failure, final)
            if attempts == 1:
                raise failure
            if isinstance(failure, ValidationError):
                detail = describe_decision_validation(failure, schema_dict)
            elif isinstance(failure, StructuredOutputError):
                detail = str(failure)
            else:
                detail = "The response did not match the required JSON fields or types."
            if final:
                raise StructuredOutputError(f"Decision still invalid after one correction (failed schema validation). {detail}") from None
            correction = (
                f"The decision was invalid. {detail}\n"
                "Correct the response for the original request using the same response format."
            )
            hint = correction_hint(failure) if callable(correction_hint) else correction_hint
            if hint:
                correction += f"\n{hint}"
            decision_messages.append(UserMessage(correction))
        raise AssertionError("Decision validation attempts were not configured")

    def decide_sync(
        self, messages: Any, schema: type[BaseModel] | dict[str, Any], *,
        decision_timeout: float | None = None, decision_cancel: Event | None = None, **options: Any,
    ) -> BaseModel | dict[str, Any]:
        async def run_decision():
            if decision_timeout is None and decision_cancel is None:
                return await self.decide(messages, schema, **options)
            loop = asyncio.get_running_loop()
            deadline = loop.time() + decision_timeout if decision_timeout is not None else float("inf")
            decision = asyncio.create_task(self.decide(messages, schema, **options))
            try:
                while True:
                    if decision_cancel is not None and decision_cancel.is_set():
                        raise InferenceCancelledError("Model decision was cancelled")
                    remaining = deadline - loop.time()
                    if remaining <= 0:
                        raise InferenceTimeoutError("Model decision deadline expired")
                    if decision.done():
                        return decision.result()
                    await asyncio.wait((decision,), timeout=min(remaining, 0.05) if decision_cancel is not None else remaining)
            finally:
                if not decision.done():
                    decision.cancel()
                await asyncio.gather(decision, return_exceptions=True)

        try:
            asyncio.get_running_loop()
        except RuntimeError:
            return asyncio.run(run_decision())
        import contextvars
        from concurrent.futures import ThreadPoolExecutor
        context = contextvars.copy_context()
        with ThreadPoolExecutor(max_workers=1, thread_name_prefix="mana-inference-decide-sync") as pool:
            return pool.submit(context.run, lambda: asyncio.run(run_decision())).result()

    async def stream(
        self, messages: Any, *, _decision_correction_available: bool = False,
        realtime_context: RealtimeCodingContext | None = None, **options: Any,
    ) -> AsyncIterator[StreamEvent]:
        preparing = time.perf_counter()
        await self._refresh_metadata()
        metadata_ms = round((time.perf_counter() - preparing) * 1000)
        preparing = time.perf_counter()
        request = self._request(messages, realtime_context=realtime_context, **options)
        self.profile(request.parameters).require("streaming", *(["tool_call_streaming"] if request.tools else []))
        self._report_context(request, realtime_context)
        reservation, started = self._reserve(request, realtime_context=realtime_context), time.perf_counter()
        adapter = None
        events = None
        completed = False
        received_event = False
        first_response_ms = None
        first_token_ms = None
        first_finalized_tool_ms = None
        context_ms = round((started - preparing) * 1000)
        permit = AsyncExitStack()
        try:
            admission_ms = await permit.enter_async_context(self._provider_permit(request))
            started = time.perf_counter()
            deadline = time.monotonic() + self.timeout
            _emit_inference_activity("model.started", title="Waiting for model stream", status="running",
                operation_id=request.request_id, metadata={"provider": self.provider, "model": self.model,
                    "timeout_seconds": self.timeout, "capability_prepare_ms": metadata_ms,
                    "context_preparation_ms": context_ms, "model_admission_ms": admission_ms,
                    "endpoint_type": self._transport_name()})
            adapter = self._adapter()
            events = adapter.stream(request).__aiter__()
            while True:
                try:
                    event = await asyncio.wait_for(events.__anext__(), timeout=max(.001, deadline - time.monotonic()))
                except StopAsyncIteration:
                    break
                if completed:
                    raise InvalidResponseError("Provider emitted data after the terminal stream event")
                if not received_event:
                    first_response_ms = round((time.perf_counter() - started) * 1000)
                received_event = True
                if event.type == "text.delta" and first_token_ms is None:
                    first_token_ms = round((time.perf_counter() - started) * 1000)
                if event.type in {"text.delta", "tool.arguments.delta"}:
                    _emit_inference_activity("model.stream", title="Receiving model response", status="running",
                        summary="Receiving text" if event.type == "text.delta" else "Receiving tool arguments",
                        operation_id=request.request_id, event_id=f"{request.request_id}:{event.sequence}",
                        metadata={"provider": self.provider, "model": self.model, "call_id": event.call_id,
                            "stream_type": event.type, "received_characters": len(event.delta)})
                if event.type == "tool.finalized" and first_finalized_tool_ms is None:
                    first_finalized_tool_ms = round((time.perf_counter() - started) * 1000)
                    _emit_inference_activity("model.stream", title="Model finalized a tool call", status="running",
                        operation_id=request.request_id, event_id=f"{request.request_id}:{event.sequence}",
                        metadata={"call_id": event.call_id, "first_finalized_tool_ms": first_finalized_tool_ms})
                if event.type == "completed":
                    if event.response is None:
                        raise InvalidResponseError("Completed stream has no response")
                    await permit.aclose()
                    self._complete(request, event.response, reservation, started, realtime_context=realtime_context,
                                   first_response_ms=first_response_ms, first_token_ms=first_token_ms,
                                   first_finalized_tool_ms=first_finalized_tool_ms)
                    reservation = ""
                    completed = True
                yield event
            if not completed:
                raise InvalidResponseError("Interrupted stream; reconcile checkpoint before continuing")
        except BaseException as exc:
            if received_event:
                exc.response_accepted = True
            request_error = self._failed(request, reservation, exc, started,
                                         decision_correction_available=_decision_correction_available,
                                         realtime_context=realtime_context)
            if request_error is not None:
                raise request_error from None
            if isinstance(exc, asyncio.TimeoutError):
                raise InferenceTimeoutError("Inference stream timed out; reconcile before continuing") from exc
            raise
        finally:
            try:
                close_stream = getattr(events, "aclose", None)
                if close_stream:
                    await close_stream()
                if self.adapter is None and adapter is not None:
                    await adapter.close()
            finally:
                await permit.aclose()


def create_model(*, api_key: str, model: str, base_url: str | None = None, provider: str | None = None,
                 default_headers: dict[str, str] | None = None, default_query: dict[str, str] | None = None,
                 model_configuration: dict[str, Any] | None = None,
                 **options: Any) -> NativeLLMEngine:
    from mana_agent.config.provider_registry import PROVIDERS, inference_protocol_for_model, model_id_for_provider
    from mana_agent.config.user_config import get_setting
    from mana_agent.config.inference_provider import resolve_inference_connection
    from mana_agent.config.settings import Settings
    selected = str(provider or get_setting("MANA_AI_PROVIDER", "") or "")
    if not selected:
        raise ValueError("Configure an inference provider before creating a native model")
    connection = resolve_inference_connection(Settings(), provider=selected, require_api_key=False)
    definition = PROVIDERS.get(selected)
    from urllib.parse import urlsplit
    effective_base_url = (base_url or connection.base_url).rstrip("/")
    parsed = urlsplit(effective_base_url)
    if parsed.scheme not in {"http", "https"} or not parsed.hostname or parsed.username or parsed.password or parsed.query or parsed.fragment:
        raise ValueError("Configure an HTTP(S) provider base URL without credentials, query fields, or a fragment")
    bare_model = model_id_for_provider(definition.id, model)
    mode = str(get_setting("MANA_LLM_API_MODE", "auto") or "auto")
    endpoint = inference_protocol_for_model(definition.id, bare_model, mode=mode)
    headers = {**connection.headers, **(default_headers or {})}
    query = {**connection.query_params, **(default_query or {})}
    if mode == "auto":
        from mana_agent.llm.registry import GLOBAL_CAPABILITY_REGISTRY, metadata_binding, observed_inference_protocol

        binding = metadata_binding(definition.id, effective_base_url, hashlib.sha256(api_key.encode()).hexdigest(),
            hashlib.sha256(json.dumps(headers, sort_keys=True).encode()).hexdigest(),
            hashlib.sha256(json.dumps(query, sort_keys=True).encode()).hexdigest())
        endpoint = observed_inference_protocol(GLOBAL_CAPABILITY_REGISTRY.get(definition.id, bare_model, binding), endpoint)
    timeout = float(options.pop("timeout", options.pop("request_timeout", 600)))
    attempts = int(options.pop("max_retries", 1)) + 1
    from mana_agent.model_routing.models import provider_request_overrides_from_configuration
    if "model_kwargs" in (model_configuration or {}) or "model_kwargs" in options:
        raise ValueError("Retired model_kwargs setting; move explicit provider fields into extra_body")
    parameters = {**provider_request_overrides_from_configuration(model_configuration), **options}
    effort = get_setting("MANA_LLM_REASONING_EFFORT", "")
    if effort and "reasoning_effort" not in parameters:
        parameters["reasoning_effort"] = effort
    return NativeLLMEngine(provider=definition.id, model=bare_model, api_key=api_key, base_url=effective_base_url,
        endpoint=endpoint, headers=headers, query=query,
        parameters=parameters, timeout=timeout, max_attempts=attempts)
