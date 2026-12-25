"""Catalog of auto-chat tools for CLI/TUI visibility.

This module discovers tool *metadata* (name + short description + category)
for display in the chat CLI TUI. It does not execute tools and does not start
MCP servers unless ``include_mcp_discovery`` is explicitly requested.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass
from typing import Iterable


@dataclass(frozen=True, slots=True)
class ToolCatalogEntry:
    """One tool visible to the chat interface."""

    name: str
    description: str
    category: str

    def to_dict(self) -> dict[str, str]:
        return asdict(self)


CATEGORY_ORDER: tuple[str, ...] = (
    "canvas",
    "server",
    "api",
    "search",
    "email",
    "computer",
    "teach",
    "mcp",
    "browser",
    "repository",
    "document",
    "git",
    "verify",
    "edit",
    "inbox",
    "other",
)

CATEGORY_LABELS: dict[str, str] = {
    "canvas": "Live Canvas",
    "api": "External APIs",
    "search": "Search & research",
    "email": "Email",
    "computer": "Computer control",
    "teach": "Teach Mode",
    "mcp": "MCP connectors",
    "browser": "Browser",
    "repository": "Repository",
    "document": "Documents",
    "git": "Git",
    "verify": "Verify & shell",
    "edit": "Edit",
    "inbox": "Human Inbox & Approvals",
    "other": "Other",
}


def _one_line(text: str, *, limit: int = 100) -> str:
    cleaned = " ".join(str(text or "").strip().split())
    if len(cleaned) <= limit:
        return cleaned
    return cleaned[: max(0, limit - 1)].rstrip() + "…"


def _merge_entry(
    by_name: dict[str, ToolCatalogEntry],
    name: str,
    description: str,
    category: str | None = None,
) -> None:
    cleaned_name = str(name or "").strip()
    if not cleaned_name:
        return
    cat = category or "other"
    desc = _one_line(description) or f"{cleaned_name} tool"
    existing = by_name.get(cleaned_name)
    # Prefer a more specific description over a generic placeholder.
    if existing is not None and len(existing.description) >= len(desc):
        return
    by_name[cleaned_name] = ToolCatalogEntry(
        name=cleaned_name,
        description=desc,
        category=cat,
    )


def _resolve_mcp_overrides(mcp_overrides: list[str] | None) -> list[str]:
    """Merge explicit overrides with MANA_MCP_SERVER_OVERRIDES session env."""
    selected = list(mcp_overrides or [])
    if selected:
        return selected
    import json
    import os

    raw_env = str(os.getenv("MANA_MCP_SERVER_OVERRIDES") or "").strip()
    if not raw_env:
        return []
    try:
        raw = json.loads(raw_env)
    except json.JSONDecodeError:
        return []
    if not isinstance(raw, list) or not all(isinstance(item, str) for item in raw):
        return []
    return list(raw)


def _add_mcp_entries(
    by_name: dict[str, ToolCatalogEntry],
    *,
    include_mcp_discovery: bool,
    mcp_overrides: list[str] | None,
) -> list[str]:
    """Add MCP connector/tool entries. Returns non-fatal warning strings."""
    warnings: list[str] = []
    try:
        from mana_agent.mcp.config import McpConfigError, load_mcp_servers
    except ImportError:
        return warnings

    selected_overrides = _resolve_mcp_overrides(mcp_overrides)
    try:
        servers = load_mcp_servers(overrides=selected_overrides, enabled_only=True)
    except (McpConfigError, ValueError, OSError) as exc:
        warnings.append(f"MCP config not loaded: {exc}")
        return warnings

    if not servers:
        # Still surface the MCP capability so users know connectors exist.
        _merge_entry(
            by_name,
            "mcp",
            "Mana MCP protocol connectors (configure providers with mana-agent mcp).",
            "mcp",
        )
        return warnings

    for server in servers:
        _merge_entry(
            by_name,
            f"mcp:{server.id}",
            (
                f"MCP connector '{server.id}' ({server.transport}); "
                "tools are discovered when the model selects this provider."
            ),
            "mcp",
        )

    if not include_mcp_discovery:
        return warnings

    try:
        from mana_agent.mcp.tools import discovered_mcp_tools
    except ImportError:
        return warnings

    tools, mcp_warnings = discovered_mcp_tools(overrides=selected_overrides)
    warnings.extend(str(item) for item in mcp_warnings if str(item).strip())
    for tool in tools:
        name = str(getattr(tool, "name", "") or "").strip()
        desc = str(getattr(tool, "description", "") or "").strip()
        _merge_entry(by_name, name, desc or f"MCP tool {name}", "mcp")
    return warnings


# Categories kept when MANA_AUTO_CHAT_TOOL_SURFACE=coding (SWE-bench / isolated
# coding runs). Everything else (canvas, server, email, api, media, browser, …)
# is omitted from the auto-chat catalog so the agent surface stays coding-only.
_CODING_SURFACE_CATEGORIES: frozenset[str] = frozenset(
    {
        "repository",
        "document",
        "git",
        "verify",
        "edit",
        "search",
    }
)
_CODING_SURFACE_SEARCH_ALLOWLIST: frozenset[str] = frozenset(
    {
                "repo_search",
        "repo_batch_search",
    }
)


def _auto_chat_tool_surface() -> str:
    from mana_agent.config.user_config import get_setting

    raw = str(get_setting("MANA_AUTO_CHAT_TOOL_SURFACE", "full") or "full").strip().lower()
    return "coding" if raw in {"coding", "code", "repo", "repository"} else "full"


def list_auto_chat_tools(
    *,
    include_mcp_discovery: bool = False,
    mcp_overrides: list[str] | None = None,
) -> list[ToolCatalogEntry]:
    """Return auto-chat tool metadata for CLI/TUI display.

    Always includes first-party tools (email, web_search, repo, browser when
    enabled). MCP providers are listed from config without starting servers
    unless ``include_mcp_discovery`` is True.

    When ``MANA_AUTO_CHAT_TOOL_SURFACE=coding``, only repository / document /
    git / verify / edit / local-search tools are listed (SWE-bench isolation).
    """
    by_name: dict[str, ToolCatalogEntry] = {}
    surface = _auto_chat_tool_surface()
    coding_surface = surface == "coding"

    from mana_agent.tool_runtime.providers import described_tools
    from mana_agent.tool_runtime.registry import tool_key

    for item, available, _reason in described_tools(surface="chat_catalog"):
        name = tool_key(item.name)
        if coding_surface and item.category not in _CODING_SURFACE_CATEGORIES:
            continue
        if coding_surface and item.category == "search" and name not in _CODING_SURFACE_SEARCH_ALLOWLIST:
            continue
        if available:
            _merge_entry(by_name, name, item.description, item.category)

    if not coding_surface:
        _add_mcp_entries(by_name, include_mcp_discovery=include_mcp_discovery, mcp_overrides=mcp_overrides)

    return sort_tool_catalog(by_name.values())


def sort_tool_catalog(entries: Iterable[ToolCatalogEntry]) -> list[ToolCatalogEntry]:
    order = {name: index for index, name in enumerate(CATEGORY_ORDER)}

    def _key(entry: ToolCatalogEntry) -> tuple[int, str]:
        return (order.get(entry.category, len(CATEGORY_ORDER)), entry.name.lower())

    # Deduplicate by name while preserving best description already chosen.
    by_name: dict[str, ToolCatalogEntry] = {}
    for entry in entries:
        if entry.name not in by_name:
            by_name[entry.name] = entry
    return sorted(by_name.values(), key=_key)


def group_tool_catalog(
    entries: Iterable[ToolCatalogEntry],
) -> list[tuple[str, list[ToolCatalogEntry]]]:
    """Group catalog entries by category in display order."""
    buckets: dict[str, list[ToolCatalogEntry]] = {}
    for entry in sort_tool_catalog(entries):
        buckets.setdefault(entry.category, []).append(entry)

    grouped: list[tuple[str, list[ToolCatalogEntry]]] = []
    for category in CATEGORY_ORDER:
        items = buckets.pop(category, None)
        if items:
            grouped.append((category, items))
    for category in sorted(buckets):
        grouped.append((category, buckets[category]))
    return grouped


def format_tool_catalog_plain(
    entries: Iterable[ToolCatalogEntry],
    *,
    max_per_category: int | None = None,
) -> str:
    """Plain-text grouped catalog suitable for console or TUI welcome text."""
    items = sort_tool_catalog(entries)
    if not items:
        return "No auto-chat tools are registered."
    lines: list[str] = [f"Auto-chat tools ({len(items)} available)"]
    for category, group in group_tool_catalog(items):
        label = CATEGORY_LABELS.get(category, category.title())
        lines.append(f"{label} ({len(group)})")
        shown = group if max_per_category is None else group[: max(0, int(max_per_category))]
        for entry in shown:
            lines.append(f"  {entry.name} — {entry.description}")
        if max_per_category is not None and len(group) > int(max_per_category):
            lines.append(f"  … +{len(group) - int(max_per_category)} more")
    return "\n".join(lines)


def format_tool_catalog_summary(entries: Iterable[ToolCatalogEntry]) -> str:
    """One-line summary for startup chrome (counts + key categories)."""
    items = sort_tool_catalog(entries)
    if not items:
        return "none"
    counts: dict[str, int] = {}
    for entry in items:
        counts[entry.category] = counts.get(entry.category, 0) + 1
    parts: list[str] = [f"{len(items)} available"]
    for category in ("email", "mcp", "search", "browser"):
        if counts.get(category):
            parts.append(f"{category}×{counts[category]}")
    return " · ".join(parts)


def catalog_as_dicts(entries: Iterable[ToolCatalogEntry]) -> list[dict[str, str]]:
    return [entry.to_dict() for entry in sort_tool_catalog(entries)]


def catalog_names(entries: Iterable[ToolCatalogEntry]) -> list[str]:
    return [entry.name for entry in sort_tool_catalog(entries)]
