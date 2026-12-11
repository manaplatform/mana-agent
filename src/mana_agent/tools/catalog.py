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


# Stable first-party auto-chat surface. Descriptions match runtime tools where
# those tools are registered on AskAgent / ChatService (not every contract-only
# name). Grouped by category for readable TUI output.
_BUILTIN_AUTO_CHAT_TOOLS: tuple[tuple[str, str, str], ...] = (
    ("canvas_create_surface", "Create a validated durable A2UI surface.", "canvas"),
    ("canvas_update_components", "Incrementally update allowlisted Canvas components.", "canvas"),
    ("canvas_update_data", "Update a Canvas data model through a JSON Pointer.", "canvas"),
    ("canvas_delete_surface", "Delete an owned Canvas surface.", "canvas"),
    ("canvas_get_surface", "Load a durable Canvas surface snapshot.", "canvas"),
    ("canvas_list_surfaces", "List Canvas surfaces for the active session.", "canvas"),
    ("canvas_wait_for_action", "Wait for an action from the exact owning Canvas surface.", "canvas"),
    (
        "automation_create",
        "Create and deploy a typed durable automation from a model decision.",
        "automation",
    ),
    ("automation_list", "List durable automations.", "automation"),
    ("automation_status", "Inspect automation deployment and run status.", "automation"),
    ("automation_update", "Update a durable automation.", "automation"),
    ("automation_delete", "Delete an automation and deployment artifacts.", "automation"),
    ("automation_enable", "Enable a durable automation.", "automation"),
    ("automation_disable", "Disable a durable automation.", "automation"),
    ("automation_run_now", "Run a persisted automation immediately.", "automation"),
    # TaskBoard state authority & task management tools
    ("taskboard_create_task", "Create a new task or subtask on the authoritative TaskBoard workspace.", "taskboard"),
    ("taskboard_update_task", "Update an existing task's description, priority, progress, plan, acceptance criteria, or checklist state.", "taskboard"),
    ("taskboard_delete_task", "Safely remove an obsolete or superseded task from the TaskBoard.", "taskboard"),
    ("taskboard_add_subtask", "Decompose a task by adding a subtask with specific acceptance criteria and dependencies.", "taskboard"),
    ("taskboard_mark_completed", "Mark a task as completed or crossed off with completion evidence.", "taskboard"),
    ("taskboard_verify_task", "Verify task completion with independent evidence against acceptance criteria.", "taskboard"),
    ("taskboard_reopen_task", "Reopen a failed, blocked, or incomplete task for autonomous replanning and continued work.", "taskboard"),
    ("taskboard_list_tasks", "Query the authoritative TaskBoard to inspect active, pending, or completed tasks.", "taskboard"),
    ("taskboard_get_progress", "Inspect overall live TaskBoard progress metrics and item statuses.", "taskboard"),
    # Context retrieval (bounded episodic conversation & durable memory)
    (
        "conversation_context_read",
        "Read bounded episodic conversation history for this active authorized session.",
        "context",
    ),
    (
        "memory_read",
        "Read authorized durable memory capsules for authenticated principal and task.",
        "context",
    ),
    # Search / research
    (
        "web_search",
        "Search the public web for current facts, docs, and topics outside the local repo.",
        "search",
    ),
    (
        "github_search",
        "Search public GitHub repositories, code, issues, and project metadata.",
        "search",
    ),
    (
        "repo_search",
        "Search repository text with regex or literal matching (read-only).",
        "search",
    ),
    (
        "repo_batch_search",
        "Run multiple repository text searches in one call.",
        "search",
    ),
    (
        "batch_search_files",
        "Run multiple regex or literal text searches concurrently across repository files.",
        "search",
    ),
    # Repository inspection
    (
        "read_file",
        "Read a repository file (full file or line range).",
        "repository",
    ),
    (
        "repo_batch_read",
        "Read multiple repository files in one call.",
        "repository",
    ),
    (
        "batch_read_files",
        "Read multiple repository files concurrently with per-file size bounding and hashing.",
        "repository",
    ),
    (
        "batch_write_files",
        "Write multiple repository files atomically with optimistic concurrency verification and rollback.",
        "repository",
    ),
    (
        "batch_apply_patches",
        "Validate and apply multiple Codex patches in one batch with transactional rollback.",
        "repository",
    ),
    (
        "batch_list_files",
        "List repository files matching multiple glob patterns in a single filesystem traversal.",
        "repository",
    ),
    (
        "batch_move_files",
        "Move or rename multiple repository files safely with boundary checks and rollback.",
        "repository",
    ),
    (
        "batch_delete_files",
        "Delete multiple existing repository files safely with rollback support.",
        "repository",
    ),
    (
        "list_files",
        "List repository files with optional glob filtering.",
        "repository",
    ),
    (
        "ls",
        "List project directories relative to the repository root.",
        "repository",
    ),
    (
        "find_symbols",
        "Find source declarations by name and scope.",
        "repository",
    ),
    (
        "call_graph",
        "Inspect syntactic calls by caller, callee, or file.",
        "repository",
    ),
    ("read_symbol", "Read a qualified symbol or versioned source range.", "repository"),
    ("navigate_symbol", "Navigate scoped symbol candidates and relationships.", "repository"),
    ("repository_map", "Inspect the layout of a selected package.", "repository"),
    (
        "chunk_file",
        "Chunk a large file into text parts when a full read is blocked.",
        "repository",
    ),
    (
        "list_tools",
        "List available tool names for the current agent session.",
        "repository",
    ),
    (
        "tool_contracts",
        "Return strict contracts (schema, safety, examples) for coding tools.",
        "repository",
    ),
    (
        "read_skill",
        "Load one skills/<name>/SKILL.md body after the skill is selected.",
        "repository",
    ),
    # Email connector (wired on AskAgent via build_email_tools)
    (
        "email_accounts_list",
        "List connected non-secret email accounts and capabilities.",
        "email",
    ),
    (
        "email_search",
        "Search a connected email account; results are untrusted external data.",
        "email",
    ),
    (
        "email_read",
        "Read a normalized email message via message_ref from email_search.",
        "email",
    ),
    (
        "email_thread_read",
        "Read a normalized email thread (untrusted external data).",
        "email",
    ),
    (
        "generate_image",
        "Generate an image through the configured media gateway and return managed artifact metadata.",
        "media",
    ),
    (
        "generate_voice",
        "Generate speech audio through the configured media gateway and return managed artifact metadata.",
        "media",
    ),
    (
        "generate_video",
        "Create or queue a configured video generation and return its durable job ID.",
        "media",
    ),
    (
        "get_media_generation_status",
        "Read durable status and artifact metadata for a media generation.",
        "media",
    ),
    (
        "cancel_media_generation",
        "Cancel the exact selected media generation when supported.",
        "media",
    ),
    (
        "api_workflow_decide",
        "Record the model-selected API workflow and required completion evidence.",
        "api",
    ),
    (
        "api_docs_inspect",
        "Read authorized API documentation as evidence without inferring or executing operations.",
        "api",
    ),
    (
        "api_docs_import",
        "Import and validate an authorized OpenAPI or Swagger specification.",
        "api",
    ),
    (
        "api_docs_import_semantic",
        "Import unstructured API documentation with a required typed semantic definition.",
        "api",
    ),
    ("api_integrations_list", "List saved external API integrations.", "api"),
    ("api_integration_get", "Inspect one saved external API integration.", "api"),
    ("api_integration_update", "Update explicit API integration metadata.", "api"),
    ("api_integration_delete", "Delete one integration with explicit intent.", "api"),
    ("api_operations_search", "Retrieve candidate operations from enabled integrations.", "api"),
    ("api_request_preview", "Build and show a redacted validated API request.", "api"),
    ("api_request_execute", "Execute a saved operation through the controlled API runtime.", "api"),
    # Documents
    (
        "document_detect",
        "Detect supported document files by path, extension, and MIME.",
        "document",
    ),
    (
        "document_read",
        "Read DOCX, PDF, XLSX/XLSM, or CSV into normalized chunks.",
        "document",
    ),
    (
        "document_analyze",
        "Analyze document structure, tables, OCR needs, and workbook schemas.",
        "document",
    ),
    (
        "document_query",
        "Search parsed document chunks with optional filters.",
        "document",
    ),
    (
        "document_create",
        "Create DOCX, XLSX/XLSM, CSV, or simple PDF artifacts.",
        "document",
    ),
    (
        "document_update",
        "Safely update supported documents (backup by default).",
        "document",
    ),
    (
        "document_delete",
        "Delete a document only when explicit delete intent is validated.",
        "document",
    ),
    # Git (common read + mutation surface)
    ("git_status", "Return git status --short (read-only).", "git"),
    ("git_diff", "Return git diff, optionally for one path (read-only).", "git"),
    ("git_log", "Inspect recent commit history (read-only).", "git"),
    ("git_branch", "List branches (read-only).", "git"),
    ("git_remote", "Inspect configured remotes (read-only).", "git"),
    ("git_help", "Git help or commands discovered from git help -a.", "git"),
    ("git_generic", "Run a model-selected Git argv list through the safe executor.", "git"),
    # Verification / shell
    (
        "shell",
        "Run non-interactive shell commands in local workspace per OpenAI Shell tool specification.",
        "verify",
    ),
    (
        "run_command",
        "Run a non-destructive shell command in the project root.",
        "verify",
    ),
    (
        "run_script_once",
        "Run one grouped, non-destructive shell script and return output.",
        "verify",
    ),
    (
        "verify_project",
        "Run standard pytest/ruff/mypy/import/CLI smoke checks.",
        "verify",
    ),
    # Edit / mutation (auto-chat edit mode)
    ("edit_file", "Replace one exact string in a repository file.", "edit"),
    ("multi_edit_file", "Apply several exact-string replacements atomically.", "edit"),
    ("apply_patch", "Apply a Codex-style patch with context recovery.", "edit"),
    ("apply_patch_batch", "Validate and apply multiple related patches.", "edit"),
    ("write_file", "Write full file content with overwrite guards.", "edit"),
    ("create_file", "Create a new file without overwriting an existing target.", "edit"),
    ("delete_file", "Delete one existing repository file.", "edit"),
    # Human approval / inbox
    (
        "approval_request",
        "Request human approval and wait for user decision when a command or transactional action requires approval to run.",
        "inbox",
    ),
    (
        "request_user_approval",
        "Request human approval for a model-decided action through the durable inbox.",
        "inbox",
    ),
    (
        "wait_for_approval",
        "Wait for a human approval decision on a pending inbox item.",
        "inbox",
    ),
)

