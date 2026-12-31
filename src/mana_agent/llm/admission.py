"""Shared model request admission across native Gateway event loops."""

from __future__ import annotations

import asyncio
from collections import Counter
from collections.abc import Mapping
from contextlib import asynccontextmanager
from dataclasses import dataclass
from threading import Event, Lock
import time


@dataclass(eq=False)
class _Request:
    provider: str
    model: str
    ready: asyncio.Future
    slot: str = ""
    advisory_stop: Event | None = None
    admitted: bool = False

    @property
    def role(self) -> str:
        role = self.slot.partition("-")[0]
        return role if role in {"main", "coding", "tools"} else "unassigned"


class ModelAdmission:
    """Fair admission with independent global and provider/model limits."""

    def __init__(self, limit: int, provider_limits: Mapping[str, int]) -> None:
        self.limit = limit
        self.limits = dict(provider_limits)
        self._lock = Lock()
        self._queued: list[_Request] = []
        self._active: set[_Request] = set()
        self._peak = 0
        self._active_roles: Counter[str] = Counter()
        self._peak_roles: Counter[str] = Counter()
        self._admitted_roles: Counter[str] = Counter()

    def _waiting_reason(self, request: _Request, active: set[_Request] | None = None) -> str:
        active = self._active if active is None else active
        if request.slot and any(item.slot == request.slot for item in active):
            return "slot_in_use"
        for field in ("provider", "model"):
            value = getattr(request, field)
            cap = self.limits.get(value)
            if cap is not None and sum(getattr(item, field) == value for item in active) >= cap:
                return f"{field}_limit"
        if len(active) >= self.limit:
            return "model_call_limit"
        return ""

    @staticmethod
    def _signal(ready: asyncio.Future) -> None:
        if not ready.done():
            ready.set_result(None)

    def _refill(self) -> None:
        required = [item for item in self._queued if item.advisory_stop is None]
        advisory = [item for item in self._queued if item.advisory_stop is not None]
        for request in [*required, *advisory]:
            stop = request.advisory_stop
            if stop is not None and stop.is_set():
                request.ready.get_loop().call_soon_threadsafe(self._signal, request.ready)
                continue
            if self._waiting_reason(request):
                if stop is None:
                    self._preempt_advice(request)
                continue
            if stop is not None:
                settled = {item for item in self._active if not (item.advisory_stop and item.advisory_stop.is_set())}
                if any(item in self._queued and not self._waiting_reason(item, settled)
                       and self._waiting_reason(item, settled | {request}) for item in required):
                    continue
            self._queued.remove(request)
            request.admitted = True
            self._active.add(request)
            self._peak = max(self._peak, len(self._active))
            self._active_roles[request.role] += 1
            self._peak_roles[request.role] = max(self._peak_roles[request.role], self._active_roles[request.role])
            self._admitted_roles[request.role] += 1
            request.ready.get_loop().call_soon_threadsafe(self._signal, request.ready)

    def _preempt_advice(self, request: _Request) -> None:
        required = {item for item in self._active if item.advisory_stop is None}
        if self._waiting_reason(request, required):
            return
        retained = {item for item in self._active if not (item.advisory_stop and item.advisory_stop.is_set())}
        while reason := self._waiting_reason(request, retained):
            blocker = next(item for item in retained - required if (
                reason == "model_call_limit"
                or reason == "slot_in_use" and item.slot == request.slot
                or reason == "provider_limit" and item.provider == request.provider
                or reason == "model_limit" and item.model == request.model
            ))
            blocker.advisory_stop.set()
            retained.remove(blocker)

    @asynccontextmanager
    async def permit(self, provider: str, model: str, *, slot: str = "",
                     advisory_stop: Event | None = None, required_review: bool = False):
        started = time.monotonic()
        request = _Request(provider, model, asyncio.get_running_loop().create_future(), slot, advisory_stop)
        with self._lock:
            position = len(self._queued)
            if required_review and slot:
                # Keep both the global and per-slot limits in force until the
                # cancelled request actually releases its permit.
                for active in self._active:
                    if active.slot == slot and active.advisory_stop is not None:
                        active.advisory_stop.set()
                for index, queued in enumerate(self._queued):
                    if queued.slot == slot and queued.advisory_stop is not None:
                        queued.advisory_stop.set()
                        position = min(position, index)
            self._queued.insert(position, request)
            self._refill()
        try:
            await request.ready
            if advisory_stop is not None and advisory_stop.is_set():
                from mana_agent.llm.errors import InferenceCancelledError

                raise InferenceCancelledError("The advisory request yielded to required work")
            yield round((time.monotonic() - started) * 1000)
        finally:
            with self._lock:
                if request.admitted:
                    self._active.remove(request)
                    self._active_roles[request.role] -= 1
                else:
                    self._queued.remove(request)
                self._refill()

    def status(self) -> dict[str, int]:
        with self._lock:
            return {"limit": self.limit, "queued": len(self._queued), "active": len(self._active), "peak": self._peak}

    def diagnostics(self) -> dict:
        with self._lock:
            return {
                "limit": self.limit, "queued": len(self._queued), "active": len(self._active), "peak": self._peak,
                "waiting_reasons": dict(Counter(self._waiting_reason(job) or "admission" for job in self._queued)),
                "active_slots": sorted({job.slot for job in self._active if job.slot}),
                "active_by_role": dict(self._active_roles),
                "peak_by_role": dict(self._peak_roles),
                "admissions_by_role": dict(self._admitted_roles),
            }
