from __future__ import annotations

import asyncio
import json
from types import SimpleNamespace

import pytest

from mana_agent.coding.adaptive import validate_adaptive_group
from mana_agent.coding.evidence_tools import (
    CodingEvidenceTools, EVIDENCE_CREATE, EVIDENCE_READ, EVIDENCE_UPDATE, INTEGRATE, INVESTIGATE,
)
from mana_agent.context_cost.artifact_store import ContextArtifactStore
from mana_agent.integrations.codex.backend import CodexCodingBackend
from mana_agent.repository_evidence.observations import read_source
from mana_agent.services.activity_context import ActivityContext, activity_scope


@pytest.fixture
def scoped_reader(tmp_path):
    task = SimpleNamespace(mode_workflow={}, coding_assignment={"allowed_scope": ["src"]},
                           primary_repository_id="repo", allowed_tools=[], forbidden_tools=[])
    calls = []
    refs = {}
    remaining = [1]

    def dispatch(name, args, *, call_id):
        calls.append((name, args, call_id))
        ref = {"evidence_id": f"read-{len(calls)}", "revision": 1}
        refs[ref["evidence_id"]] = SimpleNamespace(usable=True, sources=[
            SimpleNamespace(path=args.get("path"), excerpt="observed", start_line=1, end_line=1),
        ])
        return {"ok": True, "repository_evidence_refs": [ref]}

    knowledge = SimpleNamespace(get=lambda ref: refs[ref.evidence_id], query=lambda query: query.model_dump())
    board = SimpleNamespace(get_task=lambda _: task, evidence_board=lambda **_: knowledge,
                            update_task=lambda _, **fields: vars(task).update(fields))
    tools = CodingEvidenceTools(board, "coding", tmp_path, dispatch=dispatch,
        remaining=lambda: remaining[0], charge=lambda: remaining.__setitem__(0, remaining[0] - 1))
    with activity_scope(ActivityContext(conversation_id="session", execution_id="turn", task_id="coding")):
        yield tools, task, calls, refs, remaining


def investigate(tools, *requests, call_id="select"):
    return tools.invoke(INVESTIGATE, {"objective": "Confirm handler behavior", "paths": ["src"],
                                    "requests": list(requests)}, call_id=call_id)


def test_batch_budget_is_atomic_and_cached_excerpt_survives_a_new_invocation(scoped_reader):
    tools, task, calls, refs, remaining = scoped_reader
    handler = {"tool": "read_file", "path": "src/handler.py"}
    search = {"tool": "repo_search", "paths": ["src"], "query": "handler"}
    failed = investigate(tools, handler, search)
    assert failed["error_code"] == "BUDGET_EXCEEDED"
    assert failed["remaining"] == 1 and remaining == [1] and calls == []

    assert investigate(tools, handler, call_id="narrow")["ok"]
    reopened = CodingEvidenceTools(tools.taskboard, tools.task_id, tools.root, dispatch=tools.dispatch,
                                   remaining=tools.remaining, charge=tools.charge)
    reused = investigate(reopened, handler, call_id="resume")
    assert reused["ok"] and reused["remaining"] == 0
    assert reused["observations"][0]["result"]["content"] == "observed"
    assert reused["observations"][0]["reused"]
    assert task.mode_workflow["coding_investigation"]["objective"] == "Confirm handler behavior"
    assert len(calls) == 1

    refs["read-1"].usable = False
    assert investigate(reopened, handler)["error_code"] == "BUDGET_EXCEEDED"
    assert len(calls) == 1


@pytest.mark.parametrize("path", [".", "src/.env", "src/../README.md", "README.md"])
def test_invalid_target_rejects_whole_batch(scoped_reader, path):
    tools, _, calls, _, remaining = scoped_reader
    with pytest.raises((ValueError, PermissionError)):
        investigate(tools, {"tool": "read_file", "path": "src/handler.py"}, {"tool": "read_file", "path": path})
    assert remaining == [1] and calls == []


def test_known_file_rejects_investigation(scoped_reader, tmp_path, monkeypatch):
    monkeypatch.setenv("MANA_HOME", str(tmp_path / "mana-home"))
    tools, task, calls, _, remaining = scoped_reader
    (tmp_path / "src").mkdir()
    (tmp_path / "src" / "handler.py").write_text("def handler():\n    return 1\n")
    task.coding_assignment["allowed_scope"] = ["src"]
    rejected = tools.invoke(INVESTIGATE, {"objective": "Confirm handler behavior", "paths": ["src/handler.py"],
                                         "requests": [{"tool": "read_file", "path": "src/handler.py"}]},
                            call_id="known")
    assert rejected["error_code"] == "EVIDENCE_ALREADY_CURRENT"
    nested = investigate(tools, {"tool": "read_file", "path": "src/handler.py"})
    assert nested["error_code"] == "EVIDENCE_ALREADY_CURRENT"
    assert calls == [] and remaining == [1]


