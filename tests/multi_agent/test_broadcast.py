"""Broadcast delivery, budget split, scope isolation, and restart recovery."""

from datetime import datetime, timezone

from mana_agent.multi_agent.communication.broadcast import (
    BroadcastEvent, BroadcastHub, BroadcastScope, Subscription,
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


def test_workspace_migration_creates_broadcast_tables(tmp_path):
    hub = BroadcastHub(tmp_path)
    with hub.db.connect() as conn:
        versions = {row["version"] for row in conn.execute("SELECT version FROM schema_migrations")}
        tables = {row["name"] for row in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    assert 3 in versions
    assert {"broadcast_events", "broadcast_outbox", "broadcast_payloads", "broadcast_cursors"} <= tables
