from __future__ import annotations

import json
import os
from typing import Any

from mana_agent.llm.tools import ToolBinding

from .client import McpClient
from .config import McpConfigError, load_mcp_servers


def mcp_model_tool_name(server_id: str, tool_name: str) -> str:
    """Encode an MCP tool as an OpenAI-compatible function name."""
    return f"mcp__{server_id}__{tool_name}".replace(".", "_")


def discovered_mcp_tools(
    *,
    overrides: list[str] | None = None,
    server_ids: list[str] | None = None,
) -> tuple[list[Any], list[str]]:
    """Build model-visible MCP tools from configured providers."""
    try:
        selected_overrides = list(overrides or [])
        if not selected_overrides and os.getenv("MANA_MCP_SERVER_OVERRIDES"):
            raw = json.loads(str(os.environ["MANA_MCP_SERVER_OVERRIDES"]))
            if not isinstance(raw, list) or not all(isinstance(item, str) for item in raw):
                raise McpConfigError("MANA_MCP_SERVER_OVERRIDES must be a JSON list of server definitions")
            selected_overrides = raw
        servers = load_mcp_servers(overrides=selected_overrides, enabled_only=True)
        selected_server_ids = {str(server_id).strip() for server_id in (server_ids or []) if str(server_id).strip()}
        if selected_server_ids:
            available_server_ids = {server.id for server in servers}
            missing_server_ids = sorted(selected_server_ids - available_server_ids)
            if missing_server_ids:
                raise McpConfigError(
                    "requested MCP provider is not configured: " + ", ".join(missing_server_ids)
                )
            servers = [server for server in servers if server.id in selected_server_ids]
        client = McpClient(servers)
        discovery = client.discover()
    except (McpConfigError, RuntimeError, ValueError):
        return [], ["MCP discovery failed. Check the configured MCP providers."]
    by_id = {server.id: server for server in servers}
    tools: list[Any] = []
    for descriptor in discovery.get("tools", []):
        qualified = str(descriptor["qualified_name"])
        model_name = mcp_model_tool_name(str(descriptor["server_id"]), str(descriptor["name"]))
        schema = descriptor.get("input_schema") if isinstance(descriptor.get("input_schema"), dict) else {}
        input_model = schema

        def bind_call(registered_name: str, server_id: str, fingerprint: str):
            def call(**kwargs: Any) -> str:
                current = next((server for server in load_mcp_servers(
                    overrides=selected_overrides, enabled_only=True
                ) if server.id == server_id), None)
                if current is None or current.fingerprint != fingerprint:
                    raise PermissionError("MCP provider settings changed. Re-discover and review the action.")
                return json.dumps(client.call_tool(registered_name, {key: value for key, value in kwargs.items() if value is not None}), ensure_ascii=False, default=str)
            return call

        server = by_id[str(descriptor["server_id"])]
        tools.append(
            ToolBinding.from_callable(
                func=bind_call(qualified, server.id, server.fingerprint),
                name=model_name,
                description=str(descriptor.get("description") or f"MCP tool {qualified}"),
                input_model=input_model,
                metadata={
                    "transactional_adapter": "mcp",
                    "mcp_provider_id": str(descriptor["server_id"]),
                    "mcp_tool_name": str(descriptor["name"]),
                    "mcp_server_revision": server.fingerprint,
                },
            )
        )
    warnings = [f"MCP provider {identifier} could not be discovered ({status})."
                for identifier, status in discovery.get("failures", {}).items()]
    return tools, warnings


def discovered_mcp_tool_names(*, server_ids: list[str] | None = None) -> list[str]:
    tools, _warnings = discovered_mcp_tools(server_ids=server_ids)
    return sorted(str(tool.name) for tool in tools)
