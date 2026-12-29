"""Broadcast delivery, budget split, scope isolation, and restart recovery."""

from datetime import datetime, timezone
from threading import Event

import pytest

from mana_agent.multi_agent.communication.broadcast import (
    BroadcastEvent, BroadcastHub, BroadcastScope, Subscription, publish_board_change,
)
from mana_agent.multi_agent.communication.message_bus import MessageBus
from mana_agent.multi_agent.core.types import MessageType
from mana_agent.multi_agent.registry.agent_registry import AgentRegistry


def _event(hub, **overrides):
    payload = dict(
        event_id=overrides.pop("event_id", "evt-1"),
        producer="taskboard",
        task_id="task-1",
        attempt_id="attempt-1",
        scope=BroadcastScope(hub.workspace_id, "task-1"),
        sequence=0,
        topic="task",
        event_type="task.updated",
        correlation_id="task-1",
        causation_id="",
        priority="progress",
        revision="r1",
        payload_ref="",
        payload={"status": "in_progress"},
        delivery="broadcast",
    )
    payload.update(overrides)
    return BroadcastEvent(**payload)


@pytest.mark.parametrize("gateway_enabled", [False, True])
def test_board_change_uses_gateway_setting_and_mission_scope(tmp_path, monkeypatch, gateway_enabled):
    from types import SimpleNamespace
    from mana_agent.services.activity_context import ActivityContext, activity_scope

    monkeypatch.setattr(
        "mana_agent.multi_agent.communication.broadcast.load_agent_broadcast_config",
        lambda: SimpleNamespace(broadcast_enabled=not gateway_enabled),
    )
    hub = BroadcastHub(tmp_path)
    with activity_scope(ActivityContext(
        conversation_id="session", execution_id="turn", task_id="child", root_task_id="mission",
        broadcast_hub=hub if gateway_enabled else None, broadcast_enabled=gateway_enabled,
    )):
        event = publish_board_change(
            root=tmp_path, producer="taskboard", topic="task", event_type="task.updated",
            task_id="child", root_task_id="child", payload={"status": "in_progress"},
        )
    rows = hub.snapshot(BroadcastScope(hub.workspace_id, "mission"))["events"]
    assert hub.snapshot(BroadcastScope(hub.workspace_id, "child"))["events"] == []
    if gateway_enabled:
        assert event is not None and event.scope.assignment_id == "child"
        assert [row["event_id"] for row in rows] == [event.event_id]
    else:
        assert event is None and rows == []


def test_hub_registration_can_proceed_while_workspace_discovery_waits(tmp_path, monkeypatch):
    from concurrent.futures import ThreadPoolExecutor

    from mana_agent.multi_agent.communication import broadcast
    from mana_agent.persistence.workspace_db import WorkspaceDatabase

    discovered = WorkspaceDatabase("discovered", tmp_path / "discovered.db")
    bound = WorkspaceDatabase("bound", tmp_path / "bound.db")
    discovery_started, release_discovery = Event(), Event()

    def discover(root):
        assert root == tmp_path.resolve()
        discovery_started.set()
        assert release_discovery.wait(10)
        return discovered

    monkeypatch.setattr(broadcast, "_workspace_database", discover)
    with ThreadPoolExecutor(max_workers=2) as pool:
        lookup = pool.submit(broadcast.hub_for, tmp_path)
        try:
            assert discovery_started.wait(5)
            hub = pool.submit(broadcast.hub_for, tmp_path, db=bound).result(timeout=5)
        finally:
            release_discovery.set()
        assert lookup.result(timeout=5) is hub
        assert hub.db is bound


def test_machine_events_do_not_exhaust_discussion_budget(tmp_path):
    bus = MessageBus(tmp_path, max_messages_per_task=2)
    bus.send(task_id="task_1", from_agent_id="agent_a", to_agent_id="agent_b",
             message_type=MessageType.QUESTION, content="Need a fact.")
    for index in range(30):
        bus.send(task_id="task_1", from_agent_id="taskboard", to_agent_id=None,
                 message_type=MessageType.EVIDENCE, content=f"progress {index}",
                 metadata={"kind": "progress"})
    bus.send(task_id="task_1", from_agent_id="agent_a", to_agent_id="agent_b",
             message_type=MessageType.ANSWER, content="Here is the fact.")
    try:
        bus.send(task_id="task_1", from_agent_id="agent_a", to_agent_id="agent_b",
                 message_type=MessageType.QUESTION, content="One more?")
        raised = False
    except RuntimeError:
        raised = True
    assert raised


