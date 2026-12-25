import asyncio
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
import json

import pytest

from mana_agent.llm.tools import ToolBinding, tool_specification
from mana_agent.tool_runtime import ToolRegistration, ToolRegistry
from mana_agent.tool_runtime.gateway import ToolAdmissionError, ToolCallGate, indexed_bindings
from mana_agent.tool_runtime.providers import builtin_tools, public_tool_rows


def definition(name="fixture.inspect", **changes):
    return replace(ToolRegistration(
        name, "Inspect fixture evidence.", "fixture", "evidence",
        "fixture_read", "read_only", {"type": "object", "additionalProperties": False},
        surfaces=frozenset({"chat_catalog"}),
    ), **changes)


def test_manifest_is_lazy_and_schema_cannot_modify_a_published_definition():
    calls = []

    def schema():
        calls.append("materialized")
        return {"type": "object", "properties": {"path": {"type": "string"}}}

    item = definition(schema=schema, aliases=("inspect_fixture",))
    snapshot = ToolRegistry([item]).snapshot()
    assert snapshot.search("fixture evidence") == (item,)
    assert snapshot.scope(names=["inspect_fixture"]).describe("fixture_inspect")["effect"] == "read_only"
    assert calls == []

    projected = item.input_schema()
    projected["properties"].clear()
    assert item.input_schema()["properties"] == {"path": {"type": "string"}}
    snapshot.validate("inspect_fixture", {"path": "README.md"})
    assert calls == ["materialized"]

    source = {"type": "object", "properties": {"q": {"type": "integer"}}}
    item = definition(schema=source)
    source["properties"].clear()
    assert item.input_schema()["properties"] == {"q": {"type": "integer"}}


def test_registry_refresh_is_atomic_for_concurrent_readers():
    original = definition()
    registry = ToolRegistry([original])
    previous = registry.snapshot()
    with pytest.raises(ValueError, match="Conflicting"):
        registry.register(definition("fixture_inspect", provider="external"))
    with pytest.raises(ValueError, match="new registration revision"):
        registry.refresh("fixture", [replace(original, description="Changed")], expected_generation=0)

    updated = replace(original, revision="2")
    with ThreadPoolExecutor(max_workers=4) as pool:
        reads = [pool.submit(lambda: registry.snapshot().resolve("fixture.inspect")) for _ in range(24)]
        published = registry.refresh("fixture", [updated], expected_generation=0)
        assert all(read.result().revision in {"1", "2"} for read in reads)
    assert previous.resolve("fixture.inspect") is original
    assert published.resolve("fixture.inspect") is updated
    with pytest.raises(ValueError, match="changed"):
        registry.invalidate("fixture", expected_generation=0)
    assert registry.invalidate("fixture", expected_generation=published.generation).list() == ()


def test_native_policy_model_and_public_manifest_have_one_registration():
    from mana_agent.multi_agent.tools.operation_policy import builtin_policy
    from mana_agent.tools.catalog import list_auto_chat_tools

    registration = builtin_tools().resolve("read_file")
    binding = ToolBinding.registered(name=registration.name, func=lambda **_: {}, surface="chat")
    model = tool_specification(binding)
    assert model["description"] == registration.description
    assert model["parameters"] == registration.input_schema("chat")
    assert builtin_policy("read_file") == registration.policy()
    assert next(item for item in list_auto_chat_tools() if item.name == "read_file").category == registration.category
    public = next(item for item in public_tool_rows() if item["name"] == "read_file")
    assert public["id"] == registration.identity
    assert "schema" not in public and "handler" not in public


