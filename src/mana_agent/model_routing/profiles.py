"""Configured routing candidates projected from the canonical native registry."""
from __future__ import annotations
import json
from dataclasses import replace
from typing import Any
from mana_agent.config.provider_registry import split_qualified_model_id
from mana_agent.config.user_config import get_setting
from mana_agent.config.model_capabilities import resolve_model_capability
from mana_agent.llm.capabilities import ModelProfile as CapabilityProfile, observation
from mana_agent.llm.registry import GLOBAL_CAPABILITY_REGISTRY
from mana_agent.model_routing.models import LatencyClass, ModelProfile, sanitize_configuration
from mana_agent.multi_agent.core.types import AgentRole

class ProfileValidationError(ValueError):
    pass


_PRICE_FIELDS = {
    "input_cost_per_million": "input", "output_cost_per_million": "output",
    "cached_input_cost_per_million": "cache_read", "reasoning_cost_per_million": "reasoning",
}


def routing_capability_evidence(provider: str, model: str, overrides: dict[str, Any]) -> CapabilityProfile:
    profile = resolve_model_capability(provider, model, observed_only=True)
    for name, value in overrides.items():
        fact = observation(value, source="override", scope=profile.configuration_fingerprint,
                           method="configured_model_profile", confidence=1)
        profile.facts[name] = fact
        profile.observations.setdefault(name, []).append(fact)
    return profile


def current_catalog_pricing(profile: ModelProfile, catalog: dict[str, Any]) -> ModelProfile:
    overrides = profile.configuration.get("configured_price_overrides")
    if overrides is None:
        return profile
    prices = {setting: overrides.get(setting, catalog.get(field)) for setting, field in _PRICE_FIELDS.items()}
    prices = {setting: float(price) for setting, price in prices.items() if price is not None}
    return replace(profile, input_cost_per_million=prices.get("input_cost_per_million", 0.0),
        output_cost_per_million=prices.get("output_cost_per_million", 0.0),
        cached_input_cost_per_million=prices.get("cached_input_cost_per_million"),
        reasoning_cost_per_million=prices.get("reasoning_cost_per_million"), configuration={
            **profile.configuration, "token_prices": prices,
            "pricing_known": all(name in prices for name in ("input_cost_per_million", "output_cost_per_million")),
        })


def current_routing_evidence(profile: ModelProfile, evidence: CapabilityProfile) -> ModelProfile:
    tools = evidence.supports("tool_calling")
    structured = evidence.supports("native_structured_output")
    context = evidence.context_window if evidence.supports("context_window") else None
    output = evidence.max_output_tokens if evidence.supports("max_output_tokens") else None
    return current_catalog_pricing(replace(profile, capability_descriptor=evidence,
        supported_tools=frozenset(profile.configuration["configured_capability_tools"] or (["*"] if tools else [])),
        context_window=context or 0, max_output_tokens=output or 0,
        can_tool_call=tools, can_structured_output=structured,
        can_patch=tools and profile.configuration["configured_capability_patch"] is not False,
        can_verify=(tools or structured) and profile.configuration["configured_capability_verify"] is not False,
    ), evidence.catalog_pricing)


def configured_profiles(value: list[dict[str, Any]] | str) -> tuple[ModelProfile, ...]:
    try:
        parsed = json.loads(value) if isinstance(value, str) and value.strip() else ([] if isinstance(value, str) else value or [])
    except json.JSONDecodeError as exc:
        raise ProfileValidationError("MANA_MODEL_PROFILES must be valid JSON") from exc
    if not isinstance(parsed, list):
        raise ProfileValidationError("MANA_MODEL_PROFILES must be a list")
    candidates = []
    for raw in parsed:
        if not isinstance(raw, dict):
            raise ProfileValidationError("Each model profile must be an object")
        provider = str(raw.get("provider") or "").strip()
        model_id = str(raw.get("model_id") or raw.get("model") or "").strip()
        roles = frozenset(raw.get("supported_roles") or [role.value for role in AgentRole])
        if not provider or not model_id:
            raise ProfileValidationError("Routing candidates require explicit provider and model IDs")
        capabilities = {"can_tool_call": "tool_calling", "can_structured_output": "native_structured_output",
                            "context_window": "context_window", "max_output_tokens": "max_output_tokens",
                            "input_text": "input_text", "output_text": "output_text"}
        overrides = {native: raw[key] for key, native in capabilities.items() if key in raw}
        desc = routing_capability_evidence(provider, model_id, overrides)
        if overrides:
            # Explicit profile settings also apply when the selected native model runs.
            GLOBAL_CAPABILITY_REGISTRY.merge(desc, {name: desc.facts[name] for name in overrides})
        provider, model_id = desc.provider, desc.model_id
        config = sanitize_configuration(dict(raw.get("configuration") or {}))
        config["configured_capability_overrides"] = overrides
        config["configured_capability_tools"] = raw.get("supported_tools")
        config["configured_capability_patch"] = raw.get("can_patch")
        config["configured_capability_verify"] = raw.get("can_verify")
        config["configured_price_overrides"] = {name: raw[name] for name in _PRICE_FIELDS if name in raw}
        config.update(capability_source=desc.capability_source, capability_confidence=desc.capability_confidence,
                      capability_descriptor=desc.to_dict())
        profile = ModelProfile(provider=provider, model_id=model_id, supported_roles=roles,
            reasoning_settings=frozenset(desc.reasoning_effort_levels if isinstance(desc.reasoning_effort_levels, list) else []),
            latency_class=LatencyClass(raw.get("latency_class", "interactive")),
            logical_cost_per_1k_tokens=float(raw["logical_cost_per_1k_tokens"]) if raw.get("logical_cost_per_1k_tokens") is not None else 1.0,
            reliability_score=float(raw["reliability_score"]) if raw.get("reliability_score") is not None else 0.8,
            benchmark_scores=dict(raw.get("benchmark_scores") or {}),
            available=desc.metadata.get("available") is not False,
            configuration=config, capability_descriptor=desc, source_level=str(raw.get("source_level") or "configured"))
        candidates.append(current_routing_evidence(profile, desc))
    return tuple(candidates)

