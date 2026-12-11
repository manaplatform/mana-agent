from __future__ import annotations

import json
import socket
import sys
import threading
from concurrent.futures import ThreadPoolExecutor
from time import monotonic, sleep

import pytest

from mana_agent.api.auth import api_token_authorized
from mana_agent.api_manager.authentication import EnvironmentCredentialResolver
from mana_agent.config import provider_credentials as keys
from mana_agent.config.user_config import (
    load_effective_settings, save_user_secrets, secrets_file,
)
from mana_agent.mcp.client import McpClient
from mana_agent.mcp.config import McpServerConfig, default_mcp_config_path, load_mcp_servers, save_mcp_server
from mana_agent.mcp.tools import discovered_mcp_tools
from mana_agent.runtime.desktop import DesktopRuntime, public_payload
from mana_agent.runtime.protocol import METHODS
from mana_agent.runtime.ownership import WorkspaceBusyError
from mana_agent.search.config import SearchConfig
from mana_agent.search.github_provider import GitHubRateLimit, GitHubSearchError


@pytest.fixture
def integrations(tmp_path, monkeypatch):
    monkeypatch.setenv("MANA_HOME", str(tmp_path))
    monkeypatch.delenv("MANA_MCP_CONFIG_PATH", raising=False)
    monkeypatch.delenv("MANA_API_TOKEN", raising=False)
    passwords = {}

    class Backend:
        def get_password(self, service, name):
            return passwords.get((service, name))

        def set_password(self, service, name, value):
            passwords[service, name] = value

        def delete_password(self, service, name):
            del passwords[service, name]

    monkeypatch.setattr(keys, "_backend", Backend)
    runtime = DesktopRuntime()

    def call(method, **params):
        return public_payload(runtime.dispatch(method, METHODS[method].model_validate(params)))

    try:
        yield call, runtime, passwords
    finally:
        runtime.close()


def _finish(call, job):
    deadline = monotonic() + 10
    while monotonic() < deadline:
        state = call("integrations.job", job=job)
        if state["status"] != "connecting":
            return state
        sleep(0.02)
    pytest.fail("Integration check did not finish")


def test_mcp_lazy_crud_discovery_and_shared_config(integrations, tmp_path):
    call, _, passwords = integrations
    fixture = tmp_path / "fixture.py"
    fixture.write_text(
        'from mcp.server.fastmcp import FastMCP\n'
        'mcp = FastMCP("fixture")\n'
        '@mcp.tool()\ndef echo(value: str) -> str: return value\n'
        'mcp.run(transport="stdio")\n', encoding="utf-8",
    )
    save_mcp_server(McpServerConfig(id="cli", transport="stdio", command=sys.executable,
                                    env={"plain": "résumé"}))
    assert call("mcp.read")[0]["hidden"]["legacy_environment"] == ["plain"]

    definition = {"id": "desktop", "transport": "stdio", "command": sys.executable,
                  "args": [str(fixture)], "env": {"MCP_FIXTURE_KEY": "fixture-secret-value"}}
    assert call("mcp.save", definition=definition, version="")["saved"]
    row = next(item for item in call("mcp.read") if item["id"] == "desktop")
    assert row["connection"]["status"] == "disabled"
    assert "fixture-secret-value" not in json.dumps(call("mcp.export"))
    assert "fixture-secret-value" not in default_mcp_config_path().read_text(encoding="utf-8")
    target = {"server": "desktop", "version": row["version"]}
    assert _finish(call, call("mcp.probe", **target)["job"])["status"] == "disabled"
    assert call("mcp.state", action="enable", **target)["saved"]
    with pytest.raises(ValueError, match="changed"):
        call("mcp.state", action="remove", **target)
    row = next(item for item in call("mcp.read") if item["id"] == "desktop")
    target = {**target, "version": row["version"]}
    status = _finish(call, call("mcp.probe", **target)["job"])
    assert status["status"] == "connected"
    assert status["verified_at"]
    assert [tool["name"] for tool in status["tools"]] == ["echo"]
    tools, warnings = discovered_mcp_tools(server_ids=["desktop"])
    assert not warnings and [tool.name for tool in tools] == ["mcp__desktop__echo"]
    assert call("mcp.state", action="disable", **target)["saved"]
    assert not discovered_mcp_tools(server_ids=["desktop"])[0]
    with pytest.raises(PermissionError, match="settings changed"):
        tools[0].call({"value": "hello"})
    row = next(item for item in call("mcp.read") if item["id"] == "desktop")
    assert call("mcp.state", action="remove", server="desktop", version=row["version"])["saved"]
    assert [server.id for server in load_mcp_servers()] == ["cli"]
    assert load_mcp_servers()[0].env == {"plain": "résumé"}
    assert not any(name.startswith("mcp.desktop.") for _, name in passwords)


