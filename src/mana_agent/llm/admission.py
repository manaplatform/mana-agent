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


class ModelAdmission:
    """Fair admission with independent global and provider/model limits."""

    def __init__(self, limit: int, provider_limits: Mapping[str, int]) -> None:
        self.limit = limit
        self.limits = dict(provider_limits)
        self._lock = Lock()
        self._queued: list[_Request] = []
        self._active: set[_Request] = set()
        self._peak = 0

    def _can_start(self, request: _Request) -> bool:
        return not self._waiting_reason(request)

    def _waiting_reason(self, request: _Request) -> str:
        if len(self._active) >= self.limit:
            return "model_call_limit"
        if request.slot and any(active.slot == request.slot for active in self._active):
            return "slot_in_use"
        for field in ("provider", "model"):
            value = getattr(request, field)
            cap = self.limits.get(value)
            if cap is not None and sum(getattr(item, field) == value for item in self._active) >= cap:
                return f"{field}_limit"
        return ""

    @staticmethod
    def _signal(ready: asyncio.Future) -> None:
        if not ready.done():
            ready.set_result(None)

    def _refill(self) -> None:
        for request in self._queued[:]:
            if len(self._active) >= self.limit:
                break
            if not self._can_start(request):
                continue
            self._queued.remove(request)
            request.admitted = True
            self._active.add(request)
            self._peak = max(self._peak, len(self._active))
            request.ready.get_loop().call_soon_threadsafe(self._signal, request.ready)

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

                raise InferenceCancelledError("The advisory request was superseded by a required review")
            yield round((time.monotonic() - started) * 1000)
        finally:
            with self._lock:
                if request.admitted:
                    self._active.remove(request)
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
            }