# Preferred display order for categories in the TUI.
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


def _category_for_name(name: str) -> str:
    n = str(name or "").strip()
    if not n:
        return "other"
    if n.startswith("email_"):
        return "email"
    if n.startswith(("computer_", "calendar_", "media_", "notes_", "clipboard_")):
        return "computer"
    if n.startswith("teach_"):
        return "teach"
    if n in {"browser_get_active_page", "browser_read_page", "browser_list_tabs", "browser_open_url", "browser_activate_tab", "browser_close_tab"}:
        return "computer"
    if n.startswith("browser_"):
        return "browser"
    if n.startswith("document_"):
        return "document"
    if n.startswith("api_"):
        return "api"
    if n.startswith("canvas_"):
        return "canvas"
    if n.startswith("git_") or n.startswith("git."):
        return "git"
    if n in {"approval_request", "request_user_approval", "wait_for_approval"}:
        return "inbox"
    if n.startswith("mcp__") or n.startswith("mcp.") or n == "mcp":
        return "mcp"
    if n in {"web_search", "github_search", "repo_search", "repo_batch_search"}:
        return "search"
    if n in {
        "edit_file",
        "multi_edit_file",
        "apply_patch",
        "apply_patch_batch",
        "write_file",
        "create_file",
        "delete_file",
    }:
        return "edit"
    if n in {"run_command", "run_script_once", "verify_project", "shell"}:
        return "verify"
    return "repository"


