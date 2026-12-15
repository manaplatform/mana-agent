from __future__ import annotations

import asyncio
from hashlib import sha256
import json
import logging
import os
import time
from contextlib import asynccontextmanager
from contextvars import ContextVar
from dataclasses import dataclass
from typing import Any

try:
    from builtins import BaseExceptionGroup, ExceptionGroup
except ImportError:  # Python 3.10
    from exceptiongroup import BaseExceptionGroup, ExceptionGroup

from mana_agent.config.provider_credentials import CredentialStoreUnavailable
from mana_agent.utils.redaction import redact_secrets

from .config import McpConfigError, McpServerConfig

_PRIVATE_TRANSPORT = ContextVar("mana_mcp_transport", default=False)


def tool_schema_revision(name: str, schema: dict[str, Any], description: str) -> str:
    encoded = json.dumps([name, schema, description], ensure_ascii=False, sort_keys=True).encode()
    return sha256(encoded).hexdigest()


class _TransportLogFilter(logging.Filter):
    def filter(self, record: logging.LogRecord) -> bool:
        return not _PRIVATE_TRANSPORT.get()


# The SDK can print unsanitized payloads and exception inputs. Mana reports
# transport failures from sanitized connection and execution receipts instead.
_TRANSPORT_LOG_FILTER = _TransportLogFilter()
for _logger in ("mcp.client.stdio", "mcp.client.sse", "mcp.client.streamable_http",
                "mcp.client.session", "mcp.shared.session", "httpx",
                "httpcore.http11", "httpcore.http2", "httpcore.connection", "httpcore.proxy"):
    logging.getLogger(_logger).addFilter(_TRANSPORT_LOG_FILTER)


@dataclass(frozen=True)
class McpToolDescriptor:
    server_id: str
    name: str
    description: str
    input_schema: dict[str, Any]

    @property
    def qualified_name(self) -> str:
        return f"mcp.{self.server_id}.{self.name}"


@dataclass(frozen=True)
class McpResourceDescriptor:
    server_id: str
    uri: str
    name: str
    description: str = ""
    mime_type: str = ""


