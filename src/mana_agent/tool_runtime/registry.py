"""Versioned tool definitions. Snapshots contain metadata, never credentials or handlers."""

from __future__ import annotations

import os

from collections.abc import Callable, Iterable, Mapping
from copy import deepcopy
from dataclasses import dataclass, field
from functools import cached_property
from threading import RLock
from types import MappingProxyType
from typing import Any, Literal

from pydantic import BaseModel

Effect = Literal["unknown", "read_only", "mutation", "command", "external"]
CostClass = Literal["unknown", "cheap", "moderate", "expensive"]
OutputKind = Literal["unknown", "matches", "source", "candidates", "diagnostics", "mutation", "listing"]
Schema = Mapping[str, Any] | type[BaseModel] | Callable[[], dict[str, Any]]


def tool_key(name: str) -> str:
    return name.strip().replace(".", "_")


def _freeze_schema_value(value: Any) -> Any:
    if isinstance(value, Mapping):
        return MappingProxyType({name: _freeze_schema_value(item) for name, item in value.items()})
    if isinstance(value, (list, tuple)):
        return tuple(_freeze_schema_value(item) for item in value)
    return value


def _copy_schema_value(value: Any) -> Any:
    if isinstance(value, Mapping):
        return {name: _copy_schema_value(item) for name, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [_copy_schema_value(item) for item in value]
    return deepcopy(value)


def _schema_value(schema: Schema) -> dict[str, Any]:
    if isinstance(schema, type) and issubclass(schema, BaseModel):
        return schema.model_json_schema()
    if callable(schema):
        return schema()
    return _copy_schema_value(schema)


@dataclass(frozen=True)
class ToolRegistration:
    name: str
    description: str
    provider: str
    category: str
    capability: str
    effect: Effect
    schema: Schema = field(repr=False, compare=False)
    output: Schema = field(default_factory=dict, repr=False, compare=False)
    error: Schema = field(default_factory=dict, repr=False, compare=False)
    projections: tuple[tuple[str, Schema], ...] = field(default=(), repr=False, compare=False)
    repository: bool = False
    aliases: tuple[str, ...] = ()
    groups: tuple[str, ...] = ()
    lane_capabilities: tuple[str, ...] = ()
    surfaces: frozenset[str] = frozenset()
    modes: frozenset[str] = frozenset({"direct", "async", "programmatic", "worker", "queue", "protocol"})
    trust: str = "first_party"
    revision: str = "1"
    approval: str = "existing_policy"
    resources: tuple[str, ...] = ()
    retry: str = "existing_policy"
    safety_rules: tuple[str, ...] = ()
    examples: tuple[dict[str, Any], ...] = field(default=(), repr=False, compare=False)
    cost_class: CostClass = "unknown"
    output_kind: OutputKind = "unknown"
    cancellation: str = "existing_policy"
    broadcast_fields: tuple[str, ...] = ()
    observation_input_fields: tuple[str, ...] = ()

    def __post_init__(self) -> None:
        for field_name in ("schema", "output", "error"):
            value = getattr(self, field_name)
            if isinstance(value, Mapping):
                object.__setattr__(self, field_name, _freeze_schema_value(value))
        object.__setattr__(self, "projections", tuple(
            (name, _freeze_schema_value(model)) for name, model in self.projections
        ))
        object.__setattr__(self, "examples", tuple(_freeze_schema_value(self.examples)))
        object.__setattr__(self, "safety_rules", tuple(self.safety_rules))
        if self.broadcast_fields:
            fields = tuple(dict.fromkeys(self.broadcast_fields))
            if (self.effect != "read_only" or len(fields) > 12
                    or not set(fields) <= self.output_schema().get("properties", {}).keys()):
                raise ValueError("Broadcast fields must name registered read-only result properties")
            object.__setattr__(self, "broadcast_fields", fields)
        if self.observation_input_fields:
            inputs = tuple(dict.fromkeys(self.observation_input_fields))
            if (not self.repository or self.effect != "read_only" or not self.broadcast_fields or len(inputs) > 8
                    or not set(inputs) <= self.input_schema().get("properties", {}).keys()):
                raise ValueError("Observation input fields require a registered scoped repository read projection")
            object.__setattr__(self, "observation_input_fields", inputs)
        if self.cost_class not in {"unknown", "cheap", "moderate", "expensive"}:
            object.__setattr__(self, "cost_class", "unknown")
        if self.output_kind not in {"unknown", "matches", "source", "candidates", "diagnostics", "mutation", "listing"}:
            object.__setattr__(self, "output_kind", "unknown")

    @property
    def observation_policy(self) -> str:
        """First-party semantics or explicitly declared extension fields."""
        if self.provider == "search" and self.name == "retrieve_repository_evidence":
            return "evidence"
        if self.category == "verify" and self.repository:
            return "verification"
        if self.repository and self.effect == "read_only":
            if self.name in {"ls", "list_files"} and self.provider == "repository":
                return "listing"
            if self.category == "git":
                return "git"
            if self.name in {"read_file", "repo_search", "read_symbol", "find_symbols", "navigate_symbol",
                             "call_graph", "repo_batch_read", "batch_read_files", "repo_batch_search", "batch_search_files"}:
                return "source"
        if self.broadcast_fields:
            return "projection"
        if self.repository and self.effect in {"mutation", "command"}:
            return self.effect
        return "status"

    @property
    def identity(self) -> str:
        return f"{self.provider}:{self.name}"

    @cached_property
    def _input_schema(self) -> dict[str, Any]:
        return deepcopy(_schema_value(self.schema))

    @cached_property
    def _output_schema(self) -> dict[str, Any]:
        return deepcopy(_schema_value(self.output))

    def input_model(self, surface: str = "") -> Schema:
        return next((model for name, model in self.projections if name == surface), self.schema)

    def input_schema(self, surface: str = "") -> dict[str, Any]:
        if surface and self.input_model(surface) is not self.schema:
            return deepcopy(_schema_value(self.input_model(surface)))
        return deepcopy(self._input_schema)

    def output_schema(self) -> dict[str, Any]:
        return deepcopy(self._output_schema)

    def contract(self):
        from mana_agent.tools.contracts import ToolContract

        error_format = deepcopy(_schema_value(self.error)) or {
            "ok": False, "error": {"code": "string", "message": "string", "details": "object"},
        }
        if not isinstance(error_format, dict) or "error" not in error_format:
            error_format = {
                "ok": False, "error": {"code": "string", "message": "string", "details": "object"},
            }
        safety_rules = list(self.safety_rules) or [
            "Host admission is required before this tool can execute.",
        ]
        examples = _copy_schema_value(self.examples) or [{"input": {}}]
        output_schema = self.output_schema() or {"type": "object"}
        return ToolContract(name=self.name, description=self.description, input_schema=self.input_schema(),
                            output_schema=output_schema, error_format=error_format,
                            required_capability=self.capability, effect=self.effect, repository_operation=self.repository,
                            safety_rules=safety_rules, examples=examples)

    def policy(self):
        from mana_agent.multi_agent.tools.operation_policy import OperationPolicy

        if not self.capability or self.effect not in {"read_only", "mutation", "command", "external"}:
            return None
        return OperationPolicy(self.capability, self.effect, self.repository)

    def describe(self) -> dict[str, Any]:
        return {
            "id": self.identity, "name": self.name, "description": self.description,
            "category": self.category, "provider": self.provider, "required_capabilities": [self.capability],
            "effect": self.effect, "modes": sorted(self.modes), "revision": self.revision, "trust": self.trust,
            "cost_class": self.cost_class, "output_kind": self.output_kind, "cancellation": self.cancellation,
            "approval": self.approval, "repository": self.repository,
            "broadcast_fields": list(self.broadcast_fields),
            "observation_policy": self.observation_policy,
            "observation_input_fields": list(self.observation_input_fields),
        }


def benchmark_tool_available(item: ToolRegistration) -> bool:
    """Narrow the existing registry only inside the offline benchmark guest."""
    if os.environ.get("MANA_BENCH_RESTRICT_TOOLS") != "1":
        return True
    if item.trust != "first_party" or item.effect == "external":
        return False
    if item.provider == "search":
        return item.repository and item.name not in {"github_search", "web_search"}
    if item.provider == "git":
        return item.effect == "read_only" and item.name != "git.remote"
    return item.provider in {"repository", "edit", "verify", "context", "coding", "taskboard", "routing", "inbox"}


@dataclass(frozen=True)
class ToolSnapshot:
    generation: int
    _names: Mapping[str, ToolRegistration] = field(repr=False)
    _definitions: Mapping[str, ToolRegistration] = field(repr=False)

    @classmethod
    def build(cls, generation: int, definitions: Iterable[ToolRegistration]) -> ToolSnapshot:
        names: dict[str, ToolRegistration] = {}
        identities: dict[str, ToolRegistration] = {}
        for definition in definitions:
            if not definition.name or not definition.provider or not definition.revision:
                raise ValueError("Tool registration requires a name, provider, and revision")
            if definition.identity in identities:
                raise ValueError(f"Duplicate tool identity {definition.identity!r}")
            identities[definition.identity] = definition
            for name in {tool_key(item) for item in (definition.name, *definition.aliases)}:
                if not name or name in names:
                    raise ValueError(f"Conflicting tool registration for {name!r}")
                names[name] = definition
        return cls(generation, MappingProxyType(names), MappingProxyType(identities))

    def resolve(self, name: str) -> ToolRegistration | None:
        item = self._names.get(tool_key(name))
        return item if item is not None and benchmark_tool_available(item) else None

    def describe(self, name: str) -> dict[str, Any] | None:
        definition = self.resolve(name)
        return definition.describe() if definition else None

    def list(self, *, surface: str = "", provider: str = "") -> tuple[ToolRegistration, ...]:
        return tuple(item for item in self._definitions.values()
                     if (not surface or surface in item.surfaces) and (not provider or provider == item.provider)
                     and benchmark_tool_available(item))

    def search(self, query: str) -> tuple[ToolRegistration, ...]:
        terms = query.casefold().split()
        return tuple(item for item in self.list() if all(
            term in " ".join((item.name, item.description, item.category, *item.aliases)).casefold()
            for term in terms))

    def scope(self, *, names: Iterable[str] | None = None, surface: str = "") -> ToolSnapshot:
        selected = None if names is None else {self.resolve(name).identity for name in names if self.resolve(name)}
        return ToolSnapshot.build(self.generation, (item for item in self.list(surface=surface)
                                  if selected is None or item.identity in selected))

    def validate(self, name: str, arguments: dict[str, Any]) -> None:
        from mana_agent.multi_agent.tools.operation_policy import validate_arguments

        item = self.resolve(name)
        if item is None:
            raise KeyError(name)
        validate_arguments(arguments, item.input_schema(), redact_keys=True)


class ToolRegistry:
    """Atomically publish complete, conflict-checked definition snapshots."""

    def __init__(self, definitions: Iterable[ToolRegistration] = ()) -> None:
        self._lock = RLock()
        self._snapshot = ToolSnapshot.build(0, definitions)

    def snapshot(self) -> ToolSnapshot:
        with self._lock:
            return self._snapshot

    def register(self, *definitions: ToolRegistration) -> ToolSnapshot:
        with self._lock:
            return self._publish((*self._snapshot.list(), *definitions))

    def unregister(self, identity: str) -> ToolSnapshot:
        with self._lock:
            return self._publish(item for item in self._snapshot.list() if item.identity != identity)

    def refresh(self, provider: str, definitions: Iterable[ToolRegistration], *, expected_generation: int) -> ToolSnapshot:
        with self._lock:
            if expected_generation != self._snapshot.generation:
                raise ValueError("Tool registry changed before provider refresh")
            supplied = tuple(definitions)
            if any(item.provider != provider for item in supplied):
                raise ValueError("Provider refresh contains a different provider identity")
            old = {item.identity: item for item in self._snapshot.list(provider=provider)}
            if any(item.identity in old and item is not old[item.identity] and
                   item.revision == old[item.identity].revision for item in supplied):
                raise ValueError("Replacing a tool requires a new registration revision")
            return self._publish((*[item for item in self._snapshot.list() if item.provider != provider], *supplied))

    def invalidate(self, provider: str, *, expected_generation: int) -> ToolSnapshot:
        return self.refresh(provider, (), expected_generation=expected_generation)

    def _publish(self, definitions: Iterable[ToolRegistration]) -> ToolSnapshot:
        self._snapshot = ToolSnapshot.build(self._snapshot.generation + 1, definitions)
        return self._snapshot
