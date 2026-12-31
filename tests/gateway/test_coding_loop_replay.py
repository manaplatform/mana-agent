"""Paired offline replay through the realtime gateway and its completion gate."""

import getpass
import json
import os
import sys
from time import perf_counter

import pytest

from mana_agent.coding.background_review import BackgroundCodingReview
from mana_agent.coding.facade import UnifiedCodingAgentFacade
from mana_agent.coding.internal_engine import InternalCodingEngine
from mana_agent.coding.models import CODING_RESULT_TOOL, ISOLATED_CHECK_TOOL
from mana_agent.context_cost.estimator import estimate_value_tokens
from mana_agent.human_inbox.models import ResponseOperation, ResponseSubmission
from mana_agent.llm.types import ModelResponse
from ci_wait import ci_wait_seconds
from test_debug_plan_mode_contract import main_review, mode_gateway, workflow_choice


READ = "read_file"
CASES = ("known-config", "conditional", "unknown-file", "api-feature", "multi-module",
         "failing-test", "cross-module-diagnostic", "read-only", "recovery")


@pytest.mark.parametrize("case", CASES)
def test_feedback_responsive_coding_replay(mode_gateway, monkeypatch, case):
    gateway, workflow = mode_gateway
    mode = "auto" if case in {"known-config", "api-feature", "multi-module"} else "debug"
    read_only = case == "read-only"
    unknown = case == "unknown-file"
    diagnostic = case == "cross-module-diagnostic"
    multi = case in {"multi-module", "cross-module-diagnostic"}
    path = "settings_impl.py" if unknown else "app.py"
    before = "def answer(value):\n    return value + 1\n" + "# existing context\n" * 14
    fixed = before.replace("value + 1", "value + 2")
    if case == "api-feature":
        fixed = before + "\ndef exported():\n    return answer(1)\n"
    if case == "conditional":
        before = before.replace("value + 1", "0 if value > 0 else 3")
        fixed = before.replace("value > 0", "value < 0")
    (gateway.root / path).write_text(before)
    caller = "from app import answer\n\ndef call():\n    return answer(0)\n"
    if multi:
        (gateway.root / "caller.py").write_text(caller)
    oracle = ("from app import exported\nassert exported() == 2\n" if case == "api-feature" else
              "from caller import call\nassert call() == 3\n" if case == "multi-module" else
              "from caller import call\nassert call() == 2\n" if diagnostic else
              f"from {path[:-3]} import answer\nassert answer(1) == 3\n")
    (gateway.root / "check.py").write_text(oracle)
    events, requests, operations = [], [], []
    main_points, main_requests, main_wait = [], [], []
    tool_durations = {}
    tokens = {"fixture_input_estimate": 0, "fixture_output_estimate": 0}
    began = perf_counter()

    def elapsed():
        return round((perf_counter() - began) * 1000, 3)

    def activity(kind, **fields):
        events.append((kind, elapsed(), fields))

    monkeypatch.setattr("mana_agent.services.activity_context.emit_activity", activity)
    monkeypatch.setattr("mana_agent.observability.events.emit", activity)
    monkeypatch.setenv("MANA_TOOL_UTILITY_MODE", "disabled")
    if case == "recovery":
        original_start = BackgroundCodingReview.start

        def start(self, point, observation):
            future = original_start(self, point, observation)
            if point == "stalled":
                # Make the offline Main response available before the scripted edit.
                future.result(timeout=5)
            return future

        monkeypatch.setattr(BackgroundCodingReview, "start", start)

    class Main:
        provider = "offline-fixture"
        model = "review"

        def decide_sync(self, messages, schema):
            started = perf_counter()
            main_requests.append(elapsed())
            proposal = json.loads(messages[-1].content)
            main_points.append(proposal["point"])
            decision = main_review(proposal, "FINALIZE" if proposal["point"] == "completion" else "CONTINUE")
            tokens["fixture_input_estimate"] += estimate_value_tokens([m.content for m in messages])
            tokens["fixture_output_estimate"] += estimate_value_tokens(decision)
            main_wait.append((perf_counter() - started) * 1000)
            return decision

    class Coder:
        def with_tools(self, _tools):
            return self

        async def generate(self, messages, *, continuation):
            requests.append(elapsed())
            tokens["fixture_input_estimate"] += estimate_value_tokens([m.content for m in messages])
            receipts = {m.tool_call_id: json.loads(m.content) for m in messages if m.role == "tool"}
            for call_id, receipt in receipts.items():
                duration = (receipt.get("execution") or {}).get("duration_ms")
                if isinstance(duration, (int, float)):
                    tool_durations[call_id] = duration
            turn = len(requests)
            assert turn < 32, "The offline fixture did not settle"
            covered = any(path in str(row.get("implementation_readiness", "")) for row in receipts.values())
            covered |= any(m.role == "user" and str(m.content).startswith("Implementation readiness:\n")
                           and path in m.content for m in messages)
            if case == "recovery":
                covered = any("settled decisions since the last engineering outcome" in r.get("progress_notice", "")
                              and path in r["progress_notice"] for r in receipts.values())
            read_count = sum(name == READ for _, name, _ in operations)
            edited = [args["path"] for _, name, args in operations if name == "write_file"]
            checked = sum(name == ISOLATED_CHECK_TOOL for _, name, _ in operations)
            if read_only:
                if read_count < 12:
                    name, arguments = READ, {"path": path, "start_line": read_count + 1, "end_line": read_count + 1}
                else:
                    assert any("def answer" in r.get("content", "") for r in receipts.values())
                    name, arguments = CODING_RESULT_TOOL, {"disposition": "complete", "summary": "Observed the reader implementation."}
            elif diagnostic and not checked:
                name, arguments = ISOLATED_CHECK_TOOL, {"argv": [sys.executable, "check.py"], "purpose": "diagnostic",
                                                      "criterion": "Observe the incorrect return value."}
            elif unknown and not any(name == "repo_search" for _, name, _ in operations):
                name, arguments = "repo_search", {"query": "def answer", "paths": ["."], "glob": "*.py"}
            elif any(r.get("passed") is True for r in receipts.values()):
                name, arguments = CODING_RESULT_TOOL, {"disposition": "complete", "summary": "The fixture behavior is verified."}
            elif case == "multi-module" and path in edited and "caller.py" not in edited:
                if not any(args.get("path") == "caller.py" for _, name, args in operations if name == READ):
                    name, arguments = READ, {"path": "caller.py"}
                else:
                    name, arguments = "write_file", {"path": "caller.py", "content": caller.replace("answer(0)", "answer(1)")}
            elif case == "failing-test" and len(edited) == 1 and checked == 1:
                assert any(r.get("passed") is False for r in receipts.values())
                name, arguments = "write_file", {"path": path, "content": fixed}
            elif edited:
                name, arguments = ISOLATED_CHECK_TOOL, {"argv": [sys.executable, "check.py"]}
            elif diagnostic and not any(args.get("path") == "caller.py" for _, _, args in operations):
                name, arguments = READ, {"path": "caller.py"}
            elif case == "known-config" or covered or read_count >= 12:
                name, arguments = "write_file", {"path": path, "content": (
                    fixed.replace("value + 2", "value + 4") if case == "failing-test" else fixed)}
            else:
                line = max(1, min(read_count + 1, 14))
                name, arguments = READ, {"path": path, "start_line": line, "end_line": min(16, line + 1)}
            operations.append((elapsed(), name, arguments))
            calls = [{"id": f"replay-{turn}", "name": name, "args": arguments}]
            tokens["fixture_output_estimate"] += estimate_value_tokens(calls)
            return ModelResponse(tool_calls=calls)

    workflow.main_model = Main
    gateway._coding_agent = UnifiedCodingAgentFacade(
        repo_root=gateway.root, default_mode="internal",
        internal_engine=InternalCodingEngine(llm_client=Coder(), programmatic_tool_calling_enabled=False),
    )
    objective = ("Explain app.py with an explicit read-only inspection." if read_only else
                 "Fix the def answer implementation and verify it." if unknown else
                 f"Fix {path} and verify it." + (" The caller is in caller.py." if multi else ""))
    if case == "known-config":
        objective += " Increase the offset to 2. Current app.py source:\n" + before
    result = workflow.start("session", objective, mode=mode, repair=not read_only,
                            workflow=workflow_choice(mode=mode, effect="read" if read_only else "write"))
    for _ in range(2):
        if result.status != "input_required":
            break
        task_id, pending = result.data["task_id"], result.data["inbox_id"]
        item = workflow.inbox.repository.get(pending)
        assert operations[-1][1] == ISOLATED_CHECK_TOOL
        assert operations[-1][2]["argv"] == [sys.executable, "check.py"]
        workflow.inbox.respond(ResponseSubmission(
            inbox_item_id=pending, operation=ResponseOperation.APPROVE, actor_id=getpass.getuser(),
            current_action_digest=item.action_digest, idempotency_key=f"coding-loop-fixture:{pending}",
        ))
        result = workflow.wait_for_response(task_id, pending, timeout=ci_wait_seconds(12))
    done = elapsed()
    edit_index = next((i for i, (_, name, _) in enumerate(operations) if name == "write_file"), None)

    def time_of(kind, *, phase=None):
        return next((time for name, time, fields in events if name == kind
                     and (phase is None or fields.get("metadata", {}).get("phase") == phase)), None)

    def coding_measure(key):
        values = [fields[key] for name, _, fields in events if name == "coding.evidence" and key in fields]
        return round(sum(values), 3) if values else None

    mutation_time = time_of("coding.first_mutation")
    verification = result.data.get("verification") or ()
    report = {
        "case": case, "status": result.status, "main_points": main_points, "coder_requests": len(requests),
        "total_requests": len(requests) + len(main_points), "coder_requests_at_first_edit": None if edit_index is None else edit_index + 1,
        "inspection_decisions_before_edit": None if edit_index is None else sum(
            name in {READ, "repo_search"} for _, name, _ in operations[:edit_index]),
        "first_edit_ms": None if edit_index is None else operations[edit_index][0],
        "first_correct_edit_ms": next((time for time, name, args in operations
                                       if name == "write_file" and args.get("path") == path and args["content"] == fixed), None),
        "first_mutation_ms": mutation_time,
        "requests_at_first_mutation": None if mutation_time is None else sum(
            time <= mutation_time for time in (*requests, *main_requests)),
        "first_useful_ms": time_of("context.coding_milestone", phase="first_useful_operation"),
        "first_diagnostic_ms": time_of("context.coding_milestone", phase="first_focused_diagnostic"),
        "verified_completion_ms": done if result.status == "success" else None,
        "verification_passes": sum(check.get("passed") is True for check in verification),
        "verification_failures": sum(check.get("passed") is False for check in verification),
        "redundant_observations": sum(bool(fields.get("repetition_detected")) for name, _, fields in events if name == "progress.assessed"),
        "assessment_ms": round(1000 * sum(fields["duration_seconds"] for name, _, fields in events if name == "progress.assessed"), 3),
        "host_context_ms": coding_measure("host_context_ms"), "evidence_processing_ms": coding_measure("evidence_processing_ms"),
        "recovery_processing_ms": coding_measure("recovery_processing_ms"), "source_ranges_reused": coding_measure("source_ranges_reused"),
        "tool_ms": sum(tool_durations.values()) if tool_durations else None,
        "main_fixture_ms": round(sum(main_wait), 3),
        "coder_wait_ms": sum(fields.get("duration_ms", 0) for name, _, fields in events if name == "model.completed"),
        "recovery_attempts": sum(name == "recovery.started" for name, _, _ in events),
        "recovered_episodes": sum(name == "recovery.completed" and fields.get("recovery_outcome") == "recovered"
                                  for name, _, fields in events),
        **tokens,
    }
    print("CODING_LOOP_REPLAY " + json.dumps(report, sort_keys=True), flush=True)
    assert result.status == "success", result.message
    assert (gateway.root / path).read_text() == (before if read_only else fixed)
    if case == "multi-module":
        assert (gateway.root / "caller.py").read_text() == caller.replace("answer(0)", "answer(1)")
    if not read_only:
        child, = workflow.board.list_tasks(parent_task_id=result.data["task_id"])
        assert workflow.lane.execution_supervisor.get_verified_execution_result(child.task_id).is_verified
    if os.environ.get("MANA_CODING_REPLAY_BASELINE") != "1" and not read_only:
        assert edit_index + 1 <= ({"known-config": 1, "cross-module-diagnostic": 5, "recovery": 8}.get(case, 4))
        if case == "recovery":
            assert report["recovered_episodes"] == 1
            assert main_points.count("stalled") == 1
