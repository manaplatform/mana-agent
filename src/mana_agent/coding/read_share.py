"""Cross-lane reuse of identical safe reads bound to worktree and revision."""

from __future__ import annotations

from dataclasses import dataclass
from threading import Event, RLock
from typing import Any, Callable
import copy

from mana_agent.coding.adaptive_progress import action_identity


@dataclass(frozen=True)
class ReadShareKey:
    operation: str
    scope: str
    authorization: str
    worktree: str
    revision: str


class SharedReadCache:
    def __init__(self) -> None:
        self._lock = RLock()
        self._inflight: dict[ReadShareKey, Event] = {}
        self._ready: dict[ReadShareKey, dict[str, Any]] = {}
        self.hits = 0
        self.misses = 0

    def key(self, *, name: str, arguments: dict[str, Any], scope: str, authorization: str,
            worktree: str, revision: str) -> ReadShareKey:
        return ReadShareKey(action_identity(name, arguments), scope, authorization, worktree, revision)

    def reuse_or_run(self, key: ReadShareKey, runner: Callable[[], dict[str, Any]]) -> dict[str, Any]:
        with self._lock:
            cached = self._ready.get(key)
            if cached is not None:
                self.hits += 1
                result = copy.deepcopy(cached)
                result["cache_hit"] = True
                result["shared_read"] = True
                return result
            waiter = self._inflight.get(key)
            if waiter is None:
                waiter = Event()
                self._inflight[key] = waiter
                owner = True
            else:
                owner = False
        if not owner:
            waiter.wait(timeout=30)
            with self._lock:
                cached = self._ready.get(key)
            if cached is not None:
                self.hits += 1
                result = copy.deepcopy(cached)
                result["cache_hit"] = True
                result["shared_read"] = True
                return result
            return runner()
        try:
            result = runner()
        except Exception:
            with self._lock:
                event = self._inflight.pop(key, None)
            if event is not None:
                event.set()
            raise
        with self._lock:
            if isinstance(result, dict) and result.get("ok"):
                self._ready[key] = copy.deepcopy(result)
            event = self._inflight.pop(key, None)
            self.misses += 1
        if event is not None:
            event.set()
        return result

    def invalidate(self, *, worktree: str, paths: list[str] | None = None) -> None:
        with self._lock:
            for key in list(self._ready):
                if key.worktree != worktree:
                    continue
                if not paths or any(path in key.operation or path in key.scope for path in paths):
                    del self._ready[key]


_CACHES: dict[str, SharedReadCache] = {}
_CACHES_LOCK = RLock()


def cache_for(worktree: str) -> SharedReadCache:
    with _CACHES_LOCK:
        cache = _CACHES.get(worktree)
        if cache is None:
            cache = SharedReadCache()
            _CACHES[worktree] = cache
        return cache