def profiles_for_pinned_models(models: list[str] | tuple[str, ...], *, default_provider: str = "openai",
                               context_window: int | None = None, max_output_tokens: int | None = None) -> tuple[ModelProfile, ...]:
    rows = []
    identities = set()
    for value in dict.fromkeys(models):
        if not value:
            continue
        provider, model = split_qualified_model_id(value, default_provider=default_provider)
        if (provider, model) in identities:
            continue
        identities.add((provider, model))
        row = {
            "provider": provider,
            "model_id": model,
            "source_level": "pinned",
            "reliability_score": 0.93,
            "logical_cost_per_1k_tokens": 1.0,
            "latency_class": "interactive",
            "benchmark_scores": {
                "routing": 0.97,
                "planning": 0.97,
                "review": 0.96,
                "coding": 0.96,
                "verification": 0.94,
                "routine": 0.92,
                "tool": 0.92,
                "summarization": 0.90,
                "research": 0.84,
            },
        }
        # Explicit supplied limits are operator configuration, never inferred model defaults.
        if context_window is not None:
            row["context_window"] = context_window
        if max_output_tokens is not None:
            row["max_output_tokens"] = max_output_tokens
        rows.append(row)
    return configured_profiles(rows)

_LEVEL_METADATA = {
    "MODEL_LEVEL_1_FAST_TOOL": (0.78, 1.0, LatencyClass.INTERACTIVE, frozenset({"none"})),
    "MODEL_LEVEL_2_CODING": (0.87, 3.0, LatencyClass.STANDARD, frozenset({"medium", "high"})),
    "MODEL_LEVEL_3_HIGH_REASONING": (0.93, 6.0, LatencyClass.STANDARD, frozenset({"low", "medium", "high"})),
}
_LEVEL_BENCHMARKS = {
    "MODEL_LEVEL_1_FAST_TOOL": {"routine": 0.92, "tool": 0.92, "summarization": 0.90, "research": 0.84},
    "MODEL_LEVEL_2_CODING": {"coding": 0.96, "verification": 0.94, "routine": 0.82},
    "MODEL_LEVEL_3_HIGH_REASONING": {"routing": 0.97, "planning": 0.97, "review": 0.96, "coding": 0.88},
}
_LEVELS_INDEX = {
    "MODEL_LEVEL_1_FAST_TOOL": 1,
    "MODEL_LEVEL_2_CODING": 2,
    "MODEL_LEVEL_3_HIGH_REASONING": 3,
}

def profiles_from_legacy_configuration(*, global_model: str = "", default_provider: str = "openai",
                                       context_window: int | None = None, max_output_tokens: int | None = None) -> tuple[ModelProfile, ...]:
    from collections import defaultdict
    configured: list[tuple[str, str]] = []
    for level in ("MODEL_LEVEL_1_FAST_TOOL", "MODEL_LEVEL_2_CODING", "MODEL_LEVEL_3_HIGH_REASONING"):
        val = str(get_setting(level, "") or "").strip()
        if val:
            configured.append((level, val))
    if global_model:
        configured.append(("MODEL_LEVEL_1_FAST_TOOL", global_model))
    if not configured:
        chat_model = str(get_setting("OPENAI_CHAT_MODEL", "") or "").strip()
        if chat_model:
            configured.append(("MODEL_LEVEL_1_FAST_TOOL", chat_model))
            configured.append(("MODEL_LEVEL_3_HIGH_REASONING", chat_model))

    levels_by_model: dict[tuple[str, str], list[str]] = defaultdict(list)
    for level, value in configured:
        provider, model_id = split_qualified_model_id(value, default_provider=default_provider)
        if model_id:
            levels_by_model[(provider, model_id)].append(level)

    rows = []
    for (provider, model_id), levels in sorted(levels_by_model.items()):
        strongest = max(levels, key=lambda item: _LEVELS_INDEX[item])
        reliability, logical_cost, latency, reasoning = _LEVEL_METADATA[strongest]
        if "MODEL_LEVEL_1_FAST_TOOL" in levels:
            latency = LatencyClass.INTERACTIVE
        benchmarks: dict[str, float] = {}
        for level in levels:
            benchmarks.update(_LEVEL_BENCHMARKS.get(level, {}))
        row = {
            "provider": provider,
            "model_id": model_id,
            "source_level": "pinned",
            "reliability_score": reliability,
            "logical_cost_per_1k_tokens": logical_cost,
            "latency_class": latency.value if hasattr(latency, "value") else str(latency),
            "benchmark_scores": benchmarks,
        }
        if context_window is not None:
            row["context_window"] = context_window
        if max_output_tokens is not None:
            row["max_output_tokens"] = max_output_tokens
        rows.append(row)
    return configured_profiles(rows)
