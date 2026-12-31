"""Addressable coding slots and advisory Tools model slots for one run."""

from __future__ import annotations

from collections import Counter
from concurrent.futures import ThreadPoolExecutor, wait
from contextlib import contextmanager
from contextvars import copy_context
from dataclasses import dataclass, field
from graphlib import TopologicalSorter
from threading import Condition, RLock
from typing import Any, Callable

from mana_agent.config.agent_broadcast import AgentBroadcastConfig, load_agent_broadcast_config
from mana_agent.multi_agent.core.types import AgentRole, AgentState
from mana_agent.multi_agent.registry.agent_registry import AgentRegistry


@dataclass
class CodingSlot:
    slot_id: str
    agent_id: str
    model: str
    busy_task_id: str = ""
    affinity_workers: tuple[str, ...] = ()


@dataclass
class ToolsSlot:
    slot_id: str
    agent_id: str
    model: str
    advisory_only: bool = True


@dataclass
class RunCapacity:
    coding: list[CodingSlot] = field(default_factory=list)
    tools: list[ToolsSlot] = field(default_factory=list)
    executor_workers: int = 8


class CodingPool:
    """Fair slot assignment. Supervisor leases remain authoritative."""

    def __init__(self, registry: AgentRegistry, *, config: AgentBroadcastConfig | None = None) -> None:
        self.registry = registry
        self.config = config or load_agent_broadcast_config()
        self._lock = RLock()
        self._changed = Condition(self._lock)
        self._revision = 0
        self._routes: dict[str, dict] = {}
        self._tools_load: Counter[str] = Counter()
        self._assignment_waits: dict[str, str] = {}
        self._peak_assignments = 0
        self.capacity = RunCapacity(executor_workers=self.config.executor_workers)
        self._ensure_slots()

    def _ensure_slots(self) -> None:
        main = self.registry.find_by_role(AgentRole.MAIN)
        coding_nodes = [node for node in self.registry.agents.values()
                        if node.role == AgentRole.CODING and node.state != AgentState.DONE]
        needed = self.config.effective_coding_slots()
        while len(coding_nodes) < needed:
            node = self.registry.register(
                AgentRole.CODING, parent_agent_id=main.agent_id, agent_id=f"coding-{len(coding_nodes) + 1}",
                capabilities=list(coding_nodes[0].capabilities) if coding_nodes else [],
            )
            coding_nodes.append(node)
        assignments = {item.slot_id: item for item in self.config.slot_assignments()}
        self.capacity.coding = [
            CodingSlot(slot_id=f"coding-{index}", agent_id=node.agent_id,
                       model=(assignments.get(f"coding-{index}").model if assignments.get(f"coding-{index}") else ""),
                       affinity_workers=(f"worker-{(index * 2) - 1}", f"worker-{index * 2}"))
            for index, node in enumerate(coding_nodes[:needed], start=1)
        ]
        tools_nodes = [node for node in self.registry.agents.values()
                       if node.role == AgentRole.TOOL and node.state != AgentState.DONE]
        needed_tools = self.config.effective_tools_slots()
        while len(tools_nodes) < needed_tools:
            capabilities = list(tools_nodes[0].capabilities) if tools_nodes else []
            tools_nodes.append(self.registry.register(
                AgentRole.TOOL, parent_agent_id=main.agent_id, agent_id=f"tools-{len(tools_nodes) + 1}",
                capabilities=capabilities,
            ))
        self.capacity.tools = [
            ToolsSlot(slot_id=f"tools-{index}", agent_id=node.agent_id,
                      model=(assignments.get(f"tools-{index}").model if assignments.get(f"tools-{index}") else ""))
            for index, node in enumerate(tools_nodes[:needed_tools], start=1)
        ]

    def claim(self, task_id: str, *, agent_id: str | None = None, eligible_agents=None) -> CodingSlot | None:
        with self._lock:
            for slot in self.capacity.coding:
                if (not slot.busy_task_id and (not agent_id or slot.agent_id == agent_id)
                        and (eligible_agents is None or slot.agent_id in eligible_agents)):
                    slot.busy_task_id = task_id
                    self._assignment_waits.pop(task_id, None)
                    self._peak_assignments = max(
                        self._peak_assignments, sum(bool(item.busy_task_id) for item in self.capacity.coding),
                    )
                    return slot
        return None

    def release(self, task_id: str) -> None:
        with self._lock:
            for slot in self.capacity.coding:
                if slot.busy_task_id == task_id:
                    slot.busy_task_id = ""
                    self._wake()

    def _wake(self, _finished=None):
        with self._changed:
            self._revision += 1
            self._changed.notify_all()

    def notify_response(self) -> None:
        self._wake()

    def reassign_unclaimed(self, task_id: str, *, lease_held: bool) -> CodingSlot | None:
        if lease_held:
            return None
        return self.claim(task_id)

    def slot_for_agent(self, agent_id: str) -> CodingSlot | None:
        with self._lock:
            return next((slot for slot in self.capacity.coding if slot.agent_id == agent_id), None)

    def slot_for_task(self, task_id: str) -> CodingSlot | None:
        with self._lock:
            return next((slot for slot in self.capacity.coding if slot.busy_task_id == task_id), None)

    def tools_slot_for_agent(self, agent_id: str) -> ToolsSlot | None:
        return next((slot for slot in self.capacity.tools if slot.agent_id == agent_id), None)

    @contextmanager
    def reserve_tools_slot(self, requested: str = ""):
        """Distribute unpinned analysis across equivalent configured routes."""
        with self._lock:
            choices = [item for item in self.config.slot_assignments() if item.role == "tools"]
            eligible = [item for item in choices
                        if self.config.slot_enabled(item.slot_id, item.role)
                        and self._routes.get(item.slot_id, {}).get("eligible", True)]
            if requested:
                candidates = [item.slot_id for item in eligible if item.slot_id == requested]
            else:
                baseline = choices[0] if choices else None
                candidates = [item.slot_id for item in eligible
                              if (item.model, item.provider) == (baseline.model, baseline.provider)]
            slot = min(candidates, key=self._tools_load.__getitem__) if candidates else ""
            if slot:
                self._tools_load[slot] += 1
        if not slot:
            yield ""
            return
        try:
            yield slot
        finally:
            with self._lock:
                self._tools_load[slot] -= 1
                if not self._tools_load[slot]:
                    del self._tools_load[slot]

    def status(self) -> dict[str, Any]:
        with self._lock:
            routes = []
            for assignment in self.config.slot_assignments():
                row = dict(assignment.__dict__)
                observed = self._routes.get(assignment.slot_id)
                if observed and self.config.slot_enabled(assignment.slot_id, assignment.role):
                    row.update(observed)
                row["route_observed"] = bool(observed)
                routes.append(row)
            ineligible = [row["slot_id"] for row in routes if not row["eligible"]]
            return {
                "coding_slots": [dict(slot.__dict__) for slot in self.capacity.coding],
                "tools_slots": [dict(slot.__dict__) for slot in self.capacity.tools],
                "executor_workers": self.capacity.executor_workers,
                "active_assignments": sum(bool(slot.busy_task_id) for slot in self.capacity.coding),
                "peak_assignments": self._peak_assignments,
                "waiting_assignments": dict(self._assignment_waits),
                "tools_requests_by_slot": dict(self._tools_load),
                "logical_slots": len(self.capacity.coding) + len(self.capacity.tools) + 1,
                "model_routes": routes, "ineligible_slots": ineligible, "degraded": bool(ineligible),
            }

    def observe_model_route(self, slot_id: str, *, model: str = "", provider: str = "", unavailable: str = "") -> None:
        if not slot_id or not (unavailable or model and provider):
            return
        with self._lock:
            self._routes[slot_id] = {"eligible": False, "reason": unavailable} if unavailable else {
                "eligible": True, "reason": "", "provider": provider, "model": model,
            }

    def run_independent(self, jobs, *, scopes=None, assigned=None, dependencies=None,
                        resume_waiting=None, observation_sources=None, observations=None,
                        reconcile=None, quiesce=None, check_live=None, eligible_agents=None, bind_slot=None,
                        cancelled=None, lease_wait=None, snapshot_jobs=(), read_only_jobs=(),
                        mission_position=None) -> dict[str, Any]:
        """Dispatch from a revisable mission graph and sleep on committed changes."""
        from mana_agent.coding.scheduler import repository_scopes_overlap

        pending = dict(jobs)
        if len(pending) != len(jobs):
            raise ValueError("Duplicate coding job identity")
        scopes = scopes if scopes is not None else {}
        assigned = assigned if assigned is not None else {}
        dependencies = dependencies if dependencies is not None else {}
        observation_sources = observation_sources if observation_sources is not None else {}
        agents = set(eligible_agents) if eligible_agents is not None else {slot.agent_id for slot in self.capacity.coding}
        limit = min(len(agents), self.config.effective_coding_slots())
        if not limit:
            if pending or reconcile:
                raise ValueError("Coding mission has no eligible slot")
            return {}

        def conflicts(a, b):
            if assigned.get(a) and assigned.get(a) == assigned.get(b):
                return True
            if a in read_only_jobs and b in read_only_jobs:
                return False
            left, right = scopes.get(a) or ["."], scopes.get(b) or ["."]
            if (a in snapshot_jobs or b in snapshot_jobs) and "." not in (*left, *right):
                return False
            return bool(scopes) and repository_scopes_overlap(left, right)

        topology = ()
        graph = {}

        def revise_graph(known):
            nonlocal topology, graph
            graph = {task_id: set(dependencies.get(task_id, ())) for task_id in known}
            for task_id, producer_id in observation_sources.items():
                graph[task_id].add(producer_id)
            if any(parents - known.keys() for parents in graph.values()):
                raise ValueError("Coding dependency is outside the mission")
            if observation_sources and observations is None:
                raise ValueError("Coding observation dependencies require a mission Broadcast subscription")
            if any(agent and agent not in agents for agent in assigned.values()):
                raise ValueError("Coding assignment selects an unavailable slot")
            topology = tuple(TopologicalSorter(graph).static_order())

        known = pending.copy()
        revise_graph(known)
        results, running = {}, {}
        waits = {}
        wake_delays = []

        def collect():
            for future in [future for future in running if future.done()]:
                task_id = running.pop(future)
                try:
                    result = future.result()
                    if isinstance(result, dict) and result.get("observation_retry"):
                        pending[task_id] = known[task_id]
                    else:
                        results[task_id] = result
                except Exception as exc:
                    results[task_id] = {"ok": False, "error": str(exc)}
                finally:
                    self.release(task_id)

        def ready_jobs():
            for task_id in topology:
                if task_id not in pending:
                    continue
                if cancelled is not None and cancelled(task_id):
                    pending.pop(task_id)
                    results[task_id] = {"ok": False, "withdrawn": True, "error": "The Coding assignment was cancelled"}
                    continue
                if lease_wait is not None and (delay := lease_wait(task_id)) is not None:
                    waits[task_id] = "supervisor_lease"
                    wake_delays.append(delay)
                    continue
                parents = set(dependencies.get(task_id, ()))
                if not parents <= results.keys():
                    waits[task_id] = "dependency"
                    continue
                failed = [parent for parent in sorted(parents) if isinstance(results[parent], dict) and results[parent].get("ok") is False]
                if failed:
                    pending.pop(task_id)
                    results[task_id] = {"ok": False, "error": "A required Coding assignment failed",
                                        "failed_dependencies": failed}
                    continue
                if any(isinstance(results[parent], dict) and results[parent].get("waiting") for parent in parents):
                    waits[task_id] = "approval_or_dependency"
                    continue
                event_id = ""
                if source := observation_sources.get(task_id):
                    event_id = observations.ready_event(source, task_id)
                    if not event_id:
                        if source in results and not (isinstance(results[source], dict) and results[source].get("waiting")):
                            pending.pop(task_id)
                            results[task_id] = {
                                "ok": False, "error": "Sibling ended without the required current shareable observation",
                                "failed_dependencies": [source],
                            }
                        else:
                            waits[task_id] = "sibling_observation"
                        continue
                yield task_id, event_id

        with ThreadPoolExecutor(max_workers=limit) as executor:
            try:
                while True:
                    with self._changed:
                        revision = self._revision
                    position = mission_position() if mission_position is not None else None
                    collect()
                    if check_live is not None:
                        check_live()
                    if reconcile is not None:
                        additions = dict(reconcile())
                        if (additions.keys() & known.keys()) - pending.keys():
                            raise ValueError("A claimed Coding assignment cannot be revised")
                        if additions:
                            known.update(additions)
                            pending.update(additions)
                            revise_graph(known)
                    if resume_waiting is not None:
                        for task_id, result in list(results.items()):
                            if isinstance(result, dict) and result.get("waiting"):
                                resumed = resume_waiting(task_id, result["waiting"])
                                if resumed is not None:
                                    pending[task_id] = resumed
                                    del results[task_id]
                    waits.clear()
                    wake_delays.clear()
                    has_ready = False
                    for task_id, event_id in ready_jobs():
                        has_ready = True
                        if len(running) >= limit:
                            waits[task_id] = "capacity"
                            continue
                        if any(conflicts(task_id, other) for other in running.values()):
                            waits[task_id] = "workspace_scope"
                            continue
                        slot = self.claim(task_id, agent_id=assigned.get(task_id), eligible_agents=agents)
                        if slot is None:
                            waits[task_id] = "capacity"
                            continue
                        try:
                            if bind_slot is not None and bind_slot(task_id, slot) is False:
                                self.release(task_id)
                                continue
                            operation = pending.pop(task_id)
                            args = (event_id,) if event_id else ()
                            future = executor.submit(copy_context().run, operation, *args)
                            running[future] = task_id
                            future.add_done_callback(self._wake)
                        except BaseException:
                            self.release(task_id)
                            raise
                    if mission_position is not None and position != mission_position():
                        continue
                    with self._changed:
                        for task_id in known:
                            self._assignment_waits.pop(task_id, None)
                        self._assignment_waits.update(waits)
                        if revision != self._revision:
                            continue
                    if not running and not has_ready and not wake_delays:
                        parked = any(isinstance(row, dict) and row.get("waiting") for row in results.values())
                        if quiesce is not None:
                            arguments = (len(known), parked, dict(waits))
                            if mission_position is not None:
                                arguments += (position,)
                            if not quiesce(*arguments):
                                continue
                        for task_id in pending:
                            results[task_id] = {"waiting_dependencies": sorted(graph[task_id]),
                                                "wait_reason": waits.get(task_id, "dependency")}
                        break
                    with self._changed:
                        self._changed.wait_for(lambda: self._revision != revision,
                                               timeout=min(wake_delays, default=5.0) if mission_position is not None
                                               else min(wake_delays, default=None))
            finally:
                wait(running)
                for task_id in running.values():
                    self.release(task_id)
                with self._lock:
                    for task_id in known:
                        self._assignment_waits.pop(task_id, None)
        return results


