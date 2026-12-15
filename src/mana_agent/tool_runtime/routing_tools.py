"""Routing, legacy command inventory, and protocol-specific tool definitions."""

from .registry import ToolRegistration


def _research_search_schema() -> dict:
    from mana_agent.coding_research_contracts import CodingResearchQuery

    schema = CodingResearchQuery.model_json_schema()
    for field in ("purpose", "expected_value"):
        schema["required"].remove(field)
        del schema["properties"][field]
    return schema


def routing_tool_registrations() -> tuple[ToolRegistration, ...]:
    return (
        ToolRegistration('web_search', 'Search the public web for current facts, official docs, unknown terms, recent information, and topics not answerable from the local repository.',
                         "search", "search", "search", "read_only", {'type': 'object', 'properties': {'query': {'type': 'string'}}, 'required': ['query']},
                         surfaces=frozenset({"chat_catalog", "route", "routing_model"}), lane_capabilities=("web_search",),
                         projections=(("research", _research_search_schema),)),
        ToolRegistration('github_search', 'Search public GitHub repositories, code, issues, and project metadata for external open-source projects or examples. Use with web_search when the user asks for internet and GitHub research.',
                         "search", "search", "search", "read_only", {'type': 'object', 'properties': {'query': {'type': 'string'}, 'github_kind': {'enum': ['repositories', 'code', 'issues']}, 'repo': {'type': 'string'}}, 'required': ['query']},
                         surfaces=frozenset({"chat_catalog", "route", "routing_model"}), lane_capabilities=("web_search",),
                         projections=(("research", _research_search_schema),)),
        ToolRegistration('command_inventory', 'List commands declared in the project.',
                         "routing", "repository", "repository_execution", 'read_only', {"type": "object"},
                         repository=True, surfaces=frozenset({"route"})),
        ToolRegistration('structure_analysis', 'Inspect the repository structure.',
                         "routing", "repository", "repository_execution", 'read_only', {"type": "object"},
                         repository=True, surfaces=frozenset({"route"})),
        ToolRegistration('code_edit', 'Apply a validated repository edit.',
                         "routing", "repository", "repository_execution", 'mutation', {"type": "object"},
                         repository=True, surfaces=frozenset({"route"})),
        ToolRegistration('test_verification', 'Run a selected verification check.',
                         "routing", "repository", "repository_execution", 'command', {"type": "object"},
                         repository=True, surfaces=frozenset({"route"})),
    )


def protocol_tool_registrations() -> tuple[ToolRegistration, ...]:
    object_schema = {"type": "object"}
    command = {"type": "object", "properties": {"command": {"type": "string"}}, "required": ["command"]}
    delegated = {"type": "object", "properties": {"tool_name": {"type": "string"}, "args": object_schema},
                 "required": ["tool_name", "args"]}
    return (
        ToolRegistration("repo_read", "Read a repository-relative UTF-8 file.", "repository", "repository",
                         "repository_read", "read_only",
                         {"type": "object", "properties": {"path": {"type": "string"}}, "required": ["path"]},
                         repository=True, surfaces=frozenset({"route", "queue"})),
        ToolRegistration("git", "Run a registered repository Git operation.", "git", "git",
                         "git_execution", "command", delegated, repository=True, surfaces=frozenset({"queue"})),
        ToolRegistration("document", "Run a registered document operation.", "document", "document",
                         "document", "external", delegated, surfaces=frozenset({"queue"})),
        ToolRegistration("verify_selected_commands", "Run an approved verification command from the work queue.",
                         "verify", "verify", "test_execution", "command",
                         {"type": "object", "properties": {
                             "argv": {"type": "array", "items": {"type": "string"}, "minItems": 1},
                             "args": {"type": "array", "items": {"type": "string"}}, "cwd": {"type": "string"},
                         }, "required": ["argv"], "additionalProperties": False},
                         repository=True, lane_capabilities=("test_execution",)),
        ToolRegistration("run_tests", "Run the selected test command.", "verify", "verify",
                         "test_execution", "command", command, repository=True, lane_capabilities=("test_execution",), surfaces=frozenset({"queue"})),
        ToolRegistration("run_lint", "Run the selected lint command.", "verify", "verify",
                         "test_execution", "command", command, repository=True, lane_capabilities=("test_execution",), surfaces=frozenset({"queue"})),
        ToolRegistration("browser", "Run a validated browser action.", "browser", "browser",
                         "browser", "external", object_schema, surfaces=frozenset({"queue"})),
        ToolRegistration("mcp_tool", "Invoke a registered MCP tool through transactional admission.", "mcp", "mcp",
                         "mcp", "external", object_schema, approval="transactional", lane_capabilities=("mcp",), surfaces=frozenset({"queue"})),
        ToolRegistration("mcp_resource_read", "Read a resource from an enrolled MCP provider.", "mcp", "mcp",
                         "mcp", "read_only", object_schema, surfaces=frozenset({"queue"})),
        ToolRegistration("remote_ssh_execute", "Execute an authorized job on its enrolled remote server.", "remote", "server",
                         "remote_ssh_execute", "external", object_schema, approval="transactional", lane_capabilities=("remote_ssh_execute",)),
    )
