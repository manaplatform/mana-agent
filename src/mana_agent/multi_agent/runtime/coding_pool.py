"""Addressable coding slots and advisory Tools model slots for one run."""

from __future__ import annotations

from concurrent.futures import FIRST_COMPLETED, ThreadPoolExecutor, wait
from contextvars import copy_context
from dataclasses import dataclass, field
from threading import RLock
from time import sleep
from typing import Any, Callable

from mana_agent.config.agent_broadcast import load_agent_broadcast_config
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
    model: str
    advisory_only: bool = True


@dataclass
class RunCapacity:
    coding: list[CodingSlot] = field(default_factory=list)
    tools: list[ToolsSlot] = field(default_factory=list)
    executor_workers: int = 8
    active_model_calls: int = 0
    active_tools: int = 0


class CodingPool:
    """Fair slot assignment. Supervisor leases remain authoritative."""

    def __init__(self, registry: AgentRegistry) -> None:
        self.registry = registry
        self.config = load_agent_broadcast_config()
        self._lock = RLock()
        self.capacity = RunCapacity(executor_workers=self.config.executor_workers)
        self._ensure_slots()

    def _ensure_slots(self) -> None:
        main = self.registry.find_by_role(AgentRole.MAIN)
        coding_nodes = [node for node in self.registry.agents.values()
                        if node.role == AgentRole.CODING and node.state != AgentState.DONE]
        needed = self.config.effective_coding_slots()
        while len(coding_nodes) < needed:
            node = self.registry.create_subagent(AgentRole.CODING, main.agent_id, list(coding_nodes[0].capabilities) if coding_nodes else [])
            coding_nodes.append(node)
        assignments = {item.slot_id: item for item in self.config.slot_assignments()}
        self.capacity.coding = [
            CodingSlot(slot_id=f"coding-{index}", agent_id=node.agent_id,
                       model=(assignments.get(f"coding-{index}").model if assignments.get(f"coding-{index}") else ""),
                       affinity_workers=(f"worker-{(index * 2) - 1}", f"worker-{index * 2}"))
            for index, node in enumerate(coding_nodes[:needed], start=1)
        ]
        self.capacity.tools = [
            ToolsSlot(slot_id=f"tools-{index}",
                      model=(assignments.get(f"tools-{index}").model if assignments.get(f"tools-{index}") else ""))
            for index in range(1, self.config.effective_tools_slots() + 1)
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

    def status(self) -> dict[str, Any]:
        return {
            "coding_slots": [slot.__dict__ for slot in self.capacity.coding],
            "tools_slots": [slot.__dict__ for slot in self.capacity.tools],
            "executor_workers": self.capacity.executor_workers,
            "active_model_calls": self.capacity.active_model_calls,
            "active_tools": self.capacity.active_tools,
            "logical_slots": len(self.capacity.coding) + len(self.capacity.tools) + 1,
        }

    def run_independent(self, jobs, *, scopes=None, assigned=None) -> dict[str, Any]:
        """Reserve exactly once at dispatch. Earlier conflicting jobs have precedence."""
        from mana_agent.coding.scheduler import repository_scopes_overlap

        pending = dict(jobs)
        if len(pending) != len(jobs):
            raise ValueError("Duplicate coding job identity")
        scopes = scopes or {}
        assigned = assigned or {}
        def conflicts(a, b):
            if assigned.get(a) and assigned.get(a) == assigned.get(b):
                return True
            return bool(scopes) and repository_scopes_overlap(scopes.get(a) or ["."], scopes.get(b) or ["."])

        limit = min(len(jobs), self.config.effective_coding_slots(), self.config.max_concurrent_model_calls)
        if not limit:
            return {}
        results, running = {}, {}
        idle_rounds = 0
        with ThreadPoolExecutor(max_workers=limit) as executor:
            try:
                while pending or running:
                    for task_id in list(pending):
                        if len(running) >= limit:
                            break
                        earlier = list(pending)[:list(pending).index(task_id)]
                        if any(conflicts(task_id, other) for other in [*running.values(), *earlier]):
                            continue
                        preferred = assigned.get(task_id)
                        slot = self.claim(task_id, agent_id=preferred)
                        if slot is None and not preferred:
                            slot = self.reassign_unclaimed(task_id, lease_held=False)
                        if slot is None:
                            continue
                        try:
                            with self._lock:
                                self.capacity.active_model_calls += 1
                            running[executor.submit(copy_context().run, pending.pop(task_id))] = task_id
                        except BaseException:
                            self.release(task_id)
                            with self._lock:
                                self.capacity.active_model_calls = max(0, self.capacity.active_model_calls - 1)
                            raise
                    if not running:
                        if pending:
                            idle_rounds += 1
                            if idle_rounds > 500:
                                raise RuntimeError("Queued coding assignments could not acquire a slot")
                            sleep(0.01)
                            continue
                        break
                    idle_rounds = 0
                    completed, _ = wait(running, return_when=FIRST_COMPLETED)
                    for future in completed:
                        task_id = running.pop(future)
                        try:
                            results[task_id] = future.result()
                        except Exception as exc:
                            results[task_id] = {"ok": False, "error": str(exc)}
                        finally:
                            self.release(task_id)
                            with self._lock:
                                self.capacity.active_model_calls = max(0, self.capacity.active_model_calls - 1)
            finally:
                for task_id in list(running.values()):
                    self.release(task_id)
                with self._lock:
                    self.capacity.active_model_calls = 0
        return results


def analyze_tool_output(arguments: dict[str, Any], *, receipt: dict[str, Any] | None = None,
                        analyzer: Callable[[str, dict[str, Any] | None], dict[str, Any]] | None = None) -> dict[str, Any]:
    """Advisory interpretation. Never executes a command or mutates state."""
    config = load_agent_broadcast_config()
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
