"""Background Main coding review with broadcast activity.

Mission and stall reviews run off the Coder thread. Sensitive-action and
completion reviews still settle before the gated step. The active assignment
receives its validated decision directly from the coordinator.
"""

from __future__ import annotations

from concurrent.futures import Future, ThreadPoolExecutor
from contextvars import Context, ContextVar, copy_context
from pathlib import Path
from threading import Event, RLock
from typing import Any, Callable
import logging

from mana_agent.coding.supervision import CodingReviewDecision, CodingReviewError, StallReviewDecision

logger = logging.getLogger(__name__)

BACKGROUND_POINTS = frozenset({"mission", "stalled"})
ADVISORY_POINTS = BACKGROUND_POINTS
_current_advisory_stop: ContextVar[Event | None] = ContextVar("main_advisory_stop", default=None)


def advisory_cancellation() -> Event | None:
    return _current_advisory_stop.get()


class BackgroundCodingReview:
    """Keep advisory work independent of the required action and completion gates."""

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
        self._advisory_executors = {
            point: ThreadPoolExecutor(max_workers=1, thread_name_prefix=f"main-coding-{point}")
            for point in BACKGROUND_POINTS
        }
        self._gate_executor = ThreadPoolExecutor(max_workers=1, thread_name_prefix="main-coding-gate")
        self._advisory_stops: dict[str, Event] = {}
        self._lock = RLock()
        self._futures: dict[str, Future] = {}
        self._points: dict[str, str] = {}
        self._delivered: set[str] = set()
        self._queued: dict[str, tuple[Context, dict, Future]] = {}
        self._current: dict[str, str] = {}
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
                queued = self._queued.get(point)
                if queued is not None:
                    if self._key(point, queued[1]) == key:
                        return queued[2]
                    queued[2].cancel()
                self._advisory_stops[point].set()
                future = Future()
                self._queued[point] = (copy_context(), observation, future)
                return future
            context = copy_context()
            if point in BACKGROUND_POINTS:
                queued = self._queued.pop(point, None)
                if queued is not None:
                    queued[2].cancel()
                executor = self._advisory_executors[point]
                if point == "stalled" and "mission" in self._advisory_stops:
                    self._advisory_stops["mission"].set()
                stop = self._advisory_stops[point] = Event()
            else:
                # A required review takes priority over the same Main model's
                # outstanding advisory request. No gate waits on an advisory future.
                for stop in self._advisory_stops.values():
                    stop.set()
                for _, _, queued in self._queued.values():
                    queued.cancel()
                self._queued.clear()
                executor = self._gate_executor
                stop = None
            future = executor.submit(context.run, self._run, point, observation, stop)
            self._futures[key] = future
            self._points[key] = point
            if point in BACKGROUND_POINTS:
                previous = self._current.get(point)
                if previous is not None:
                    finished = self._futures.pop(previous)
                    self._points.pop(previous)
                    if not finished.cancelled() and finished.exception() is None:
                        self._delivered.discard(finished.result().review_id)
                self._current[point] = key
                future.add_done_callback(self._start_queued)
            return future

    def wait(self, point: str, observation: dict | None = None) -> CodingReviewDecision:
        if point in ADVISORY_POINTS:
            raise ValueError("Advisory reviews can only be consumed after settlement")
        if observation is None:
            future = self._latest(point)
            if future is None:
                raise RuntimeError(f"No in-flight Main {point} review")
        else:
            future = self.start(point, observation)
        return future.result()

    def drain(self) -> list[tuple[str, CodingReviewDecision]]:
        ready = []
        with self._lock:
            for point, key in self._current.items():
                future = self._futures[key]
                if (point in self._queued or not future.done() or future.cancelled()
                        or future.exception() is not None):
                    continue
                decision = future.result()
                if decision.review_id in self._delivered:
                    continue
                self._delivered.add(decision.review_id)
                ready.append((point, decision))
        return ready

    def settled(self, point: str) -> CodingReviewDecision | None:
        with self._lock:
            if point in ADVISORY_POINTS and point in self._queued:
                return None
            matches = [
                future for key, future in self._futures.items()
                if self._points.get(key) == point and future.done() and not future.cancelled()
                and (point not in ADVISORY_POINTS or self._current.get(point) == key)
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
            for stop in self._advisory_stops.values():
                stop.set()
            for _, _, queued in self._queued.values():
                queued.cancel()
            self._queued.clear()
        for executor in self._advisory_executors.values():
            executor.shutdown(wait=False, cancel_futures=True)
        self._gate_executor.shutdown(wait=False, cancel_futures=True)

    def __call__(self, point: str, observation: dict) -> CodingReviewDecision:
        return self.wait(point, observation)

    def _run(self, point: str, observation: dict, stop: Event | None) -> CodingReviewDecision:
        _current_advisory_stop.set(stop)
        if stop is not None and stop.is_set():
            raise RuntimeError("Advisory review was superseded")
        self._publish("review.requested", {
            "point": point,
            "coding_task_id": self.coding_task_id,
            "task_id": self.task_id,
        })
        try:
            decision = self._review(point, observation)
            if stop is not None and stop.is_set():
                raise RuntimeError("Advisory review was superseded")
            schema = StallReviewDecision if point == "stalled" else CodingReviewDecision
            if not isinstance(decision, schema):
                raise CodingReviewError(f"Main returned a response outside the {point} review contract")
        except Exception as error:
            if point in ADVISORY_POINTS and not self._closed and not stop.is_set():
                logger.debug("Advisory Main review did not produce usable guidance (%s)", type(error).__name__)
                self._publish("review.unavailable", {
                    "point": point,
                    "coding_task_id": self.coding_task_id,
                    "task_id": self.task_id,
                })
                raise
            if point in ADVISORY_POINTS or isinstance(error, CodingReviewError):
                raise
            raise CodingReviewError(f"Main could not make a valid {point} decision ({type(error).__name__}).") from None
        if stop is not None and stop.is_set():
            raise RuntimeError("Advisory review was superseded")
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

    def _start_queued(self, _future: Future) -> None:
        with self._lock:
            if self._closed:
                return
            for point in tuple(self._queued):
                if not self.in_flight(point):
                    context, observation, promised = self._queued.pop(point)
                    if promised.set_running_or_notify_cancel():
                        try:
                            actual = context.run(self.start, point, observation)
                        except RuntimeError as error:
                            promised.set_exception(error)
                        else:
                            actual.add_done_callback(lambda done, result=promised: self._settle_queued(done, result))

    @staticmethod
    def _settle_queued(done, result):
        if done.cancelled():
            result.set_exception(RuntimeError("Advisory review was superseded"))
        elif error := done.exception():
            result.set_exception(error)
        else:
            result.set_result(done.result())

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