def analyze_tool_output(arguments: dict[str, Any], *, receipt: dict[str, Any] | None = None,
                        analyzer: Callable[[str, dict[str, Any] | None], dict[str, Any]] | None = None,
                        config: AgentBroadcastConfig | None = None) -> dict[str, Any]:
    """Advisory interpretation. Never executes a command or mutates state."""
    config = config or load_agent_broadcast_config()
    if not config.adaptive_multi_agent_enabled or config.effective_tools_slots() <= 0:
        return {"ok": False, "error_code": "TOOLS_SLOTS_DISABLED",
                "error": "Tools model slots are not enabled.", "advisory": True}
    question = str(arguments.get("question") or "").strip()
    if not question:
        return {"ok": False, "error": "A question is required.", "advisory": True}
    slot_id = str(arguments.get("slot_id") or "tools-1")
    allowed = {f"tools-{index}" for index in range(1, config.effective_tools_slots() + 1)}
    if slot_id not in allowed:
        return {"ok": False, "error_code": "TOOLS_SLOT_INELIGIBLE",
                "error": f"Tools slot {slot_id} is not configured.", "advisory": True, "executed": False}
    summary = ""
    if isinstance(receipt, dict):
        summary = str(receipt.get("summary") or receipt.get("error") or receipt.get("ok"))
    interpretation = summary or "No settled receipt was attached."
    proposed = ""
    if analyzer is not None:
        try:
            advice = analyzer(question, receipt) or {}
            interpretation = str(advice.get("interpretation") or interpretation)
            proposed = str(advice.get("proposed_next_operation") or "")
        except Exception as exc:
            return {"ok": False, "advisory": True, "executed": False, "error": str(exc),
                    "counts_as_progress": False}
    return {
        "ok": True,
        "advisory": True,
        "executed": False,
        "slot_id": slot_id,
        "interpretation": interpretation,
        "proposed_next_operation": proposed,
        "counts_as_progress": False,
        "counts_as_verification": False,
    }