def test_inbox_does_not_leak_across_tasks(tmp_path):
    bus = MessageBus(tmp_path)
    bus.broadcast("task_1", "agent_a", MessageType.EVIDENCE, "Task one.")
    bus.send(task_id="task_2", from_agent_id="agent_a", to_agent_id="agent_b",
             message_type=MessageType.QUESTION, content="Task two.", root_task_id="task_2")
    inbox = bus.inbox("agent_b", task_id="task_2", root_task_id="task_2")
    assert all(item.task_id == "task_2" for item in inbox)
    assert all("Task one" not in item.content for item in inbox)


def test_broadcast_scope_subscription_duplicate_and_restart(tmp_path):
    from mana_agent.multi_agent.core.types import AgentRole
    registry = AgentRegistry()
    coding = registry.find_by_role(AgentRole.CODING)
    hub = BroadcastHub(tmp_path)
    hub.register_identity(coding.agent_id, role="coding", assignment_id="task-1")
    received = []
    hub.subscribe(Subscription(
        subscriber_id="sub-1", agent_id=coding.agent_id, role="coding",
        topics=frozenset({"task"}), event_types=frozenset({"task.updated"}),
        scope=BroadcastScope(hub.workspace_id, "task-1"),
    ), received.append)
    first = hub.publish(_event(hub, event_id="evt-dup"))
    hub.publish(_event(hub, event_id="evt-dup"))
    assert first.sequence >= 1
    snapshot = hub.snapshot(BroadcastScope(hub.workspace_id, "task-1"))
    assert snapshot["cursor"] >= 1
    restarted = BroadcastHub(tmp_path)
    recovered = restarted.recover()
    assert isinstance(recovered, list)
    other = BroadcastHub(tmp_path)
    leaked = other.inbox_events(coding.agent_id, root_task_id="other-task")
    assert leaked == []


def test_payload_fetch_rechecks_grants(tmp_path):
    from mana_agent.multi_agent.core.types import AgentRole
    registry = AgentRegistry()
    coding = registry.find_by_role(AgentRole.CODING)
    hub = BroadcastHub(tmp_path)
    hub.register_identity(coding.agent_id, role="coding", grants=("evidence.read",))
    ref = hub.store_payload({"body": "secret-range"}, required_grant="evidence.read")
    assert hub.fetch_payload(ref, agent_id=coding.agent_id)["body"] == "secret-range"
    hub.register_identity(coding.agent_id, role="coding", grants=())
    try:
        hub.fetch_payload(ref, agent_id=coding.agent_id)
        denied = False
    except PermissionError:
        denied = True
    assert denied


def test_slow_subscriber_does_not_block_publish(tmp_path):
    from mana_agent.multi_agent.core.types import AgentRole
    registry = AgentRegistry()
    coding = registry.find_by_role(AgentRole.CODING)
    hub = BroadcastHub(tmp_path)
    hub.register_identity(coding.agent_id, role="coding")

    def boom(_event):
        raise RuntimeError("slow")

    hub.subscribe(Subscription(
        subscriber_id="slow", agent_id=coding.agent_id, role="coding",
        topics=frozenset({"*"}), event_types=frozenset({"*"}),
        scope=BroadcastScope(hub.workspace_id, "task-1"),
    ), boom)
    event = hub.publish(_event(hub, event_id="evt-slow", priority="terminal"))
    assert event.event_id == "evt-slow"
    clock = datetime.now(timezone.utc)
    assert clock.tzinfo is not None


def test_committed_subscription_delivery_isolated_from_slow_callback(tmp_path):
    hub = BroadcastHub(tmp_path)
    scope = BroadcastScope(hub.workspace_id, "task-1")
    slow_started, release_slow, fast_finished = Event(), Event(), Event()
    fast_rows = []

    def slow(_event):
        slow_started.set()
        release_slow.wait(5)

    def fast(event):
        rows = hub.inbox_events("fast", root_task_id="task-1")
        fast_rows.append((event.event_id, [row["event_id"] for row in rows]))
        if len(fast_rows) == 2:
            fast_finished.set()

    hub.register_identity("slow", role="coding")
    hub.register_identity("fast", role="coding")
    for subscriber, callback in (("slow", slow), ("fast", fast)):
        hub.subscribe(Subscription(subscriber, subscriber, "coding", frozenset({"task"}),
                                   frozenset({"task.updated"}), scope), callback)
    missed = Event()
    hub.subscribe(Subscription("fast-other", "fast", "coding", frozenset({"other"}),
                               frozenset(), scope), lambda _: missed.set())
    try:
        hub.publish(_event(hub, event_id="one", delivery="subscription"))
        assert slow_started.wait(5)
        hub.publish(_event(hub, event_id="two", delivery="subscription"))
        assert fast_finished.wait(5)
        assert [event_id for event_id, _ in fast_rows] == ["one", "two"]
        assert all(event_id in visible for event_id, visible in fast_rows)
        assert not missed.is_set()
        assert hub._subscriptions["fast"].cursor == 0
        assert hub.inbox_events("fast", root_task_id="other-task") == []
    finally:
        release_slow.set()