def test_investigation_reuses_current_tool_artifact_without_legacy_references(scoped_reader, tmp_path, monkeypatch):
    tools, _, _, _, remaining = scoped_reader
    monkeypatch.setenv("MANA_HOME", str(tmp_path / "mana-home"))
    (tmp_path / "src").mkdir()
    handler = tmp_path / "src/handler.py"
    handler.write_text("def handler():\n    return 1\n")
    calls = []
    remaining[0] = 2

    def dispatch(name, args, *, call_id):
        calls.append(name)
        if name == "repo_search":
            return {"ok": True, "matches": []}
        result = read_source(tmp_path, args["path"], start_line=args["start_line"])
        reference = ContextArtifactStore().put(result, session_id="session", repository_id="repo",
                                               workspace_id="checkout", content_type="execution/result")
        return {**result, "artifact_ref": reference.artifact_id, "repository_evidence_refs": []}

    def legacy_board(**kwargs):
        pytest.fail("Current file evidence should not open the Evidence Board")

    tools.dispatch = dispatch
    tools.workspace_id = lambda: "checkout"
    tools.taskboard.evidence_board = legacy_board
    read = {"tool": "read_file", "path": "src/handler.py"}
    assert investigate(tools, read, {"tool": "repo_search", "query": "handler", "paths": ["src"]})["ok"]
    assert calls == ["read_file", "repo_search"]

    reopened = CodingEvidenceTools(tools.taskboard, tools.task_id, tools.root, dispatch=dispatch,
                                   remaining=tools.remaining, charge=tools.charge, workspace_id=tools.workspace_id)
    reused = investigate(reopened, read, call_id="reused")
    observation, = reused["observations"]
    assert observation["reused"] and "return 1" in observation["result"]["content"]
    assert calls == ["read_file", "repo_search"]
    handler.write_text("def handler():\n    return 2\n")
    assert investigate(reopened, read, call_id="drift")["error_code"] == "EVIDENCE_ALREADY_CURRENT"
    assert calls == ["read_file", "repo_search"]


def test_investigation_cannot_be_called_from_hosted_program():
    validated, rejection, call_id = validate_adaptive_group(
        [{"id": "compound", "name": INVESTIGATE, "args": {},
          "caller": {"type": "program", "caller_id": "hosted"}}],
        None, {INVESTIGATE},
    )
    assert not validated
    assert rejection[0] == "INVALID_TOOL_CALLER"
    assert call_id == "compound"


def test_recovery_rejects_an_unfocused_inspection_and_keeps_other_calls():
    edit = {"id": "edit", "name": "write_file", "args": {"path": "app.py", "content": "fixed\n"}}
    check = {"id": "read", "name": "read_file", "args": {"path": "dependency.py", "evidence_need": "  "}}
    offered = {"read_file", "write_file"}

    validated, rejection, call_id = validate_adaptive_group(
        [edit, check], None, offered, require_focused_inspection=True, allow_partial_inspection=True,
    )
    assert not rejection and call_id is None
    assert "inspection_rejection" not in validated[0]
    assert validated[1]["inspection_rejection"]["error_code"] == "FOCUSED_INSPECTION_REQUIRED"
    assert validated[1]["inspection_rejection"]["executed"] == 0

    check["args"]["evidence_need"] = "Confirm the input consumed by the edit in app.py."
    validated, rejection, call_id = validate_adaptive_group(
        [check], None, offered, require_focused_inspection=True,
    )
    assert not rejection and call_id is None
    assert validated[0]["args"] == {"path": "dependency.py"}
    assert validated[0]["evidence_need"] == check["args"]["evidence_need"]

    validated, rejection, call_id = validate_adaptive_group(
        [edit, check], None, offered, unauthorized_names=frozenset({"read_file"}),
        require_focused_inspection=True, allow_partial_inspection=True,
    )
    assert not validated
    assert rejection[0] == "TOOL_NOT_AUTHORIZED"
    assert call_id == "read"