def test_one_provider_registration_supplies_each_projection(monkeypatch):
    from mana_agent.multi_agent.tools.operation_policy import builtin_policy
    from mana_agent.tool_runtime import providers
    from mana_agent.tools.catalog import list_auto_chat_tools

    item = definition()
    providers_snapshot = ToolRegistry([item]).snapshot()
    monkeypatch.setattr(providers, "builtin_tools", lambda: providers_snapshot)
    binding = ToolBinding.registered(name=item.name, func=lambda: {"ok": True})
    assert tool_specification(binding)["parameters"] == item.input_schema()
    assert builtin_policy(item.name) == item.policy()
    catalog = list_auto_chat_tools(include_mcp_discovery=False)
    assert next(row for row in catalog if row.name == "fixture_inspect").description == item.description
    assert next(row for row in public_tool_rows() if row["name"] == item.name)["id"] == item.identity


def test_shared_admission_rejects_unscoped_calls_and_normalized_collisions(tmp_path):
    from mana_agent.observability.events import EventType, FailureCategory, telemetry_scope

    calls = []
    item = definition(aliases=("inspect_fixture",))

    def handler():
        calls.append("called")
        return {"ok": True, "value": 42}

    binding = ToolBinding.registered(name=item.name, definition=item, func=handler)
    conflicting = ToolBinding.registered(name="fixture_inspect", definition=item, func=handler)
    with pytest.raises(ToolAdmissionError, match="Conflicting"):
        indexed_bindings([binding, conflicting])
    gate = ToolCallGate(root=tmp_path, tools={binding.name: binding}, task_id="fixture")
    events = []
    with telemetry_scope(events.append, trace_id="fixture-turn"), pytest.raises(ToolAdmissionError, match="host-admitted"):
        gate.invoke(binding.name, {}, call_id="denied")
    assert calls == []
    rejected, = events
    assert rejected.event_type == EventType.TOOL_ADMISSION_REJECTED
    assert rejected.failure == FailureCategory.PERMISSION_DENIED
    assert rejected.task_id == "fixture" and rejected.action_id == "denied"

    gate = ToolCallGate(root=tmp_path, tools={binding.name: binding}, task_id="fixture", allow_local=True)
    assert json.loads(gate.invoke("inspect_fixture", {}, call_id="allowed"))["value"] == 42
    assert calls == ["called"]


@pytest.mark.parametrize("effect", ["unknown", "unclassified"])
def test_missing_effect_classification_denies_the_handler(tmp_path, effect):
    item = definition(effect=effect)
    binding = ToolBinding.registered(name=item.name, definition=item, func=lambda: pytest.fail("Unclassified tool ran"))
    gate = ToolCallGate(root=tmp_path, tools={binding.name: binding}, task_id="fixture", allow_local=True)
    with pytest.raises(ToolAdmissionError, match="no scoped registration"):
        gate.invoke(binding.name, {}, call_id="denied")


def test_async_uses_the_same_admission_and_invocation_mode(tmp_path):
    from mana_agent.multi_agent.agents.tool_runner_agent import current_operation

    async def handler():
        return {"ok": True, "mode": current_operation().request.invocation_mode}

    item = definition()
    binding = ToolBinding.registered(name=item.name, definition=item, coroutine=handler)
    gate = ToolCallGate(root=tmp_path, tools={binding.name: binding}, task_id="fixture", allow_local=True)
    result = asyncio.run(gate.invoke_async(binding.name, {}, call_id="async"))
    assert json.loads(result)["mode"] == "async"


def test_public_manifest_does_not_connect_to_mcp(monkeypatch):
    from mana_agent.mcp.client import McpClient
    from mana_agent.tools.catalog import list_auto_chat_tools

    def unexpected(*args, **kwargs):
        pytest.fail("Displaying registration metadata must not connect to MCP")

    monkeypatch.setattr(McpClient, "discover", unexpected)
    assert public_tool_rows()
    assert list_auto_chat_tools(include_mcp_discovery=False)


