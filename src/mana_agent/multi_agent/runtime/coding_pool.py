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

    def claim(self, task_id: str, *, agent_id: str | None = None) -> CodingSlot | None:
        with self._lock:
            for slot in self.capacity.coding:
                if not slot.busy_task_id and (not agent_id or slot.agent_id == agent_id):
                    slot.busy_task_id = task_id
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
            if requested:
                slot = requested
            else:
                choices = [item for item in self.config.slot_assignments() if item.role == "tools"]
                baseline = choices[0] if choices else None
                equivalent = [item.slot_id for item in choices
                              if (item.model, item.provider) == (baseline.model, baseline.provider)
                              and item.eligible and self._routes.get(item.slot_id, {}).get("eligible", True)]
                slot = min(equivalent, key=self._tools_load.__getitem__) if equivalent else "tools-1"
            self._tools_load[slot] += 1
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
                if assignment.eligible and observed:
                    row.update(observed)
                row["route_observed"] = bool(observed)
                routes.append(row)
            ineligible = [row["slot_id"] for row in routes if not row["eligible"]]
            return {
                "coding_slots": [dict(slot.__dict__) for slot in self.capacity.coding],
                "tools_slots": [dict(slot.__dict__) for slot in self.capacity.tools],
                "executor_workers": self.capacity.executor_workers,
                "active_assignments": sum(bool(slot.busy_task_id) for slot in self.capacity.coding),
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
                        resume_waiting=None) -> dict[str, Any]:
        """Run ready assignments as Coding slots become available."""
        from mana_agent.coding.scheduler import repository_scopes_overlap

        pending = dict(jobs)
        if len(pending) != len(jobs):
            raise ValueError("Duplicate coding job identity")
        scopes = scopes or {}
        assigned = assigned or {}
        dependencies = {task_id: set(parents) for task_id, parents in (dependencies or {}).items()}
        if set(dependencies) - pending.keys() or any(parents - pending.keys() for parents in dependencies.values()):
            raise ValueError("Coding dependency is outside the mission")
        topology = tuple(TopologicalSorter({task_id: dependencies.get(task_id, set()) for task_id in pending}).static_order())
        agents = {slot.agent_id for slot in self.capacity.coding}
        if any(agent and agent not in agents for agent in assigned.values()):
            raise ValueError("Coding assignment selects an unavailable slot")

        def conflicts(a, b):
            if assigned.get(a) and assigned.get(a) == assigned.get(b):
                return True
            return bool(scopes) and repository_scopes_overlap(scopes.get(a) or ["."], scopes.get(b) or ["."])

        limit = min(len(jobs), self.config.effective_coding_slots())
        if not limit:
            return {}
        results, running = {}, {}
        with ThreadPoolExecutor(max_workers=limit) as executor:
            try:
                while pending or running:
                    with self._changed:
                        for future in [future for future in running if future.done()]:
                            task_id = running.pop(future)
                            try:
                                results[task_id] = future.result()
                            except Exception as exc:
                                results[task_id] = {"ok": False, "error": str(exc)}
                            finally:
                                self.release(task_id)
                        revision = self._revision
                        if resume_waiting is not None:
                            for task_id, result in list(results.items()):
                                if isinstance(result, dict) and result.get("waiting"):
                                    resumed = resume_waiting(task_id, result["waiting"])
                                    if resumed is not None:
                                        pending[task_id] = resumed
                                        del results[task_id]
                        ready = []
                        for task_id in topology:
                            if task_id not in pending:
                                continue
                            parents = dependencies.get(task_id, set())
                            if not parents <= results.keys():
                                continue
                            blocked = [parent for parent in sorted(parents) if isinstance(results[parent], dict)
                                       and (results[parent].get("ok") is False or results[parent].get("waiting")
                                            or results[parent].get("waiting_dependencies"))]
                            if blocked:
                                if any(results[parent].get("ok") is False for parent in blocked):
                                    pending.pop(task_id)
                                    results[task_id] = {"ok": False, "error": "A required Coding assignment failed",
                                                        "failed_dependencies": blocked}
                            else:
                                ready.append(task_id)
                        for index, task_id in enumerate(ready):
                            if len(running) >= limit:
                                break
                            earlier = [other for other in ready[:index] if other in pending]
                            if any(conflicts(task_id, other) for other in [*running.values(), *earlier]):
                                continue
                            if self.claim(task_id, agent_id=assigned.get(task_id)) is None:
                                continue
                            try:
                                future = executor.submit(copy_context().run, pending.pop(task_id))
                                running[future] = task_id
                                future.add_done_callback(self._wake)
                            except BaseException:
                                self.release(task_id)
                                raise
                        if not running and not ready:
                            # Any remaining branch depends transitively on a durable
                            # wait. Exit without calling that branch or retaining a slot.
                            for task_id in topology:
                                if task_id in pending:
                                    results[task_id] = {"waiting_dependencies": sorted(
                                        parent for parent in dependencies[task_id]
                                        if isinstance(results[parent], dict)
                                        and (results[parent].get("waiting") or results[parent].get("waiting_dependencies"))
                                    )}
                            break
                        if pending or running:
                            self._changed.wait_for(lambda: self._revision != revision)
            finally:
                wait(running)
                for task_id in running.values():
                    self.release(task_id)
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
