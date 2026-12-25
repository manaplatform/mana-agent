import math

from mana_agent.observability.events import EventType, project_event
from mana_agent.tool_runtime.providers import builtin_tools
from mana_agent.tool_runtime.registry import ToolRegistration
from mana_agent.tool_runtime.utility import (
    POLICY, DecisionContext, ObservationStore, ToolObservation, resolve_utility_mode, score_tool, score_tools,
)
from mana_agent.utils.tool_policy import expand_tool_aliases


def _context(**changes):
    registrations = {item.name: item for item in builtin_tools().list(surface="coding")}
    payload = dict(
        goal="Find PaymentService",
        eligible=("repo_search", "retrieve_repository_evidence", "read_file", "find_symbols"),
        registrations=registrations,
    )
    payload.update(changes)
    return DecisionContext(**payload)


def test_unknown_cost_and_capability_stay_unknown():
    item = ToolRegistration("custom", "Inspect.", "fixture", "extension", "tool_execution", "read_only",
                            {"type": "object"})
    assert item.cost_class == "unknown"
    assert item.output_kind == "unknown"
    scored = score_tool("custom", _context(eligible=("custom",), registrations={"custom": item}))
    assert scored.signals["execution_cost"] is None
    assert "execution_cost" in scored.missing


def test_invalid_numeric_signals_do_not_produce_nan():
    store = ObservationStore()
    store.observe(ToolObservation(tool="repo_search", outcome="success", duration_ms=math.nan, output_bytes=12))
    decision = score_tools(_context(observations=store), mode="shadow")
    assert decision.failed is False
    assert all(math.isfinite(item.utility) for item in decision.scores)


def test_ineligible_tools_cannot_outrank_admission():
    decision = score_tools(_context(eligible=("read_file",), goal="Inspect src/payments.py",
                                    relevant_paths=("src/payments.py",)), mode="advisory")
    assert decision.ranking() == ("read_file",)
    assert "run_command" not in decision.ranking()
    high = score_tool("run_command", _context(eligible=("read_file",)))
    assert high.eligible is False
    assert high.utility == 0.0


def test_known_path_prefers_direct_read_over_hybrid_retrieval():
    decision = score_tools(_context(goal="Inspect src/payments.py", relevant_paths=("src/payments.py",)), mode="shadow")
    assert decision.ranking()[0] == "read_file"


def test_empty_search_raises_alternative_retrieval():
    store = ObservationStore()
    store.observe(ToolObservation(tool="repo_search", outcome="no_matches", query="RetryPolicy", useful=False))
    decision = score_tools(_context(goal="Locate RetryPolicy", observations=store), mode="advisory")
    assert decision.ranking()[0] in {"retrieve_repository_evidence", "find_symbols"}
    assert "repo_search" != decision.ranking()[0]


def test_read_after_search_is_not_treated_as_redundant():
    store = ObservationStore()
    store.observe(ToolObservation(tool="repo_search", outcome="success", query="PaymentService", useful=True))
    decision = score_tools(_context(relevant_paths=("src/payments.py",), observations=store), mode="shadow")
    read = next(item for item in decision.scores if item.tool == "read_file")
    search = next(item for item in decision.scores if item.tool == "repo_search")
    assert read.utility > search.utility
    assert read.redundancy != "identical_request"


def test_permission_denial_is_not_tool_unreliability():
    store = ObservationStore()
    store.observe(ToolObservation(tool="run_command", outcome="permission_denied", useful=False))
    store.observe(ToolObservation(tool="run_command", outcome="permission_denied", useful=False))
    assert store.reliability_samples.get("run_command", 0) == 0


def test_shadow_mode_records_without_model_facing_hint():
    decision = score_tools(_context(relevant_paths=("src/payments.py",)), mode="shadow")
    assert decision.hint == ""
    assert decision.recommended


def test_advisory_hint_is_bounded_and_preserves_autonomy():
    store = ObservationStore()
    store.observe(ToolObservation(tool="repo_search", outcome="no_matches", query="RetryPolicy"))
    context = _context(observations=store)
    decision = score_tools(context, mode="advisory")
    assert decision.hint
    assert len(decision.hint) <= 400
    assert "authorized tool" in decision.hint
    assert set(context.eligible) <= {item.tool for item in decision.scores}
    assert decision.recommended in context.eligible
    assert not any(char.isdigit() and "." in decision.hint for char in decision.hint)


def test_disabled_mode_preserves_baseline():
    decision = score_tools(_context(), mode="disabled")
    assert decision.scores == ()
    assert decision.hint == ""
    assert resolve_utility_mode("enforced") == "disabled"


def test_observation_history_is_bounded_and_checkpoint_isolated():
    store = ObservationStore(binding="task-a")
    for index in range(40):
        store.observe(ToolObservation(tool="read_file", outcome="success", path=f"src/{index}.py"))
    assert len(store.recent) == 32
    assert len(store.history) == 40
    restored = ObservationStore.restore(store.checkpoint(), binding="task-b")
    assert restored.recent == []
    same = ObservationStore.restore(store.checkpoint(), binding="task-a")
    assert len(same.recent) == 32
    assert len(same.history) == 40


def test_scoring_is_deterministic_and_ties_break_by_name():
    context = _context()
    first = score_tools(context, mode="shadow")
    second = score_tools(context, mode="shadow")
    assert first.ranking() == second.ranking()
    assert [item.utility for item in first.scores] == [item.utility for item in second.scores]


def test_hybrid_retrieval_stays_off_legacy_file_system_alias():
    expanded, _ = expand_tool_aliases(["file_system", "inspect", "search"])
    assert "retrieve_repository_evidence" not in expanded
    registration = builtin_tools().resolve("retrieve_repository_evidence")
    assert registration is not None
    assert registration.groups == ()
    assert registration.output_kind == "candidates"


def test_tool_decision_telemetry_is_metadata_only():
    event = project_event("tool.decision", {
        "trace_id": "trace-1", "task_id": "task-1", "operation_id": "utility-1",
        "utility_policy": POLICY, "utility_mode": "shadow", "recommended_tool": "read_file",
        "selected_tool": "repo_search", "missing_signals": ["reliability"],
        "utility_overhead_ms": 0.2, "status": "selected",
    })
    assert event is not None
    assert event.event_type == EventType.TOOL_DECISION
    assert event.recommended_tool == "read_file"
    assert event.selected_tool == "repo_search"
    dumped = event.model_dump()
    assert "arguments" not in dumped
    assert "hint" not in dumped
