from __future__ import annotations

import json

import pytest
from fastapi.testclient import TestClient

from mana_agent.analysis.models import AskResponseWithTrace
from mana_agent.mcp.client import ExceptionGroup, McpClient
from mana_agent.mcp.display import (
    extract_mcp_text_content,
    format_mcp_completion_message,
    format_mcp_result_preview,
    is_documentation_mcp_operation,
)
from mana_agent.mcp.tools import discovered_mcp_tools, mcp_model_tool_name
from mana_agent.mcp.config import McpConfigError, McpServerConfig, load_mcp_servers, load_mcp_token, parse_mcp_server_json, save_mcp_server, save_mcp_token
from mana_agent.mcp.server import protected_http_app
from mana_agent.transactional_actions.adapters import McpActionAdapter
from mana_agent.transactional_actions.models import PolicyOutcome
from mana_agent.transactional_actions.policy import ActionPolicy
from mana_agent.gateway.chat_gateway import AgentChatGateway
from mana_agent.multi_agent.core.types import QueueJob, QueueJobType
from mana_agent.multi_agent.tools.tool_manager import ToolsManager
from mana_agent.multi_agent.runtime.entry_router import EntryRouter, RouteDecision
from mana_agent.multi_agent.runtime.route_executor import RouteExecutionContext, RouteExecutor, available_tool_names
from mana_agent.services.ask_service import AskService
from mana_agent.commands.chat_cli import _explicit_mcp_server_request


def test_mcp_config_loads_servers_and_rejects_duplicate_ids(tmp_path):
    config = tmp_path / "mcp.toml"
    config.write_text('[[servers]]\nid = "local"\ntransport = "stdio"\ncommand = "python"\nargs = ["server.py"]\n', encoding="utf-8")
    servers = load_mcp_servers(config)
    assert servers[0].namespace == "mcp.local"
    with pytest.raises(McpConfigError, match="duplicate"):
        load_mcp_servers(config, [json.dumps({"id": "local", "transport": "stdio", "command": "other"})])


def test_mcp_config_rejects_invalid_inline_definition():
    with pytest.raises(McpConfigError, match="object"):
        parse_mcp_server_json("[]")
    with pytest.raises(McpConfigError, match="require command"):
        parse_mcp_server_json('{"id":"x","transport":"stdio"}')


def test_mcp_queue_job_uses_namespaced_tool(monkeypatch, tmp_path):
    monkeypatch.setenv("MANA_HOME", str(tmp_path))
    calls = []

    class FakeClient:
        def __init__(self, servers):
            assert servers == []
        def call_tool(self, name, args):
            calls.append((name, args))
            return {"ok": True, "server_id": "demo", "tool_name": "echo"}

    monkeypatch.setattr("mana_agent.multi_agent.tools.tool_manager.McpClient", FakeClient)
    manager = ToolsManager(tmp_path)
    job = QueueJob("job", "task", "agent", QueueJobType.MCP_TOOL, {"tool_name": "mcp.demo.echo", "args": {"value": 1}})
    result = manager.execute_job(job)
    assert result.ok is False
    assert result.result["error_code"] == "transactional_adapter_required"
    assert calls == []


def test_mcp_model_tool_name_is_openai_compatible():
    assert mcp_model_tool_name("context7", "query-docs") == "mcp__context7__query-docs"


def test_mcp_display_extracts_documentation_text_without_envelope_noise():
    result = {
        "ok": True,
        "content": [
            {
                "annotations": None,
                "meta": None,
                "text": (
                    "Available Libraries:\n\n"
                    "- Title: LangChain\n"
                    "- Context7-compatible library ID: /websites/langchain"
                ),
                "type": "text",
            }
        ],
        "duration_ms": 4718.15,
        "is_error": False,
        "server_id": "context7",
        "structured_content": None,
        "tool_name": "resolve-library-id",
        "transport": "stdio",
    }
    text = extract_mcp_text_content(result)
    assert "Available Libraries:" in text
    assert "LangChain" in text
    assert is_documentation_mcp_operation("resolve-library-id")
    assert is_documentation_mcp_operation("query-docs")
    assert not is_documentation_mcp_operation("authorize")

    message = format_mcp_completion_message(
        provider_id="context7",
        operation_name="resolve-library-id",
        result=result,
    )
    assert "mcp.context7.resolve-library-id" in message
    assert "Documentation (untrusted data):" in message
    assert "Available Libraries:" in message
    assert "```json" not in message
    assert '"annotations"' not in message
    assert "4718.15 ms" in message
    assert format_mcp_result_preview(result).startswith("Available Libraries:")