def test_recovery_evidence_reference_must_name_a_settled_call():
    arguments = {"path": "dependency.py", "evidence_need": "Check who owns the default before editing app.py."}
    call = {"id": "read", "name": "read_file", "args": arguments}
    options = {"allow_partial_inspection": True, "require_focused_inspection": True,
               "recovery_observations": ("prior-read",)}

    calls, rejection, _ = validate_adaptive_group([call], None, {"read_file"}, **options)
    assert rejection is None and calls[0]["inspection_rejection"]["error_code"] == "RECOVERY_EVIDENCE_REQUIRED"

    arguments["evidence_from"] = "read"
    calls, rejection, _ = validate_adaptive_group([call], None, {"read_file"}, **options)
    assert rejection is None and calls[0]["inspection_rejection"]["error_code"] == "RECOVERY_EVIDENCE_REQUIRED"

    arguments["evidence_from"] = "prior-read"
    arguments["recovery_probe"] = {"if_confirmed": "Edit app.py", "if_disconfirmed": "Run a diagnostic."}
    calls, rejection, _ = validate_adaptive_group([call], None, {"read_file"}, **options)
    assert rejection is None and "inspection_rejection" not in calls[0]
    assert calls[0]["args"] == {"path": "dependency.py"}
    assert calls[0]["evidence_from"] == "prior-read"

    del arguments["evidence_from"]
    calls, rejection, _ = validate_adaptive_group(
        [call], None, {"read_file"}, require_focused_inspection=True,
    )
    assert rejection is None and "inspection_rejection" not in calls[0]


def test_file_evidence_tools_round_trip_and_conflict(scoped_reader, tmp_path, monkeypatch):
    monkeypatch.setenv("MANA_HOME", str(tmp_path / "mana-home"))
    tools, task, _, _, _ = scoped_reader
    (tmp_path / "src").mkdir()
    (tmp_path / "src" / "handler.py").write_text("def handler():\n    return 1\n")
    created = tools.invoke(EVIDENCE_CREATE, {"path": "src/handler.py", "data": {"summary": "handler"}},
                           call_id="create")
    assert created["ok"] and created["evidence"]["status"] == "current"
    loaded = tools.invoke(EVIDENCE_READ, {"path": "src/handler.py"}, call_id="read")
    assert loaded["evidence"]["summary"] == "handler"
    conflict = tools.invoke(EVIDENCE_UPDATE, {"path": "src/handler.py", "data": {"summary": "changed"},
                                             "expected_sha256": "0" * 64}, call_id="conflict")
    assert conflict["error_code"] == "EVIDENCE_CONFLICT"
    updated = tools.invoke(EVIDENCE_UPDATE, {"path": "src/handler.py", "data": {"summary": "changed"},
                                            "expected_sha256": created["evidence"]["sha256"]}, call_id="update")
    assert updated["ok"] and updated["evidence"]["summary"] == "changed"


def test_integration_queries_require_current_task_or_assigned_paths(scoped_reader):
    tools, _, calls, _, _ = scoped_reader
    result = tools.invoke(INTEGRATE, {"include_stale": True}, call_id="relevant")
    assert result["task_id"] == "coding" and not result["include_stale"]
    with pytest.raises(PermissionError):
        tools.invoke(INTEGRATE, {"task_id": "other-task"}, call_id="unrelated")
    assert calls == []


def test_codex_dynamic_tool_dispatch_is_turn_bound_and_deduplicated(scoped_reader):
    tools, _, calls, _, remaining = scoped_reader
    replies = []

    async def reply(request_id, *, success, text):
        replies.append((request_id, success, json.loads(text)))

    backend = SimpleNamespace(evidence_tools=tools, _client=SimpleNamespace(respond_to_dynamic_tool=reply))
    params = {"threadId": "thread", "turnId": "turn", "callId": "read", "tool": INVESTIGATE, "arguments": {
        "objective": "Confirm handler behavior", "paths": ["src"],
        "requests": [{"tool": "read_file", "path": "src/handler.py"}],
    }}

    async def dispatch_requests():
        results = {}
        for request_id, turn, args in ((1, "retired", params["arguments"]), (2, "turn", params["arguments"]),
                                       (3, "turn", params["arguments"]), (4, "turn", {})):
            await CodexCodingBackend._dispatch_dynamic_tool(backend,
                {"id": request_id, "params": {**params, "turnId": turn, "arguments": args}},
                thread_id="thread", turn_id="turn", results=results)

    asyncio.run(dispatch_requests())
    assert [success for _, success, _ in replies] == [False, True, True, False]
    assert replies[1][2] == replies[2][2]
    assert len(calls) == 1 and remaining == [0]
