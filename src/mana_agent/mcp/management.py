"""Desktop-editable MCP definitions and secret-free transfer formats."""

from __future__ import annotations

import json
import re
from datetime import datetime, timezone
from typing import Literal
from urllib.parse import urlsplit
from uuid import uuid4

from pydantic import BaseModel, ConfigDict, Field

from mana_agent.compat import tomllib
from mana_agent.config.provider_credentials import remove_key, set_key
from mana_agent.mcp.config import (
    McpConfigError, McpServerConfig, add_mcp_servers, load_mcp_servers, mcp_token_source, save_mcp_server,
)
from mana_agent.chat.activity import safe_text

Transport = Literal["stdio", "streamable_http", "sse"]
ImportFormat = Literal["mana", "codex", "claude", "cursor"]
_SERVER_ID = re.compile(r"[A-Za-z0-9_-]{1,100}")
_ENV_NAME = re.compile(r"[A-Za-z_][A-Za-z0-9_]{0,127}")
_HEADER_NAME = re.compile(r"[!#$%&'*+.^_`|~0-9A-Za-z-]{1,128}")
_SENSITIVE_ARG = re.compile(
    r"(?i)(?:^|[-_])(?:token|api[-_]?key|secret|password|authorization|credential|cookie)(?:$|[=:\s])"
)
_MAX_IMPORT_BYTES = 262_144


