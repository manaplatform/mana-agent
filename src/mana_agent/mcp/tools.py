"""Scoped MCP registration and shared discovery receipts."""

from __future__ import annotations

from collections import OrderedDict
from hashlib import sha256
import hmac
import json
import os
import secrets
from threading import RLock
from time import monotonic
from typing import Any

from mana_agent.llm.tools import ToolBinding
from mana_agent.transactional_actions.adapters import ActionInvalidatedError
from mana_agent.tool_runtime.registry import ToolRegistration, ToolSnapshot, tool_key

from .client import McpClient, tool_schema_revision
from .config import McpConfigError, load_mcp_servers

_CACHE_KEY = secrets.token_bytes(32)
_CACHE_TTL = 60.0
_CACHE_LOCK = RLock()
_CACHE = OrderedDict()


def mcp_model_tool_name(server_id: str, tool_name: str) -> str:
    """Encode an MCP tool as an OpenAI-compatible function name."""
    return tool_key(f"mcp__{server_id}__{tool_name}")


def _connection_revision(server) -> str:
    values = server.resolved_env() if server.transport == "stdio" else server.resolved_headers()
    return hmac.new(_CACHE_KEY, json.dumps([server.fingerprint, values], sort_keys=True).encode(), sha256).hexdigest()


def invalidate_mcp_provider(server_id: str) -> None:
    with _CACHE_LOCK:
        for key in tuple(_CACHE):
            if key[0] == server_id:
                _CACHE.pop(key)


def mcp_registrations(server_id: str, descriptors: list[dict]) -> tuple[tuple[str, ToolRegistration], ...]:
    registrations = []
    for descriptor in descriptors:
        if descriptor.get("server_id") != server_id:
            continue
        name = str(descriptor["name"])
        schema = descriptor.get("input_schema", {})
        if not isinstance(schema, dict) or not isinstance(schema.get("properties", {}), dict):
            continue
        revision_id = tool_schema_revision(name, schema, str(descriptor.get("description") or ""))
        registration = ToolRegistration(
            name=mcp_model_tool_name(server_id, name),
            description=str(descriptor.get("description") or f"MCP tool {name}"),
            provider=f"mcp:{server_id}", category="mcp", capability="mcp", effect="external",
            schema=schema, trust="untrusted_external", revision=revision_id,
            approval="transactional", lane_capabilities=("mcp",), retry="reconcile", resources=(f"mcp.{server_id}.{name}",),
        )
        registrations.append((name, registration))
    ToolSnapshot.build(0, (item for _, item in registrations))
    return tuple(registrations)


def _discover_server(server, revision: str, *, refresh: bool):
    key = (server.id, revision)
    with _CACHE_LOCK:
        cached = _CACHE.get(key)
        if cached is not None and not refresh and monotonic() < cached[0]:
            _CACHE.move_to_end(key)
            return cached[1]
    client = McpClient([server])
    result = client.discover()
    status = result.get("failures", {}).get(server.id)
    registrations = mcp_registrations(server.id, result.get("tools", []))
    entry = (registrations, status)
    with _CACHE_LOCK:
        if status is None:
            _CACHE[key] = (monotonic() + _CACHE_TTL, entry)
            _CACHE.move_to_end(key)
            if len(_CACHE) > 128:
                _CACHE.popitem(last=False)
        else:
            _CACHE.pop(key, None)
    return entry


def discovered_mcp_tools(
    *, overrides: list[str] | None = None, server_ids: list[str] | None = None, refresh: bool = False,
) -> tuple[list[ToolBinding], list[str]]:
    """Return fresh scoped bindings over shared, credential-free provider registrations."""
    try:
        selected_overrides = list(overrides or [])
        if not selected_overrides and os.getenv("MANA_MCP_SERVER_OVERRIDES"):
            raw = json.loads(os.environ["MANA_MCP_SERVER_OVERRIDES"])
            if not isinstance(raw, list) or not all(isinstance(item, str) for item in raw):
                raise McpConfigError("MANA_MCP_SERVER_OVERRIDES must be a JSON list of server definitions")
            selected_overrides = raw
        servers = load_mcp_servers(overrides=selected_overrides, enabled_only=True)
    except (McpConfigError, RuntimeError, ValueError, OSError):
        return [], ["MCP discovery failed. Check the configured MCP providers."]
    selected = {str(server_id).strip() for server_id in server_ids or () if str(server_id).strip()}
    by_id = {server.id: server for server in servers}
    if selected - by_id.keys():
        return [], ["A requested MCP provider is missing or disabled."]

    registrations: list[ToolRegistration] = []
    tools = []
    warnings = []
    for server in servers:
        if selected and server.id not in selected:
            continue
        try:
            connection_revision = _connection_revision(server)
            entries, status = _discover_server(server, connection_revision, refresh=refresh)
            definitions = [item for _, item in entries]
            ToolSnapshot.build(0, (*registrations, *definitions))
        except (McpConfigError, RuntimeError, ValueError, OSError):
            warnings.append(f"MCP provider {server.id} could not be discovered or has conflicting tool names.")
            continue
        if status is not None:
            warnings.append(f"MCP provider {server.id} could not be discovered ({status}).")
            continue
        registrations.extend(definitions)
        for remote_name, item in entries:
            def binding(name, registration, server_id, expected_connection, expected_server):
                def invoke(**kwargs: Any) -> str:
                    from mana_agent.transactional_actions.gateway import current_admitted_action

                    current = next((candidate for candidate in load_mcp_servers(
                        overrides=selected_overrides, enabled_only=True) if candidate.id == server_id), None)
                    if current is None or _connection_revision(current) != expected_connection:
                        raise PermissionError("MCP provider settings changed. Re-discover and review the action.")
                    action = current_admitted_action()
                    normalized = action.normalized_arguments if action is not None else {}
                    digest = sha256(json.dumps(kwargs, sort_keys=True, ensure_ascii=False, default=str).encode()).hexdigest()
                    if (action is None or action.tool_name != "mcp" or normalized.get("provider_id") != server_id
                            or normalized.get("tool_name") != name or normalized.get("arguments_sha256") != digest
                            or normalized.get("tool_revision") != registration.revision
                            or normalized.get("server_revision") != expected_server):
                        raise ActionInvalidatedError("MCP execution requires the exact approved provider, tool revision, and arguments.")
                    client = McpClient([current])
                    result = client.call_registered_tool(f"mcp.{server_id}.{name}",
                        {key: value for key, value in kwargs.items() if value is not None},
                        expected_revision=registration.revision)
                    return json.dumps(result, ensure_ascii=False, default=str)
                return invoke

            tools.append(ToolBinding.registered(
                name=item.name, definition=item, func=binding(remote_name, item, server.id, connection_revision, server.fingerprint),
                metadata={"transactional_adapter": "mcp", "mcp_provider_id": server.id,
                          "mcp_tool_name": remote_name, "mcp_server_revision": server.fingerprint,
                          "mcp_tool_revision": item.revision},
            ))
    return tools, warnings


def discovered_mcp_tool_names(*, server_ids: list[str] | None = None) -> list[str]:
    tools, _warnings = discovered_mcp_tools(server_ids=server_ids)
    return sorted(tool.name for tool in tools)
