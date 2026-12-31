"""Model-selectable peer consultation over DecisionRoom and the broadcast hub."""

from __future__ import annotations

from dataclasses import dataclass, field
from contextlib import nullcontext
from datetime import datetime, timedelta, timezone
from hashlib import sha256
from pathlib import Path
from threading import Event, RLock
from concurrent.futures import ThreadPoolExecutor, as_completed
from contextvars import copy_context
from typing import Any, Callable
from uuid import uuid4
import json
import logging

from mana_agent.config.agent_broadcast import AgentBroadcastConfig, CONSULT_PEER_TOOL, load_agent_broadcast_config
from mana_agent.multi_agent.communication.broadcast import BroadcastEvent, BroadcastScope, Subscription, hub_for
from mana_agent.multi_agent.communication.decision_room import DecisionRoom
from mana_agent.multi_agent.communication.message_bus import MessageBus
from mana_agent.multi_agent.core.types import MessageType
from mana_agent.multi_agent.taskboard.taskboard import TaskBoard
from mana_agent.tool_runtime.registry import ToolRegistration
from mana_agent.services.activity_context import current_activity_context
from mana_agent.chat.activity import safe_text
from mana_agent.utils.redaction import redact_secrets

logger = logging.getLogger(__name__)


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


def consultation_signals(progress) -> list[str]:
    notes = []
    if getattr(progress, "inspection_streak", 0) >= 2:
        notes.append("consecutive inspections")
    if getattr(progress, "decisions_without_outcome", 0) >= 2:
        notes.append("no settled engineering outcome yet")
    recent = getattr(progress, "recent", []) or []
    reasons = [str((row.get("assessment") or {}).get("reason") or "") for row in recent[-6:]]
    if any("conflict" in reason for reason in reasons):
        notes.append("conflicting evidence")
    if sum(1 for reason in reasons if "fail" in reason) >= 2:
        notes.append("repeated verification or patch failure")
    return notes


def blocker_fingerprint(*, goal: str, failure: str, revision: str, missing_fact: str) -> str:
    payload = json.dumps({"goal": goal, "failure": failure, "revision": revision, "missing_fact": missing_fact},
                         sort_keys=True)
    return sha256(payload.encode()).hexdigest()


@dataclass
class ConsultationRequest:
    request_id: str
    task_id: str
    owner_agent_id: str
    fingerprint: str
    question: str
    goal: str
    constraints: str
    revision: str
    evidence_refs: tuple[str, ...]
    observed_failure: str
    ruled_out: tuple[str, ...]
    missing_fact: str
    requested_outcome: str
    peers: tuple[str, ...]
    deadline: datetime
    status: str = "open"
    replies: list[dict[str, Any]] = field(default_factory=list)
    stop: Event = field(default_factory=Event, repr=False)
    first_ready: Event = field(default_factory=Event, repr=False)
    closed: bool = False
    first_waiters: int = 0
    settled_peers: int = 0
    rejected_peers: int = 0
    first_reply_at: str = ""
    last_reply_at: str = ""


@dataclass
class ConsultationReply:
    request_id: str
    peer_agent_id: str
    hypothesis: str
    evidence_ids: tuple[str, ...]
    proposed_change: str
    expected_result: str
    falsification: str
    risks: str
    uncertainty: str
    insufficient_evidence: bool = False
    revision: str = ""
    peer_slot: str = ""


