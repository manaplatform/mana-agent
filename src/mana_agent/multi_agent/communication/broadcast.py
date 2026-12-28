"""Sparse, scoped broadcast interface over existing workspace persistence.

The bus transports facts and requests. It never authorizes execution, never
calls providers from delivery callbacks, and never spends the discussion
budget on machine event traffic.
"""

from __future__ import annotations

from collections import defaultdict
from dataclasses import asdict, dataclass, field
from datetime import datetime, timedelta, timezone
from pathlib import Path
from threading import RLock
from typing import Any, Callable, Iterable
from uuid import uuid4
import json
import logging

from mana_agent.config.agent_broadcast import load_agent_broadcast_config
from mana_agent.persistence.workspace_db import get_workspace_db
from mana_agent.utils.redaction import redact_secrets
from mana_agent.workspaces.service import WorkspaceService

logger = logging.getLogger(__name__)

EVENT_VERSION = 1
PRIORITY_ORDER = {
    "cancellation": 0,
    "permission": 1,
    "invalidation": 2,
    "terminal": 3,
    "consultation": 4,
    "progress": 8,
    "default": 5,
}
COALESCE_TOPICS = frozenset({"progress", "task.progress", "coding.progress"})
FORBIDDEN_PAYLOAD_KEYS = frozenset({
    "transcript", "raw_transcript", "hidden_reasoning", "chain_of_thought",
    "api_key", "password", "secret", "token", "authorization",
})
MACHINE_EVENT_KINDS = frozenset({"machine", "progress", "receipt", "invalidation", "control"})


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


def _iso(value: datetime | None = None) -> str:
    return (value or _utc_now()).isoformat()


@dataclass(frozen=True)
class BroadcastScope:
    workspace_id: str
    root_task_id: str
    assignment_id: str = ""
    worktree_revision: str = ""
    resource: str = ""

    def key(self) -> tuple[str, str, str, str, str]:
        return (self.workspace_id, self.root_task_id, self.assignment_id,
                self.worktree_revision, self.resource)


@dataclass
class BroadcastEvent:
    event_id: str
    producer: str
    task_id: str
    attempt_id: str
    scope: BroadcastScope
    sequence: int
    topic: str
    event_type: str
    correlation_id: str
    causation_id: str
    priority: str
    revision: str
    payload_ref: str
    payload: dict[str, Any] = field(default_factory=dict)
    expires_at: str = ""
    version: int = EVENT_VERSION
    delivery: str = "subscription"
    recipients: tuple[str, ...] = ()
    recipient_roles: tuple[str, ...] = ()
    created_at: str = field(default_factory=_iso)

    def compact(self) -> dict[str, Any]:
        body = asdict(self)
        body["scope"] = asdict(self.scope)
        if self.payload_ref:
            body["payload"] = {}
        return body


@dataclass
class Subscription:
    subscriber_id: str
    agent_id: str
    role: str
    topics: frozenset[str]
    event_types: frozenset[str]
    scope: BroadcastScope
    cursor: int = 0
    grants: frozenset[str] = field(default_factory=frozenset)