class McpClient:
    """Short-lived MCP sessions, safe for sync worker processes and queues."""

    def __init__(self, servers: list[McpServerConfig]) -> None:
        self.servers = {server.id: server for server in servers if server.enabled}

    def discover(self) -> dict[str, Any]:
        return self._run(self._discover())

    def call_tool(self, qualified_name: str, arguments: dict[str, Any]) -> dict[str, Any]:
        server_id, name = self._parse_tool_name(qualified_name)
        return self._run(self._safe_call(self._call_tool(server_id, name, arguments)))

    def call_registered_tool(self, qualified_name: str, arguments: dict[str, Any], *,
                             expected_revision: str) -> dict[str, Any]:
        server_id, name = self._parse_tool_name(qualified_name)
        if not expected_revision:
            raise ValueError("MCP execution requires a registration revision")
        return self._run(self._safe_call(self._call_tool(server_id, name, arguments, expected_revision)))

    def read_resource(self, server_id: str, uri: str) -> dict[str, Any]:
        if server_id not in self.servers:
            raise ValueError(f"unknown MCP server: {server_id}")
        return self._run(self._safe_call(self._read_resource(server_id, uri)))

    @staticmethod
    def _run(coro: Any) -> dict[str, Any]:
        try:
            asyncio.get_running_loop()
        except RuntimeError:
            try:
                return asyncio.run(coro)
            except ExceptionGroup as exc:
                raise RuntimeError(
                    "MCP transport failed: " + _exception_group_detail(exc)
                ) from exc
        raise RuntimeError("MCP client cannot run synchronously inside an active event loop")

    def _parse_tool_name(self, value: str) -> tuple[str, str]:
        bits = str(value).split(".", 2)
        if len(bits) != 3 or bits[0] != "mcp" or not bits[1] or not bits[2]:
            raise ValueError("MCP tool must be named mcp.<server_id>.<tool_name>")
        if bits[1] not in self.servers:
            raise ValueError(f"unknown MCP server: {bits[1]}")
        return bits[1], bits[2]

    @staticmethod
    async def _safe_call(operation):
        try:
            return await operation
        except PermissionError:
            raise
        except Exception as exc:
            raise RuntimeError(f"MCP operation failed ({_probe_error(exc)}).") from None

    async def _discover(self) -> dict[str, Any]:
        slots = asyncio.Semaphore(4)

        async def discover(server):
            async with slots:
                return await self.probe(server)

        results = await asyncio.gather(*(discover(server) for server in self.servers.values()))
        tools = sorted(
            (tool for result in results for tool in result["tools"]),
            key=lambda tool: tool["qualified_name"],
        )
        resources = sorted(
            (row for result in results for row in result["resources"]),
            key=lambda row: (row["server_id"], row["uri"]),
        )
        failures = {
            server_id: result["status"] for server_id, result in zip(self.servers, results)
            if result["status"] != "connected"
        }
        return {"ok": not failures, "tools": tools, "resources": resources, "failures": failures}

    async def probe(self, server: McpServerConfig) -> dict[str, Any]:
        if not server.enabled:
            return {"status": "disabled", "tools": [], "resources": []}
        try:
            return await asyncio.wait_for(self._probe(server), timeout=server.timeout_seconds)
        except Exception as exc:
            return {"status": _probe_error(exc), "tools": [], "resources": []}

    async def _probe(self, server: McpServerConfig) -> dict[str, Any]:
        tools = []
        resources = []
        async with self._session(server) as (session, capabilities, protected):
            if capabilities.tools is not None:
                for tool in await _mcp_pages(session.list_tools, "tools"):
                    tools.append({
                        "server_id": server.id, "name": tool.name,
                        "qualified_name": f"mcp.{server.id}.{tool.name}",
                        "description": _redact_values(tool.description or "", protected),
                        "input_schema": _redact_values(dict(tool.inputSchema or {}), protected),
                    })
            if capabilities.resources is not None:
                for resource in await _mcp_pages(session.list_resources, "resources"):
                    resources.append({
                        "server_id": server.id, "uri": str(resource.uri), "name": resource.name,
                        "description": resource.description or "", "mime_type": resource.mimeType or "",
                    })
        names = [tool["name"] for tool in tools]
        if len(names) != len(set(names)):
            raise ValueError("MCP discovery returned duplicate qualified tool names")
        # A server may echo a credential in an advertised identifier.
        tools = [
            tool for tool in tools if _redact_values(tool["name"], protected) == tool["name"]
        ]
        return {"status": "connected", "tools": tools, "resources": _redact_values(resources, protected)}

    async def _call_tool(self, server_id: str, name: str, arguments: dict[str, Any],
                         expected_revision: str = "") -> dict[str, Any]:
        from mana_agent.multi_agent.tools.operation_policy import validate_arguments

        server = self.servers[server_id]
        started = time.perf_counter()
        async with self._session(server) as (session, capabilities, protected):
            if expected_revision:
                from .tools import invalidate_mcp_provider

                advertised = await asyncio.wait_for(
                    _mcp_pages(session.list_tools, "tools"), timeout=server.timeout_seconds,
                ) if capabilities.tools is not None else []
                matches = [tool for tool in advertised if tool.name == name]
                if len(matches) != 1:
                    invalidate_mcp_provider(server_id)
                    raise PermissionError("The MCP tool was removed or duplicated. Discover the provider again.")
                tool = matches[0]
                schema = _redact_values(dict(tool.inputSchema or {}), protected)
                description = _redact_values(tool.description or "", protected)
                if expected_revision != tool_schema_revision(name, schema, description):
                    invalidate_mcp_provider(server_id)
                    raise PermissionError("MCP tool schema changed. Re-discover and review the action.")
                validate_arguments(arguments, schema, redact_keys=True)
            result = await asyncio.wait_for(session.call_tool(name, arguments=arguments), timeout=server.timeout_seconds)
        content = [item.model_dump(mode="json") if hasattr(item, "model_dump") else str(item) for item in result.content]
        return {"ok": not bool(getattr(result, "isError", False)), "server_id": server_id, "tool_name": name, "transport": server.transport, "content": _redact_values(content, protected), "structured_content": _redact_values(getattr(result, "structuredContent", None), protected), "is_error": bool(getattr(result, "isError", False)), "duration_ms": round((time.perf_counter() - started) * 1000, 2)}

    async def _read_resource(self, server_id: str, uri: str) -> dict[str, Any]:
        server = self.servers[server_id]
        started = time.perf_counter()
        async with self._session(server) as (session, _, protected):
            result = await asyncio.wait_for(session.read_resource(uri), timeout=server.timeout_seconds)
        content = [item.model_dump(mode="json") if hasattr(item, "model_dump") else str(item) for item in result.contents]
        return {"ok": True, "server_id": server_id, "uri": uri, "transport": server.transport, "content": _redact_values(content, protected), "duration_ms": round((time.perf_counter() - started) * 1000, 2)}

    @asynccontextmanager
    async def _session(self, server: McpServerConfig):
        scope = _PRIVATE_TRANSPORT.set(True)
        try:
            async with self._transport_session(server) as connection:
                yield connection
        finally:
            _PRIVATE_TRANSPORT.reset(scope)

    @asynccontextmanager
    async def _transport_session(self, server: McpServerConfig):
        try:
            from mcp import ClientSession, StdioServerParameters
            from mcp.client.stdio import stdio_client
            from mcp.client.streamable_http import streamable_http_client
            from mcp.client.sse import sse_client
        except ImportError as exc:
            raise RuntimeError("MCP support requires the 'mcp' package; reinstall mana-agent") from exc
        if server.transport == "stdio":
            env = server.resolved_env()
            protected = set((env or {}).values()) - {""}
            params = StdioServerParameters(command=server.command, args=server.args, env=env)
            with open(os.devnull, "w", encoding="utf-8") as stderr:
                async with stdio_client(params, errlog=stderr) as (read, write):
                    async with ClientSession(read, write) as session:
                        initialized = await asyncio.wait_for(session.initialize(), timeout=server.timeout_seconds)
                        yield session, initialized.capabilities, protected
            return

        from urllib.parse import urlsplit
        import httpx

        headers = server.resolved_headers()
        protected = set(headers.values()) - {""}
        protected.update(value[7:] for value in headers.values() if value.lower().startswith("bearer "))

        def origin(url):
            parsed = urlsplit(str(url))
            return parsed.scheme, parsed.hostname, parsed.port or (443 if parsed.scheme == "https" else 80)

        async def check_origin(request):
            if origin(request.url) != origin(server.url):
                raise McpConfigError("MCP endpoint changed origin.")

        def http_client_factory(**kwargs):
            return httpx.AsyncClient(**{
                **kwargs, "follow_redirects": False, "event_hooks": {"request": [check_origin]},
            })

        if server.transport == "streamable_http":
            async with http_client_factory(headers=headers, timeout=server.timeout_seconds) as http_client:
                async with streamable_http_client(server.url, http_client=http_client) as (read, write, _):
                    async with ClientSession(read, write) as session:
                        initialized = await asyncio.wait_for(session.initialize(), timeout=server.timeout_seconds)
                        yield session, initialized.capabilities, protected
            return
        async with sse_client(server.url, headers=headers, timeout=server.timeout_seconds,
                              httpx_client_factory=http_client_factory) as (read, write):
            async with ClientSession(read, write) as session:
                initialized = await asyncio.wait_for(session.initialize(), timeout=server.timeout_seconds)
                yield session, initialized.capabilities, protected