class ServerDefinition(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    id: str = Field(pattern=r"^[A-Za-z0-9_-]{1,100}$")
    transport: Transport
    command: str = Field(default="", max_length=1024)
    args: list[str] = Field(default_factory=list, max_length=64)
    url: str = Field(default="", max_length=2048)
    timeout_seconds: int = Field(default=30, ge=1, le=300)
    token_env: str = Field(default="", max_length=128)
    env_refs: dict[str, str] = Field(default_factory=dict, max_length=32)
    header_refs: dict[str, str] = Field(default_factory=dict, max_length=32)
    env: dict[str, str] = Field(default_factory=dict, max_length=32, repr=False)
    headers: dict[str, str] = Field(default_factory=dict, max_length=32, repr=False)


def server_for_id(server_id: str) -> McpServerConfig:
    if not _SERVER_ID.fullmatch(server_id):
        raise McpConfigError("Invalid MCP server ID.")
    for server in load_mcp_servers():
        if server.id == server_id:
            return server
    raise LookupError("This MCP server is no longer configured.")


def _public_launch(value: str) -> bool:
    return (len(value) <= 1024 and all(ord(char) >= 32 and ord(char) != 127 for char in value)
            and safe_text(value, limit=None) == value and not _SENSITIVE_ARG.search(value)
            and not re.search(r"(?i)(?:gh[pousr]_|github_pat_|AKIA)[A-Za-z0-9_]{12,}", value))


def _public_url(value: str) -> bool:
    try:
        url = urlsplit(value)
        return bool(url.scheme in ("http", "https") and url.hostname and url.port != 0
                    and not (url.username or url.password or url.query or url.fragment)
                    and safe_text(value, limit=None) == value)
    except ValueError:
        return False


def _transport_security(url: str, has_credentials: bool) -> None:
    parsed = urlsplit(url)
    if has_credentials and parsed.scheme != "https" and parsed.hostname not in {"localhost", "127.0.0.1", "::1"}:
        raise McpConfigError("Use HTTPS to send credentials to a remote MCP server.")


def _validate_refs(server_id: str, refs: dict[str, str], pattern: re.Pattern[str]) -> None:
    for name, reference in refs.items():
        kind, _, target = reference.partition("://")
        if not pattern.fullmatch(name):
            raise McpConfigError("Invalid MCP environment or header name.")
        if kind == "env" and _ENV_NAME.fullmatch(target):
            continue
        if kind == "mana-secret" and (
            re.fullmatch(r"external\.[A-Za-z0-9_-]{1,64}", target)
            or re.fullmatch(rf"mcp\.{re.escape(server_id)}\.[a-f0-9]{{32}}", target)
        ):
            continue
        raise McpConfigError("Use an environment reference or an allowlisted Mana credential reference.")


def _public_refs(server_id: str, refs: dict[str, str], pattern: re.Pattern[str]) -> dict[str, str]:
    result = {}
    for name, value in refs.items():
        try:
            _validate_refs(server_id, {name: value}, pattern)
        except McpConfigError:
            continue
        result[name] = value
    return result


def _prepare(
    definition: ServerDefinition, previous: McpServerConfig | None = None,
) -> tuple[McpServerConfig, dict[str, str]]:
    data = definition.model_dump(exclude={"env", "headers"})
    pending = {}
    if definition.transport == "stdio":
        if not definition.command.strip() or not all(map(_public_launch, [definition.command, *definition.args])):
            raise McpConfigError("Provide a public executable and arguments. Pass secrets by environment reference.")
        if definition.url or definition.headers or definition.header_refs or definition.token_env:
            raise McpConfigError("Stdio servers use command, arguments and environment values.")
    else:
        if not _public_url(definition.url):
            raise McpConfigError("Enter an HTTP or HTTPS endpoint without embedded credentials, query, or fragment.")
        if definition.command or definition.args or definition.env or definition.env_refs:
            raise McpConfigError("HTTP servers use an endpoint and headers.")
        if definition.token_env and not _ENV_NAME.fullmatch(definition.token_env):
            raise McpConfigError("Enter a valid environment variable name for the bearer token.")
        _transport_security(
            definition.url,
            bool(definition.headers or definition.header_refs or definition.token_env or mcp_token_source(definition.id)),
        )

    for field, values, pattern in (
        ("env_refs", definition.env, _ENV_NAME), ("header_refs", definition.headers, _HEADER_NAME),
    ):
        refs = dict(data[field])
        for name, value in values.items():
            if not value or len(value) > 4096 or any(ord(char) < 32 or ord(char) == 127 for char in value):
                raise McpConfigError("Enter a valid environment or header value.")
            key = f"mcp.{definition.id}.{uuid4().hex}"
            refs[name] = f"mana-secret://{key}"
            pending[key] = value
        _validate_refs(definition.id, refs, pattern)
        if field == "header_refs" and len({name.casefold() for name in refs}) != len(refs):
            raise McpConfigError("HTTP header names must be unique regardless of case.")
        data[field] = refs
    if previous and previous.transport == definition.transport:
        data["env"] = {name: value for name, value in previous.env.items() if name not in data["env_refs"]}
        header_names = {name.casefold() for name in data["header_refs"]}
        data["headers"] = {name: value for name, value in previous.headers.items() if name.casefold() not in header_names}
        if definition.transport != "stdio":
            _transport_security(definition.url, bool(data["headers"]))
    return McpServerConfig.model_validate({**data, "enabled": False, "public_launch": True}), pending


def _save_pending(pending: dict[str, str], commit) -> None:
    saved = []
    try:
        for key, value in pending.items():
            set_key(key, value)
            saved.append(key)
        commit()
    except Exception:
        for key in saved:
            try:
                remove_key(key)
            except (OSError, RuntimeError):
                # The new key is unreachable because its configuration never committed.
                continue
        raise


def save_definition(definition: ServerDefinition, expected: str) -> None:
    previous = server_for_id(definition.id) if expected else None
    server, pending = _prepare(definition, previous)
    # Every change to launch settings needs review before the server can run again.
    _save_pending(pending, lambda: save_mcp_server(server, replace=bool(previous), expected=expected))


def describe_server(server: McpServerConfig) -> dict:
    safe_command = server.command if _public_launch(server.command) else ""
    safe_url = server.url if _public_url(server.url) else ""
    args = server.args if server.public_launch and all(map(_public_launch, server.args)) else []
    definition = {
        "id": server.id, "transport": server.transport,
        "command": safe_command, "args": args, "url": safe_url, "timeout_seconds": server.timeout_seconds,
        "env_refs": _public_refs(server.id, server.env_refs, _ENV_NAME),
        "header_refs": _public_refs(server.id, server.header_refs, _HEADER_NAME),
        "token_env": server.token_env if _ENV_NAME.fullmatch(server.token_env) else "",
    }
    hidden = {
        "arguments": bool(server.args and args != server.args),
        "destination": bool((server.url and not safe_url) or (server.command and not safe_command)),
        "legacy_environment": sorted(name for name in server.env if _ENV_NAME.fullmatch(name)),
        "legacy_headers": sorted(name for name in server.headers if _HEADER_NAME.fullmatch(name)),
        "references": definition["env_refs"] != server.env_refs or definition["header_refs"] != server.header_refs,
    }
    return {
        **definition, "enabled": server.enabled, "version": server.fingerprint, "hidden": hidden,
        "source": "Environment" if definition["token_env"] else mcp_token_source(server.id),
        "has_credential": bool(definition["token_env"] or mcp_token_source(server.id)
                               or server.env_refs or server.header_refs or server.env or server.headers),
    }


def export_servers() -> str:
    definitions, omissions = [], []
    for server in load_mcp_servers():
        row = describe_server(server)
        row.pop("version")
        hidden = row.pop("hidden")
        has_credential = row.pop("has_credential")
        row.pop("source")
        row["enabled"] = False
        definitions.append(row)
        if has_credential or any(hidden.values()):
            omissions.append(server.id)
    return json.dumps({"servers": definitions, "credentials_or_private_values_omitted": omissions},
                      indent=2, ensure_ascii=False) + "\n"


def parse_import(
    text: str, source: ImportFormat,
) -> list[tuple[McpServerConfig, dict[str, str]]]:
    if len(text.encode("utf-8")) > _MAX_IMPORT_BYTES:
        raise McpConfigError("The MCP import is larger than 256 KiB.")
    try:
        if source in {"mana", "codex"}:
            document = json.loads(text) if text.lstrip().startswith("{") else tomllib.loads(text)
        else:
            document = json.loads(text)
    except ValueError:
        raise McpConfigError("The selected file is not valid TOML or JSON.") from None
    if not isinstance(document, dict):
        raise McpConfigError("The import must contain a configuration object.")
    if source == "mana":
        rows = document.get("servers", [document] if "id" in document else None)
    else:
        rows = document.get("mcp_servers" if source == "codex" else "mcpServers")
        if isinstance(rows, dict) and all(isinstance(row, dict) for row in rows.values()):
            rows = [{**row, "id": key} for key, row in rows.items()]
    if not isinstance(rows, list) or not 1 <= len(rows) <= 32:
        raise McpConfigError("The import must contain between 1 and 32 MCP servers.")
    prepared = []
    for number, row in enumerate(rows, 1):
        try:
            prepared.append(_prepare(_normalize_import_row(row, source)))
        except (TypeError, ValueError, AttributeError):
            raise McpConfigError(
                f"MCP entry {number} has invalid or unsupported fields. Review its transport, launch fields and references."
            ) from None
    if len({server.id for server, _ in prepared}) != len(prepared):
        raise McpConfigError("The import contains duplicate MCP server IDs.")
    return prepared


def _normalize_import_row(row: dict, source: ImportFormat) -> ServerDefinition:
    if not isinstance(row, dict):
        raise McpConfigError("Expected a server object.")
    fields = dict(row)
    fields.pop("enabled", None)
    for name in ("revision", "public_launch"):
        if source == "mana":
            fields.pop(name, None)
    transport = fields.pop("type", None) or fields.get("transport")
    if not transport:
        if bool(fields.get("command")) == bool(fields.get("url")):
            raise McpConfigError("Select exactly one MCP transport.")
        transport = "stdio" if fields.get("command") else "streamable_http"
    if not isinstance(transport, str):
        raise McpConfigError("Invalid MCP transport.")
    fields["transport"] = {"http": "streamable_http", "streamable-http": "streamable_http"}.get(transport, transport)
    if source == "codex":
        aliases = {"bearer_token_env_var": "token_env", "http_headers": "headers",
                   "startup_timeout_sec": "timeout_seconds", "env_http_headers": "header_refs"}
        for old, new in aliases.items():
            if old in fields:
                if new in fields:
                    raise McpConfigError("Conflicting MCP settings.")
                fields[new] = fields.pop(old)
        if "header_refs" in fields:
            fields["header_refs"] = {name: f"env://{value}" for name, value in fields["header_refs"].items()}
        if "env_vars" in fields:
            fields["env_refs"] = {name: f"env://{name}" for name in fields.pop("env_vars")}
    return ServerDefinition.model_validate(fields)


def import_servers(prepared: list[tuple[McpServerConfig, dict[str, str]]]) -> None:
    pending = {key: value for _, secrets in prepared for key, value in secrets.items()}
    _save_pending(pending, lambda: add_mcp_servers([server for server, _ in prepared]))


def connection_receipt(result: dict) -> dict:
    status = result["status"]
    if status == "connected":
        from mana_agent.mcp.tools import mcp_registrations

        rows = result["tools"]
        providers = {row.get("server_id", "") for row in rows}
        try:
            registered = {
                (registration.provider.removeprefix("mcp:"), name): registration
                for provider in providers
                for name, registration in mcp_registrations(provider, rows)
            }
        except ValueError:
            return {"status": "failed", "message": "The server reported conflicting tool names."}
        tools = []
        for row in rows[:200]:
            item = registered.get((row.get("server_id", ""), row["name"]))
            if item is None:
                continue
            tools.append({**item.describe(), "name": safe_text(row["name"], 160),
                          "description": safe_text(item.description, 400),
                          "available": True, "unavailability_reason": ""})
        return {"status": status, "tools": tools, "total": len(result["tools"]),
                "verified_at": datetime.now(timezone.utc).isoformat()}
    messages = {
        "authentication_required": "Check the server’s credential and credential references.",
        "timeout": "The server did not finish the handshake within the configured timeout.",
        "failed": "The server could not complete the MCP handshake or tool discovery.",
        "disabled": "Enable the server before testing its connection.",
    }
    return {"status": status, "message": messages[status]}