def test_mcp_display_falls_back_to_compact_json_without_text_content():
    result = {"ok": True, "server_id": "demo", "tool_name": "ping", "payload": {"status": "up"}}
    message = format_mcp_completion_message(
        provider_id="demo",
        operation_name="ping",
        result=result,
    )
    assert "Provider result (untrusted data):" in message
    assert "```json" in message
    assert '"status": "up"' in message


def test_mcp_client_reports_the_concrete_task_group_failure():
    async def fail() -> None:
        raise ExceptionGroup("transport", [ValueError("credential rejected")])

    with pytest.raises(RuntimeError, match="credential rejected"):
        McpClient._run(fail())


def test_mcp_transactional_adapter_requires_provider_success_for_verification():
    adapter = McpActionAdapter(
        provider_id="kaggle",
        tool_name="authorize",
        arguments={"request": "authorize this session"},
        invoke=lambda: {"ok": True, "server_id": "kaggle", "tool_name": "authorize"},
        parent_task_id="task-kaggle",
        actor="model_tool",
        originating_agent="ask_agent",
    )

    action = adapter.build_intent()
    result = adapter.execute(action)
    verification = adapter.verify(action, result)

    assert action.tool_name == "mcp"
    assert action.target_resources == ["mcp.kaggle.authorize"]
    assert verification.complete is True
    assert ActionPolicy().evaluate(action).outcome is PolicyOutcome.REQUIRE_APPROVAL


def test_mcp_transactional_adapter_reports_a_provider_failure_without_inventing_detail():
    adapter = McpActionAdapter(
        provider_id="kaggle",
        tool_name="start_competition_submission_upload",
        arguments={"request": {}},
        invoke=lambda: {"ok": False},
        parent_task_id="task-kaggle",
        actor="model_tool",
        originating_agent="ask_agent",
    )

    with pytest.raises(RuntimeError, match="ok=false without a diagnostic"):
        adapter.execute(adapter.build_intent())


def test_mcp_transactional_idempotency_is_scoped_to_the_durable_task():
    def build(parent_task_id: str) -> McpActionAdapter:
        return McpActionAdapter(
            provider_id="kaggle",
            tool_name="authorize",
            arguments={"request": {}},
            invoke=lambda: {"ok": True},
            parent_task_id=parent_task_id,
            actor="model_tool",
            originating_agent="ask_agent",
        )

    first_attempt = build("task-first")
    duplicate_in_first_attempt = build("task-first")
    fresh_attempt = build("task-fresh")

    assert first_attempt.idempotency_key == duplicate_in_first_attempt.idempotency_key
    assert first_attempt.idempotency_key != fresh_attempt.idempotency_key


def test_approved_mcp_action_rehydrates_only_its_exact_provider_tool(monkeypatch):
    adapter = McpActionAdapter(
        provider_id="kaggle",
        tool_name="authorize",
        arguments={"request": "authorize this session"},
        invoke=lambda: {"ok": True},
        parent_task_id="task-kaggle",
        actor="model_tool",
        originating_agent="ask_agent",
        server_revision="test-revision", tool_revision="tool-1",
    )
    action = adapter.build_intent()
    calls = []

    from mana_agent.llm.tools import ToolBinding
    from mana_agent.tool_runtime.registry import ToolRegistration

    registration = ToolRegistration("mcp__kaggle__authorize", "Authorize a session.", "mcp:kaggle",
                                    "mcp", "mcp", "external", {"type": "object"},
                                    revision="tool-1", trust="untrusted_external")

    def authorize(**arguments):
        calls.append(arguments)
        return {"ok": True, "tool_name": "authorize"}

    selected = ToolBinding.registered(name=registration.name, func=authorize, definition=registration,
        metadata={"mcp_provider_id": "kaggle", "mcp_tool_name": "authorize",
                  "mcp_server_revision": "test-revision", "mcp_tool_revision": "tool-1"})

    monkeypatch.setattr(
        "mana_agent.mcp.tools.discovered_mcp_tools",
        lambda *, server_ids: ([selected], []),
    )

    resumed = AgentChatGateway._mcp_adapter_for_stored_action(
        action,
        protected_context=adapter.protected_action_context(),
    )

    assert resumed.idempotency_key == action.idempotency_key
    assert resumed.execute(action)["ok"] is True
    assert calls == [{"request": "authorize this session"}]

    selected.metadata["mcp_server_revision"] = "changed"
    with pytest.raises(PermissionError, match="settings changed"):
        AgentChatGateway._mcp_adapter_for_stored_action(action, protected_context=adapter.protected_action_context())

    legacy = adapter.protected_action_context()
    del legacy["server_revision"]
    with pytest.raises(PermissionError, match="missing its server revision"):
        AgentChatGateway._mcp_adapter_for_stored_action(action, protected_context=legacy)


