"""Exercise actual mode admission, native loop, filesystem and verification with offline providers."""
import json
import sys
from pathlib import Path
from time import perf_counter

import pytest

from mana_agent.approval.policy import set_approval_mode
from mana_agent.coding.facade import UnifiedCodingAgentFacade
from mana_agent.coding.internal_engine import InternalCodingEngine
from mana_agent.coding.models import CODING_RESULT_TOOL, ISOLATED_CHECK_TOOL
from mana_agent.coding.read_share import SharedReadCache
from mana_agent.llm.types import ModelResponse
from mana_agent.multi_agent.registry.agent_registry import AgentRegistry

# Pytest prepends this file's directory, not tests/gateway, so sibling gateway
# fixtures are otherwise invisible when evals are collected on their own.
_GATEWAY_TESTS = Path(__file__).resolve().parents[1] / "gateway"
if str(_GATEWAY_TESTS) not in sys.path:
    sys.path.insert(0, str(_GATEWAY_TESTS))

from test_debug_plan_mode_contract import mode_gateway as mode_gateway, main_review, workflow_choice
from test_multidimensional_broadcast import _approve_if_needed, _flags


@pytest.mark.parametrize("mode", ["disabled", "adaptive", "full"])
@pytest.mark.parametrize("case", ["known", "unknown", "blocked", "route"])
def test_measured_gateway(mode_gateway, monkeypatch, mode, case, record_property):
    gateway, workflow = mode_gateway
    set_approval_mode("full_access")
    _flags(monkeypatch, MANA_ADAPTIVE_MULTI_AGENT_ENABLED=mode != "disabled",
           MANA_AGENT_BROADCAST_ENABLED=mode != "disabled", MANA_AGENT_CONSULTATION_ENABLED=mode == "full",
           MANA_CODING_SLOTS=4, MANA_TOOLS_MODEL_SLOTS=8)
    gateway._execution_registry = AgentRegistry(default_main_agent_id="main")
    source = gateway.root / "app.py"
    before, after = "PREFIX = '/v1'\\n", "PREFIX = '/api'\\n"
    source.write_text(before)
    (gateway.root / "check.py").write_text("from app import PREFIX\\nassert PREFIX == '/api'\\n")
    calls, selections, mutations, checks = [], [], [], []
    started = perf_counter()

    class Main:
        provider, model = "offline-fixture", "supervisor"

        def decide_sync(self, messages, schema):
            calls.append(("main", perf_counter()))
            payload = json.loads(messages[-1].content)
            return main_review(payload, "FINALIZE" if payload["point"] == "completion" else "CONTINUE")

    class Peer:
        def decide_sync(self, messages, schema):
            calls.append(("peer", perf_counter()))
            return {"hypothesis": "The route prefix is stale.", "falsification": "PREFIX equals /api.",
                    "proposed_change": "Update PREFIX in app.py."}

    class Coder:
        def with_tools(self, tools):
            self.names = {entry["function"]["name"] for entry in tools}
            return self

        async def generate(self, messages, *, continuation):
            calls.append(("coding", perf_counter()))
            results = [json.loads(m.content) for m in messages if m.role == "tool"]
            if source.read_text() == after and not mutations:
                mutations.append(perf_counter() - started)
            if len(selections) >= 10:
                raise AssertionError("fixture exceeded decision bound")
            if any(item.get("passed") is True for item in results):
                checks.append(perf_counter() - started)
                name, args = CODING_RESULT_TOOL, {"disposition": "complete", "summary": "Verified prefix."}
            elif case == "blocked":
                name, args = CODING_RESULT_TOOL, {"disposition": "blocked", "summary": "Missing upstream contract.",
                                                "blocker_kind": "repository"}
            elif mutations:
                name, args = ISOLATED_CHECK_TOOL, {"argv": [sys.executable, "check.py"]}
            elif case == "unknown" and not selections:
                name, args = "repo_search", {"query": "PREFIX =", "paths": ["."], "glob": "*.py"}
            elif case == "route" and not selections:
                name, args = "read_file", {"path": "app.py"}
            elif case == "route" and "consult_peer" in self.names and "consult_peer" not in selections:
                name, args = "consult_peer", {"question": "Why does /api fail?", "goal": "Resolve 404",
                                               "missing_fact": "route prefix", "wait_for_first": True}
            else:
                name, args = "write_file", {"path": "app.py", "content": after}
            selections.append(name)
            return ModelResponse(tool_calls=[{"id": f"step-{len(selections)}", "name": name, "args": args}])

    workflow.main_model = Main
    monkeypatch.setattr(workflow, "_advisory_model", lambda *args: Peer())
    gateway._coding_agent = UnifiedCodingAgentFacade(
        repo_root=gateway.root, default_mode="internal",
        internal_engine=InternalCodingEngine(llm_client=Coder(), programmatic_tool_calling_enabled=False))
    goal = "Fix the route prefix to /api and verify."
    if case == "known":
        goal += " app.py contains " + before
    result = workflow.start("session", goal, mode="debug", repair=True, workflow=workflow_choice(mode="debug"))
    result = _approve_if_needed(workflow, result)
    reads_before_edit = 0
    for name in selections:
        if name in {"write_file", "apply_patch"}:
            break
        if name in {"read_file", "repo_search", "list_files", "find_symbols", "investigate_repository"}:
            reads_before_edit += 1
    profile = {"disabled": "B", "adaptive": "C", "full": "E"}.get(mode, mode)
    row = dict(profile=profile, case=case, mode=mode, status=result.status, elapsed=perf_counter() - started,
               first_observed_edit=next(iter(mutations), None), verified_at=next(iter(checks), None),
               calls=len(calls), peer_calls=sum(role == "peer" for role, _ in calls),
               coding_calls=sum(role == "coding" for role, _ in calls),
               main_calls=sum(role == "main" for role, _ in calls),
               tool_calls=len(selections), reads_before_edit=reads_before_edit,
               duplicate_reads=max(0, selections.count("read_file") - len({item for item in selections if item == "read_file"})),
               selections=selections,
               solved=result.status == "success" and bool(checks) and source.read_text() == after,
               scripted_offline=True)
    record_property("broadcast_sample", json.dumps(row))
    print(json.dumps(row))
    if case == "blocked":
        assert not row["solved"] and not mutations
    else:
        assert row["solved"], result.message
    if case == "known":
        assert row["peer_calls"] == 0 and selections[0] == "write_file"
    if case == "route" and mode == "full":
        assert row["peer_calls"] >= 1


def test_shared_reads_reuse_identical_revision():
    cache = SharedReadCache()
    calls = {"count": 0}

    def runner():
        calls["count"] += 1
        return {"ok": True, "content": "print(1)"}

    key = cache.key(name="read_file", arguments={"path": "app.py"}, scope="app.py",
                    authorization="repository_read", worktree="/repo", revision="abc")
    first = cache.reuse_or_run(key, runner)
    second = cache.reuse_or_run(key, runner)
    assert first["ok"] is True
    assert second.get("shared_read") is True
    assert calls["count"] == 1
    cache.invalidate(worktree="/repo", paths=["app.py"])
    third = cache.reuse_or_run(key, runner)
    assert calls["count"] == 2
    assert third["ok"] is True
