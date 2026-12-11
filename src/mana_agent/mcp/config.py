from __future__ import annotations

import json
import os
import re
from hashlib import sha256
from pathlib import Path
from typing import Any, Literal
from uuid import uuid4

from pydantic import BaseModel, Field, HttpUrl, ValidationError, field_validator, model_validator

from mana_agent.compat import tomllib
from mana_agent.config.file_lock import config_lock
from mana_agent.config import provider_credentials
from mana_agent.config.settings import mana_home
from mana_agent.config.user_config import _write_toml


class McpConfigError(ValueError):
    """Raised for invalid MCP configuration; callers must not guess a fallback."""


class McpServerConfig(BaseModel):
    id: str = Field(pattern=r"^[A-Za-z0-9_-]{1,100}$")
    transport: Literal["stdio", "streamable_http", "sse"]
    enabled: bool = True
    revision: str = ""
    public_launch: bool = False
    command: str = ""
    args: list[str] = Field(default_factory=list)
    env: dict[str, str] = Field(default_factory=dict)
    url: str = ""
    headers: dict[str, str] = Field(default_factory=dict)
    env_refs: dict[str, str] = Field(default_factory=dict)
    header_refs: dict[str, str] = Field(default_factory=dict)
    token_env: str = ""
    timeout_seconds: int = Field(default=30, ge=1, le=300)

    @field_validator("id")
    @classmethod
    def _normalize_id(cls, value: str) -> str:
        value = str(value).strip()
        if not value:
            raise ValueError("server id is required")
        return value

    @model_validator(mode="after")
    def _validate_transport_fields(self) -> "McpServerConfig":
        if self.transport == "stdio" and not self.command.strip():
            raise ValueError("stdio MCP servers require command")
        if self.transport != "stdio":
            try:
                HttpUrl(self.url)
            except Exception as exc:
                raise ValueError("HTTP MCP servers require a valid url") from exc
        return self

    @property
    def namespace(self) -> str:
        return f"mcp.{self.id}"

    @property
    def fingerprint(self) -> str:
        data = json.dumps(self.model_dump(mode="json"), sort_keys=True).encode()
        return sha256(data).hexdigest()

    def resolve_reference(self, reference: str) -> str:
        kind, _, name = reference.partition("://")
        if kind == "env" and re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", name):
            value = os.getenv(name, "")
        elif kind == "mana-secret" and (
            name.startswith(f"mcp.{self.id}.") or name.startswith("external.")
        ):
            value = provider_credentials.read_key(name)
        else:
            raise McpConfigError("Unsupported MCP credential reference.")
        if not value:
            raise McpConfigError("An MCP credential reference is unavailable.")
        return value

    def resolved_headers(self) -> dict[str, str]:
        headers = dict(self.headers)
        for name, reference in self.header_refs.items():
            headers = {key: value for key, value in headers.items() if key.casefold() != name.casefold()}
            headers[name] = self.resolve_reference(reference)
        token = str(os.getenv(self.token_env) or "").strip() if self.token_env else load_mcp_token(self.id)
        if token:
            if self.id.casefold() == "context7":
                for key in list(headers):
                    if key.casefold() == "context7_api_key":
                        del headers[key]
                headers["CONTEXT7_API_KEY"] = token
            else:
                # HTTP header names are case-insensitive. A configured example
                # header such as `authorization: Bearer <YOUR_TOKEN>` must not
                # be sent alongside the locally stored real credential.
                for key in list(headers):
                    if key.casefold() == "authorization":
                        del headers[key]
                headers["Authorization"] = f"Bearer {token}"
        return headers

    def resolved_env(self) -> dict[str, str] | None:
        """Return stdio environment overrides without exposing secrets in config."""
        values = dict(self.env)
        values.update({name: self.resolve_reference(ref) for name, ref in self.env_refs.items()})
        token = load_mcp_token(self.id)
        if token and self.id.casefold() == "context7":
            values.setdefault("CONTEXT7_API_KEY", token)
        if not values:
            return None
        return values


def default_mcp_config_path() -> Path:
    configured = str(os.getenv("MANA_MCP_CONFIG_PATH") or "").strip()
    return Path(configured).expanduser().resolve() if configured else mana_home() / "mcp.toml"


def mcp_secrets_path() -> Path:
    return mana_home() / "mcp_secrets.toml"


def _legacy_mcp_tokens() -> dict:
    path = mcp_secrets_path()
    if not path.exists():
        return {}
    try:
        with path.open("rb") as handle:
            values = tomllib.load(handle)
        tokens = values.get("tokens") if isinstance(values, dict) else {}
        return tokens if isinstance(tokens, dict) else {}
    except (OSError, tomllib.TOMLDecodeError):
        return {}


def mcp_token_source(server_id: str) -> str | None:
    name = f"mcp.{server_id}.token"
    if provider_credentials.key_state(name) != "absent":
        return "OS credential store"
    return "Legacy Mana secrets" if _legacy_mcp_tokens().get(server_id) else None


def load_mcp_token(server_id: str) -> str:
    name = f"mcp.{server_id}.token"
    if provider_credentials.key_state(name) != "absent":
        return provider_credentials.read_key(name)
    return str(_legacy_mcp_tokens().get(server_id) or "")


def save_mcp_token(server_id: str, token: str) -> None:
    _update_mcp_token(server_id, token)


