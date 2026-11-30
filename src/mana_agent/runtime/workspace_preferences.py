"""Desktop preferences adapter for existing user configuration contracts."""

from __future__ import annotations

from mana_agent.config.provider_registry import PROVIDERS, qualify_model_id
from mana_agent.config.user_config import (
    invalidate_model_cache,
    load_effective_settings,
    load_user_config,
    save_user_config,
    validate_config_values,
)
from mana_agent.runtime.protocol import RuntimePreferences


def read_preferences() -> dict:
    values = load_effective_settings()
    coding = values.get("coding_engine") or {}
    return {
        "activity": values.get("MANA_ACTIVITY_VISIBILITY") or "normal",
        "provider": values.get("MANA_AI_PROVIDER") or "openai",
        "model": values.get("LLM_MODEL") or "",
        "coding_model": values.get("MODEL_LEVEL_2_CODING") or "",
        "fast_model": values.get("MODEL_LEVEL_1_FAST_TOOL") or "",
        "adaptive_routing": bool(values.get("MANA_ADAPTIVE_ROUTING_ENABLED")),
        "lane_workers": int(values.get("MANA_LANE_GLOBAL_WORKER_LIMIT") or 8),
        "engine": "internal" if coding.get("mode") == "internal" else "external",
        "tool_limit": int(values.get("MANA_INTERNAL_MAX_TOOL_CALLS") or 50),
        "approval": values.get("MANA_AGENT_APPROVAL_MODE") or "default",
        "memory_timeout": int(values.get("MANA_MEMORY_TIMEOUT_SECONDS") or 15),
        "log_retention": int(values.get("MANA_CONTEXT_COST_LOG_RETENTION_DAYS") or 30),
    }


def save_preferences(params: RuntimePreferences) -> None:
    provider = PROVIDERS.get(params.provider).id
    current = load_user_config()
    engine = dict(current.get("coding_engine") or {})
    engine["mode"] = params.engine
    internal = dict(engine.get("internal") or {})
    internal["max_tool_calls"] = params.tool_limit
    engine["internal"] = internal
    execution = dict(current.get("execution") or {})
    execution["approval_mode"] = params.approval
    inputs = {
        "MANA_ACTIVITY_VISIBILITY": params.activity, "MANA_AI_PROVIDER": provider,
        "LLM_MODEL": params.model, "OPENAI_CHAT_MODEL": params.model,
        "MANA_PRIMARY_MODEL": qualify_model_id(provider, params.model) if params.model else "",
        "MODEL_LEVEL_3_HIGH_REASONING": params.model, "MODEL_LEVEL_2_CODING": params.coding_model,
        "MODEL_LEVEL_1_FAST_TOOL": params.fast_model, "MANA_ADAPTIVE_ROUTING_ENABLED": params.adaptive_routing,
        "MANA_LANE_GLOBAL_WORKER_LIMIT": params.lane_workers,
        "MANA_CODING_BACKEND": params.engine, "coding_engine": engine,
        "MANA_INTERNAL_MAX_TOOL_CALLS": params.tool_limit, "MANA_AGENT_APPROVAL_MODE": params.approval,
        "execution": execution, "MANA_MEMORY_TIMEOUT_SECONDS": params.memory_timeout,
        "MANA_CONTEXT_COST_LOG_RETENTION_DAYS": params.log_retention,
    }
    save_user_config(validate_config_values(inputs))
    invalidate_model_cache()