class ConsultationService:
    def __init__(self, root: str | Path, taskboard: TaskBoard, *,
                 registry=None, peer_solver: Callable[[ConsultationRequest, str], ConsultationReply] | None = None,
                 clock: Callable[[], datetime] | None = None, config: AgentBroadcastConfig | None = None) -> None:
        self.root = Path(root).resolve()
        self.taskboard = taskboard
        self.registry = registry
        self.peer_solver = peer_solver
        self.clock = clock or _utc_now
        self.config = config or load_agent_broadcast_config()
        self.bus = MessageBus(self.root)
        self.room = DecisionRoom(self.root, taskboard, self.bus)
        self._lock = RLock()
        self._open: dict[str, ConsultationRequest] = {}
        self._by_fingerprint: dict[tuple[str, str, str], str] = {}
        self._peer_counts: dict[tuple[str, str, str], int] = {}
        self._rounds: dict[tuple[str, str], int] = {}
        self._delivered: set[str] = set()
        self._replay_cursor = 0
        self._replay_subscription = None
        self.validate_source_citation: Callable[[str], bool] | None = None
        self._records: list[dict[str, Any]] = []
        self._executor = ThreadPoolExecutor(max_workers=2, thread_name_prefix="mana-advice")
        self._pending = {}
        self._closed = False

    def schedule(self, arguments, *, owner_agent_id, task_id, revision):
        """Submit the consultation and return a handle before peers respond."""
        request, reused, error = self._submit(
            arguments, owner_agent_id=owner_agent_id, task_id=task_id, revision=revision,
        )
        if error is not None:
            return error
        return {
            "ok": True, "pending": not request.closed, "request_id": request.request_id,
            "reused": reused, "advisory": True, "counts_as_progress": False,
            "continue_locally": True, "counts_as_verification": False,
        }

    def bind_consumer(self, *, owner_agent_id: str, task_id: str) -> None:
        context = current_activity_context()
        if context is None or context.broadcast_hub is None:
            return
        if task_id != context.task_id:
            raise PermissionError("Consultation consumer must own its active assignment")
        hub = context.broadcast_hub
        grant = self._grant(task_id, owner_agent_id)
        # Only the Gateway binds this subscription after selecting the operator's
        # Coding assignment. The grant names this purpose and exact assignment.
        self._replay_subscription = Subscription(
            f"consultation-{uuid4().hex}", owner_agent_id, "coding",
            frozenset({"consultation"}),
            frozenset({"consultation.requested", "consultation.reply", "consultation.closed"}),
            BroadcastScope(hub.workspace_id, context.root_task_id, assignment_id=task_id),
            grants=frozenset({grant}),
        )
        with context.publication():
            hub.register_identity(owner_agent_id, role="coding", assignment_id=task_id, grants=(grant,))
            hub.subscribe(self._replay_subscription)

    @staticmethod
    def _grant(task_id: str, owner_agent_id: str) -> str:
        return f"consultation:{task_id}:{owner_agent_id}"

    def restore_consumed(self, identities) -> None:
        self._delivered.update(identity for identity in identities if isinstance(identity, str))

    def _current_citations(self, task_id, citations) -> bool:
        if not citations:
            return True
        context = current_activity_context()
        if context is None or context.supervisor is None:
            return True  # Standalone peer callers supply their own evidence identifiers.
        from mana_agent.repository_evidence.models import EvidenceRef
        from mana_agent.repository_evidence.tasks import validate_assignment

        task = self.taskboard.get_task(task_id)
        if task_id != context.task_id or task.root_task_id != context.root_task_id:
            return False
        try:
            validate_assignment(self.taskboard, task_id)
            receipt_refs = [item for item in citations if item.startswith("receipt:")]
            if any(self.validate_source_citation is None or not self.validate_source_citation(item)
                   for item in receipt_refs):
                return False
            board_refs = [item for item in citations if not item.startswith("receipt:")]
            if not board_refs:
                return True
            linked = [EvidenceRef.model_validate(row) for row in task.evidence_refs]
            board = self.taskboard.evidence_board(root=self.root, repository_id=task.primary_repository_id)
            for citation in board_refs:
                matches = [ref for ref in linked if citation == f"{ref.evidence_id}:{ref.revision}"]
                if len(matches) != 1 or not board.get(matches[0]).usable:
                    return False
        except (KeyError, ValueError, OSError):
            return False
        return True

    def _recorded_rounds(self, request: ConsultationRequest) -> tuple[int, int]:
        context = current_activity_context()
        subscription = self._replay_subscription
        if context is None or context.supervisor is None or subscription is None:
            return 0, 0
        attempts = set(context.supervisor.get_task(request.task_id).attempt_ids)
        rounds, peers, cursor = 0, 0, 0
        while rounds < self.config.consultation_rounds:
            page = context.broadcast_hub.inbox_page(
                subscription.agent_id, root_task_id=subscription.scope.root_task_id,
                after=cursor, topic="consultation", limit=64,
            )
            for event in page["events"]:
                if (event["event_type"] != "consultation.requested" or event["task_id"] != request.task_id
                        or event["attempt_id"] == context.attempt_id or event["attempt_id"] not in attempts
                        or event["owner"] != request.owner_agent_id):
                    continue
                rounds += 1
                if event["causation_id"] == request.fingerprint:
                    peers += len(event["payload"].get("peers", ()))
            if cursor == page["cursor"]:
                break
            cursor = page["cursor"]
        return rounds, peers

    def drain(self):
        with self._lock:
            if self._closed:
                return
            ready = []
            for request in self._open.values():
                if not self._current(request) or (request.closed and request.status not in {"answered", "timeout"}):
                    continue
                for index, reply in enumerate(request.replies):
                    if (reply["reply_id"] in self._delivered or (index == 0 and request.first_waiters)
                            or not self._peer_is_current(request.owner_agent_id, reply["peer_agent_id"])
                            or not self._current_citations(request.task_id, reply["evidence_ids"])):
                        continue
                    ready.append(self._result(request, reused=False, replies=(reply,)))
        recovered, cursor = self._recover_replies()
        # Older durable replies precede new local advice at this boundary.
        for result in (*recovered, *ready):
            reply_id = result["advice"]["reply_id"]
            with self._lock:
                if reply_id in self._delivered:
                    continue
                self._delivered.add(reply_id)
            yield result
        self._replay_cursor = max(self._replay_cursor, cursor)

    def _recover_replies(self) -> tuple[list[dict[str, Any]], int]:
        context = current_activity_context()
        subscription = self._replay_subscription
        if context is None or subscription is None or context.broadcast_hub is None or context.supervisor is None:
            return [], self._replay_cursor
        hub = context.broadcast_hub
        replies = []
        retired = {}
        accepted = {}
        cursor = self._replay_cursor

        def replay_events():
            nonlocal cursor
            for page in hub.inbox_pages(subscription.agent_id, root_task_id=subscription.scope.root_task_id,
                                        after=cursor, topic="consultation"):
                yield from page["events"]
                cursor = page["cursor"]

        with self._lock, context.publication():
            current_task = context.supervisor.get_task(context.task_id)
            board_task = self.taskboard.get_task(context.task_id)
            owner = self.registry.agents.get(subscription.agent_id) if self.registry is not None else None
            if (owner is None or getattr(owner.state, "value", "") == "done"
                    or subscription.agent_id not in {board_task.owner_agent_id, *board_task.assigned_agent_ids,
                                                     *board_task.assigned_subagent_ids}):
                return [], cursor
            prior_attempts = set(current_task.attempt_ids)
            revision = self.current_revision()
            workspace = self._worktree_binding(board_task)
            for event in replay_events():
                if (event["task_id"] != context.task_id or event["attempt_id"] not in prior_attempts
                        or event["owner"] != subscription.agent_id):
                    continue
                origin = context.supervisor.store.get_attempt(event["attempt_id"])
                if (origin is None or origin.task_id != context.task_id or origin.generation != event["attempt_generation"]
                        or origin.generation > context.attempt_generation):
                    continue
                if event["event_type"] == "consultation.requested":
                    if (origin.generation < context.attempt_generation
                            and event["payload"].get("worktree_binding", workspace) == workspace):
                        retired[event["correlation_id"]] = event
                    continue
                if event["event_type"] != "consultation.reply":
                    continue
                if event["correlation_id"] in retired:
                    accepted[event["correlation_id"]] = accepted.get(event["correlation_id"], 0) + 1
                # The live first-reply and advisory paths preserve local ordering.
                if event["correlation_id"] in self._open or revision != event["revision"]:
                    continue
                request_id = event["correlation_id"]
                requested = hub.subscribed_event(subscription.subscriber_id, f"consultation.requested:{request_id}")
                if (not requested or requested["attempt_id"] != event["attempt_id"]
                        or requested["owner"] != event["owner"]
                        or requested["causation_id"] != event["causation_id"] or requested["revision"] != revision):
                    continue
                details = requested["payload"]
                if details.get("worktree_binding", workspace) != workspace:
                    continue
                try:
                    deadline = datetime.fromisoformat(details["deadline"])
                    accepted_at = datetime.fromisoformat(event["created_at"])
                    if accepted_at > deadline:
                        continue
                except (KeyError, TypeError, ValueError):
                    continue
                closure = hub.subscribed_event(subscription.subscriber_id,
                                               f"consultation.closed:{request_id}")
                if closure and closure["payload"]["status"] not in {"answered", "timeout", "shutdown", "interrupted"}:
                    continue
                ref = event.get("payload_ref")
                if not ref:
                    continue
                try:
                    reply = hub.fetch_payload(ref, agent_id=subscription.agent_id, grants=subscription.grants)
                except (PermissionError, FileNotFoundError):
                    continue
                if (reply.get("request_id") != request_id or reply.get("revision") != revision
                        or reply.get("peer_agent_id") not in details.get("peers", ())
                        or not self._peer_is_current(event["owner"], reply.get("peer_agent_id"))
                        or not set(reply.get("evidence_ids") or ()).issubset(details.get("evidence_refs", ()))
                        or not self._current_citations(context.task_id, reply.get("evidence_ids", ()))):
                    continue
                if reply.get("reply_id") and reply["reply_id"] not in self._delivered:
                    replies.append({"ok": True, "advice": reply, "replies": [reply],
                                    "request_id": request_id, "advisory": True,
                                    "counts_as_progress": False, "counts_as_verification": False})
            for request_id, request in retired.items():
                self._reconcile_retired_close(hub, subscription, request_id, request, accepted.get(request_id, 0))
        return replies, cursor

    def _worktree_binding(self, task):
        return sha256(json.dumps([str(self.root), task.workspace_id, task.primary_repository_id]).encode()).hexdigest()

    def _reconcile_retired_close(self, hub, subscription, request_id, request, accepted):
        event_id = f"consultation.closed:{request_id}"
        if hub.subscribed_event(subscription.subscriber_id, event_id) is not None:
            return
        hub.publish(BroadcastEvent(
            event_id=event_id, producer="consultation", task_id=request["task_id"],
            attempt_id=request["attempt_id"], attempt_generation=request["attempt_generation"],
            scope=subscription.scope, sequence=0, topic="consultation", event_type="consultation.closed",
            correlation_id=request_id, causation_id=request["causation_id"], priority="consultation",
            revision=request["revision"], payload_ref="", owner=request["owner"],
            required_grant=request["required_grant"], delivery="direct", recipients=(request["owner"],),
            payload={"request_id": request_id, "status": "interrupted", "accepted": accepted,
                     "invited": len(request["payload"].get("peers", ()))},
        ))

    def shutdown(self):
        with self._lock:
            self._closed = True
            active = [request.request_id for request in self._open.values() if not request.closed]
        for request_id in active:
            self.close(request_id, reason="shutdown")
        context = current_activity_context()
        if context and context.broadcast_hub and self._replay_subscription:
            context.broadcast_hub.unsubscribe(self._replay_subscription.subscriber_id)
        self._executor.shutdown(wait=False, cancel_futures=True)

    def signals(self, progress) -> list[str]:
        return consultation_signals(progress)

    def consult(self, arguments: dict[str, Any], *, owner_agent_id: str, task_id: str,
                revision: str) -> dict[str, Any]:
        request, reused, error = self._submit(
            arguments, owner_agent_id=owner_agent_id, task_id=task_id, revision=revision,
            wait_for_first=True,
        )
        if error is not None:
            return error
        try:
            remaining = max(0.0, (request.deadline - self.clock()).total_seconds())
            if not request.first_ready.wait(remaining):
                self.close(request.request_id, reason="timeout")
            with self._lock:
                replies = [reply for reply in request.replies[:1] if self._current(request)
                           and self._peer_is_current(request.owner_agent_id, reply["peer_agent_id"])
                           and self._current_citations(task_id, reply["evidence_ids"])]
                self._delivered.update(reply["reply_id"] for reply in replies)
                return self._result(request, reused=reused, replies=replies)
        finally:
            with self._lock:
                request.first_waiters -= 1

    def _submit(self, arguments, *, owner_agent_id, task_id, revision, wait_for_first=False):
        config = self.config
        if not config.consultation_enabled:
            return None, False, {"ok": False, "error_code": "CONSULTATION_DISABLED",
                                 "error": "Peer consultation is disabled for this run."}
        request = self._build_request(arguments, owner_agent_id=owner_agent_id, task_id=task_id, revision=revision)
        if not self._current_citations(task_id, request.evidence_refs):
            return None, False, {"ok": False, "error_code": "CONSULTATION_EVIDENCE_UNAVAILABLE",
                                 "continue_locally": True}
        key = (task_id, owner_agent_id, request.fingerprint)
        with self._lock:
            if self._closed:
                return None, False, {"ok": False, "error_code": "CONSULTATION_CLOSED"}
            self._pending = {identity: future for identity, future in self._pending.items() if not future.done()}
            existing_id = self._by_fingerprint.get(key)
            if existing_id:
                existing = self._open[existing_id]
                if not existing.closed or existing.status == "answered":
                    existing.first_waiters += int(wait_for_first)
                    return existing, True, None
            used = self._peer_counts.get(key, 0)
            round_key = (task_id, owner_agent_id)
            rounds = self._rounds.get(round_key, 0)
            if rounds >= config.consultation_rounds:
                return None, False, {"ok": False, "error_code": "CONSULTATION_ROUND_LIMIT",
                                     "continue_locally": True}
            recorded, invited = self._recorded_rounds(request)
            if rounds + recorded >= config.consultation_rounds:
                return None, False, {"ok": False, "error_code": "CONSULTATION_ROUND_LIMIT",
                                     "continue_locally": True}
            if used + invited >= config.consultation_peers:
                return None, False, {"ok": False, "error_code": "CONSULTATION_PEER_LIMIT",
                                     "continue_locally": True}
            if len(self._pending) >= 2:
                return None, False, {"ok": False, "error_code": "CONSULTATION_BUSY", "continue_locally": True}
            request.peers = request.peers[:config.consultation_peers - used - invited]
            self._peer_counts[key] = used + len(request.peers)
            self._rounds[round_key] = rounds + 1
            self._open[request.request_id] = request
            self._by_fingerprint[key] = request.request_id
            request.first_waiters = int(wait_for_first)
            self._pending[key] = self._executor.submit(copy_context().run, self._collect, request)
        return request, False, None

    def _current(self, request: ConsultationRequest) -> bool:
        revision = getattr(self, "current_revision", None)
        if revision is not None and revision() != request.revision:
            return False
        context = current_activity_context()
        if context is None or context.supervisor is None:
            return True
        task = self.taskboard.get_task(request.task_id)
        return (context.task_id == task.task_id and context.root_task_id == task.root_task_id
                and request.owner_agent_id in {task.owner_agent_id, *task.assigned_agent_ids,
                                               *task.assigned_subagent_ids})

    def _collect(self, request: ConsultationRequest) -> None:
        reason = "no_peer"
        try:
            if request.stop.is_set():
                return
            discussion = self.room.open_discussion(
                request.task_id, f"Consultation {request.fingerprint[:12]}",
                [request.owner_agent_id, *request.peers], created_by_agent_id=request.owner_agent_id,
            )
            self.room.post_message(
                discussion.discussion_id, task_id=request.task_id, from_agent_id=request.owner_agent_id,
                to_agent_id=request.peers[0] if request.peers else None,
                message_type=MessageType.QUESTION, content=request.question,
                metadata={"consultation_id": request.request_id, "fingerprint": request.fingerprint,
                          "revision": request.revision, "kind": "consultation"},
            )
            if not self._publish(request, "consultation.requested"):
                reason = "unavailable"
                return
            if not request.peers or request.stop.is_set():
                return
            pool = ThreadPoolExecutor(max_workers=len(request.peers), thread_name_prefix="mana-peer")
            futures = {pool.submit(copy_context().run, self._invite, request, peer): peer for peer in request.peers}
            try:
                remaining = max(0.0, (request.deadline - self.clock()).total_seconds())
                for future in as_completed(futures, timeout=remaining):
                    if request.stop.is_set():
                        return
                    if self.clock() >= request.deadline:
                        reason = "timeout"
                        break
                    if not self._current(request):
                        reason = "obsolete"
                        break
                    self._accept_reply(request, futures[future], future.result())
                else:
                    reason = "answered" if request.replies else "no_peer"
            except TimeoutError:
                reason = "timeout"
            finally:
                pool.shutdown(wait=False, cancel_futures=True)
        except Exception:
            reason = "unavailable"
        finally:
            self.close(request.request_id, reason=reason)

    def _accept_reply(self, request, peer, reply):
        with self._lock:
            accepted_at = self.clock()
            if request.closed or accepted_at > request.deadline or not self._current(request):
                return
            request.settled_peers += 1
            validated = None
            if (reply and reply.peer_agent_id == peer and not reply.insufficient_evidence
                    and self._peer_is_current(request.owner_agent_id, peer)
                    and self._current_citations(request.task_id, reply.evidence_ids)):
                validated = self._validate_reply(request, reply)
            if not validated:
                request.rejected_peers += 1
                return
            validated["request_id"] = request.request_id
            validated["reply_id"] = f"{request.request_id}:{peer}"
            first = not request.replies
            if not self._publish(request, "consultation.reply", reply=validated, accepted_at=accepted_at):
                request.rejected_peers += 1
                return
            request.replies.append(validated)
            request.last_reply_at = accepted_at.isoformat()
            if first:
                request.first_reply_at = request.last_reply_at
                request.status = "answered"
                request.first_ready.set()
                self._publish(request, "consultation.answered")

    def close(self, request_id: str, *, reason: str = "resolved") -> None:
        with self._lock:
            request = self._open.get(request_id)
            if request is None or request.closed:
                return
            request.closed = True
            request.stop.set()
            request.status = reason
            request.first_ready.set()
            self._records.append({"request_id": request_id, "reason": reason,
                                  "fingerprint": request.fingerprint, "replies": list(request.replies)})
        self._publish(request, "consultation.closed")

    def record_outcome(self, request_id: str, *, tried: str, outcome: str, rejected: str = "") -> None:
        self._records.append({"request_id": request_id, "tried": tried, "outcome": outcome, "rejected": rejected})
        try:
            self.taskboard.add_evidence(
                self._open[request_id].task_id if request_id in self._open else "",
                f"Consultation {request_id}: tried {tried}; outcome {outcome}; rejected {rejected}".strip(),
            )
        except Exception:
            pass

    def registration(self) -> ToolRegistration:
        return consultation_registration()

    def _build_request(self, arguments: dict[str, Any], *, owner_agent_id: str, task_id: str,
                       revision: str) -> ConsultationRequest:
        config = self.config
        question = str(arguments.get("question") or "").strip()
        missing = str(arguments.get("missing_fact") or "").strip()
        failure = str(arguments.get("observed_failure") or "").strip()
        goal = str(arguments.get("goal") or "").strip()
        if arguments.get("consulting_peer"):
            raise PermissionError("Peer consultation cannot recurse")
        if not question or not missing or not goal:
            raise ValueError("Consultation requires a question, goal, and missing fact")
        fingerprint = blocker_fingerprint(
            goal=goal, failure=failure, revision=revision, missing_fact=missing)
        selected = arguments.get("peer_agent_ids") or ()
        if selected:
            if (arguments.get("peer_agent_id") or not isinstance(selected, (tuple, list))
                    or not all(isinstance(item, str) and item.strip() for item in selected)
                    or len(set(selected)) != len(selected) or len(selected) > config.consultation_peers):
                raise ValueError("Select distinct eligible peers within the configured invitation allowance")
            peers = tuple(self._eligible_peers(owner_agent_id, peer)[0] for peer in selected)
        else:
            peers = tuple(self._eligible_peers(owner_agent_id, arguments.get("peer_agent_id")))
        remaining = config.consultation_deadline_seconds
        parent_remaining = arguments.get("remaining_budget_seconds")
        if parent_remaining is not None:
            try:
                remaining = max(0, min(remaining, int(parent_remaining)))
            except (TypeError, ValueError):
                remaining = config.consultation_deadline_seconds
        deadline = self.clock() + timedelta(seconds=remaining)
        return ConsultationRequest(
            request_id=f"consult-{uuid4().hex[:12]}",
            task_id=task_id,
            owner_agent_id=owner_agent_id,
            fingerprint=fingerprint,
            question=question,
            goal=goal,
            constraints=str(arguments.get("constraints") or ""),
            revision=revision,
            evidence_refs=tuple(str(item) for item in (arguments.get("evidence_refs") or ()) if str(item).strip()),
            observed_failure=failure,
            ruled_out=tuple(str(item) for item in (arguments.get("ruled_out") or ()) if str(item).strip()),
            missing_fact=missing,
            requested_outcome=str(arguments.get("requested_outcome") or ""),
            peers=peers[:config.consultation_peers],
            deadline=deadline,
        )

    def _peer_is_current(self, owner_agent_id: str, peer: str | None) -> bool:
        node = self.registry.agents.get(peer) if peer and self.registry is not None else None
        if node is None or peer == owner_agent_id or getattr(node.state, "value", "") == "done":
            return False
        role = getattr(node.role, "value", str(node.role))
        if role not in {"coding", "reviewer", "research", "verifier", "tool"}:
            return False
        allow_peer = getattr(self, "allow_peer", None)
        return bool(allow_peer(node)) if allow_peer is not None else role != "tool"

    def _eligible_peers(self, owner_agent_id: str, requested: Any) -> list[str]:
        if self.registry is None:
            return []
        peers = []
        requested_id = str(requested or "").strip()
        for agent_id in self.registry.agents:
            if not self._peer_is_current(owner_agent_id, agent_id):
                continue
            if requested_id and agent_id != requested_id:
                continue
            peers.append(agent_id)
        if requested_id and requested_id not in peers:
            raise PermissionError("Requested peer is not an eligible live agent")
        return sorted(peers, key=lambda identity: self.registry.agents[identity].role.value != "coding")

    def _invite(self, request: ConsultationRequest, peer: str) -> ConsultationReply | None:
        if self.peer_solver is None:
            return ConsultationReply(
                request_id=request.request_id, peer_agent_id=peer, hypothesis="",
                evidence_ids=(), proposed_change="", expected_result="",
                falsification="", risks="", uncertainty="no peer solver bound",
                insufficient_evidence=True, revision=request.revision,
            )
        try:
            return self.peer_solver(request, peer)
        except Exception:
            return None

    def _validate_reply(self, request: ConsultationRequest, reply: ConsultationReply) -> dict[str, Any] | None:
        if reply.request_id != request.request_id:
            return None
        if reply.revision and reply.revision != request.revision:
            return None
        if reply.insufficient_evidence:
            return {"peer_agent_id": reply.peer_agent_id, "insufficient_evidence": True,
                    "uncertainty": reply.uncertainty, "revision": request.revision}
        if (not reply.hypothesis.strip() or not reply.falsification.strip()
                or not set(reply.evidence_ids).issubset(request.evidence_refs)):
            return None
        return {
            "peer_agent_id": reply.peer_agent_id,
            "peer_slot": reply.peer_slot,
            "hypothesis": reply.hypothesis,
            "evidence_ids": list(reply.evidence_ids),
            "proposed_change": reply.proposed_change,
            "expected_result": reply.expected_result,
            "falsification": reply.falsification,
            "risks": reply.risks,
            "uncertainty": reply.uncertainty,
            "insufficient_evidence": False,
            "revision": request.revision,
            "advisory": True,
        }

    def _result(self, request: ConsultationRequest, *, reused: bool, replies) -> dict[str, Any]:
        reply = replies[0] if replies else None
        return {
            "ok": True,
            "request_id": request.request_id,
            "fingerprint": request.fingerprint,
            "reused": reused,
            "advice": reply,
            "replies": list(replies),
            "status": request.status,
            "advisory": True,
            "counts_as_progress": False,
            "counts_as_verification": False,
            "continue_locally": reply is None,
        }

    def _publish(self, request: ConsultationRequest, event_type: str, *, reply=None, accepted_at=None) -> bool:
        try:
            context = current_activity_context()
            hub = context.broadcast_hub if context else hub_for(self.taskboard.store.root, db=self.taskboard.store.db)
            if hub is None:
                return True
            task = self.taskboard.get_task(request.task_id)
            grant = self._grant(request.task_id, request.owner_agent_id)
            event = BroadcastEvent(
                event_id=f"{event_type}:{reply['reply_id'] if reply else request.request_id}",
                producer="consultation",
                task_id=request.task_id,
                attempt_id=context.attempt_id if context else "",
                attempt_generation=context.attempt_generation if context else 0,
                scope=BroadcastScope(hub.workspace_id, task.root_task_id, assignment_id=request.task_id,
                                     worktree_revision=request.revision),
                sequence=0,
                topic="consultation",
                event_type=event_type,
                correlation_id=request.request_id,
                causation_id=request.fingerprint,
                priority="consultation",
                revision=request.revision,
                payload_ref="",
                required_grant=grant,
                owner=request.owner_agent_id,
                payload={"request_id": request.request_id, "status": request.status,
                         "fingerprint": request.fingerprint,
                         "invited": len(request.peers), "settled": request.settled_peers,
                         "rejected": request.rejected_peers, "accepted": len(request.replies) + int(reply is not None),
                         "first_reply_at": request.first_reply_at, "last_reply_at": request.last_reply_at},
                delivery="direct",
                recipients=(request.owner_agent_id,),
            )
            if accepted_at is not None:
                event.created_at = accepted_at.isoformat()
            with context.publication() if context else nullcontext():
                with hub.db.transaction() as conn:
                    if event_type == "consultation.requested":
                        evidence_refs = json.loads(safe_text(
                            json.dumps(redact_secrets(request.evidence_refs)), None,
                            protected=getattr(context, "protected_text", ()),
                        ))
                        event.payload.update(
                            deadline=request.deadline.isoformat(), peers=list(request.peers),
                            evidence_refs=evidence_refs, worktree_binding=self._worktree_binding(task),
                        )
                    if reply:
                        body = json.loads(safe_text(json.dumps(redact_secrets(reply)), None,
                                                    protected=getattr(context, "protected_text", ())))
                        event.payload_ref = hub.stage_payload(conn, body, required_grant=grant)
                    inserted = hub.stage(conn, event)
            if inserted:
                hub.notify_committed(event)
            return True
        except Exception:
            logger.debug("Consultation event could not be persisted", exc_info=True)
            return False