def remove_mcp_token(server_id: str) -> None:
    _update_mcp_token(server_id, None)


def _update_mcp_token(server_id: str, token: str | None) -> None:
    path = default_mcp_config_path()
    with config_lock(path):
        document = _load_mcp_document(path)
        rows = document.get("servers", [])
        for index, server in enumerate(_validated_servers(rows)):
            if server.id == server_id:
                # Invalidate pending approvals and verified connections before
                # a change can take effect under the same server ID.
                rows[index]["revision"] = uuid4().hex
                _write_toml(path, document)
                break
        _change_mcp_token(server_id, token)


def _change_mcp_token(server_id: str, value: str | None) -> None:
    name = f"mcp.{server_id}.token"
    path = mcp_secrets_path()
    with config_lock(path):
        if value is not None:
            provider_credentials.set_key(name, value)
        if path.exists():
            data = _load_mcp_document(path)
            tokens = data.get("tokens")
            if isinstance(tokens, dict) and server_id in tokens:
                del tokens[server_id]
                _write_toml(path, data)
        if value is None:
            provider_credentials.remove_key(name)


def save_mcp_server(server: McpServerConfig, *, replace: bool = False, expected: str | None = None) -> Path:
    return _write_server(server.id, server, replace=replace, expected=expected)


def remove_mcp_server(server_id: str, *, expected: str) -> None:
    _write_server(server_id, None, replace=True, expected=expected)


def add_mcp_servers(servers: list[McpServerConfig]) -> None:
    path = default_mcp_config_path()
    with config_lock(path):
        document = _load_mcp_document(path)
        rows = document.get("servers", [])
        existing_ids = {server.id for server in _validated_servers(rows)}
        ids = {server.id for server in servers}
        if len(ids) != len(servers) or ids & existing_ids:
            raise McpConfigError("An imported server ID is duplicated or already in use.")
        rows.extend(server.model_copy(update={"revision": uuid4().hex}).model_dump(mode="json")
                    for server in servers)
        document["servers"] = rows
        _write_toml(path, document)


def _load_mcp_document(path: Path) -> dict:
    try:
        with path.open("rb") as handle:
            return tomllib.load(handle)
    except FileNotFoundError:
        return {}
    except (OSError, tomllib.TOMLDecodeError):
        raise McpConfigError("Could not load the MCP configuration.") from None


def _write_server(
    server_id: str, server: McpServerConfig | None, *, replace: bool, expected: str | None
) -> Path:
    path = default_mcp_config_path()
    with config_lock(path):
        document = _load_mcp_document(path)
        rows = document.get("servers", [])
        servers = _validated_servers(rows)
        index = next((i for i, item in enumerate(servers) if item.id == server_id), None)
        existing = servers[index] if index is not None else None
        if expected is not None and (existing.fingerprint if existing else "") != expected:
            raise McpConfigError("The server has changed. Reload its settings and try again.")
        if existing and not replace:
            raise McpConfigError(f"MCP server already exists: {server_id}")
        if server is not None:
            entry = server.model_copy(update={"revision": uuid4().hex}).model_dump(mode="json")
            if index is None:
                rows.append(entry)
            else:
                rows[index] = {**rows[index], **entry}
        elif index is not None:
            _change_mcp_token(server_id, None)
            for name in provider_credentials.mcp_key_names(server_id):
                provider_credentials.remove_key(name)
            rows.pop(index)
        document["servers"] = rows
        _write_toml(path, document)
    return path


def parse_mcp_server_json(value: str) -> McpServerConfig:
    try:
        raw = json.loads(value)
    except json.JSONDecodeError as exc:
        raise McpConfigError(f"invalid --mcp-server-json: {exc.msg}") from exc
    if not isinstance(raw, dict):
        raise McpConfigError("--mcp-server-json must be an object")
    try:
        return McpServerConfig.model_validate(raw)
    except ValidationError as exc:
        issue = exc.errors(include_input=False, include_context=False, include_url=False)[0]
        raise McpConfigError(f"Invalid MCP server definition. {issue['msg']}") from None


def _validated_servers(rows: Any) -> list[McpServerConfig]:
    if not isinstance(rows, list):
        raise McpConfigError("mcp.toml [servers] must be an array of tables")
    servers: list[McpServerConfig] = []
    for row in rows:
        try:
            servers.append(McpServerConfig.model_validate(row))
        except ValueError:
            raise McpConfigError("Invalid MCP server in the configuration.") from None
    ids = [server.id for server in servers]
    duplicates = sorted({item for item in ids if ids.count(item) > 1})
    if duplicates:
        raise McpConfigError("duplicate MCP server id(s): " + ", ".join(duplicates))
    return servers


def load_mcp_servers(
    path: str | Path | None = None, overrides: list[str] | None = None, *, enabled_only: bool = False
) -> list[McpServerConfig]:
    config_path = Path(path).expanduser().resolve() if path else default_mcp_config_path()
    rows = _load_mcp_document(config_path).get("servers", [])
    if not isinstance(rows, list):
        raise McpConfigError("mcp.toml [servers] must be an array of tables")
    servers = _validated_servers([*rows, *(parse_mcp_server_json(value) for value in overrides or [])])
    return [server for server in servers if server.enabled] if enabled_only else servers
