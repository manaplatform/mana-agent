"""
mana_agent.utils.tool_policy

Helpers for resolving high-level tool-policy aliases (e.g. ``file_system``)
into the concrete tool names the worker actually registers.

Upstream callers (and LLM-produced policies) sometimes emit grouped aliases
such as ``allowed_tools=["file_system"]``. The worker only understands real
tool names like ``ls`` / ``read_file`` / ``repo_search``, so an unexpanded
alias silently blocks every real tool. This module expands aliases up front
and reports any names that are still unknown after expansion.
"""

from __future__ import annotations

from typing import Iterable

from mana_agent.tool_runtime.providers import builtin_tools
from mana_agent.tool_runtime.registry import tool_key


def _policy_groups() -> dict[str, set[str]]:
    groups: dict[str, set[str]] = {}
    for item in builtin_tools().list():
        for group in item.groups:
            groups.setdefault(group, set()).add(tool_key(item.name))
    return groups


class InvalidToolPolicyError(ValueError):
    """Raised when a tool policy references names that cannot be resolved."""

    def __init__(self, unknown: Iterable[str]) -> None:
        self.unknown = sorted({str(item) for item in unknown})
        super().__init__(
            "invalid tool policy: unknown tool(s) "
            + ", ".join(self.unknown)
            + ". Use real tool names or known aliases: "
            + ", ".join(sorted(_policy_groups()))
        )

    def to_error_payload(self) -> dict[str, object]:
        return {
            "ok": False,
            "error_code": "invalid_tool_policy",
            "error": str(self),
            "unknown_tools": list(self.unknown),
        }


def expand_tool_aliases(
    names: Iterable[str],
    *,
    registered: Iterable[str] | None = None,
) -> tuple[list[str], list[str]]:
    """Expand alias groups into concrete tool names.

    Returns ``(expanded, unknown)`` where ``expanded`` is the sorted, de-duped
    list of concrete tool names and ``unknown`` is any name that is neither a
    known alias nor a registered tool. Names already valid pass through
    unchanged, so this is safe to call on policies that never used aliases.
    """
    snapshot = builtin_tools()
    groups = _policy_groups()
    registered_set = frozenset(registered) if registered is not None else None
    expanded: set[str] = set()
    unknown: list[str] = []
    for raw in names:
        name = str(raw or "").strip()
        if not name:
            continue
        if name in groups:
            expanded.update(groups[name] if registered_set is None else groups[name] & registered_set)
            continue
        if registered_set is not None and name in registered_set:
            expanded.add(name)
            continue
        item = snapshot.resolve(name)
        if item is not None:
            normalized = tool_key(item.name)
            if registered_set is None or normalized in registered_set:
                expanded.add(normalized)
                continue
        unknown.append(name)
    return sorted(expanded), unknown


def resolve_allowed_tools(
    names: Iterable[str],
    *,
    registered: Iterable[str] | None = None,
    strict: bool = False,
) -> list[str]:
    """Resolve ``allowed_tools`` aliases to concrete names.

    With ``strict=True`` an unknown tool raises :class:`InvalidToolPolicyError`
    so callers can surface a structured policy error before a worker run
    begins. With ``strict=False`` unknown names are dropped (the legacy,
    permissive behavior) but aliases are still expanded.
    """
    expanded, unknown = expand_tool_aliases(names, registered=registered)
    if unknown and strict:
        raise InvalidToolPolicyError(unknown)
    return expanded