def test_transactional_event_rollback_and_cross_hub_sequence(tmp_path):
    first, second = BroadcastHub(tmp_path), BroadcastHub(tmp_path)
    scope = BroadcastScope(first.workspace_id, "task-1")
    event = _event(first, event_id="rolled-back")
    with pytest.raises(RuntimeError, match="roll back"):
        with first.db.transaction() as conn:
            assert first.stage(conn, event)
            raise RuntimeError("roll back")
    assert second.snapshot(scope)["events"] == []
    before = first.publish(_event(first, event_id="before"))
    after = second.publish(_event(second, event_id="after"))
    duplicate = first.publish(_event(first, event_id="after"))
    assert before.sequence < after.sequence == duplicate.sequence
    assert [row["event_id"] for row in first.snapshot(scope)["events"]] == ["before", "after"]


def test_callback_replays_after_acknowledgement_and_recovers_missed_commit(tmp_path):
    writer = BroadcastHub(tmp_path)
    event = writer.publish(_event(writer, event_id="acknowledged"))
    writer.register_identity("reader", role="coding")

    def subscription(hub):
        return Subscription("consumer", "reader", "coding", frozenset({"task"}), frozenset(),
                            BroadcastScope(hub.workspace_id, "task-1"))

    writer.subscribe(subscription(writer))
    writer.acknowledge("consumer", event.sequence)
    writer.publish(_event(writer, event_id="unacknowledged"))

    restarted = BroadcastHub(tmp_path)
    restarted.register_identity("reader", role="coding")
    delivered, recovered = Event(), Event()
    received = []

    def consume(event):
        received.append(event.event_id)
        if event.event_id == "unacknowledged":
            delivered.set()
        if event.event_id == "missed":
            recovered.set()

    resumed = subscription(restarted)
    restarted.subscribe(resumed, consume)
    assert delivered.wait(5), "Subscription must replay from the durable cursor without a new publication"
    assert resumed.cursor == event.sequence
    missed = _event(writer, event_id="missed")
    with writer.db.transaction() as conn:
        writer.stage(conn, missed)
    restarted.recover()
    assert recovered.wait(5), "Recovery must reconcile committed events whose notification was lost"
    assert received == ["unacknowledged", "missed"]
    assert resumed.cursor == event.sequence


def test_replay_and_payload_require_current_grant(tmp_path):
    hub = BroadcastHub(tmp_path)
    scope = BroadcastScope(hub.workspace_id, "task-1", assignment_id="coding-task")
    hub.register_identity("owner", role="coding", assignment_id="coding-task", grants=("source.read",))
    hub.register_identity("sibling", role="coding", assignment_id="sibling")
    hub.subscribe(Subscription("owner-task", "owner", "coding", frozenset(), frozenset(), scope,
                               grants=frozenset({"source.read"})))
    hub.subscribe(Subscription("sibling-task", "sibling", "coding", frozenset(), frozenset(),
                               BroadcastScope(hub.workspace_id, "task-1")))
    ref = hub.store_payload({"body": "retained result"}, required_grant="source.read")
    hub.publish(_event(hub, scope=scope, payload_ref=ref, required_grant="source.read"))
    assert len(hub.inbox_events("owner", root_task_id="task-1")) == 1
    assert hub.inbox_events("sibling", root_task_id="task-1") == []
    hub.register_identity("owner", role="coding", assignment_id="coding-task")
    assert hub.inbox_events("owner", root_task_id="task-1") == []
    with pytest.raises(PermissionError, match="revoked"):
        hub.fetch_payload(ref, agent_id="owner", grants=("source.read",))


def test_workspace_migration_creates_broadcast_tables(tmp_path):
    hub = BroadcastHub(tmp_path)
    with hub.db.connect() as conn:
        versions = {row["version"] for row in conn.execute("SELECT version FROM schema_migrations")}
        tables = {row["name"] for row in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    assert 3 in versions
    assert {"broadcast_events", "broadcast_outbox", "broadcast_payloads", "broadcast_cursors"} <= tables
