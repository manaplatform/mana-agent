"""Validated 1+4+8 slot configuration for adaptive multi-agent execution."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Mapping

from mana_agent.config.user_config import DEFAULT_TEAM_RUNTIME, get_setting


CONSULT_PEER_TOOL = "consult_peer"
ANALYZE_TOOL_OUTPUT = "analyze_tool_output"
MAX_CODING_SLOTS = 4
MAX_TOOLS_SLOTS = 8
MAX_EXECUTOR_WORKERS = 8
DEFAULT_CONSULTATION_ROUNDS = 1
DEFAULT_CONSULTATION_PEERS = 2


def _as_bool(value: Any, default: bool = False) -> bool:
    if value is None or value == "":
        return default
    if isinstance(value, bool):
        return value
    return str(value).strip().lower() in {"1", "true", "yes", "on"}


def _as_int(value: Any, default: int, *, minimum: int, maximum: int) -> int:
    try:
        number = int(value)
    except (TypeError, ValueError):
        number = default
    return max(minimum, min(maximum, number))


def _as_mapping(value: Any) -> dict[str, Any]:
    if isinstance(value, Mapping):
        return {str(key): item for key, item in value.items()}
    return {}


@dataclass(frozen=True)
class SlotAssignment:
    slot_id: str
    role: str
    model: str
    provider: str = ""
    eligible: bool = True
    reason: str = ""


@dataclass(frozen=True)
class AgentBroadcastConfig:
    adaptive_multi_agent_enabled: bool = DEFAULT_TEAM_RUNTIME["MANA_ADAPTIVE_MULTI_AGENT_ENABLED"]
    consultation_enabled: bool = DEFAULT_TEAM_RUNTIME["MANA_AGENT_CONSULTATION_ENABLED"]
    broadcast_enabled: bool = DEFAULT_TEAM_RUNTIME["MANA_AGENT_BROADCAST_ENABLED"]
    coding_slots: int = DEFAULT_TEAM_RUNTIME["MANA_CODING_SLOTS"]
    tools_slots: int = DEFAULT_TEAM_RUNTIME["MANA_TOOLS_MODEL_SLOTS"]
    executor_workers: int = 8
    max_concurrent_model_calls: int = DEFAULT_TEAM_RUNTIME["MANA_AGENT_MAX_CONCURRENT_MODEL_CALLS"]
    max_concurrent_tools: int = DEFAULT_TEAM_RUNTIME["MANA_AGENT_MAX_CONCURRENT_TOOLS"]
    consultation_rounds: int = DEFAULT_CONSULTATION_ROUNDS
    consultation_peers: int = DEFAULT_CONSULTATION_PEERS
    consultation_deadline_seconds: int = 60
    slot_overrides: dict[str, Any] = field(default_factory=dict)
    main_model: str = ""
    coding_model: str = ""
    tools_model: str = ""

    @property
    def topology_enabled(self) -> bool:
        return self.adaptive_multi_agent_enabled

    def effective_coding_slots(self) -> int:
        return self.coding_slots if self.adaptive_multi_agent_enabled else 1

    def effective_tools_slots(self) -> int:
        return self.tools_slots if self.adaptive_multi_agent_enabled else 0

    def registry_capacity(self) -> int:
        if not self.adaptive_multi_agent_enabled:
            return 16
        # Default specialists (9) + extra coding + tools slots + workers.
        return max(16, 9 + max(0, self.coding_slots - 1) + self.tools_slots + self.executor_workers)

    def slot_assignments(self) -> list[SlotAssignment]:
        assignments = [
            self._assignment("main-1", "main", self.main_model),
        ]
        for index in range(1, self.effective_coding_slots() + 1):
            assignments.append(self._assignment(f"coding-{index}", "coding", self.coding_model))
        for index in range(1, self.effective_tools_slots() + 1):
            assignments.append(self._assignment(f"tools-{index}", "tools", self.tools_model))
        return assignments

    def _assignment(self, slot_id: str, role: str, inherited: str) -> SlotAssignment:
        override = _as_mapping(self.slot_overrides.get(slot_id) or self.slot_overrides.get(role))
        model = str(override.get("model") or inherited or "").strip()
        provider = str(override.get("provider") or "").strip()
        eligible = bool(model)
        reason = "" if eligible else "no model assignment"
        if override.get("eligible") is False:
            eligible = False
            reason = str(override.get("reason") or "slot marked ineligible")
        return SlotAssignment(slot_id=slot_id, role=role, model=model, provider=provider,
                              eligible=eligible, reason=reason)

    def slot_enabled(self, slot_id: str, role: str) -> bool:
        override = _as_mapping(self.slot_overrides.get(slot_id) or self.slot_overrides.get(role))
        return override.get("eligible") is not False

    def status(self) -> dict[str, Any]:
        slots = [assignment.__dict__ for assignment in self.slot_assignments()]
        ineligible = [row["slot_id"] for row in slots if not row["eligible"]]
        return {
            "adaptive_multi_agent_enabled": self.adaptive_multi_agent_enabled,
            "consultation_enabled": self.consultation_enabled,
            "broadcast_enabled": self.broadcast_enabled,
            "logical_coding_slots": self.effective_coding_slots(),
            "logical_tools_slots": self.effective_tools_slots(),
            "executor_workers": self.executor_workers,
            "max_concurrent_model_calls": self.max_concurrent_model_calls,
            "max_concurrent_tools": self.max_concurrent_tools,
            "slots": slots,
            "ineligible_slots": ineligible,
            "degraded": bool(ineligible) and self.adaptive_multi_agent_enabled,
        }


def load_agent_broadcast_config(settings: Any | None = None) -> AgentBroadcastConfig:
    """Load flags from Settings when provided, otherwise from persisted user config."""

    def read(name: str, default: Any) -> Any:
        if settings is not None:
            attr = name.lower()
            if hasattr(settings, attr):
                return getattr(settings, attr)
        return get_setting(name, default)

    def flag(name: str) -> bool:
        default = DEFAULT_TEAM_RUNTIME[name]
        return _as_bool(read(name, default), default)

    def slots(name: str, *, minimum: int, maximum: int) -> int:
        default = DEFAULT_TEAM_RUNTIME[name]
        return _as_int(read(name, default), default, minimum=minimum, maximum=maximum)

    adaptive = flag("MANA_ADAPTIVE_MULTI_AGENT_ENABLED")
    coding_slots = slots("MANA_CODING_SLOTS", minimum=1, maximum=MAX_CODING_SLOTS)
    tools_slots = slots("MANA_TOOLS_MODEL_SLOTS", minimum=0, maximum=MAX_TOOLS_SLOTS)
    workers = _as_int(read("MANA_LANE_GLOBAL_WORKER_LIMIT", 8), 8, minimum=1, maximum=50)
    return AgentBroadcastConfig(
        adaptive_multi_agent_enabled=adaptive,
        consultation_enabled=flag("MANA_AGENT_CONSULTATION_ENABLED"),
        broadcast_enabled=flag("MANA_AGENT_BROADCAST_ENABLED"),
        coding_slots=coding_slots if adaptive else 1,
        tools_slots=tools_slots if adaptive else 0,
        executor_workers=min(workers, MAX_EXECUTOR_WORKERS) if adaptive else workers,
        max_concurrent_model_calls=slots("MANA_AGENT_MAX_CONCURRENT_MODEL_CALLS", minimum=1, maximum=13),
        max_concurrent_tools=slots("MANA_AGENT_MAX_CONCURRENT_TOOLS", minimum=1, maximum=32),
        consultation_rounds=_as_int(read("MANA_CONSULTATION_MAX_ROUNDS", 1), 1, minimum=1, maximum=2),
        consultation_peers=_as_int(read("MANA_CONSULTATION_MAX_PEERS", 2), 2, minimum=1, maximum=2),
        consultation_deadline_seconds=_as_int(read("MANA_CONSULTATION_DEADLINE_SECONDS", 60), 60, minimum=5, maximum=600),
        slot_overrides=_as_mapping(read("MANA_AGENT_SLOT_OVERRIDES", {})),
        main_model=str(read("MANA_MODEL_MAIN", "") or ""),
        coding_model=str(read("MANA_MODEL_CODING", "") or ""),
        tools_model=str(read("MANA_MODEL_TOOL", "") or ""),
    )


def configure_team_profile(*, enabled: bool) -> dict[str, Any]:
    """Explicitly toggle the team features without replacing saved capacity."""
    from mana_agent.config.user_config import save_user_config, validate_config_values

    values = {
        "MANA_ADAPTIVE_MULTI_AGENT_ENABLED": enabled,
        "MANA_AGENT_CONSULTATION_ENABLED": enabled,
        "MANA_AGENT_BROADCAST_ENABLED": enabled,
    }
    save_user_config(validate_config_values(values), merge=True)
    return load_agent_broadcast_config().status()


def feature_enabled(name: str, settings: Any | None = None) -> bool:
    config = load_agent_broadcast_config(settings)
    return {
        "adaptive": config.adaptive_multi_agent_enabled,
        "consultation": config.consultation_enabled,
        "broadcast": config.broadcast_enabled,
    }.get(name, False)
