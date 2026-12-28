"""Model-selectable peer consultation over DecisionRoom and the broadcast hub."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from hashlib import sha256
from pathlib import Path
from threading import Event, RLock
from concurrent.futures import ThreadPoolExecutor, as_completed
from contextvars import copy_context
from typing import Any, Callable
from uuid import uuid4
import json

from mana_agent.config.agent_broadcast import CONSULT_PEER_TOOL, load_agent_broadcast_config
from mana_agent.multi_agent.communication.broadcast import BroadcastEvent, BroadcastScope, hub_for
from mana_agent.multi_agent.communication.decision_room import DecisionRoom
from mana_agent.multi_agent.communication.message_bus import MessageBus
from mana_agent.multi_agent.core.types import MessageType
from mana_agent.multi_agent.taskboard.taskboard import TaskBoard
from mana_agent.tool_runtime.registry import ToolRegistration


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


class ConsultationService:
    def __init__(self, root: str | Path, taskboard: TaskBoard, *,
                 registry=None, peer_solver: Callable[[ConsultationRequest, str], ConsultationReply] | None = None,
                 clock: Callable[[], datetime] | None = None) -> None:
        self.root = Path(root).resolve()
        self.taskboard = taskboard
        self.registry = registry
        self.peer_solver = peer_solver
        self.clock = clock or _utc_now
        self.bus = MessageBus(self.root)
        self.room = DecisionRoom(self.root, taskboard, self.bus)
        self._lock = RLock()
        self._open: dict[str, ConsultationRequest] = {}
        self._by_fingerprint: dict[str, str] = {}
        self._peer_counts: dict[str, int] = {}
        self._records: list[dict[str, Any]] = []
        self._executor = ThreadPoolExecutor(max_workers=2, thread_name_prefix="mana-advice")
        self._pending = {}
        self._closed = False

    def schedule(self, arguments, *, owner_agent_id, task_id, revision):
        """Submit once and deliver at a safe Coder boundary."""
        key = (task_id, revision, blocker_fingerprint(
            goal=arguments.get("goal", ""), failure=arguments.get("observed_failure", ""),
            revision=revision, missing_fact=arguments.get("missing_fact", "")))
        with self._lock:
            if self._closed:
                return {"ok": False, "error_code": "CONSULTATION_CLOSED"}
            if key not in self._pending:
                if len(self._pending) >= 2:
                    return {"ok": False, "error_code": "CONSULTATION_BUSY", "continue_locally": True}
                self._pending[key] = self._executor.submit(
                    copy_context().run, self.consult, dict(arguments), owner_agent_id=owner_agent_id,
                    task_id=task_id, revision=revision)
        return {"ok": True, "pending": True, "advisory": True, "counts_as_progress": False,
                "continue_locally": True, "counts_as_verification": False}

    def drain(self):
        with self._lock:
            ready = [(key, self._pending.pop(key)) for key in list(self._pending) if self._pending[key].done()]
        for key, future in ready:
            if self._closed or (hasattr(self, "current_revision") and self.current_revision() != key[1]):
                continue
            try:
                yield future.result()
            except Exception:
                yield {"advisory": True, "status": "unavailable", "continue_locally": True}

    def shutdown(self):
        with self._lock:
            self._closed = True
            for request in self._open.values():
                request.stop.set()
        self._executor.shutdown(wait=False, cancel_futures=True)

    def signals(self, progress) -> list[str]:
        return consultation_signals(progress)

    def consult(self, arguments: dict[str, Any], *, owner_agent_id: str, task_id: str,
                revision: str) -> dict[str, Any]:
        config = load_agent_broadcast_config()
        if not config.consultation_enabled:
            return {"ok": False, "error_code": "CONSULTATION_DISABLED",
                    "error": "Peer consultation is disabled for this run."}
        request = self._build_request(arguments, owner_agent_id=owner_agent_id, task_id=task_id, revision=revision)
        with self._lock:
            if self._closed:
                return {"ok": False, "error_code": "CONSULTATION_CLOSED"}
            existing_id = self._by_fingerprint.get(request.fingerprint)
            if existing_id and existing_id in self._open:
                existing = self._open[existing_id]
                if existing.revision == revision and existing.status in {"open", "answered"}:
                    return self._result(existing, reused=True)
            used = self._peer_counts.get(request.fingerprint, 0)
            if used >= config.consultation_peers:
                return {"ok": False, "error_code": "CONSULTATION_PEER_LIMIT",
                        "error": "This blocker already used the configured peer limit.",
                        "continue_locally": True}
            request.peers = request.peers[:config.consultation_peers - used]
            self._peer_counts[request.fingerprint] = used + len(request.peers)
            self._open[request.request_id] = request
            self._by_fingerprint[request.fingerprint] = request.request_id
        discussion = self.room.open_discussion(
            task_id, f"Consultation {request.fingerprint[:12]}",
            [owner_agent_id, *request.peers], created_by_agent_id=owner_agent_id,
        )
        self.room.post_message(
            discussion.discussion_id, task_id=task_id, from_agent_id=owner_agent_id,
            to_agent_id=request.peers[0] if request.peers else None,
            message_type=MessageType.QUESTION, content=request.question,
            metadata={"consultation_id": request.request_id, "fingerprint": request.fingerprint,
                      "revision": revision, "kind": "consultation"},
        )
        self._publish(request, "consultation.requested")
        replies = []
        if request.peers and not request.stop.is_set():
            pool = ThreadPoolExecutor(max_workers=len(request.peers), thread_name_prefix="mana-peer")
            futures = {pool.submit(copy_context().run, self._invite, request, peer): peer for peer in request.peers}
            try:
                remaining = max(0.0, (request.deadline - self.clock()).total_seconds())
                for future in as_completed(futures, timeout=remaining):
                    if request.stop.is_set() or self.clock() >= request.deadline:
                        break
                    reply = future.result()
                    if not reply or reply.peer_agent_id != futures[future] or reply.insufficient_evidence:
                        continue
                    validated = self._validate_reply(request, reply)
                    if validated is not None:
                        replies.append(validated)
                        request.replies.append(validated)
                        break
            except TimeoutError:
                pass
            finally:
                request.stop.set()
                pool.shutdown(wait=False, cancel_futures=True)
        if self._closed:
            return {"ok": False, "error_code": "CONSULTATION_CLOSED"}
        request.status = "answered" if replies else "unanswered"
        if not replies:
            request.status = "timeout" if self.clock() >= request.deadline else "no_peer"
            self.close(request.request_id, reason=request.status)
            return {"ok": True, "advice": None, "continue_locally": True,
                    "status": request.status, "signals_are_advisory": True,
                    "request_id": request.request_id}
        self._publish(request, "consultation.answered")
        return self._result(request, reused=False)

    def close(self, request_id: str, *, reason: str = "resolved") -> None:
        with self._lock:
            request = self._open.get(request_id)
            if request is None:
                return
            request.stop.set()
            request.status = reason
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
        config = load_agent_broadcast_config()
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

    def _eligible_peers(self, owner_agent_id: str, requested: Any) -> list[str]:
        if self.registry is None:
            return []
        peers = []
        requested_id = str(requested or "").strip()
        for agent_id, node in self.registry.agents.items():
            if agent_id == owner_agent_id or getattr(node.state, "value", "") == "done":
                continue
            role = getattr(node.role, "value", str(node.role))
            if role not in {"coding", "reviewer", "research", "verifier"}:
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
        if not reply.hypothesis or not reply.falsification:
            return None
        return {
            "peer_agent_id": reply.peer_agent_id,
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

    def _result(self, request: ConsultationRequest, *, reused: bool) -> dict[str, Any]:
        reply = request.replies[0] if request.replies else None
        return {
            "ok": True,
            "request_id": request.request_id,
            "fingerprint": request.fingerprint,
            "reused": reused,
            "advice": reply,
            "advisory": True,
            "counts_as_progress": False,
            "counts_as_verification": False,
            "continue_locally": reply is None,
        }

    def _publish(self, request: ConsultationRequest, event_type: str) -> None:
        try:
            hub = hub_for(self.root)
            hub.register_identity(request.owner_agent_id, role="coding", assignment_id=request.task_id)
            hub.publish(BroadcastEvent(
                event_id=f"consult-{uuid4().hex}",
                producer="consultation",
                task_id=request.task_id,
                attempt_id="",
                scope=BroadcastScope(hub.workspace_id, request.task_id, assignment_id=request.task_id,
                                     worktree_revision=request.revision),
                sequence=0,
                topic="consultation",
                event_type=event_type,
                correlation_id=request.request_id,
                causation_id=request.fingerprint,
                priority="consultation",
                revision=request.revision,
                payload_ref="",
                payload={"request_id": request.request_id, "status": request.status,
                         "fingerprint": request.fingerprint},
                delivery="direct",
                recipients=(request.owner_agent_id,),
            ))
        except Exception:
            pass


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
                "evidence_refs": {"type": "array", "items": {"type": "string"}},
                "ruled_out": {"type": "array", "items": {"type": "string"}},
                "peer_agent_id": {"type": "string"},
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
