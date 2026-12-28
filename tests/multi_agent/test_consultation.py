"""Peer consultation stays advisory, bounded, and revision-scoped."""

from mana_agent.coding.adaptive_progress import AdaptiveProgress
from mana_agent.multi_agent.communication.consultation import (
    ConsultationReply, ConsultationService, consultation_signals,
)
from mana_agent.multi_agent.core.types import AgentRole
from mana_agent.multi_agent.registry.agent_registry import AgentRegistry
from mana_agent.multi_agent.taskboard.taskboard import TaskBoard


def _enable(monkeypatch):
    from mana_agent.config.agent_broadcast import AgentBroadcastConfig
    config = AgentBroadcastConfig(
        adaptive_multi_agent_enabled=True, consultation_enabled=True,
        coding_slots=4, tools_slots=8, consultation_peers=2,
        consultation_deadline_seconds=60, coding_model="coding-model",
        main_model="main-model", tools_model="tool-model",
    )
    monkeypatch.setattr(
        "mana_agent.multi_agent.communication.consultation.load_agent_broadcast_config",
        lambda settings=None: config,
    )


def test_consultation_disabled_by_default(tmp_path):
    board = TaskBoard(tmp_path)
    task = board.create_task(title="Edit", user_request="fix handler")
    service = ConsultationService(tmp_path, board)
    result = service.consult(
        {"question": "Why 404?", "goal": "restore endpoint", "missing_fact": "route prefix"},
        owner_agent_id="coding", task_id=task.task_id, revision="r1",
    )
    assert result["error_code"] == "CONSULTATION_DISABLED"


def test_useful_peer_reply_is_advisory(tmp_path, monkeypatch):
    _enable(monkeypatch)
    board = TaskBoard(tmp_path)
    task = board.create_task(title="Edit", user_request="fix 404")
    registry = AgentRegistry()
    owner = registry.find_by_role(AgentRole.CODING)
    peer = registry.find_by_role(AgentRole.REVIEWER)

    def solver(request, peer_id):
        return ConsultationReply(
            request_id=request.request_id, peer_agent_id=peer_id,
            hypothesis="Compare the registered route prefix with the requested URL.",
            evidence_ids=("ev-route",),
            proposed_change="Align the handler prefix.",
            expected_result="GET /api/items returns 200.",
            falsification="The registered prefix already matches the request.",
            risks="Do not rewrite the database.",
            uncertainty="Prefix still needs a current read.",
            revision=request.revision,
        )

    service = ConsultationService(tmp_path, board, registry=registry, peer_solver=solver)
    result = service.consult(
        {"question": "Why does the endpoint test return 404?",
         "goal": "Make the endpoint test pass",
         "missing_fact": "effective route prefix",
         "observed_failure": "404",
         "evidence_refs": ["ev-route"]},
        owner_agent_id=owner.agent_id, task_id=task.task_id, revision="routes-v1",
    )
    assert result["ok"] is True
    assert result["advisory"] is True
    assert result["counts_as_verification"] is False
    assert "route prefix" in result["advice"]["hypothesis"]
    reused = service.consult(
        {"question": "Why does the endpoint test return 404?",
         "goal": "Make the endpoint test pass",
         "missing_fact": "effective route prefix",
         "observed_failure": "404",
         "blocker_fingerprint": result["fingerprint"]},
        owner_agent_id=owner.agent_id, task_id=task.task_id, revision="routes-v1",
    )
    assert reused["reused"] is True


def test_stale_and_malformed_replies_are_rejected(tmp_path, monkeypatch):
    _enable(monkeypatch)
    board = TaskBoard(tmp_path)
    task = board.create_task(title="Edit", user_request="fix 404")
    registry = AgentRegistry()
    owner = registry.find_by_role(AgentRole.CODING)

    def stale(request, peer_id):
        return ConsultationReply(
            request_id=request.request_id, peer_agent_id=peer_id,
            hypothesis="Rewrite the database.",
            evidence_ids=(), proposed_change="drop table",
            expected_result="maybe", falsification="n/a",
            risks="destructive", uncertainty="guess",
            revision="old-revision",
        )

    service = ConsultationService(tmp_path, board, registry=registry, peer_solver=stale)
    result = service.consult(
        {"question": "Why 404?", "goal": "fix route", "missing_fact": "prefix"},
        owner_agent_id=owner.agent_id, task_id=task.task_id, revision="routes-v2",
    )
    assert result["advice"] is None
    assert result["continue_locally"] is True


def test_recursive_consultation_is_rejected(tmp_path, monkeypatch):
    _enable(monkeypatch)
    board = TaskBoard(tmp_path)
    task = board.create_task(title="Edit", user_request="fix 404")
    service = ConsultationService(tmp_path, board)
    try:
        service.consult(
            {"question": "Why 404?", "goal": "fix route", "missing_fact": "prefix", "consulting_peer": True},
            owner_agent_id="coding", task_id=task.task_id, revision="r1",
        )
        raised = False
    except PermissionError:
        raised = True
    assert raised


def test_cancellation_closes_open_consultation(tmp_path, monkeypatch):
    _enable(monkeypatch)
    board = TaskBoard(tmp_path)
    task = board.create_task(title="Edit", user_request="fix 404")
    registry = AgentRegistry()
    owner = registry.find_by_role(AgentRole.CODING)

    def solver(request, peer_id):
        return ConsultationReply(
            request_id=request.request_id, peer_agent_id=peer_id,
            hypothesis="Check the prefix.", evidence_ids=(),
            proposed_change="Align prefix.", expected_result="200",
            falsification="Prefix matches.", risks="none", uncertainty="low",
            revision=request.revision,
        )

    service = ConsultationService(tmp_path, board, registry=registry, peer_solver=solver)
    result = service.consult(
        {"question": "Why 404?", "goal": "fix route", "missing_fact": "prefix"},
        owner_agent_id=owner.agent_id, task_id=task.task_id, revision="r1",
    )
    service.close(result["request_id"], reason="cancelled")
    assert service._open[result["request_id"]].status == "cancelled"


def test_unrelated_rewrite_cannot_count_as_progress():
    progress = AdaptiveProgress()
    progress.inspection_streak = 2
    progress.decisions_without_outcome = 2
    signals = consultation_signals(progress)
    assert "consecutive inspections" in signals
    assert "repeated equivalent reads" not in signals


def test_background_peers_overlap_and_return_first_useful_reply(tmp_path, monkeypatch):
    from threading import Barrier, Event
    _enable(monkeypatch)
    board = TaskBoard(tmp_path)
    task = board.create_task(title="Edit", user_request="fix 404")
    registry = AgentRegistry()
    owner = registry.find_by_role(AgentRole.CODING)
    both = Barrier(2, timeout=4)
    release = Event()

    def solve(request, peer):
        both.wait()
        assert release.wait(4)
        return ConsultationReply(request.request_id, peer, "Check prefix", (), "Align prefix", "200",
                                 "Prefix already matches", "none", "low", revision=request.revision)

    service = ConsultationService(tmp_path, board, registry=registry, peer_solver=solve)
    try:
        pending = service.schedule({"question": "Why 404?", "goal": "fix", "missing_fact": "prefix"},
                                   owner_agent_id=owner.agent_id, task_id=task.task_id, revision="v1")
        assert pending["pending"] and not list(service.drain())
        release.set()
        next(iter(service._pending.values())).result(timeout=6)
        assert next(service.drain())["advice"]["hypothesis"] == "Check prefix"
        assert not list(service.drain())
    finally:
        release.set()
        service.shutdown()