async def _mcp_pages(list_page, collection: str) -> list:
    cursor = None
    seen = set()
    items = []
    for _ in range(20):
        page = await (list_page(cursor=cursor) if cursor else list_page())
        items.extend(getattr(page, collection))
        if len(items) > 2_000:
            raise McpConfigError("MCP discovery exceeded its item limit.")
        cursor = page.nextCursor
        if not cursor:
            return items
        if cursor in seen:
            raise McpConfigError("MCP discovery returned a repeated page cursor.")
        seen.add(cursor)
    raise McpConfigError("MCP discovery exceeded its page limit.")


def _redact_values(payload: Any, protected: set[str]) -> Any:
    if isinstance(payload, str):
        for value in sorted(protected, key=len, reverse=True):
            if len(value) >= 4 or value == payload:
                payload = payload.replace(value, "[redacted]")
    elif isinstance(payload, list):
        return [_redact_values(item, protected) for item in payload]
    elif isinstance(payload, dict):
        return {_redact_values(key, protected): _redact_values(value, protected) for key, value in payload.items()}
    return payload


def _probe_error(error: BaseException) -> str:
    if isinstance(error, BaseExceptionGroup):
        return next((status for item in error.exceptions if (status := _probe_error(item)) != "failed"), "failed")
    if isinstance(error, CredentialStoreUnavailable) or (
        isinstance(error, McpConfigError) and "credential" in str(error)
    ):
        return "authentication_required"
    if getattr(getattr(error, "response", None), "status_code", 0) in (401, 403):
        return "authentication_required"
    if isinstance(error, (TimeoutError, asyncio.TimeoutError)):
        return "timeout"
    return "failed"


def _exception_group_detail(error: ExceptionGroup) -> str:
    """Return one safe, concrete transport failure from an async task group."""
    current: BaseException = error
    while isinstance(current, BaseExceptionGroup) and current.exceptions:
        current = current.exceptions[0]
    detail = str(current).strip() or type(current).__name__
    return str(redact_secrets(detail))[:1000]