def consultation_registration() -> ToolRegistration:
    return ToolRegistration(
        name=CONSULT_PEER_TOOL,
        description=("Ask eligible peers about one blocker. Replies arrive asynchronously. Continue independent work. Set wait_for_first only when no independent action remains. "
                     "Advice is read-only and never authorizes a mutation or verification."),
        provider="coding", category="consultation", capability="context",
        effect="read_only", repository=False, lane_capabilities=("context",),
        surfaces=frozenset(("coding",)),
        schema={
            "type": "object",
            "properties": {
                "question": {"type": "string"},
                "goal": {"type": "string"},
                "constraints": {"type": "string"},
                "observed_failure": {"type": "string"},
                "missing_fact": {"type": "string"},
                "requested_outcome": {"type": "string"},
                "blocker_fingerprint": {"type": "string"},
                "evidence_refs": {"type": "array", "maxItems": 12, "items": {"type": "string"},
                                  "description": "Current consultation_evidence_ref values from tool results or exact Evidence Board ID:revision."},
                "ruled_out": {"type": "array", "items": {"type": "string"}},
                "peer_agent_id": {"type": "string"},
                "peer_agent_ids": {"type": "array", "maxItems": 2, "uniqueItems": True,
                                   "items": {"type": "string", "minLength": 1},
                                   "description": "Optional eligible peer IDs. Omit peer_agent_id when using this."},
                "wait_for_first": {"type": "boolean"},
            },
            "required": ["question", "goal", "missing_fact"],
            "additionalProperties": False,
        },
        output={
            "type": "object",
            "properties": {
                "ok": {"type": "boolean"},
                "advice": {"type": ["object", "null"]},
                "advisory": {"type": "boolean"},
            },
        },
        safety_rules=[
            "Advice never counts as proof, approval, progress, or verification.",
            "Do not apply a peer proposal without checking cited evidence at the current revision.",
        ],
    )


def tools_analysis_registration() -> ToolRegistration:
    from mana_agent.config.agent_broadcast import ANALYZE_TOOL_OUTPUT

    return ToolRegistration(
        name=ANALYZE_TOOL_OUTPUT,
        description=("Ask an advisory Tools model slot to interpret a settled tool receipt. "
                     "The slot cannot run commands, grant permissions, or mutate state."),
        provider="coding", category="consultation", capability="context",
        effect="read_only", repository=False, lane_capabilities=("context",),
        surfaces=frozenset(("coding",)),
        schema={
            "type": "object",
            "properties": {
                "receipt_id": {"type": "string"},
                "question": {"type": "string"},
                "slot_id": {"type": "string"},
            },
            "required": ["question"],
            "additionalProperties": False,
        },
        safety_rules=["Tools model advice is optional. Ordinary tools execute without this call."],
    )