@pytest.mark.parametrize("transport", ["streamable_http", "sse"])
def test_mcp_http_transports_verify_handshake(transport):
    import uvicorn
    from mcp.server.fastmcp import FastMCP

    mcp = FastMCP("fixture", host="127.0.0.1")

    @mcp.tool()
    def echo(value: str) -> str:
        return value

    app = mcp.streamable_http_app() if transport == "streamable_http" else mcp.sse_app()
    with socket.socket(socket.AF_INET) as listener:
        listener.bind(("127.0.0.1", 0))
        listener.listen()
        url = f"http://127.0.0.1:{listener.getsockname()[1]}/" + ("mcp" if transport == "streamable_http" else "sse")
        server = uvicorn.Server(uvicorn.Config(app, log_config=None, access_log=False, timeout_graceful_shutdown=1))
        thread = threading.Thread(target=server.run, kwargs={"sockets": [listener]}, daemon=True)
        thread.start()
        try:
            deadline = monotonic() + 5
            while not server.started and monotonic() < deadline:
                sleep(0.01)
            parsed = McpServerConfig(id="fixture", transport=transport, url=url, timeout_seconds=4)
            broken = McpServerConfig(id="broken", transport=transport, url=url + "/invalid", timeout_seconds=1)
            discovery = McpClient([broken, parsed]).discover()
            assert set(discovery["failures"]) == {"broken"}
            assert [item["qualified_name"] for item in discovery["tools"]] == ["mcp.fixture.echo"]
        finally:
            server.should_exit = True
            thread.join(timeout=6)
        assert not thread.is_alive()


@pytest.mark.parametrize(("source", "text"), [
    ("codex", '[mcp_servers.demo]\ncommand = "python"\nargs = ["server.py"]\nenabled = true\n'),
    ("claude", '{"mcpServers":{"demo":{"command":"python","args":["server.py"]}}}'),
    ("cursor", '{"mcpServers":{"demo":{"url":"https://example.test/sse","type":"sse"}}}'),
    ("mana", '[[servers]]\nid = "demo"\ntransport = "stdio"\ncommand = "python"\n'),
])
def test_mcp_import_is_disabled(integrations, source, text):
    call, _, _ = integrations
    prepared = call("mcp.import", source=source, text=text)
    assert prepared["servers"][0]["id"] == "demo"
    assert not call("mcp.read")
    assert call("mcp.importcommit", job=prepared["job"])["saved"]
    assert not load_mcp_servers(enabled_only=True)
    with pytest.raises(ValueError, match="expired"):
        call("mcp.importcommit", job=prepared["job"])


def test_invalid_import_and_stale_config_write_fail_closed(integrations):
    call, _, _ = integrations
    with pytest.raises(ValueError, match="unsupported"):
        call("mcp.import", source="codex", text='[mcp_servers.demo]\ncommand = "python"\ncwd = "/tmp"\n')
    assert not call("mcp.read")

    def add(index):
        save_mcp_server(McpServerConfig(id=f"server-{index}", transport="stdio", command="python"))

    with ThreadPoolExecutor(max_workers=5) as pool:
        list(pool.map(add, range(10)))
    assert len(load_mcp_servers()) == 10


def test_credential_migration_unavailable_storage_and_active_run(integrations, monkeypatch):
    call, runtime, passwords = integrations
    save_user_secrets({"OPENAI_API_KEY": "legacy-secret", "MANA_WEB_SEARCH_API_KEY": "legacy-search"})
    runtime._active["fixture"] = "active"
    with pytest.raises(WorkspaceBusyError):
        call("credentials.change", kind="provider", id="openai", value="fixture-new-secret")
    assert not passwords
    runtime._active.clear()
    assert call("credentials.change", kind="provider", id="openai", value="fixture-new-secret")["saved"]
    assert "legacy-secret" not in secrets_file().read_text()
    assert "legacy-search" in secrets_file().read_text()
    assert load_effective_settings()["OPENAI_API_KEY"] == "fixture-new-secret"
    assert "fixture-new-secret" not in json.dumps(call("credentials.read"))
    assert call("credentials.change", kind="external", id="billing", value="fixture-billing-key")["saved"]
    assert EnvironmentCredentialResolver().resolve("mana-secret://external.billing") == "fixture-billing-key"

    def unavailable():
        raise keys.CredentialStoreUnavailable("Credential store is locked.")

    monkeypatch.setattr(keys, "_backend", unavailable)
    with pytest.raises(ValueError, match="locked"):
        call("credentials.change", kind="web", id="search", value="reject-fixture-secret")
    assert "reject-fixture-secret" not in secrets_file().read_text()
    assert load_effective_settings()["OPENAI_API_KEY"] == ""
    provider = next(row for row in call("credentials.read")["rows"] if row["id"] == "openai")
    assert provider["status"] == "unavailable"


