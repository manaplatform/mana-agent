"""Sparse, scoped broadcast interface over existing workspace persistence.

The bus transports facts and requests. It never authorizes execution, never
calls providers from delivery callbacks, and never spends the discussion
budget on machine event traffic.
"""

from __future__ import annotations

from collections import defaultdict
from dataclasses import asdict, dataclass, field
from datetime import datetime, timedelta, timezone
from hashlib import sha256
from pathlib import Path
from threading import RLock, Thread
from typing import Any, Callable, Iterable
from uuid import uuid4
import json
import logging

from mana_agent.config.agent_broadcast import load_agent_broadcast_config
from mana_agent.persistence.workspace_db import WorkspaceDatabase, get_workspace_db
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
    attempt_generation: int = 0
    job_id: str = ""
    owner: str = ""
    status: str = ""
    required_grant: str = ""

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
    wake_on_commit: bool = False


class BroadcastHub:
    """Indexed maps for sender, recipient, role, topic, scope, and event type."""

    def __init__(self, root: str | Path = ".", *, clock: Callable[[], datetime] | None = None,
                 db: WorkspaceDatabase | None = None) -> None:
        self.root = Path(root).resolve()
        self.db = db if db is not None else _workspace_database(self.root)
        self.workspace_id = self.db.workspace_id
        self.clock = clock or _utc_now
        self._lock = RLock()
        self._subscriptions: dict[str, Subscription] = {}
        self._by_recipient: dict[str, set[str]] = defaultdict(set)
        self._by_scope: dict[tuple[str, str], set[str]] = defaultdict(set)
        self._live_agents: dict[str, dict[str, Any]] = {}
        self._callbacks: dict[str, Callable[[BroadcastEvent], None]] = {}
        self._callback_workers: set[tuple[str, int]] = set()
        self._callback_wakes: dict[str, int] = {}
        self._callback_positions: dict[str, int] = {}
        self._ensure_schema()

    def register_identity(self, agent_id: str, *, role: str, parent_agent_id: str = "",
                          grants: Iterable[str] = (), assignment_id: str = "") -> None:
        if not agent_id or agent_id.startswith("agent_name:"):
            raise PermissionError("Broadcast identity requires a live registry agent id")
        with self._lock:
            self._live_agents[agent_id] = {
                "role": role, "parent_agent_id": parent_agent_id,
                "grants": frozenset(grants), "assignment_id": assignment_id,
            }

    def unregister_identity(self, agent_id: str) -> None:
        with self._lock:
            for subscriber_id in tuple(self._by_recipient.get(agent_id, ())):
                self.unsubscribe(subscriber_id)
            self._by_recipient.pop(agent_id, None)
            self._live_agents.pop(agent_id, None)

    def subscribe(self, subscription: Subscription, callback: Callable[[BroadcastEvent], None] | None = None) -> str:
        with self.db.connect() as conn:
            saved = conn.execute("SELECT cursor FROM broadcast_cursors WHERE subscriber_id = ?",
                                 (self._cursor_key(subscription),)).fetchone()
        with self._lock:
            self._authorize_subscriber(subscription)
            if subscription.subscriber_id in self._subscriptions:
                raise ValueError("Broadcast subscription ID already exists")
            if saved:
                subscription.cursor = max(subscription.cursor, saved["cursor"])
            self._subscriptions[subscription.subscriber_id] = subscription
            self._by_recipient[subscription.agent_id].add(subscription.subscriber_id)
            self._by_scope[(subscription.scope.workspace_id, subscription.scope.root_task_id)].add(
                subscription.subscriber_id)
            if callback is not None:
                self._callbacks[subscription.subscriber_id] = callback
        if callback is not None:
            # Register before checking the tail so a concurrent commit is
            # observed here, by the notifier, or by both.
            self._wake_from_store(subscription)
        return subscription.subscriber_id

    @staticmethod
    def _cursor_key(subscription: Subscription) -> str:
        binding = [subscription.subscriber_id, subscription.agent_id, subscription.role,
                   asdict(subscription.scope), sorted(subscription.topics), sorted(subscription.event_types),
                   sorted(subscription.grants)]
        return sha256(json.dumps(binding, sort_keys=True).encode()).hexdigest()

    def unsubscribe(self, subscriber_id: str) -> None:
        with self._lock:
            subscription = self._subscriptions.pop(subscriber_id, None)
            if subscription is None:
                return
            self._by_recipient[subscription.agent_id].discard(subscriber_id)
            self._by_scope[(subscription.scope.workspace_id, subscription.scope.root_task_id)].discard(subscriber_id)
            self._callbacks.pop(subscriber_id, None)
            self._callback_wakes.pop(subscriber_id, None)
            self._callback_positions.pop(subscriber_id, None)

    def publish(self, event: BroadcastEvent) -> BroadcastEvent:
        with self.db.transaction() as conn:
            if self.stage(conn, event):
                self.db.after_commit(lambda: self.notify_committed(event))
        return event

    def stage(self, conn, event: BroadcastEvent) -> bool:
        """Persist an event inside the producer's workspace transaction."""
        self._validate_event(event)
        prior = conn.execute(
            "SELECT sequence FROM broadcast_events WHERE event_id = ?", (event.event_id,),
        ).fetchone()
        if prior:
            event.sequence = int(prior["sequence"])
            return False
        row = conn.execute(
            """SELECT MAX(sequence) AS sequence FROM
               (SELECT MAX(sequence) AS sequence FROM broadcast_events
                UNION ALL SELECT MAX(sequence) AS sequence FROM broadcast_outbox)""",
        ).fetchone()
        event.sequence = max(int(row["sequence"] or 0) + 1, event.sequence)
        encoded = json.dumps(event.compact(), default=str)
        conn.execute(
            "INSERT INTO broadcast_outbox (event_id, sequence, payload, committed) VALUES (?, ?, ?, 1) "
            "ON CONFLICT(event_id) DO UPDATE SET sequence=excluded.sequence, payload=excluded.payload, committed=1",
            (event.event_id, event.sequence, encoded),
        )
        self._persist_event(conn, event, encoded)
        scope_key = (event.scope.workspace_id, event.scope.root_task_id)
        with self._lock:
            has_watcher = any(self._subscriptions[key].wake_on_commit for key in self._by_scope.get(scope_key, ()))
        if has_watcher:
            self.db.after_commit(lambda: self._wake_committed_scope(scope_key, event.sequence))
        return True

    def _wake_committed_scope(self, scope_key: tuple[str, str], sequence: int) -> None:
        """Signal host readiness subscribers from the durable commit watermark."""
        with self._lock:
            for key in self._by_scope.get(scope_key, ()):
                subscription = self._subscriptions[key]
                if subscription.wake_on_commit and key in self._callbacks:
                    self._wake_callback(subscription, sequence)

    def snapshot(self, scope: BroadcastScope, *, after: int = 0, limit: int = 100,
                 topic: str | None = None, through: int | None = None) -> dict[str, Any]:
        with self.db.connect() as conn:
            rows = conn.execute(
                """
                SELECT payload FROM broadcast_events
                WHERE workspace_id = ? AND root_task_id = ? AND sequence > ?
                AND (? IS NULL OR sequence <= ?)
                AND (? IS NULL OR topic = ?)
                ORDER BY sequence ASC LIMIT ?
                """,
                (scope.workspace_id, scope.root_task_id, after, through, through,
                 topic, topic, max(1, min(limit, 500))),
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
        allowed = set(identity.get("grants") or ())
        if grants:
            allowed.intersection_update(grants)
        if required and required not in allowed:
            raise PermissionError("Payload grant is missing or revoked")
        if row["workspace_id"] != self.workspace_id:
            raise PermissionError("Payload belongs to a different workspace")
        return json.loads(row["payload"])

    def recover(self) -> list[str]:
        recovered: list[BroadcastEvent] = []
        with self.db.transaction() as conn:
            rows = conn.execute(
                "SELECT event_id, payload FROM broadcast_outbox WHERE committed = 0 ORDER BY sequence ASC"
            ).fetchall()
            for row in rows:
                event = self._event_from_payload(json.loads(row["payload"]))
                self._persist_event(conn, event, row["payload"])
                conn.execute("UPDATE broadcast_outbox SET committed = 1 WHERE event_id = ?", (event.event_id,))
                recovered.append(event)
        for event in recovered:
            self.notify_committed(event)
        with self._lock:
            callbacks = [self._subscriptions[key] for key in self._callbacks]
        for subscription in callbacks:
            self._wake_from_store(subscription)
        return [event.event_id for event in recovered]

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

    def inbox_events(self, agent_id: str, *, root_task_id: str, after: int = 0,
                     limit: int = 100) -> list[dict[str, Any]]:
        return self.inbox_page(agent_id, root_task_id=root_task_id, after=after, limit=limit)["events"]

    def inbox_page(self, agent_id: str, *, root_task_id: str, after: int = 0,
                   limit: int = 100, topic: str | None = None, through: int | None = None) -> dict[str, Any]:
        snapshot = self.snapshot(BroadcastScope(self.workspace_id, root_task_id), after=after, limit=limit,
                                 topic=topic, through=through)
        with self._lock:
            visible = []
            subscriptions = tuple(self._agent_subscriptions(agent_id))
            for row in snapshot["events"]:
                event = self._event_from_payload(row)
                if any(self._matches(subscription, event) for subscription in subscriptions):
                    visible.append(row)
        return {"cursor": snapshot["cursor"], "events": visible}

    def inbox_pages(self, agent_id: str, *, root_task_id: str, after: int = 0, topic: str):
        """Read through one committed watermark. Later arrivals belong to the next drain."""
        with self.db.connect() as conn:
            row = conn.execute(
                "SELECT MAX(sequence) AS tail FROM broadcast_events "
                "WHERE workspace_id = ? AND root_task_id = ? AND topic = ?",
                (self.workspace_id, root_task_id, topic),
            ).fetchone()
        tail = int(row["tail"] or 0)
        while after < tail:
            page = self.inbox_page(agent_id, root_task_id=root_task_id, after=after, topic=topic, through=tail)
            if page["cursor"] == after:
                break
            yield page
            after = page["cursor"]

    def subscribed_event(self, subscriber_id: str, event_id: str) -> dict[str, Any] | None:
        with self.db.connect() as conn:
            row = conn.execute("SELECT payload FROM broadcast_events WHERE event_id = ?", (event_id,)).fetchone()
        if row is None:
            return None
        payload = json.loads(row["payload"])
        with self._lock:
            subscription = self._subscriptions.get(subscriber_id)
            if subscription and self._matches(subscription, self._event_from_payload(payload)):
                return payload
        return None

    def acknowledge(self, subscriber_id: str, cursor: int) -> None:
        """Record a processed cursor. Delivery alone never acknowledges an event."""
        with self._lock:
            subscription = self._subscriptions[subscriber_id]
            self._authorize_subscriber(subscription)
        with self.db.transaction() as conn:
            conn.execute(
                "INSERT INTO broadcast_cursors (subscriber_id, cursor) VALUES (?, ?) "
                "ON CONFLICT(subscriber_id) DO UPDATE SET cursor=MAX(cursor, excluded.cursor)",
                (self._cursor_key(subscription), cursor),
            )
        with self._lock:
            if self._subscriptions.get(subscriber_id) is subscription:
                subscription.cursor = max(subscription.cursor, cursor)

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
            elif isinstance(value, (list, tuple)):
                cleaned[key] = [self._sanitize({"item": item})["item"] for item in value]
            else:
                cleaned[key] = value
        return cleaned

    def _authorize_subscriber(self, subscription: Subscription) -> None:
        identity = self._live_agents.get(subscription.agent_id)
        if identity is None:
            raise PermissionError("Subscription requires a live agent identity")
        if subscription.scope.workspace_id != self.workspace_id:
            raise PermissionError("Subscription workspace mismatch")
        if identity["role"] != subscription.role:
            raise PermissionError("Subscription role does not match the registered identity")
        assignment = identity["assignment_id"]
        if assignment and subscription.scope.assignment_id and assignment != subscription.scope.assignment_id:
            raise PermissionError("Subscription assignment mismatch")
        if not subscription.grants <= identity["grants"]:
            raise PermissionError("Subscription grant is missing or revoked")

    def _agent_subscriptions(self, agent_id: str) -> Iterable[Subscription]:
        return (
            self._subscriptions[subscriber_id]
            for subscriber_id in self._by_recipient.get(agent_id, ())
        )

    def _eligible(self, subscription: Subscription, event: BroadcastEvent) -> bool:
        try:
            self._authorize_subscriber(subscription)
        except PermissionError:
            return False
        scope = subscription.scope
        identity = self._live_agents[subscription.agent_id]
        if (scope.workspace_id != event.scope.workspace_id or scope.root_task_id != event.scope.root_task_id
                or (scope.assignment_id and scope.assignment_id != event.scope.assignment_id)
                or (scope.worktree_revision and scope.worktree_revision != event.scope.worktree_revision)
                or (scope.resource and scope.resource != event.scope.resource)):
            return False
        if (event.scope.assignment_id and identity["assignment_id"]
                and event.scope.assignment_id != identity["assignment_id"]
                and "broadcast.mission.read" not in identity["grants"]):
            return False
        if event.required_grant and event.required_grant not in identity["grants"]:
            return False
        if event.expires_at and datetime.fromisoformat(event.expires_at) <= self.clock():
            return False
        if subscription.topics and event.topic not in subscription.topics and "*" not in subscription.topics:
            return False
        if (subscription.event_types and event.event_type not in subscription.event_types
                and "*" not in subscription.event_types):
            return False
        addressed = subscription.agent_id in event.recipients
        role_addressed = subscription.role in event.recipient_roles
        if event.delivery == "direct":
            return addressed
        if event.delivery == "multicast":
            return addressed or role_addressed
        return (not event.recipients or addressed) and (not event.recipient_roles or role_addressed)

    def _matches(self, subscription: Subscription, event: BroadcastEvent) -> bool:
        if not self._eligible(subscription, event):
            return False
        if event.delivery != "anycast":
            return True
        scope_key = (event.scope.workspace_id, event.scope.root_task_id)
        first_agent = min(
            self._subscriptions[key].agent_id
            for key in self._by_scope.get(scope_key, ())
            if self._eligible(self._subscriptions[key], event)
        )
        return subscription.agent_id == first_agent

    def notify_committed(self, event: BroadcastEvent) -> None:
        """Wake independent callback readers of the durable mailbox."""
        scope_key = (event.scope.workspace_id, event.scope.root_task_id)
        with self._lock:
            for key in self._by_scope.get(scope_key, ()):
                if key not in self._callbacks or not self._matches(self._subscriptions[key], event):
                    continue
                self._wake_callback(self._subscriptions[key], event.sequence)

    def _wake_from_store(self, subscription: Subscription) -> None:
        with self.db.connect() as conn:
            tail = conn.execute(
                "SELECT MAX(sequence) AS tail FROM broadcast_events WHERE workspace_id = ? AND root_task_id = ?",
                (subscription.scope.workspace_id, subscription.scope.root_task_id),
            ).fetchone()
        with self._lock:
            key = subscription.subscriber_id
            if self._subscriptions.get(key) is subscription and key in self._callbacks:
                self._wake_callback(subscription, int(tail["tail"] or 0))

    def _wake_callback(self, subscription: Subscription, sequence: int) -> None:
        key = subscription.subscriber_id
        if sequence <= max(self._callback_positions.get(key, 0), subscription.cursor):
            return
        self._callback_wakes[key] = max(sequence, self._callback_wakes.get(key, 0))
        worker = (key, id(subscription))
        if worker not in self._callback_workers:
            self._callback_workers.add(worker)
            try:
                Thread(target=self._drain_callback, args=(subscription,), daemon=True,
                       name="mana-broadcast-subscriber").start()
            except RuntimeError:
                self._callback_workers.discard(worker)
                raise

    def _drain_callback(self, subscription: Subscription) -> None:
        # Only a wake watermark lives in memory. A slow callback's queue remains
        # in the durable event stream, and each iteration reads a bounded page.
        subscriber_id = subscription.subscriber_id
        worker = (subscriber_id, id(subscription))
        position = 0
        try:
            with self._lock:
                if self._subscriptions.get(subscriber_id) is not subscription:
                    self._callback_workers.discard(worker)
                    return
                position = max(self._callback_positions.get(subscriber_id, 0), subscription.cursor)
                callback = self._callbacks[subscriber_id]
            while True:
                with self._lock:
                    if self._subscriptions.get(subscriber_id) is not subscription:
                        self._callback_workers.discard(worker)
                        return
                    if position >= self._callback_wakes[subscriber_id]:
                        self._callback_positions[subscriber_id] = position
                        self._callback_workers.discard(worker)
                        return
                page = self.snapshot(subscription.scope, after=position)
                for row in page["events"]:
                    event = self._event_from_payload(row)
                    with self._lock:
                        deliver = (self._subscriptions.get(subscriber_id) is subscription
                                   and self._matches(subscription, event))
                    if deliver:
                        callback(event)
                    position = event.sequence
                position = page["cursor"]
        except Exception:
            with self._lock:
                if self._subscriptions.get(subscriber_id) is subscription:
                    self._callback_positions[subscriber_id] = position
                self._callback_workers.discard(worker)
            logger.debug("Broadcast subscriber delivery failed; events remain available for replay", exc_info=True)
        finally:
            self.db.release_thread_connection()

    @staticmethod
    def _persist_event(conn, event: BroadcastEvent, encoded: str) -> None:
        conn.execute(
            """
            INSERT OR IGNORE INTO broadcast_events
            (event_id, workspace_id, root_task_id, sequence, topic, event_type, payload, created_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (event.event_id, event.scope.workspace_id, event.scope.root_task_id, event.sequence,
             event.topic, event.event_type, encoded, event.created_at),
        )

    def store_payload(self, payload: dict[str, Any], *, required_grant: str = "") -> str:
        with self.db.transaction() as conn:
            return self.stage_payload(conn, payload, required_grant=required_grant)

    def stage_payload(self, conn, payload: dict[str, Any], *, required_grant: str = "") -> str:
        payload_ref = f"payload-{uuid4().hex}"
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
            version=int(payload.get("version") or EVENT_VERSION),
            attempt_generation=int(payload.get("attempt_generation") or 0),
            job_id=payload.get("job_id") or "",
            owner=payload.get("owner") or "",
            status=payload.get("status") or "",
            required_grant=payload.get("required_grant") or "",
        )


_HUBS: dict[WorkspaceDatabase, BroadcastHub] = {}
_ROOT_DATABASES: dict[Path, WorkspaceDatabase] = {}
_HUBS_LOCK = RLock()


def _workspace_database(root: Path) -> WorkspaceDatabase:
    service = WorkspaceService()
    repo = service.register_repository(root)
    workspace = service.workspace_for_repository(repo.repository_id)
    return get_workspace_db(workspace.workspace_id)


def existing_hub(root: str | Path = ".") -> BroadcastHub | None:
    with _HUBS_LOCK:
        return _HUBS.get(_ROOT_DATABASES.get(Path(root).resolve()))


def _bind_hub(root: Path, database: WorkspaceDatabase) -> BroadcastHub:
    hub = _HUBS.get(database)
    if hub is None:
        hub = _HUBS[database] = BroadcastHub(root, db=database)
    _ROOT_DATABASES[root] = database
    return hub


def hub_for(root: str | Path = ".", *, db: WorkspaceDatabase | None = None) -> BroadcastHub:
    key = Path(root).resolve()
    with _HUBS_LOCK:
        if db is not None:
            return _bind_hub(key, db)
        if key in _ROOT_DATABASES:
            return _HUBS[_ROOT_DATABASES[key]]

    # Workspace discovery can open the supervisor store. Holding the hub
    # registry lock across that call would invert the lock order used by
    # evidence publication. Recheck the binding after discovery.
    discovered = _workspace_database(key)
    with _HUBS_LOCK:
        return _bind_hub(key, _ROOT_DATABASES.get(key, discovered))


def publish_board_change(*, root: str | Path, producer: str, topic: str, event_type: str,
                         task_id: str, root_task_id: str, payload: dict[str, Any],
                         revision: str = "", priority: str = "progress",
                         assignment_id: str = "", discover_workspace: bool = True) -> BroadcastEvent | None:
    from mana_agent.services.activity_context import current_activity_context

    activity = current_activity_context()
    enabled = activity.broadcast_enabled if activity else None
    if enabled is None:
        enabled = load_agent_broadcast_config().broadcast_enabled
    if not enabled:
        return None
    scoped = activity if activity and activity.task_id == task_id else None
    hub = scoped.broadcast_hub if scoped else None
    if hub is None:
        hub = hub_for(root) if discover_workspace else existing_hub(root)
    if hub is None:
        return None
    root_task_id = (scoped.root_task_id if scoped else "") or root_task_id or task_id
    event = BroadcastEvent(
        event_id=f"evt-{uuid4().hex}",
        producer=producer,
        task_id=task_id,
        attempt_id=scoped.attempt_id if scoped else "",
        attempt_generation=scoped.attempt_generation if scoped else 0,
        scope=BroadcastScope(hub.workspace_id, root_task_id, assignment_id=assignment_id or (task_id if scoped else ""),
                             worktree_revision=revision),
        sequence=0,
        topic=topic,
        event_type=event_type,
        correlation_id=root_task_id,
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
        from mana_agent.services.activity_context import current_activity_context

        activity = current_activity_context()
        hub = getattr(activity, "broadcast_hub", None) or hub_for(root)
        scoped = activity if activity and activity.task_id == task_id else None
        event = BroadcastEvent(
            event_id=f"evt-{uuid4().hex}",
            producer="control",
            task_id=task_id,
            attempt_id=scoped.attempt_id if scoped else "",
            attempt_generation=scoped.attempt_generation if scoped else 0,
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