def test_explicit_mcp_discovery_uses_only_the_requested_configured_provider(monkeypatch, tmp_path):
    monkeypatch.setenv("MANA_HOME", str(tmp_path))
    save_mcp_server(McpServerConfig(id="context7", transport="stdio", command="context7"))
    save_mcp_server(McpServerConfig(id="unrelated", transport="stdio", command="unrelated"))
    captured = []

    class FakeClient:
        def __init__(self, servers):
            captured.extend(server.id for server in servers)

        def discover(self):
            return {"tools": []}

    monkeypatch.setattr("mana_agent.mcp.tools.McpClient", FakeClient)
    tools, warnings = discovered_mcp_tools(server_ids=["context7"])

    assert tools == []
    assert warnings == []
    assert captured == ["context7"]


def test_mcp_stdio_discovers_calls_tool_and_reads_resource(tmp_path):
    server = tmp_path / "server.py"
    server.write_text(
        """
from mcp.server.fastmcp import FastMCP
mcp = FastMCP("fixture")
@mcp.tool()
def echo(value: str) -> str:
    return value
@mcp.resource("fixture://status")
def status() -> str:
    return "ready"
mcp.run(transport="stdio")
""",
        encoding="utf-8",
    )
    config = McpServerConfig(id="fixture", transport="stdio", command=str(__import__("sys").executable), args=[str(server)])
    client = McpClient([config])
    discovery = client.discover()
    assert discovery["tools"][0]["qualified_name"] == "mcp.fixture.echo"
    assert client.call_tool("mcp.fixture.echo", {"value": "ok"})["ok"] is True
    assert client.read_resource("fixture", "fixture://status")["ok"] is True


def test_mcp_http_requires_bearer_token(tmp_path):
    client = TestClient(protected_http_app(repo_root=tmp_path, token="secret"))
    assert client.post("/mcp", json={}).status_code == 401
    assert client.post("/mcp", headers={"Authorization": "Bearer secret"}, json={}).status_code != 401



@pytest.fixture
def secure_mcp_store(monkeypatch):
    from mana_agent.config import provider_credentials

    values = {}

    class Backend:
        def get_password(self, service, name):
            return values.get((service, name))

        def set_password(self, service, name, value):
            values[service, name] = value

        def delete_password(self, service, name):
            del values[service, name]

    monkeypatch.setattr(provider_credentials, "_backend", Backend)


def test_mcp_token_is_stored_outside_server_config(monkeypatch, tmp_path, secure_mcp_store):
    monkeypatch.setenv("MANA_HOME", str(tmp_path))
    save_mcp_token("remote", "secret-value")
    config = McpServerConfig(id="remote", transport="streamable_http", url="https://example.test/mcp")
    assert config.resolved_headers()["Authorization"] == "Bearer secret-value"
    assert "secret-value" not in config.model_dump_json()


def test_mcp_stored_token_replaces_case_variant_authorization_header(monkeypatch, tmp_path, secure_mcp_store):
    monkeypatch.setenv("MANA_HOME", str(tmp_path))
    save_mcp_token("kaggle", "stored-token")
    config = McpServerConfig(
        id="kaggle",
        transport="streamable_http",
        url="https://www.kaggle.com/mcp",
        headers={"authorization": "Bearer <YOUR_TOKEN>"},
    )

    headers = config.resolved_headers()

    assert headers == {"Authorization": "Bearer stored-token"}