def test_managed_api_rotation_revocation_and_environment_precedence(integrations, monkeypatch):
    call, _, _ = integrations
    first, second = "A" * 43, "B" * 43
    assert api_token_authorized(None)
    assert call("credentials.api", action="generate", value=first) == {"saved": True}
    assert not api_token_authorized(None)
    assert not api_token_authorized(None, legacy_query=first)
    assert api_token_authorized(f"Bearer {first}")
    assert call("credentials.api", action="rotate", value=second) == {"saved": True}
    assert not api_token_authorized(f"Bearer {first}")
    assert api_token_authorized(f"Bearer {second}")
    assert call("credentials.api", action="revoke") == {"saved": True}
    assert not api_token_authorized(f"Bearer {second}")
    assert not api_token_authorized(None)
    monkeypatch.setenv("MANA_API_TOKEN", "deployment-token")
    assert api_token_authorized("Bearer deployment-token")
    assert api_token_authorized(None, legacy_query="deployment-token")
    with pytest.raises(ValueError, match="environment"):
        call("credentials.api", action="generate", value=first)


def test_github_connect_shared_source_refresh_and_disconnect(integrations, monkeypatch):
    call, _, _ = integrations
    def verify(client):
        assert client.token in {"first-pat", "named-pat"}
        return {"username": "mana-user", "name": "Mana", "scopes": None, "verified_at": "2026-12-11T00:00:00Z"}

    monkeypatch.setattr("mana_agent.search.github_provider.GitHubSearchProvider.verify_account", verify)
    assert call("github.connect", source="token", value="first-pat")["saved"]
    assert SearchConfig.from_env().github_token == "first-pat"
    assert call("github.read")["connection"]["account"]["username"] == "mana-user"
    assert "first-pat" not in json.dumps(call("github.read"))
    call("credentials.change", kind="external", id="github", value="named-pat")
    assert call("github.connect", source="reference", reference="mana-secret://external.github")["saved"]
    assert SearchConfig.from_env().github_token == "named-pat"
    assert call("github.disconnect")["saved"]
    assert SearchConfig.from_env().github_token == ""
    assert EnvironmentCredentialResolver().resolve("mana-secret://external.github") == "named-pat"


def test_github_rate_limit_does_not_save_draft(integrations, monkeypatch):
    call, _, _ = integrations

    def rate_limited(client):
        raise GitHubSearchError("GitHub rate limit reached.", status=429,
                                rate_limit=GitHubRateLimit(remaining=0, retry_after=5))

    monkeypatch.setattr("mana_agent.search.github_provider.GitHubSearchProvider.verify_account", rate_limited)
    reply = call("github.connect", source="token", value="unsaved-pat")
    assert reply == {"saved": False, "connection": {"status": "rate_limited",
                     "message": "GitHub rate limit reached.", "remaining": 0, "retry_after": 5, "reset_at": None}}
    assert SearchConfig.from_env().github_credential_source == "disabled"
    assert keys.key_state("MANA_GITHUB_TOKEN") == "absent"


def test_mcp_transport_diagnostics_drop_raw_remote_payload(integrations, tmp_path, caplog):
    import logging

    call, _, _ = integrations
    fixture = tmp_path / "broken.py"
    fixture.write_text('import os\nprint(os.environ["FIXTURE_KEY"], flush=True)\n', encoding="utf-8")
    definition = {"id": "broken", "transport": "stdio", "command": sys.executable,
                  "args": [str(fixture)], "env": {"FIXTURE_KEY": "unparseable-secret-sentinel"}}
    call("mcp.save", definition=definition, version="")
    row = call("mcp.read")[0]
    call("mcp.state", server="broken", version=row["version"], action="enable")
    row = call("mcp.read")[0]
    with caplog.at_level(logging.DEBUG):
        receipt = _finish(call, call("mcp.probe", server="broken", version=row["version"])["job"])
    assert receipt["status"] in {"failed", "timeout"}
    assert "unparseable-secret-sentinel" not in caplog.text
    assert "unparseable-secret-sentinel" not in json.dumps(receipt)


def test_configure_draft_merges_unrelated_desktop_change(integrations):
    from mana_agent.config.session import ConfigurationDraft
    from mana_agent.config.user_config import UserConfigError

    call, _, _ = integrations
    draft = ConfigurationDraft.load()
    call("credentials.change", kind="web", id="search", value="new-web-search-credential")
    draft.values["MANA_CONTEXT_COST_LOG_RETENTION_DAYS"] = 42
    draft.save()
    assert load_effective_settings()["MANA_WEB_SEARCH_API_KEY"] == "new-web-search-credential"

    concurrent = ConfigurationDraft.load()
    concurrent.set_secret("MANA_WEB_SEARCH_API_KEY", "stale-configure-key")
    call("credentials.change", kind="web", id="search", value="newer-web-search-credential")
    with pytest.raises(UserConfigError, match="Shared settings changed"):
        concurrent.save()
    assert load_effective_settings()["MANA_WEB_SEARCH_API_KEY"] == "newer-web-search-credential"
