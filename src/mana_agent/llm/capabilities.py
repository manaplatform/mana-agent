"""Native model profiles with field-level, scoped capability evidence."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
from enum import Enum
from typing import Any, Literal
from pydantic import BaseModel, ConfigDict, Field


class CapabilityState(str, Enum):
    SUPPORTED = "SUPPORTED"
    UNSUPPORTED = "UNSUPPORTED"
    UNKNOWN = "UNKNOWN"
    STALE = "STALE"


class CapabilityFact(BaseModel):
    model_config = ConfigDict(extra="forbid")
    state: CapabilityState = CapabilityState.UNKNOWN
    value: Any = None
    source: str = "unknown"
    method: str = "unobserved"
    observed_at: datetime | None = None
    confidence: float = Field(default=0, ge=0, le=1)
    scope: str = ""
    expires_at: datetime | None = None
    expiration_policy: str = "ttl"
    last_failure: str | None = None
    failure_timestamp: datetime | None = None
    provider: str = ""
    model_id: str = ""
    capability: str = ""

    def current(self, now: datetime | None = None) -> bool:
        now = now or datetime.now(timezone.utc)
        return self.expires_at is None or self.expires_at > now


_VIEWS: dict[str, str] = {
    "tool_calls": "tool_calling", "supports_tool_calls": "tool_calling", "function_calling": "tool_calling",
    "function_calling_supported": "tool_calling", "supports_repository_read": "tool_calling",
    "supports_repository_write": "tool_calling", "supports_shell": "tool_calling",
    "structured_output": "native_structured_output", "supports_structured_output": "native_structured_output", "structured_output_supported": "native_structured_output",
    "supports_streaming": "streaming", "streaming_supported": "streaming",
    "supports_reasoning": "reasoning", "supports_public_reasoning_summaries": "public_reasoning_summaries",
    "parallel_tools": "parallel_tool_calls", "supports_parallel_tools": "parallel_tool_calls", "parallel_function_calling_supported": "parallel_tool_calls",
    "supports_server_tools": "server_tools", "programmatic_tool_calling": "programmatic_tool_calling",
    "computer_use": "computer_use", "image_generation": "image_generation",
    "prompt_caching_supported": "prompt_caching", "web_search": "web_search", "file_search": "file_search",
    "code_interpreter": "code_interpreter", "shell_and_local_shell": "tool_calling",
    "apply_patch": "tool_calling", "mcp": "tool_calling", "tool_search": "tool_search", "skills": "tool_calling",
}


class ModelProfile(BaseModel):
    model_config = ConfigDict(extra="forbid")
    schema_version: Literal[1] = 1
    provider: str
    model_id: str
    endpoint: str = ""
    api_version: str = ""
    transport: str = ""
    configuration_fingerprint: str = ""
    facts: dict[str, CapabilityFact] = Field(default_factory=dict)
    observations: dict[str, list[CapabilityFact]] = Field(default_factory=dict)
    metadata: dict[str, Any] = Field(default_factory=dict)

    @property
    def model(self) -> str:
        return self.model_id

    def fact(self, capability: str) -> CapabilityFact:
        canonical = _VIEWS.get(capability, capability)
        value = self.facts.get(canonical, self.facts.get(capability))
        if value is None:
            return CapabilityFact(
                provider=self.provider,
                model_id=self.model_id,
                capability=canonical,
                state=CapabilityState.UNKNOWN,
            )
        if not value.current():
            return value.model_copy(
                update={
                    "state": CapabilityState.STALE,
                    "method": "expired",
                    "provider": self.provider,
                    "model_id": self.model_id,
                    "capability": canonical,
                }
            )
        return value

    def is_stale(self, capability: str) -> bool:
        return self.fact(capability).state is CapabilityState.STALE

    def is_unknown(self, capability: str) -> bool:
        return self.fact(capability).state is CapabilityState.UNKNOWN

    def is_unsupported(self, capability: str) -> bool:
        return self.fact(capability).state is CapabilityState.UNSUPPORTED

    def supports(self, capability: str, *, allow_stale: bool = False) -> bool:
        fact = self.fact(capability)
        if fact.state is CapabilityState.SUPPORTED:
            return True
        if allow_stale and fact.state is CapabilityState.STALE:
            return bool(fact.value and fact.value is not False)
        return False

    def supports_value(self, capability: str, value: str) -> bool:
        def latest_current(name: str) -> list[CapabilityFact]:
            latest: dict[str, CapabilityFact] = {}
            for fact in self.observations.get(name, [self.fact(name)]):
                if fact.scope not in {"", self.configuration_fingerprint}:
                    continue
                prior = latest.get(fact.source)
                stamp = fact.observed_at.isoformat() if fact.observed_at else ""
                earlier = prior.observed_at.isoformat() if prior is not None and prior.observed_at else ""
                if stamp >= earlier:
                    latest[fact.source] = fact
            return [fact for fact in latest.values()
                    if fact.current() and fact.state in {CapabilityState.SUPPORTED, CapabilityState.UNSUPPORTED}]

        choices = []
        for parent in latest_current(capability):
            if parent.state is CapabilityState.UNSUPPORTED or parent.value is False:
                choices.append((parent, False))
            elif isinstance(parent.value, (list, tuple, set)):
                if value in parent.value or parent.source != "probe":
                    choices.append((parent, value in parent.value))
            elif parent.value is True:
                if capability == "tool_choice":
                    choices.append((parent, value in {"auto", "required", "none", "function"}))
                elif parent.source != "probe":
                    choices.append((parent, True))
            elif isinstance(parent.value, str):
                choices.append((parent, parent.value == value))
        for specific in latest_current(f"{capability}.{value}"):
            choices.append((specific, specific.state is CapabilityState.SUPPORTED and specific.value is not False))
        priority = {"unknown": 0, "models.dev": 1, "provider": 2, "probe": 3, "override": 4}
        choices.sort(key=lambda item: (priority.get(item[0].source, 0), item[0].observed_at.isoformat() if item[0].observed_at else ""), reverse=True)
        return choices[0][1] if choices else False

    def require(self, *capabilities: str) -> None:
        from mana_agent.llm.errors import CapabilityError
        rejected = [f"{name}={self.fact(name).state.value}" for name in capabilities if not self.supports(name)]
        if rejected:
            raise CapabilityError(f"{self.provider}/{self.model_id}: {', '.join(rejected)}. Check the provider connection or choose another model in settings.")

    def value(self, name: str, default: Any = None, *, allow_stale: bool = True) -> Any:
        fact = self.fact(name)
        if fact.state is CapabilityState.SUPPORTED:
            return fact.value
        if allow_stale and fact.state is CapabilityState.STALE and fact.value is not None and fact.value is not False:
            return fact.value
        return default

    @property
    def is_known(self) -> bool:
        return any(self.fact(name).state is not CapabilityState.UNKNOWN for name in self.facts)

    @property
    def capability_source(self) -> str:
        return ",".join(sorted({f.source for f in self.facts.values() if f.source != "unknown"})) or "unknown"

    @property
    def capability_confidence(self) -> str:
        scores = [f.confidence for f in self.facts.values() if f.state is not CapabilityState.UNKNOWN]
        return "unknown" if not scores else "high" if min(scores) >= .8 else "medium" if min(scores) >= .5 else "low"

    @property
    def context_window(self) -> int | None:
        value = self.value("context_window", allow_stale=True)
        return value if type(value) is int and value > 0 else None

    @property
    def max_output_tokens(self) -> int | None:
        value = self.value("max_output_tokens", allow_stale=True)
        return value if type(value) is int and value > 0 else None

    @property
    def input_modalities(self) -> list[str]:
        return self.value("input_modalities", [])

    @property
    def output_modalities(self) -> list[str]:
        return self.value("output_modalities", [])

    @property
    def reasoning_effort_levels(self) -> list[str]:
        value = self.value("reasoning_effort", [])
        return value if isinstance(value, list) else []

    @property
    def reasoning_policy(self) -> str:
        return self.value("reasoning_policy", "unknown")

    @property
    def reasoning_required(self) -> bool:
        return self.reasoning_policy in {"required", "required_unconfigurable"}

    @property
    def reasoning_can_disable(self) -> bool:
        return self.reasoning_policy in {"disabled", "optional"}

    @property
    def reasoning_effort_configurable(self) -> bool:
        return self.supports("reasoning_effort")

    @property
    def supports_batch(self) -> bool | None:
        state = self.fact("batch").state
        return True if state is CapabilityState.SUPPORTED else False if state is CapabilityState.UNSUPPORTED else None

    @property
    def supports_batch_display(self) -> str:
        return "unknown" if self.supports_batch is None else "yes" if self.supports_batch else "no"

    @property
    def supported_batch_endpoints(self) -> list[str]:
        return self.value("batch_endpoints", [])

    @property
    def supported_api_endpoints(self) -> list[str]:
        return self.value("api_endpoints", [])

    @property
    def batch_pricing(self) -> dict[str, Any]:
        return self.metadata.get("batch_pricing", {})

    @property
    def batch_rate_limits(self) -> dict[str, Any]:
        return self.metadata.get("batch_rate_limits", {})

    @property
    def batch_restrictions(self) -> list[str]:
        return self.metadata.get("batch_restrictions", [])

    @property
    def supported_completion_windows(self) -> list[str]:
        return self.value("batch_completion_windows", [])

    def to_dict(self) -> dict[str, Any]:
        return self.model_dump(mode="json")

    @property
    def raw_metadata(self) -> dict[str, Any]:
        return self.metadata

    @property
    def catalog_pricing(self) -> dict[str, Any]:
        if self.metadata.get("catalog_pricing_source") not in {"provider", "models.dev"}:
            return {}
        timestamp = self.metadata.get("catalog_pricing_expires_at")
        if not isinstance(timestamp, str):
            return {}
        try:
            expiration = datetime.fromisoformat(timestamp)
        except ValueError:
            return {}
        if expiration.tzinfo is None or expiration <= datetime.now(timezone.utc):
            return {}
        pricing = self.metadata.get("catalog_pricing")
        return pricing if isinstance(pricing, dict) else {}


# These views expose the canonical facts to existing Mana domain contracts.
# Client tool support describes inference, never workspace permissions.
for _attribute, _capability in _VIEWS.items():
    setattr(ModelProfile, _attribute, property(lambda self, name=_capability: self.supports(name, allow_stale=True)))


def observation(value: Any, *, source: str, scope: str = "", method: str = "metadata", confidence: float = .8, provider: str = "", model_id: str = "", capability: str = "") -> CapabilityFact:
    now = datetime.now(timezone.utc)
    state = CapabilityState.UNKNOWN if value is None else CapabilityState.UNSUPPORTED if value is False else CapabilityState.SUPPORTED
    return CapabilityFact(state=state, value=value, source=source, method=method,
        observed_at=now, confidence=confidence, scope=scope, provider=provider, model_id=model_id, capability=capability,
        expires_at=None if source == "override" else now + timedelta(days=7 if source == "probe" else 1))


def metadata_facts(record: dict[str, Any], *, source: str, scope: str = "", provider: str = "", model_id: str = "") -> dict[str, CapabilityFact]:
    """Only explicit fields grant capabilities. Model names are never inspected."""
    values: dict[str, Any] = {}
    names = {"image_request_format": "image_request_format", "image_flexible_dimensions": "image_flexible_dimensions",
        "image_quality_levels": "image_quality_levels", "image_input_fidelity": "image_input_fidelity", "embedding": "embedding", "tool_call": "tool_calling", "tool_calling": "tool_calling", "tools": "tool_calling",
        "tool_choice": "tool_choice", "reasoning": "reasoning", "reasoning_effort": "reasoning_effort",
        "image_input": "input_image", "vision": "input_image", "function_calling": "tool_calling",
        "thinking_control": "thinking_control",
        "structured_output": "native_structured_output", "native_structured_output": "native_structured_output",
        "structured_outputs": "native_structured_output", "response_format": "native_structured_output",
        "json_output": "json_output",
        "tool_call_streaming": "tool_call_streaming", "streaming": "streaming", "supports_streaming": "streaming",
        "parallel_tool_calls": "parallel_tool_calls", "context_window": "context_window",
        "context_length": "context_window", "max_output_tokens": "max_output_tokens",
        "max_completion_tokens": "max_output_tokens", "max_input_tokens": "max_input_tokens",
        "reasoning_policy": "reasoning_policy", "programmatic_tool_calling": "programmatic_tool_calling",
        "supports_batch": "batch", "decisions_api": "decisions_api", "supported_batch_endpoints": "batch_endpoints",
        "supported_api_endpoints": "api_endpoints", "api_endpoints": "api_endpoints",
        "public_reasoning_summaries": "public_reasoning_summaries"}
    for external, native in names.items():
        if external in record:
            values[native] = record[external]
    capabilities = record.get("capabilities")
    if isinstance(capabilities, dict):
        for key, value in capabilities.items():
            if key in names:
                if isinstance(value, dict) and "supported" in value:
                    value = value["supported"] if type(value["supported"]) is bool else None
                values[names[key]] = value
    elif isinstance(capabilities, list):
        for key in capabilities:
            if key in names:
                values[names[key]] = True
    parameters = record.get("supported_parameters")
    if isinstance(parameters, list):
        for key, native in {"tools": "tool_calling", "tool_choice": "tool_choice", "reasoning": "reasoning", "reasoning_effort": "reasoning_effort", "stream": "streaming", "structured_outputs": "native_structured_output", "response_format": "native_structured_output", "parallel_tool_calls": "parallel_tool_calls"}.items():
            if key in parameters:
                values.setdefault(native, True)
    limits = record.get("limit")
    if not isinstance(limits, dict):
        limits = {}
    for key, native in {"context": "context_window", "input": "max_input_tokens", "output": "max_output_tokens"}.items():
        if key in limits:
            values[native] = limits[key] if type(limits[key]) is int and limits[key] > 0 else None
    top_provider = record.get("top_provider")
    if isinstance(top_provider, dict):
        values.setdefault("context_window", top_provider.get("context_length"))
        values.setdefault("max_output_tokens", top_provider.get("max_completion_tokens"))
    for name in ("input_text", "input_image", "input_audio", "input_video", "input_pdf", "output_text", "output_image", "output_audio", "output_video", "image_generation", "image_editing", "speech_to_text", "text_to_speech", "realtime", "batch", "batch_endpoints", "batch_completion_windows"):
        if name in record:
            values[name] = record[name]
    modalities = record.get("modalities") or record.get("architecture") or {key: record.get(key) for key in ("input_modalities", "output_modalities")}
    if not isinstance(modalities, dict):
        modalities = {}
    for key in ("input", "output"):
        value = modalities.get(key, modalities.get(f"{key}_modalities"))
        if isinstance(value, list):
            values[f"{key}_modalities"] = value
            for modality in value:
                if isinstance(modality, str):
                    values.setdefault(f"{key}_{modality}", True)
    modality_val = str(modalities.get("modality") or record.get("modality") or "").lower()
    if "text->" in modality_val:
        values.setdefault("input_text", True)
    if "->text" in modality_val or modality_val == "text":
        values.setdefault("output_text", True)
    for option in record.get("reasoning_options") or []:
        if isinstance(option, dict) and option.get("type") == "effort":
            values["reasoning_effort"] = option.get("values")
    for name in ("context_window", "max_input_tokens", "max_output_tokens"):
        if name in values and (type(values[name]) is not int or values[name] <= 0):
            values[name] = None
    for name in ("tool_choice", "reasoning_effort"):
        if values.get(name) is True:
            values[name] = []
    return {name: observation(value, source=source, scope=scope, provider=provider, model_id=model_id, capability=name) for name, value in values.items()}