def test_context7_stdio_receives_its_stored_token(monkeypatch, tmp_path, secure_mcp_store):
    monkeypatch.setenv("MANA_HOME", str(tmp_path))
    save_mcp_token("context7", "ctx7-token")
    config = McpServerConfig(id="context7", transport="stdio", command="npx")
    assert config.resolved_env()["CONTEXT7_API_KEY"] == "ctx7-token"


def test_mcp_server_registration_persists_a_chat_usable_definition(monkeypatch, tmp_path):
    monkeypatch.setenv("MANA_HOME", str(tmp_path))
    path = save_mcp_server(McpServerConfig(id="demo", transport="stdio", command="python", args=["server.py"]))
    assert path.exists()
    assert load_mcp_servers()[0].id == "demo"


def test_mcp_server_registration_can_replace_a_provider(monkeypatch, tmp_path):
    monkeypatch.setenv("MANA_HOME", str(tmp_path))
    save_mcp_server(McpServerConfig(id="demo", transport="stdio", command="python"))
    save_mcp_server(
        McpServerConfig(id="demo", transport="streamable_http", url="https://example.test/mcp"),
        replace=True,
    )
    servers = load_mcp_servers()
    assert len(servers) == 1
    assert servers[0].transport == "streamable_http"


def test_mcp_token_set_interactively_selects_configured_server(monkeypatch, tmp_path, secure_mcp_store):
    monkeypatch.setenv("MANA_HOME", str(tmp_path))
    save_mcp_server(McpServerConfig(id="first", transport="stdio", command="python"))
    save_mcp_server(McpServerConfig(id="second", transport="stdio", command="python"))
    monkeypatch.setattr("mana_agent.tui.menu.select_option", lambda **kwargs: "second")
    from mana_agent.commands.cli_internal import mcp_token_set_command
    mcp_token_set_command(server_id=None, token="token-value")
    assert load_mcp_token("second") == "token-value"


def test_explicit_mcp_provider_blocks_web_search_substitution(monkeypatch, tmp_path):
    monkeypatch.setenv("MANA_HOME", str(tmp_path))
    save_mcp_server(McpServerConfig(id="context7", transport="stdio", command="python"))
    assert AskService._requested_mcp_server("Use Context7 for this") == "context7"
    executor = RouteExecutor(router=EntryRouter(llm=object()), store=None, qna_chain=None)
    decision = RouteDecision(kind="web_search", confidence=1.0, reason="wrong route")
    context = RouteExecutionContext(question="use Context7", index_dir=None, required_mcp_server="context7")
    assert "explicitly required MCP provider" in str(executor._validate(decision, context))


def test_route_executor_passes_required_mcp_provider_to_ask_agent():
    calls = []

    class RecordingAskAgent:
        def run(self, **kwargs):
            calls.append(kwargs)
            return AskResponseWithTrace(answer="ok", sources=[])

    executor = RouteExecutor(
        router=EntryRouter(llm=object()),
        store=None,
        qna_chain=None,
        ask_agent=RecordingAskAgent(),
    )
    executor._run_agent_single(
        RouteExecutionContext(
            question="Use Context7",
            index_dir=None,
            required_mcp_server="context7",
        )
    )

    assert calls == [{
        "question": "Use Context7",
        "index_dir": None,
        "k": 8,
        "max_steps": 6,
        "timeout_seconds": 30,
        "callbacks": None,
        "required_mcp_server": "context7",
    }]


def test_router_tool_context_includes_only_explicitly_required_mcp_tools(monkeypatch):
    calls = []

    def _discovered_tool_names(*, server_ids=None):
        calls.append(server_ids)
        return ["mcp__context7__query-docs"]

    monkeypatch.setattr(
        "mana_agent.multi_agent.runtime.route_executor.discovered_mcp_tool_names",
        _discovered_tool_names,
    )

    names = available_tool_names(required_mcp_server="context7")

    assert "mcp__context7__query-docs" in names
    assert calls == [["context7"]]


def test_chat_fast_path_detects_explicit_mcp_provider():
    class AskServiceStub:
        @staticmethod
        def _requested_mcp_server(question):
            return "context7" if "Context7" in question else None

    assert _explicit_mcp_server_request(ask_service=AskServiceStub(), question="use Context7") == "context7"