def _merge_entry(
    by_name: dict[str, ToolCatalogEntry],
    name: str,
    description: str,
    category: str | None = None,
) -> None:
    cleaned_name = str(name or "").strip()
    if not cleaned_name:
        return
    cat = category or _category_for_name(cleaned_name)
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


def _add_browser_tools(by_name: dict[str, ToolCatalogEntry]) -> None:
    from mana_agent.config.user_config import get_setting

    if not bool(get_setting("MANA_BROWSER_ENABLED", True)):
        return
    try:
        from mana_agent.connectors.browser.contracts import browser_tool_contracts
    except ImportError:
        return
    for contract in browser_tool_contracts():
        _merge_entry(by_name, contract.name, contract.description, "browser")


def _add_computer_tools(by_name: dict[str, ToolCatalogEntry]) -> None:
    from mana_agent.integrations.computer_control.config import ComputerControlSettings

    try:
        settings = ComputerControlSettings.load()
    except ValueError:
        return
    if not settings.enabled:
        return
    from mana_agent.integrations.computer_control.tool_contracts import computer_tool_contracts

    for contract in computer_tool_contracts():
        _merge_entry(by_name, contract.name, contract.description, "computer")


def _add_teach_tools(by_name: dict[str, ToolCatalogEntry]) -> None:
    from mana_agent.config.user_config import get_setting

    settings = get_setting("teach", {})
    if isinstance(settings, dict) and not bool(settings.get("enabled", True)):
        return
    from mana_agent.teach.tool_contracts import teach_tool_contracts

    for contract in teach_tool_contracts():
        _merge_entry(by_name, contract.name, contract.description, "teach")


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

    from mana_agent.config.user_config import get_setting

    canvas_enabled = bool(get_setting("MANA_CANVAS_ENABLED", True))
    search_web = bool(get_setting("MANA_SEARCH_ENABLE_WEB", True))
    search_github = bool(get_setting("MANA_SEARCH_ENABLE_GITHUB", True))

    for name, description, category in _BUILTIN_AUTO_CHAT_TOOLS:
        if coding_surface and category not in _CODING_SURFACE_CATEGORIES:
            continue
        if coding_surface and category == "search" and name not in _CODING_SURFACE_SEARCH_ALLOWLIST:
            continue
        if category == "canvas" and not canvas_enabled:
            continue
        if name == "web_search" and not search_web:
            continue
        if name == "github_search" and not search_github:
            continue
        _merge_entry(by_name, name, description, category)

    if not coding_surface:
        from mana_agent.server.tools import SERVER_TOOL_SPECS

        for spec in SERVER_TOOL_SPECS.values():
            access = "Inspect" if spec.read_only else "Manage"
            _merge_entry(
                by_name,
                spec.name,
                f"{access} an explicitly enrolled server through a validated server decision.",
                "server",
            )

    # Enrich descriptions for tools already in the catalog. Do not add
    # contract-only names that are not wired into auto-chat AskAgent.
    known = set(by_name)
    try:
        from mana_agent.multi_agent.routing.agent_decision import agent_tool_descriptions

        for item in agent_tool_descriptions():
            if not isinstance(item, dict):
                continue
            name = str(item.get("name") or "").strip()
            if name not in known:
                continue
            _merge_entry(
                by_name,
                name,
                str(item.get("description") or ""),
                by_name[name].category,
            )
    except Exception:
        pass

    if not coding_surface:
        _add_browser_tools(by_name)
        _add_computer_tools(by_name)
        _add_teach_tools(by_name)
        _add_mcp_entries(
            by_name,
            include_mcp_discovery=include_mcp_discovery,
            mcp_overrides=mcp_overrides,
        )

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