def test_native_read_and_mcp_share_admission_with_exact_transaction_authority(monkeypatch, tmp_path):
    from mana_agent.multi_agent.agents.tool_runner_agent import current_operation
    from mana_agent.mcp.config import McpServerConfig
    from mana_agent.mcp import tools
    from mana_agent.transactional_actions.adapters import ActionInvalidatedError, McpActionAdapter
    from mana_agent.transactional_actions.gateway import ApprovalRequired
    from mana_agent.transactional_actions.runtime import default_action_gateway

    server = McpServerConfig(id="runtime-test", transport="stdio", command="fixture-provider")
    discoveries = []
    invocations = []
    task_id = "mixed-native-mcp"

    class Client:
        def __init__(self, servers):
            assert [item.id for item in servers] == [server.id]

        def discover(self):
            discoveries.append("discovery")
            return {"tools": [{"server_id": server.id, "name": "echo", "description": "", "input_schema": {}}]}

        def call_registered_tool(self, *args, **kwargs):
            request = current_operation().request
            assert request.task_id == task_id
            assert request.registration_revision == kwargs["expected_revision"]
            invocations.append(args)
            return {"ok": True, "provider": "fixture"}

    monkeypatch.setenv("MANA_HOME", str(tmp_path / "mana-home"))
    monkeypatch.setattr(tools, "load_mcp_servers", lambda **kwargs: [server])
    monkeypatch.setattr(tools, "McpClient", Client)
    tools.invalidate_mcp_provider(server.id)
    first, warnings = tools.discovered_mcp_tools(server_ids=[server.id])
    second, _ = tools.discovered_mcp_tools(server_ids=[server.id])
    assert not warnings and discoveries == ["discovery"]
    assert first[0].registration is second[0].registration
    mcp = first[0]
    with pytest.raises(ActionInvalidatedError, match="exact approved provider"):
        mcp.call({})
    assert invocations == []

    (tmp_path / "known.txt").write_text("known file evidence", encoding="utf-8")

    def read(path, **kwargs):
        assert current_operation().request.task_id == task_id
        return {"ok": True, "content": (tmp_path / path).read_text(encoding="utf-8")}

    native = ToolBinding.registered(name="read_file", func=read, surface="chat")
    gate = ToolCallGate(root=tmp_path, tools=indexed_bindings([native, mcp]), task_id=task_id, allow_local=True)
    assert json.loads(gate.invoke(native.name, {"path": "known.txt"}, call_id="first"))["content"] == "known file evidence"
    transaction = default_action_gateway(tmp_path, enable_human_inbox=False)
    adapter = McpActionAdapter(
        provider_id=server.id, tool_name="echo", arguments={}, parent_task_id=task_id,
        actor="model_tool", originating_agent="ask_agent", server_revision=server.fingerprint,
        tool_revision=mcp.registration.revision, invoke=lambda: gate.invoke(mcp.name, {}, call_id="second"),
    )
    with pytest.raises(ApprovalRequired) as pending:
        transaction.execute(adapter)
    assert invocations == []
    grant = transaction.approvals.issue(pending.value.action, approved_by="fixture-reviewer")
    result = transaction.execute(adapter, approval_id=grant.approval_id)
    assert result.result["provider"] == "fixture"

    revised = McpActionAdapter(
        provider_id=server.id, tool_name="echo", arguments={}, parent_task_id=task_id,
        actor="model_tool", originating_agent="ask_agent", server_revision=server.fingerprint,
        tool_revision="new-schema", invoke=lambda: pytest.fail("Logical action was already committed"),
    )
    assert revised.idempotency_key == adapter.idempotency_key
    with pytest.raises(ValueError, match="materially different action"):
        transaction.execute(revised)
    assert len(invocations) == 1
    tools.invalidate_mcp_provider(server.id)


def test_http_manifest_uses_the_same_rows_and_requires_api_authority(monkeypatch):
    from fastapi.testclient import TestClient

    from mana_agent.api.app import create_app

    monkeypatch.setenv("MANA_API_TOKEN", "fixture-catalog-token")
    client = TestClient(create_app())
    assert client.get("/api/v1/tools").status_code == 401
    response = client.get("/api/v1/tools", headers={"Authorization": "Bearer fixture-catalog-token"})
    assert response.status_code == 200
    assert response.json() == public_tool_rows()
    assert "fixture-catalog-token" not in response.text
