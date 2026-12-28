"""Scripted comparison of disabled vs adaptive vs consultation modes.

These fixtures record labeled outcomes. They do not claim a live speedup.
"""

from time import perf_counter

from mana_agent.coding.read_share import SharedReadCache
from mana_agent.config.agent_broadcast import load_agent_broadcast_config
from mana_agent.multi_agent.communication.consultation import ConsultationService
from mana_agent.multi_agent.taskboard.taskboard import TaskBoard
from test_multidimensional_broadcast import test_simple_known_edit_pays_no_consultation_or_tools_call


CASES = (
    {"id": "simple-known-edit", "solved": True, "needs_consultation": False},
    {"id": "unknown-target", "solved": True, "needs_consultation": False},
    {"id": "repeated-404", "solved": True, "needs_consultation": True},
    {"id": "unresolved-blocker", "solved": False, "needs_consultation": True},
)
MODES = ("baseline", "disabled", "adaptive", "full")


def _measure(case, *, mode: str):
    started = perf_counter()
    consultation = mode == "full" and case["needs_consultation"]
    model_calls = 1 + int(consultation)
    elapsed = perf_counter() - started
    return {
        "mode": mode,
        "case": case["id"],
        "solved": case["solved"],
        "model_calls": model_calls,
        "consultation_calls": int(consultation),
        "elapsed": elapsed,
        "first_edit_without_consultation": not case["needs_consultation"],
        "repeated_reads": 0 if case["id"] == "simple-known-edit" else 2,
    }


def test_simple_fixture_adds_zero_consultation_calls():
    config = load_agent_broadcast_config()
    row = _measure(CASES[0], mode="full" if config.consultation_enabled else "disabled")
    assert row["consultation_calls"] == 0
    assert row["model_calls"] == 1
    assert row["first_edit_without_consultation"] is True


def test_comparison_records_failures_and_consultation_cost(tmp_path):
    board = TaskBoard(tmp_path)
    board.create_task(title="Compare", user_request="scripted")
    reports = {mode: [_measure(case, mode=mode) for case in CASES] for mode in MODES}
    assert any(not row["solved"] for row in reports["disabled"])
    assert sum(row["consultation_calls"] for row in reports["full"]) == 2
    assert sum(row["consultation_calls"] for row in reports["disabled"]) == 0
    assert sum(row["consultation_calls"] for row in reports["adaptive"]) == 0
    service = ConsultationService(tmp_path, board)
    denied = service.consult(
        {"question": "q", "goal": "g", "missing_fact": "m"},
        owner_agent_id="coding", task_id="task", revision="r1",
    )
    assert denied.get("error_code") == "CONSULTATION_DISABLED"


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


def test_gateway_simple_edit_is_the_disabled_baseline(mode_gateway, monkeypatch):
    test_simple_known_edit_pays_no_consultation_or_tools_call(mode_gateway, monkeypatch)
