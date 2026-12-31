"""Desktop preferences adapter for existing user configuration contracts."""

from __future__ import annotations

from mana_agent.config.provider_registry import PROVIDERS
from mana_agent.config.session import ConfigurationDraft
from mana_agent.config.user_config import (
    DEFAULT_CODING_BACKEND,
    DEFAULT_USER_CONFIG,
    load_effective_settings,
    load_user_config,
    save_user_config,
    validate_config_values,
)
from mana_agent.runtime.protocol import RuntimePreferences


def _model_preferences(values: dict) -> dict[str, str]:
    return {
        "provider": PROVIDERS.get(values.get("MANA_AI_PROVIDER") or "openai").id,
        "model": values.get("LLM_MODEL") or values.get("OPENAI_CHAT_MODEL") or "",
        "coding_model": values.get("MODEL_LEVEL_2_CODING") or values.get("OPENAI_CODING_PLANNER_MODEL") or "",
        "fast_model": values.get("MODEL_LEVEL_1_FAST_TOOL") or values.get("OPENAI_TOOL_WORKER_MODEL") or "",
    }


def read_preferences() -> dict:
    values = load_effective_settings()
    return {
        "activity": values.get("MANA_ACTIVITY_VISIBILITY") or "normal",
        **_model_preferences(values),
        "adaptive_routing": bool(values.get("MANA_ADAPTIVE_ROUTING_ENABLED")),
        "lane_workers": int(values.get("MANA_LANE_GLOBAL_WORKER_LIMIT") or 8),
        "adaptive_multi_agent": bool(values.get("MANA_ADAPTIVE_MULTI_AGENT_ENABLED")),
        "consultation": bool(values.get("MANA_AGENT_CONSULTATION_ENABLED")),
        "broadcast": bool(values.get("MANA_AGENT_BROADCAST_ENABLED")),
        "coding_slots": int(values.get("MANA_CODING_SLOTS") or 1),
        "tools_slots": int(values.get("MANA_TOOLS_MODEL_SLOTS") or 0),
        "engine": "internal" if values.get("MANA_CODING_BACKEND", DEFAULT_CODING_BACKEND) == "internal" else "external",
        "tool_limit": int(values.get("MANA_INTERNAL_MAX_TOOL_CALLS") or 50),
        "approval": values.get("MANA_AGENT_APPROVAL_MODE") or "default",
        "memory_timeout": int(values.get("MANA_MEMORY_TIMEOUT_SECONDS") or 15),
        "log_retention": int(values.get("MANA_CONTEXT_COST_LOG_RETENTION_DAYS") or 30),
    }


def save_preferences(params: RuntimePreferences) -> None:
    provider = PROVIDERS.get(params.provider).id
    current = load_user_config()
    effective = load_effective_settings()
    mode = params.engine if "engine" in params.model_fields_set else effective["MANA_CODING_BACKEND"]
    engine = dict(current.get("coding_engine") or {})
    engine["mode"] = "internal" if mode == "internal" else "external"
    internal = dict(engine.get("internal") or {})
    internal["max_tool_calls"] = params.tool_limit
    engine["internal"] = internal
    execution = dict(current.get("execution") or {})
    execution["approval_mode"] = params.approval
    inputs = {
        "MANA_ACTIVITY_VISIBILITY": params.activity,
        "MANA_ADAPTIVE_ROUTING_ENABLED": params.adaptive_routing,
        "MANA_LANE_GLOBAL_WORKER_LIMIT": params.lane_workers,
        "MANA_CODING_BACKEND": mode, "coding_engine": engine,
        "MANA_INTERNAL_MAX_TOOL_CALLS": params.tool_limit, "MANA_AGENT_APPROVAL_MODE": params.approval,
        "execution": execution, "MANA_MEMORY_TIMEOUT_SECONDS": params.memory_timeout,
        "MANA_CONTEXT_COST_LOG_RETENTION_DAYS": params.log_retention,
    }
    for name, key in {
        "adaptive_multi_agent": "MANA_ADAPTIVE_MULTI_AGENT_ENABLED",
        "consultation": "MANA_AGENT_CONSULTATION_ENABLED",
        "broadcast": "MANA_AGENT_BROADCAST_ENABLED",
        "coding_slots": "MANA_CODING_SLOTS",
        "tools_slots": "MANA_TOOLS_MODEL_SLOTS",
    }.items():
        if name in params.model_fields_set:
            inputs[key] = getattr(params, name)
    models = {
        "provider": provider, "model": params.model.strip(),
        "coding_model": params.coding_model.strip(), "fast_model": params.fast_model.strip(),
    }
    if models != _model_preferences(current):
        if not models["model"]:
            raise ValueError("Choose a Main model before saving inference settings.")
        draft = ConfigurationDraft(original={}, values={
            "MANA_CONFIGURED_PROVIDERS": current.get(
                "MANA_CONFIGURED_PROVIDERS", DEFAULT_USER_CONFIG["MANA_CONFIGURED_PROVIDERS"],
            ),
        })
        draft.set_models(provider=provider, high=models["model"], coding=models["coding_model"], fast=models["fast_model"])
        inputs.update(draft.values)
    save_user_config(validate_config_values(inputs))
