"""Focused regressions for live Coding admission and exact receipt selection."""

from concurrent.futures import ThreadPoolExecutor
from queue import Empty, SimpleQueue
from threading import Event

import pytest

from mana_agent.coding.observation_requirements import ObservationRequirement
from mana_agent.coding.runtime_observations import result_artifact_ranges
from mana_agent.config.agent_broadcast import AgentBroadcastConfig
from mana_agent.multi_agent.registry.agent_registry import AgentRegistry
from mana_agent.multi_agent.runtime.coding_pool import CodingPool
from mana_agent.tools.repository_search import effective_text_search_options


def test_new_assignment_joins_a_running_pool():
    pool = CodingPool(AgentRegistry(), config=AgentBroadcastConfig(
        adaptive_multi_agent_enabled=True, coding_slots=4,
    ))
    started, release = Event(), Event()
    admitted = SimpleQueue()

    def producer():
        started.set()
        assert release.wait(5)
        return {"ok": True}

    def followup():
        assert started.is_set() and not release.is_set()
        release.set()
        return {"ok": True}

    def reconcile():
        try:
            return [admitted.get_nowait()]
        except Empty:
            return []

    with ThreadPoolExecutor(max_workers=1) as coordinator:
        running = coordinator.submit(
            pool.run_independent, [("first", producer)],
            scopes={"first": ["first.py"], "followup": ["followup.py"]},
            reconcile=reconcile,
        )
        try:
            assert started.wait(5)
            admitted.put(("followup", followup))
            pool.notify_response()
            assert running.result(timeout=5) == {"first": {"ok": True}, "followup": {"ok": True}}
        finally:
            release.set()


def test_preselected_snapshot_can_start_while_the_scoped_writer_is_active():
    pool = CodingPool(AgentRegistry(), config=AgentBroadcastConfig(
        adaptive_multi_agent_enabled=True, coding_slots=2,
    ))
    writer_started, check_started = Event(), Event()

    def writer():
        writer_started.set()
        assert check_started.wait(5)
        return {"ok": True}

    def check():
        assert writer_started.wait(5)
        check_started.set()
        return {"ok": True}

    assert pool.run_independent(
        [("writer", writer), ("check", check)], scopes={"writer": ["src/auth.py"], "check": ["src/auth.py"]},
        snapshot_jobs={"check"},
    ) == {"writer": {"ok": True}, "check": {"ok": True}}


@pytest.mark.parametrize(
    ("changes", "matches"),
    [
        ({}, True),
        ({"query": "different"}, False),
        ({"path": "src/config.py"}, False),
        ({"outcome": "no_matches"}, False),
        ({"partial": True}, False),
        ({"fields": ["exit_code"]}, False),
        ({"search_options": effective_text_search_options("repo_search", {"case_sensitive": False})}, False),
    ],
)
def test_precise_search_dependency_requires_the_committed_result(changes, matches):
    requirement = ObservationRequirement.model_validate({
        "producer": "first", "kind": "source", "tool": "repo_search",
        "path": "src/auth.py", "query": "validate_session", "outcome": "matches",
        "required_fields": ["matches"],
    })
    row = {
        "path": "src/auth.py", "scope": ["src/auth.py"], "query": "validate_session",
        "outcome": "matches", "fields": ["matches"], "partial": False,
        "search_options": effective_text_search_options("repo_search", {}),
    }
    selector = {"kind": "source", "rows": [row | changes]}
    request = {"tool_name": "repo_search"}
    result = {"operation_id": "search-auth", "status": "success"}
    assert requirement.matches({"job_id": "search"}, request, result, {"selector": selector}) is matches
    assert not requirement.matches({"job_id": "list"}, {"tool_name": "list_files"}, result, {"selector": selector})


def test_failed_verification_needs_its_exact_criterion():
    requirement = ObservationRequirement(
        producer="check", kind="verification", tool="verify_isolated",
        criterion="session regression", outcome="failed", required_fields=("diagnostics",),
    )
    selected = {
        "kind": "verification", "criteria": ["session regression"], "fields": ["diagnostics"],
    }
    assert requirement.matches({"job_id": "check"}, {"tool_name": requirement.tool},
                               {"status": "failed"}, {"selector": selected})
    assert not requirement.matches({"job_id": "check"}, {"tool_name": requirement.tool},
                                   {"status": "success"}, {"selector": selected})


def test_result_ranges_preserve_fragments_after_a_gap():
    result = {"trace_complete": False, "output_references": {"result": [
        {"reference": "first", "offset": 0, "length": 10, "bytes": 10},
        {"reference": "", "offset": 10, "length": 4, "bytes": 4},
        {"reference": "last", "offset": 14, "length": 10, "bytes": 10},
    ]}}
    fragments, spans, complete = result_artifact_ranges(result)
    assert [ref for _, _, ref, _ in fragments] == ["first", "last"]
    assert spans == [[0, 10], [14, 24]]
    assert complete is False


@pytest.mark.parametrize("newline", [b"\n", b"\r\n"])
def test_overlapping_read_fetches_just_the_missing_suffix(tmp_path, monkeypatch, newline):
    from mana_agent.repository_evidence import observations

    path = tmp_path / "source.py"
    path.write_bytes(newline.join(f"line {number}".encode() for number in range(1, 21)) + newline)
    first = observations.read_source(tmp_path, "source.py", start_line=1, end_line=10)

    def unexpected_snapshot(*args):
        pytest.fail("Reopening a full source snapshot repeats the already retained range")

    monkeypatch.setattr(observations, "source_snapshot", unexpected_snapshot)
    result = observations.read_source(tmp_path, "source.py", start_line=5, end_line=15, retained=(first,))
    assert result["content"].encode() == newline.join(f"line {number}".encode() for number in range(5, 16)) + newline
    assert result["reused_source_lines"] == 6
    assert result["new_source_lines"] == 5
