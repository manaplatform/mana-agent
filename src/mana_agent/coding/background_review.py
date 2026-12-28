"""Background Main coding review with broadcast delivery.

Mission and stall reviews run off the Coder thread. Sensitive-action and
completion reviews still settle before the gated step. Delivery uses the
broadcast hub; in-process futures remain the wait path when a gate must
observe the exact decision.
"""

from __future__ import annotations

from concurrent.futures import Future, ThreadPoolExecutor
from contextvars import copy_context
from pathlib import Path
from threading import RLock
from typing import Any, Callable
import logging

from mana_agent.coding.supervision import CodingReviewDecision, StallReviewDecision

logger = logging.getLogger(__name__)

BACKGROUND_POINTS = frozenset({"mission", "stalled"})
ADVISORY_POINTS = frozenset({"stalled"})


class BackgroundCodingReview:
    """Serialize Main reviews on one worker and publish them through broadcast."""

    def __init__(
        self,
        review: Callable[[str, dict], CodingReviewDecision],
        *,
        root: str | Path,
        task_id: str,
        coding_task_id: str,
        root_task_id: str = "",
    ) -> None:
        self._review = review
        self.root = Path(root)
        self.task_id = task_id
        self.coding_task_id = coding_task_id
        self.root_task_id = root_task_id or task_id
        self._executor = ThreadPoolExecutor(max_workers=1, thread_name_prefix="main-coding-review")
        self._lock = RLock()
        self._futures: dict[str, Future] = {}
        self._points: dict[str, str] = {}
        self._observations: dict[str, dict] = {}
        self._delivered: set[str] = set()
        self._queued: dict[str, dict] = {}
        self._cursor = 0
        self._closed = False

    def start(self, point: str, observation: dict) -> Future:
        key = self._key(point, observation)
        with self._lock:
            if self._closed:
                raise RuntimeError("Main coding review is closed")
            existing = self._futures.get(key)
            if existing is not None:
                return existing
            if point in BACKGROUND_POINTS and any(
                    self._points.get(item) == point and not future.done()
                    for item, future in self._futures.items()):
                self._queued[point] = observation
                latest = self._latest(point)
                if latest is not None:
                    return latest
            context = copy_context()
            future = self._executor.submit(context.run, self._run, point, observation, key)
            self._futures[key] = future
            self._points[key] = point
            self._observations[key] = observation
            return future

    def wait(self, point: str, observation: dict | None = None) -> CodingReviewDecision:
        if observation is None:
            future = self._latest(point)
            if future is None:
                raise RuntimeError(f"No in-flight Main {point} review")
        else:
            future = self.start(point, observation)
        decision = future.result()
        with self._lock:
            self._delivered.add(decision.review_id)
        return decision

    def wait_advisory(self) -> None:
        with self._lock:
            pending = [
                future for key, future in self._futures.items()
                if self._points.get(key) in BACKGROUND_POINTS and not future.done()
            ]
        for future in pending:
            future.result()

    def drain(self) -> list[tuple[str, CodingReviewDecision]]:
        self._collect_done()
        self._start_queued()
        ready = self._ingest_broadcast()
        with self._lock:
            seen = {decision.review_id for _, decision in ready}
            for key, future in self._futures.items():
                point = self._points.get(key, "")
                if point not in BACKGROUND_POINTS or not future.done() or future.cancelled():
                    continue
                if future.exception() is not None:
                    if point in ADVISORY_POINTS:
                        continue
                    future.result()
                decision = future.result()
                if decision.review_id in self._delivered or decision.review_id in seen:
                    continue
                self._delivered.add(decision.review_id)
                ready.append((point, decision))
        return ready

    def settled(self, point: str) -> CodingReviewDecision | None:
        with self._lock:
            matches = [
                future for key, future in self._futures.items()
                if self._points.get(key) == point and future.done() and not future.cancelled()
            ]
        if not matches:
            return None
        latest = matches[-1]
        if latest.exception() is not None:
            if point in ADVISORY_POINTS:
                return None
            latest.result()
        return latest.result()

    def in_flight(self, point: str) -> bool:
        with self._lock:
            return any(
                self._points.get(key) == point and not future.done()
                for key, future in self._futures.items()
            )

    def close(self) -> None:
        with self._lock:
            self._closed = True
            pending = list(self._futures.values())
        for future in pending:
            if not future.done():
                try:
                    future.result()
                except Exception:
                    logger.debug("Main coding review settled with an error during close", exc_info=True)
        self._executor.shutdown(wait=True)

    def __call__(self, point: str, observation: dict) -> CodingReviewDecision:
        return self.wait(point, observation)

    def _run(self, point: str, observation: dict, key: str) -> CodingReviewDecision:
        self._publish("review.requested", {
            "point": point,
            "coding_task_id": self.coding_task_id,
            "task_id": self.task_id,
        })
        try:
            decision = self._review(point, observation)
        except Exception:
            if point in ADVISORY_POINTS:
                logger.debug("Advisory Main review did not produce usable guidance", exc_info=True)
                self._publish("review.unavailable", {
                    "point": point,
                    "coding_task_id": self.coding_task_id,
                    "task_id": self.task_id,
                })
                raise
            raise
        self._publish("review.decided", {
            "point": point,
            "coding_task_id": self.coding_task_id,
            "task_id": self.task_id,
            "review_id": decision.review_id,
            "action": decision.action.value,
            "summary": decision.summary,
            "decision": decision.model_dump(mode="json"),
        }, causation_id=decision.review_id)
        return decision

    def _collect_done(self) -> None:
        with self._lock:
            failed = [
                (key, future) for key, future in self._futures.items()
                if future.done() and not future.cancelled() and future.exception() is not None
            ]
        for key, future in failed:
            if self._points.get(key) in ADVISORY_POINTS:
                continue
            future.result()

    def _start_queued(self) -> None:
        with self._lock:
            queued = dict(self._queued)
            self._queued.clear()
        for point, observation in queued.items():
            if not self.in_flight(point):
                self.start(point, observation)

    def _ingest_broadcast(self) -> list[tuple[str, CodingReviewDecision]]:
        try:
            from mana_agent.multi_agent.communication.broadcast import BroadcastScope, hub_for
            hub = hub_for(self.root)
            snapshot = hub.snapshot(BroadcastScope(hub.workspace_id, self.root_task_id), after=self._cursor)
        except Exception:
            logger.debug("Main review broadcast snapshot skipped", exc_info=True)
            return []
        self._cursor = int(snapshot.get("cursor") or self._cursor)
        ready: list[tuple[str, CodingReviewDecision]] = []
        for event in snapshot.get("events") or ():
            if event.get("event_type") != "review.decided":
                continue
            payload = event.get("payload") or {}
            if payload.get("coding_task_id") != self.coding_task_id:
                continue
            point = str(payload.get("point") or "")
            if point not in ADVISORY_POINTS:
                continue
            raw = payload.get("decision")
            if not isinstance(raw, dict):
                continue
            if point == "stalled" and "directive" not in raw:
                continue
            schema = StallReviewDecision if point == "stalled" else CodingReviewDecision
            decision = schema.model_validate(raw)
            # Only deliver results belonging to this live assignment instance.
            if self.settled(point) != decision:
                continue
            with self._lock:
                if decision.review_id in self._delivered:
                    continue
                self._delivered.add(decision.review_id)
            ready.append((point, decision))
        return ready

    def _publish(self, event_type: str, payload: dict[str, Any], *, causation_id: str = "") -> None:
        from mana_agent.multi_agent.communication.broadcast import publish_review
        publish_review(
            root=self.root,
            task_id=self.coding_task_id,
            root_task_id=self.root_task_id,
            event_type=event_type,
            payload=payload,
            causation_id=causation_id or self.coding_task_id,
        )

    def _latest(self, point: str) -> Future | None:
        with self._lock:
            matches = [future for key, future in self._futures.items() if self._points.get(key) == point]
        return matches[-1] if matches else None

    @staticmethod
    def _key(point: str, observation: dict) -> str:
        from mana_agent.human_inbox.models import canonical_digest
        return f"{point}:{canonical_digest(observation)}"
