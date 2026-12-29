"""Peer consultation stays advisory, bounded, and revision-scoped."""

from threading import Event

import pytest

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


def test_consultation_respects_explicit_disable(tmp_path):
    from mana_agent.config.agent_broadcast import AgentBroadcastConfig

    board = TaskBoard(tmp_path)
    task = board.create_task(title="Edit", user_request="fix handler")
    service = ConsultationService(tmp_path, board, config=AgentBroadcastConfig(consultation_enabled=False))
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

    started, release = Event(), Event()

    def solver(request, peer_id):
        started.set()
        release.wait(4)
        return None

    service = ConsultationService(tmp_path, board, registry=registry, peer_solver=solver)
    try:
        result = service.schedule(
            {"question": "Why 404?", "goal": "fix route", "missing_fact": "prefix"},
            owner_agent_id=owner.agent_id, task_id=task.task_id, revision="r1",
        )
        assert started.wait(4)
        service.close(result["request_id"], reason="cancelled")
        service.close(result["request_id"], reason="obsolete")
        assert service._open[result["request_id"]].status == "cancelled"
    finally:
        release.set()
        service.shutdown()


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


@pytest.mark.parametrize("wait_for_first", [False, True])
def test_two_distinct_replies_arrive_before_and_after_slow_peer(tmp_path, monkeypatch, wait_for_first):
    _enable(monkeypatch)
    board = TaskBoard(tmp_path)
    task = board.create_task(title="Edit", user_request="fix 404")
    registry = AgentRegistry()
    owner = registry.find_by_role(AgentRole.CODING)
    later_started, release_later = Event(), Event()
    service = ConsultationService(tmp_path, board, registry=registry)
    peers = service._eligible_peers(owner.agent_id, None)[:2]
    assert len(peers) == 2

    def solve(request, peer):
        if peer == peers[0]:
            assert later_started.wait(4)
            hypothesis = "Check prefix"
        else:
            later_started.set()
            assert release_later.wait(4)
            hypothesis = "Check registration"
        return ConsultationReply(request.request_id, peer, hypothesis, (), hypothesis, "200",
                                 "Observed path is correct", "none", "low", revision=request.revision)

    service.peer_solver = solve
    call = service.consult if wait_for_first else service.schedule
    arguments = {"question": "Why 404?", "goal": "fix", "missing_fact": "path"}
    try:
        result = call(arguments, owner_agent_id=owner.agent_id, task_id=task.task_id, revision="v1")
        request = service._open[result["request_id"]]
        assert request.first_ready.wait(4)
        first = result if wait_for_first else next(service.drain())
        assert first["advice"]["hypothesis"] == "Check prefix"
        assert later_started.is_set() and not release_later.is_set()
        assert not request.stop.is_set()
        assert list(service.drain()) == []
        release_later.set()
        next(iter(service._pending.values())).result(timeout=4)
        second, = service.drain()
        assert second["advice"]["hypothesis"] == "Check registration"
        assert second["advice"]["reply_id"] != first["advice"]["reply_id"]
        assert list(service.drain()) == []
    finally:
        release_later.set()
        service.shutdown()


def test_consultation_recovery_excludes_checkpointed_reply(tmp_path, monkeypatch):
    from mana_agent.multi_agent.communication.broadcast import BroadcastHub
    from mana_agent.services.activity_context import ActivityContext, activity_scope

    _enable(monkeypatch)
    board = TaskBoard(tmp_path)
    task = board.create_task(title="Edit", user_request="fix 404")
    registry = AgentRegistry()
    owner = registry.find_by_role(AgentRole.CODING)
    hub = BroadcastHub(tmp_path, db=board.store.db)
    later = Event()
    active = ConsultationService(tmp_path, board, registry=registry)
    active.current_revision = lambda: "v1"
    first_peer = active._eligible_peers(owner.agent_id, None)[0]

    def solve(request, peer):
        if peer != first_peer:
            assert later.wait(4)
        return ConsultationReply(request.request_id, peer, f"Check {peer}", (), "Check route",
                                 "200", "Route is current", "none", "low", revision=request.revision)

    active.peer_solver = solve
    args = {"question": "Why 404?", "goal": "fix", "missing_fact": "path"}
    with activity_scope(ActivityContext("session", "execution", task_id=task.task_id,
                                       root_task_id=task.root_task_id, attempt_generation=1, broadcast_hub=hub)):
        try:
            active.bind_consumer(owner_agent_id=owner.agent_id, task_id=task.task_id)
            first = active.consult(args, owner_agent_id=owner.agent_id, task_id=task.task_id, revision="v1")
            first_id = first["advice"]["reply_id"]
            later.set()
            next(iter(active._pending.values())).result(timeout=4)
        finally:
            later.set()
            active.shutdown()

    restarted = BroadcastHub(tmp_path, db=board.store.db)
    resumed = ConsultationService(tmp_path, board, registry=registry)
    resumed.current_revision = lambda: "v1"
    with activity_scope(ActivityContext("session", "resume", task_id=task.task_id,
                                       root_task_id=task.root_task_id, attempt_generation=2,
                                       broadcast_hub=restarted)):
        try:
            resumed.bind_consumer(owner_agent_id=owner.agent_id, task_id=task.task_id)
            resumed.restore_consumed([first_id])
            reply, = resumed.drain()
            assert reply["advice"]["reply_id"] != first_id
            assert reply["advice"]["request_id"] == first["request_id"]
            assert not list(resumed.drain())
        finally:
            resumed.shutdown()