class BroadcastHub:
    """Indexed maps for sender, recipient, role, topic, scope, and event type."""

    def __init__(self, root: str | Path = ".", *, clock: Callable[[], datetime] | None = None) -> None:
        self.root = Path(root).resolve()
        service = WorkspaceService()
        repo = service.register_repository(self.root)
        workspace = service.workspace_for_repository(repo.repository_id)
        self.workspace_id = workspace.workspace_id
        self.db = get_workspace_db(self.workspace_id)
        self.clock = clock or _utc_now
        self._lock = RLock()
        self._sequence = 0
        self._subscriptions: dict[str, Subscription] = {}
        self._by_recipient: dict[str, set[str]] = defaultdict(set)
        self._by_role: dict[str, set[str]] = defaultdict(set)
        self._by_topic: dict[str, set[str]] = defaultdict(set)
        self._by_type: dict[str, set[str]] = defaultdict(set)
        self._by_scope: dict[tuple[str, str], set[str]] = defaultdict(set)
        self._live_agents: dict[str, dict[str, Any]] = {}
        self._slow: set[str] = set()
        self._delivered: set[str] = set()
        self._callbacks: dict[str, Callable[[BroadcastEvent], None]] = {}
        self._ensure_schema()
        self._load_sequence()

    def register_identity(self, agent_id: str, *, role: str, parent_agent_id: str = "",
                          grants: Iterable[str] = (), assignment_id: str = "") -> None:
        if not agent_id or agent_id.startswith("agent_name:"):
            raise PermissionError("Broadcast identity requires a live registry agent id")
        with self._lock:
            self._live_agents[agent_id] = {
                "role": role, "parent_agent_id": parent_agent_id,
                "grants": frozenset(grants), "assignment_id": assignment_id,
            }

    def subscribe(self, subscription: Subscription, callback: Callable[[BroadcastEvent], None] | None = None) -> str:
        self._authorize_subscriber(subscription)
        with self._lock:
            self._subscriptions[subscription.subscriber_id] = subscription
            self._by_recipient[subscription.agent_id].add(subscription.subscriber_id)
            if subscription.role:
                self._by_role[subscription.role].add(subscription.subscriber_id)
            for topic in subscription.topics or {"*"}:
                self._by_topic[topic].add(subscription.subscriber_id)
            for event_type in subscription.event_types or {"*"}:
                self._by_type[event_type].add(subscription.subscriber_id)
            self._by_scope[(subscription.scope.workspace_id, subscription.scope.root_task_id)].add(
                subscription.subscriber_id)
            if callback is not None:
                self._callbacks[subscription.subscriber_id] = callback
        return subscription.subscriber_id

    def publish(self, event: BroadcastEvent) -> BroadcastEvent:
        self._validate_event(event)
        with self._lock:
            if event.sequence <= 0:
                self._sequence += 1
                event.sequence = self._sequence
            else:
                self._sequence = max(self._sequence, event.sequence)
            if self._duplicate(event.event_id):
                return event
            self._write_outbox(event)
            recipients = self._resolve_recipients(event)
            self._deliver(event, recipients)
            self._commit_outbox(event.event_id)
        return event

    def snapshot(self, scope: BroadcastScope, *, after: int = 0, limit: int = 100) -> dict[str, Any]:
        with self.db.connect() as conn:
            rows = conn.execute(
                """
                SELECT payload FROM broadcast_events
                WHERE workspace_id = ? AND root_task_id = ? AND sequence > ?
                ORDER BY sequence ASC LIMIT ?
                """,
                (scope.workspace_id, scope.root_task_id, after, max(1, min(limit, 500))),
            ).fetchall()
        events = [json.loads(row["payload"]) for row in rows]
        cursor = events[-1]["sequence"] if events else after
        return {"cursor": cursor, "events": events, "scope": asdict(scope)}

    def fetch_payload(self, payload_ref: str, *, agent_id: str, grants: Iterable[str] = ()) -> dict[str, Any]:
        identity = self._live_agents.get(agent_id)
        if identity is None:
            raise PermissionError("Payload reads require a live agent identity")
        with self.db.connect() as conn:
            row = conn.execute(
                "SELECT payload, required_grant, workspace_id FROM broadcast_payloads WHERE payload_ref = ?",
                (payload_ref,),
            ).fetchone()
        if row is None:
            raise FileNotFoundError(payload_ref)
        required = str(row["required_grant"] or "")
        allowed = set(identity.get("grants") or ()) | set(grants)
        if required and required not in allowed:
            raise PermissionError("Payload grant is missing or revoked")
        if row["workspace_id"] != self.workspace_id:
            raise PermissionError("Payload belongs to a different workspace")
        return json.loads(row["payload"])

    def recover(self) -> list[str]:
        recovered = []
        with self.db.transaction() as conn:
            rows = conn.execute(
                "SELECT event_id, payload FROM broadcast_outbox WHERE committed = 0 ORDER BY sequence ASC"
            ).fetchall()
            for row in rows:
                event = self._event_from_payload(json.loads(row["payload"]))
                recipients = self._resolve_recipients(event)
                self._deliver(event, recipients)
                conn.execute("UPDATE broadcast_outbox SET committed = 1 WHERE event_id = ?", (event.event_id,))
                recovered.append(event.event_id)
        return recovered

    def rebuild_from_state(self, scope: BroadcastScope, snapshots: Iterable[dict[str, Any]]) -> int:
        count = 0
        for snapshot in snapshots:
            event = BroadcastEvent(
                event_id=f"rebuild-{uuid4().hex}",
                producer=str(snapshot.get("producer") or "taskboard"),
                task_id=str(snapshot.get("task_id") or scope.root_task_id),
                attempt_id=str(snapshot.get("attempt_id") or ""),
                scope=scope,
                sequence=0,
                topic=str(snapshot.get("topic") or "task"),
                event_type=str(snapshot.get("event_type") or "task.updated"),
                correlation_id=str(snapshot.get("correlation_id") or scope.root_task_id),
                causation_id=str(snapshot.get("causation_id") or ""),
                priority="progress",
                revision=str(snapshot.get("revision") or ""),
                payload_ref="",
                payload=self._sanitize(snapshot.get("payload") or snapshot),
                delivery="subscription",
            )
            self.publish(event)
            count += 1
        return count

    def inbox_events(self, agent_id: str, *, root_task_id: str, after: int = 0) -> list[dict[str, Any]]:
        identity = self._live_agents.get(agent_id)
        if identity is None:
            return []
        snapshot = self.snapshot(
            BroadcastScope(self.workspace_id, root_task_id), after=after,
        )
        visible = []
        for event in snapshot["events"]:
            recipients = set(event.get("recipients") or ())
            roles = set(event.get("recipient_roles") or ())
            if event.get("delivery") == "broadcast" or agent_id in recipients or identity["role"] in roles:
                if event.get("scope", {}).get("root_task_id") == root_task_id:
                    visible.append(event)
        return visible

    def _ensure_schema(self) -> None:
        with self.db.transaction() as conn:
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS broadcast_events (
                    event_id TEXT PRIMARY KEY,
                    workspace_id TEXT NOT NULL,
                    root_task_id TEXT NOT NULL,
                    sequence INTEGER NOT NULL,
                    topic TEXT NOT NULL,
                    event_type TEXT NOT NULL,
                    payload TEXT NOT NULL,
                    created_at TEXT NOT NULL
                )
                """
            )
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS broadcast_outbox (
                    event_id TEXT PRIMARY KEY,
                    sequence INTEGER NOT NULL,
                    payload TEXT NOT NULL,
                    committed INTEGER NOT NULL DEFAULT 0
                )
                """
            )
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS broadcast_payloads (
                    payload_ref TEXT PRIMARY KEY,
                    workspace_id TEXT NOT NULL,
                    required_grant TEXT NOT NULL DEFAULT '',
                    payload TEXT NOT NULL
                )
                """
            )
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS broadcast_cursors (
                    subscriber_id TEXT PRIMARY KEY,
                    cursor INTEGER NOT NULL DEFAULT 0
                )
                """
            )

    def _load_sequence(self) -> None:
        with self.db.connect() as conn:
            row = conn.execute("SELECT MAX(sequence) AS sequence FROM broadcast_events").fetchone()
        self._sequence = int(row["sequence"] or 0) if row is not None else 0

    def _validate_event(self, event: BroadcastEvent) -> None:
        if event.scope.workspace_id != self.workspace_id:
            raise PermissionError("Broadcast scope workspace does not match the hub")
        if not event.producer or event.producer not in self._live_agents and event.producer not in {
            "taskboard", "evidence", "supervisor", "consultation", "control", "progress", "locks",
        }:
            if event.producer not in self._live_agents:
                # Host producers are allowed; agent producers must be live.
                if event.producer.startswith("agent_") or event.producer.startswith("subagent_"):
                    raise PermissionError("Unknown broadcast producer")
        event.payload = self._sanitize(event.payload)

    def _sanitize(self, payload: dict[str, Any]) -> dict[str, Any]:
        cleaned = {}
        for key, value in dict(payload or {}).items():
            if str(key).lower() in FORBIDDEN_PAYLOAD_KEYS:
                continue
            if isinstance(value, str):
                cleaned[key] = redact_secrets(value)
            elif isinstance(value, dict):
                cleaned[key] = self._sanitize(value)
            else:
                cleaned[key] = value
        return cleaned

    def _authorize_subscriber(self, subscription: Subscription) -> None:
        identity = self._live_agents.get(subscription.agent_id)
        if identity is None:
            raise PermissionError("Subscription requires a live agent identity")
        if subscription.scope.workspace_id != self.workspace_id:
            raise PermissionError("Subscription workspace mismatch")

    def _resolve_recipients(self, event: BroadcastEvent) -> list[str]:
        candidates: set[str] = set()
        if event.delivery == "direct" and event.recipients:
            candidates.update(event.recipients)
        elif event.delivery == "anycast":
            for agent_id, identity in self._live_agents.items():
                if event.recipient_roles and identity["role"] not in event.recipient_roles:
                    continue
                if event.scope.assignment_id and identity.get("assignment_id") not in {"", event.scope.assignment_id}:
                    continue
                candidates.add(agent_id)
                break
        elif event.delivery == "multicast":
            candidates.update(event.recipients)
            for agent_id, identity in self._live_agents.items():
                if identity["role"] in event.recipient_roles:
                    candidates.add(agent_id)
        else:
            scoped = self._by_scope.get((event.scope.workspace_id, event.scope.root_task_id), set())
            topic_hits = self._by_topic.get(event.topic, set()) | self._by_topic.get("*", set())
            type_hits = self._by_type.get(event.event_type, set()) | self._by_type.get("*", set())
            for subscriber_id in scoped & topic_hits & type_hits:
                subscription = self._subscriptions.get(subscriber_id)
                if subscription is None:
                    continue
                if event.recipients and subscription.agent_id not in event.recipients:
                    continue
                if event.recipient_roles and subscription.role not in event.recipient_roles:
                    continue
                candidates.add(subscription.agent_id)
            if event.delivery == "broadcast":
                for agent_id, identity in self._live_agents.items():
                    if event.scope.assignment_id and identity.get("assignment_id") not in {"", event.scope.assignment_id}:
                        continue
                    candidates.add(agent_id)
        resolved = []
        for agent_id in candidates:
            identity = self._live_agents.get(agent_id)
            if identity is None:
                continue
            resolved.append(agent_id)
        return resolved

    def _deliver(self, event: BroadcastEvent, recipients: list[str]) -> None:
        compact = event.compact()
        coalesced = event.topic in COALESCE_TOPICS or event.priority == "progress"
        for agent_id in recipients:
            if agent_id in self._slow and event.priority not in {"cancellation", "permission", "invalidation", "terminal"}:
                continue
            for subscriber_id in self._by_recipient.get(agent_id, ()):
                callback = self._callbacks.get(subscriber_id)
                if callback is None:
                    continue
                try:
                    callback(event)
                except Exception:
                    self._slow.add(agent_id)
                    logger.debug("Broadcast subscriber isolated after delivery failure", exc_info=True)
            subscription_ids = self._by_recipient.get(agent_id, ())
            for subscriber_id in subscription_ids:
                subscription = self._subscriptions.get(subscriber_id)
                if subscription is None:
                    continue
                if coalesced:
                    subscription.cursor = max(subscription.cursor, event.sequence)
                else:
                    subscription.cursor = event.sequence
        self._persist_event(event, compact)

    def _write_outbox(self, event: BroadcastEvent) -> None:
        payload = json.dumps(event.compact(), default=str)
        with self.db.transaction() as conn:
            conn.execute(
                "INSERT OR REPLACE INTO broadcast_outbox (event_id, sequence, payload, committed) VALUES (?, ?, ?, 0)",
                (event.event_id, event.sequence, payload),
            )

    def _commit_outbox(self, event_id: str) -> None:
        with self.db.transaction() as conn:
            conn.execute("UPDATE broadcast_outbox SET committed = 1 WHERE event_id = ?", (event_id,))

    def _persist_event(self, event: BroadcastEvent, compact: dict[str, Any]) -> None:
        with self.db.transaction() as conn:
            conn.execute(
                """
                INSERT OR IGNORE INTO broadcast_events
                (event_id, workspace_id, root_task_id, sequence, topic, event_type, payload, created_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (event.event_id, event.scope.workspace_id, event.scope.root_task_id, event.sequence,
                 event.topic, event.event_type, json.dumps(compact, default=str), event.created_at),
            )
        self._delivered.add(event.event_id)

    def _duplicate(self, event_id: str) -> bool:
        if event_id in self._delivered:
            return True
        with self.db.connect() as conn:
            row = conn.execute("SELECT 1 FROM broadcast_events WHERE event_id = ?", (event_id,)).fetchone()
        return row is not None

    def store_payload(self, payload: dict[str, Any], *, required_grant: str = "") -> str:
        payload_ref = f"payload-{uuid4().hex}"
        with self.db.transaction() as conn:
            conn.execute(
                "INSERT INTO broadcast_payloads (payload_ref, workspace_id, required_grant, payload) VALUES (?, ?, ?, ?)",
                (payload_ref, self.workspace_id, required_grant, json.dumps(self._sanitize(payload), default=str)),
            )
        return payload_ref

    def _event_from_payload(self, payload: dict[str, Any]) -> BroadcastEvent:
        scope = payload.get("scope") or {}
        return BroadcastEvent(
            event_id=payload["event_id"],
            producer=payload["producer"],
            task_id=payload["task_id"],
            attempt_id=payload.get("attempt_id") or "",
            scope=BroadcastScope(
                workspace_id=scope.get("workspace_id") or self.workspace_id,
                root_task_id=scope.get("root_task_id") or payload["task_id"],
                assignment_id=scope.get("assignment_id") or "",
                worktree_revision=scope.get("worktree_revision") or "",
                resource=scope.get("resource") or "",
            ),
            sequence=int(payload.get("sequence") or 0),
            topic=payload.get("topic") or "",
            event_type=payload.get("event_type") or "",
            correlation_id=payload.get("correlation_id") or "",
            causation_id=payload.get("causation_id") or "",
            priority=payload.get("priority") or "default",
            revision=payload.get("revision") or "",
            payload_ref=payload.get("payload_ref") or "",
            payload=payload.get("payload") or {},
            expires_at=payload.get("expires_at") or "",
            delivery=payload.get("delivery") or "subscription",
            recipients=tuple(payload.get("recipients") or ()),
            recipient_roles=tuple(payload.get("recipient_roles") or ()),
            created_at=payload.get("created_at") or _iso(),
        )


_HUBS: dict[str, BroadcastHub] = {}
_HUBS_LOCK = RLock()


def existing_hub(root: str | Path = ".") -> BroadcastHub | None:
    key = str(Path(root).resolve())
    with _HUBS_LOCK:
        return _HUBS.get(key)


def hub_for(root: str | Path = ".") -> BroadcastHub:
    key = str(Path(root).resolve())
    with _HUBS_LOCK:
        hub = _HUBS.get(key)
        if hub is None:
            hub = BroadcastHub(root)
            _HUBS[key] = hub
        return hub


def publish_board_change(*, root: str | Path, producer: str, topic: str, event_type: str,
                         task_id: str, root_task_id: str, payload: dict[str, Any],
                         revision: str = "", priority: str = "progress",
                         assignment_id: str = "") -> BroadcastEvent | None:
    config = load_agent_broadcast_config()
    if not config.broadcast_enabled:
        return None
    hub = hub_for(root)
    event = BroadcastEvent(
        event_id=f"evt-{uuid4().hex}",
        producer=producer,
        task_id=task_id,
        attempt_id="",
        scope=BroadcastScope(hub.workspace_id, root_task_id or task_id, assignment_id=assignment_id,
                             worktree_revision=revision),
        sequence=0,
        topic=topic,
        event_type=event_type,
        correlation_id=root_task_id or task_id,
        causation_id=task_id,
        priority=priority,
        revision=revision,
        payload_ref="",
        payload=payload,
        delivery="broadcast" if topic in {"control", "invalidation"} else "subscription",
        expires_at=_iso(_utc_now() + timedelta(hours=12)) if priority == "progress" else "",
    )
    try:
        return hub.publish(event)
    except Exception:
        logger.debug("Board broadcast publish skipped", exc_info=True)
        return None


def publish_review(*, root: str | Path, task_id: str, root_task_id: str, event_type: str,
                   payload: dict[str, Any], causation_id: str = "") -> BroadcastEvent | None:
    """Publish a Main coding review event on the broadcast hub.

    Review delivery is a control-plane signal for the coding assignment. It
    uses the hub even when optional board-delta broadcast is disabled.
    """
    try:
        hub = hub_for(root)
        event = BroadcastEvent(
            event_id=f"evt-{uuid4().hex}",
            producer="control",
            task_id=task_id,
            attempt_id="",
            scope=BroadcastScope(hub.workspace_id, root_task_id or task_id, assignment_id=task_id),
            sequence=0,
            topic="review",
            event_type=event_type,
            correlation_id=root_task_id or task_id,
            causation_id=causation_id or task_id,
            priority="default",
            revision="",
            payload_ref="",
            payload=payload,
            delivery="broadcast",
        )
        return hub.publish(event)
    except Exception:
        logger.debug("Main review broadcast publish skipped", exc_info=True)
        return None
