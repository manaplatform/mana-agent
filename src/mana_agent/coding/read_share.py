"""Cross-lane reuse of identical safe reads bound to worktree and revision.

Source knowledge is identified by workspace, repository, worktree, canonical
path, source view, revision, digest, authorization scope and exact coverage.
Tool names are not the identity of an observation.
"""

from __future__ import annotations

from concurrent.futures import Future
from dataclasses import dataclass, field
from threading import Event, RLock
from time import monotonic
from typing import Any, Callable
import copy
import hashlib
import json

from mana_agent.human_inbox.models import canonical_digest


WORKING_TREE = "working_tree"
STAGED = "staged"
GIT_HISTORY = "git_history"
GIT_DIFF = "git_diff"
SEARCH = "search"
SOURCE_VIEWS = frozenset({WORKING_TREE, STAGED, GIT_HISTORY, GIT_DIFF, SEARCH})
_MAX_FILES = 256
_MAX_INTERVALS = 32
_MAX_CONTENT_BYTES = 512_000


def merge_intervals(spans: list[tuple[int, int]]) -> list[tuple[int, int]]:
    """Merge overlapping or adjacent inclusive line intervals."""
    merged: list[tuple[int, int]] = []
    for first, last in sorted((start, end) for start, end in spans if start <= end):
        if merged and first <= merged[-1][1] + 1:
            merged[-1] = (merged[-1][0], max(merged[-1][1], last))
        else:
            merged.append((first, last))
    return merged[-_MAX_INTERVALS:]


def missing_intervals(needed: tuple[int, int], covered: list[tuple[int, int]]) -> list[tuple[int, int]]:
    start, end = needed
    missing = []
    cursor = start
    for first, last in merge_intervals(covered):
        if last < cursor:
            continue
        if first > end:
            break
        if first > cursor:
            missing.append((cursor, min(end, first - 1)))
        cursor = max(cursor, last + 1)
        if cursor > end:
            break
    if cursor <= end:
        missing.append((cursor, end))
    return missing


def coverage_complete(needed: tuple[int, int], covered: list[tuple[int, int]]) -> bool:
    return not missing_intervals(needed, covered)


def authorization_identity(*, worktree: str, sandbox: str = "", scope: tuple[str, ...] | list[str] = (),
                           conversation_id: str = "", actor_id: str = "", root_task_id: str = "") -> str:
    """Bind reuse to the consumer's actual workspace and assignment scope."""
    payload = {
        "worktree": str(worktree or ""),
        "sandbox": str(sandbox or ""),
        "scope": sorted(str(item) for item in scope if item),
        "conversation_id": str(conversation_id or ""),
        "root_task_id": str(root_task_id or ""),
        "actor_id": str(actor_id or ""),
    }
    return hashlib.sha256(json.dumps(payload, sort_keys=True).encode()).hexdigest()


def path_authorized(path: str, scope: tuple[str, ...] | list[str] = ()) -> bool:
    allowed = tuple(item for item in scope if item and item != ".")
    if not allowed:
        return True
    return any(path == item or path.startswith(item + "/") for item in allowed)


@dataclass(frozen=True)
class ReadShareKey:
    operation: str
    scope: str
    authorization: str
    worktree: str
    revision: str
    source_view: str = WORKING_TREE
    conversation_id: str = ""
    paths: tuple[str, ...] = ()


@dataclass(frozen=True)
class SourceIdentity:
    workspace: str
    repository: str
    worktree: str
    path: str
    source_view: str
    authorization: str
    conversation_id: str = ""


@dataclass
class SourceObservation:
    identity: SourceIdentity
    digest: str
    revision: tuple[int, ...]
    start_line: int
    end_line: int
    content: str
    complete: bool = False
    truncated: bool = False
    total_lines: int = 0
    producer: str = ""
    observation_id: str = ""
    artifact_ref: str = ""
    freshness: str = "current"
    symbols: dict[str, tuple[int, int]] = field(default_factory=dict)
    bytes_read: int | None = None
    byte_range: tuple[int, int] | None = None
    producer_request: dict[str, Any] | None = None

    def covers(self, start: int, end: int) -> bool:
        return self.start_line <= start and self.end_line >= end and not self.truncated


class SharedReadCache:
    def __init__(self) -> None:
        self._lock = RLock()
        self._inflight: dict[ReadShareKey, Future] = {}
        self._invalidated: set[Future] = set()
        self._ready: dict[ReadShareKey, dict[str, Any]] = {}
        self.hits = 0
        self.misses = 0
        self.physical_reads = 0

    def key(self, *, name: str, arguments: dict[str, Any], scope: str, authorization: str,
            worktree: str, revision: str, source_view: str = WORKING_TREE,
            conversation_id: str = "", paths=()) -> ReadShareKey:
        return ReadShareKey(
            canonical_digest([name, arguments]), scope, authorization, worktree, revision,
            source_view, conversation_id, tuple(paths),
        )

    @staticmethod
    def _reuse(result: dict[str, Any], *, joined: bool = False) -> dict[str, Any]:
        result = copy.deepcopy(result)
        if result.get("ok"):
            result.update(cache_hit=True, shared_read=True, reused=True)
            if joined:
                result["joined_inflight"] = True
        return result

    def reuse_or_run(self, key: ReadShareKey, runner: Callable[[], dict[str, Any]], *,
                     retain: bool = True) -> dict[str, Any]:
        with self._lock:
            cached = self._ready.get(key) if retain else None
            if cached is not None:
                self.hits += 1
                return self._reuse(cached)
            in_flight = self._inflight.get(key)
            owner = in_flight is None
            if owner:
                in_flight = Future()
                self._inflight[key] = in_flight
        if not owner:
            result = in_flight.result(timeout=30)
            if result.get("ok"):
                with self._lock:
                    self.hits += 1
            return self._reuse(result, joined=True)
        try:
            result = runner()
        except BaseException as exc:
            with self._lock:
                self._inflight.pop(key, None)
                self._invalidated.discard(in_flight)
                in_flight.set_exception(exc)
            raise
        with self._lock:
            self.misses += 1
            if not result.get("cache_hit") and not result.get("reused"):
                self.physical_reads += 1
            if in_flight in self._invalidated:
                result = {"ok": False, "stale": True, "error_code": "STALE_SOURCE_OBSERVATION",
                          "error": "Source changed while the shared read was in flight."}
            elif retain and result.get("ok") and not result.get("truncated") and not result.get("model_context_truncated"):
                self._ready[key] = copy.deepcopy(result)
                if len(self._ready) > _MAX_FILES:
                    self._ready.pop(next(iter(self._ready)))
            self._invalidated.discard(in_flight)
            self._inflight.pop(key, None)
            in_flight.set_result(copy.deepcopy(result))
        return result

    def invalidate(self, *, worktree: str, paths: list[str] | None = None) -> None:
        def affected(key):
            return key.worktree == worktree and (not paths or set(paths).intersection(key.paths or key.scope.split(",")))

        with self._lock:
            for key in [key for key in self._ready if affected(key)]:
                del self._ready[key]
            self._invalidated.update(future for key, future in self._inflight.items() if affected(key))


@dataclass(frozen=True)
class SourceReadClaim:
    operation: Any
    claimed_at: float
    result: Future

    def provenance(self):
        from mana_agent.repository_evidence.tool_queue import ToolQueueStore

        request = self.operation.request
        return {
            "producer_job_id": ToolQueueStore.operation_key(request),
            "producer_task_id": request.task_id, "producer_actor_id": request.requested_by_agent_id,
            "producer_worker_id": request.agent_id, "producer_operation_id": request.operation_id,
            "producer_attempt_id": request.attempt_id, "producer_generation": request.attempt_generation,
            "claim_time": self.claimed_at,
        }


class SourceCoverageIndex:
    """Revision-aware interval coverage shared by authorized consumers of one worktree."""

    def __init__(self) -> None:
        self._lock = RLock()
        self._files: dict[SourceIdentity, list[SourceObservation]] = {}
        self._snapshots: dict[SourceIdentity, tuple[Any, dict | None]] = {}
        self._discovered: dict[tuple[str, str, str], dict[str, Any]] = {}
        self._generation = 0
        self._inflight: dict[tuple, Event] = {}
        self._physical_claims: dict[tuple, SourceReadClaim] = {}
        self.hits = 0
        self.misses = 0
        self.physical_reads = 0
        self.reused_lines = 0
        self.coalesced = 0

    @property
    def generation(self) -> int:
        with self._lock:
            return self._generation

    def remember(self, observation: SourceObservation) -> None:
        if (observation.truncated or observation.freshness != "current"
                or not observation.identity.path or not observation.digest):
            return
        if observation.identity.source_view not in SOURCE_VIEWS:
            return
        encoded = observation.content.encode("utf-8")
        if len(encoded) > _MAX_CONTENT_BYTES:
            return
        with self._lock:
            rows = [row for row in self._files.get(observation.identity, ())
                    if row.digest == observation.digest and row.revision == observation.revision]
            rows.append(observation)
            self._files[observation.identity] = rows[-_MAX_INTERVALS:]
            while len(self._files) > _MAX_FILES:
                stale = next(iter(self._files))
                self._files.pop(stale)
                self._snapshots.pop(stale, None)

    def remember_snapshot(self, identity: SourceIdentity, snapshot: Any, *, producer_request=None) -> None:
        if snapshot is None or identity.source_view not in SOURCE_VIEWS:
            return
        with self._lock:
            self._snapshots[identity] = (snapshot, producer_request)
            while len(self._snapshots) > _MAX_FILES:
                self._snapshots.pop(next(iter(self._snapshots)))

    def current_snapshot(self, identity: SourceIdentity, revision: tuple[int, ...] = (), *, validate_origin=None) -> Any:
        with self._lock:
            entry = self._snapshots.get(identity)
        if entry is None:
            return None
        snapshot, producer = entry
        if (producer is not None and (validate_origin is None or not validate_origin(producer))
                or producer is None and validate_origin is not None):
            return None
        if revision and getattr(snapshot, "revision", ()) != revision:
            return None
        return snapshot

    def note_delta(self, payload: dict[str, Any]) -> None:
        path = str(payload.get("path") or "")
        worktree = str(payload.get("worktree") or "")
        authorization = str(payload.get("authorization_scope") or payload.get("authorization") or "")
        if not path or not worktree:
            return
        with self._lock:
            self._discovered[(worktree, path, authorization)] = {
                "path": path, "worktree": worktree, "authorization_scope": authorization,
                "digest": payload.get("digest") or "",
                "source_revision": list(payload.get("source_revision") or ()),
                "ranges": list(payload.get("ranges") or ()),
                "artifact_ref": payload.get("artifact_ref") or "",
                "producer": payload.get("producer") or "",
                "observation_id": payload.get("observation_id") or "",
                "freshness": payload.get("freshness") or "current",
                "source_view": payload.get("source_view") or WORKING_TREE,
            }

    def discovered(self, *, worktree: str, path: str = "", authorization: str = "") -> tuple[dict[str, Any], ...]:
        with self._lock:
            rows = tuple(self._discovered.values())
        return tuple(
            row for row in rows
            if row.get("worktree") == worktree
            and (not path or row.get("path") == path)
            and (not authorization or row.get("authorization_scope") in {"", authorization})
            and row.get("freshness") == "current"
        )

    def identity_for_path(self, path: str, *, worktree: str = "", source_view: str = WORKING_TREE,
                          authorization: str = "") -> SourceIdentity | None:
        with self._lock:
            for identity in self._files:
                if identity.path != path or identity.source_view != source_view:
                    continue
                if worktree and identity.worktree != worktree:
                    continue
                if authorization and identity.authorization != authorization:
                    continue
                return identity
        return None

    def observations(self, identity: SourceIdentity, *, digest: str = "",
                     revision: tuple[int, ...] = ()) -> tuple[SourceObservation, ...]:
        with self._lock:
            rows = tuple(self._files.get(identity, ()))
        return tuple(
            row for row in rows
            if (not digest or row.digest == digest) and (not revision or row.revision == revision)
            and row.freshness == "current"
        )

    def covered_ranges(self, identity: SourceIdentity, *, digest: str = "",
                       revision: tuple[int, ...] = ()) -> list[tuple[int, int]]:
        return merge_intervals([
            (row.start_line, row.end_line) for row in self.observations(identity, digest=digest, revision=revision)
            if row.start_line and row.end_line
        ])

    def retained_rows(self, identity: SourceIdentity, *, digest: str = "",
                      revision: tuple[int, ...] = (), validate_origin=None) -> tuple[dict[str, Any], ...]:
        rows = []
        for row in self.observations(identity, digest=digest, revision=revision):
            if validate_origin is not None and not validate_origin(row.producer_request):
                continue
            rows.append({
                "path": identity.path, "sha256": row.digest, "start_line": row.start_line,
                "end_line": row.end_line, "content": row.content, "source_revision": list(row.revision),
                "bytes_read": row.bytes_read, "byte_range": row.byte_range,
                "complete": row.complete, "truncated": row.truncated, "total_lines": row.total_lines,
                "artifact_ref": row.artifact_ref, "producer": row.producer,
                "observation_id": row.observation_id,
            })
        return tuple(rows)

    def lookup(self, identity: SourceIdentity, start: int, end: int, *, digest: str = "",
               revision: tuple[int, ...] = (), validate_origin=None) -> dict[str, Any] | None:
        rows = self.observations(identity, digest=digest, revision=revision)
        if validate_origin is not None:
            rows = tuple(row for row in rows if validate_origin(row.producer_request))
        if not rows:
            return None
        if start == 1 and end == 0:
            empty = next((row for row in rows if row.total_lines == 0 and row.content == ""), None)
            if empty is None:
                return None
            return self._hit(empty, "", 1, 0, reused=0)
        if end < start:
            return None
        from mana_agent.repository_evidence.observations import source_byte_boundaries

        lines: dict[int, str] = {}
        boundaries: dict[int, int] = {}
        chosen = rows[0]
        for row in rows:
            if (row.digest, row.revision, row.total_lines) != (chosen.digest, chosen.revision, chosen.total_lines):
                continue
            retained = row.content.splitlines(keepends=True)
            offsets = source_byte_boundaries({
                "start_line": row.start_line, "end_line": row.end_line, "content": row.content,
                "source_revision": row.revision, "byte_range": row.byte_range,
            })
            for number, offset in offsets.items():
                if number in boundaries and boundaries[number] != offset:
                    return None
                boundaries[number] = offset
            for number in range(max(start, row.start_line), min(end, row.end_line) + 1):
                offset = number - row.start_line
                if 0 <= offset < len(retained):
                    line = retained[offset]
                    if number in lines and lines[number] != line:
                        return None
                    lines[number] = line
                    chosen = row
        if any(number not in lines for number in range(start, end + 1)):
            return None
        content = "".join(lines[number] for number in range(start, end + 1))
        hit = self._hit(chosen, content, start, end, reused=end - start + 1)
        if all(number in boundaries and number + 1 in boundaries
               and boundaries[number + 1] - boundaries[number] == len(lines[number].encode("utf-8"))
               for number in range(start, end + 1)):
            hit.update(byte_range=[boundaries[start], boundaries[end + 1]],
                       bytes_read=boundaries[end + 1] - boundaries[start])
        return hit

    def _hit(self, row: SourceObservation, content: str, start: int, end: int, *, reused: int) -> dict[str, Any]:
        with self._lock:
            self.hits += 1
            self.reused_lines += reused
        complete = start == 1 and (end == row.total_lines or (row.total_lines == 0 and end == 0))
        return {
            "ok": True, "path": row.identity.path, "content": content, "start_line": start,
            "end_line": end, "total_lines": row.total_lines, "sha256": row.digest,
            "source_revision": list(row.revision), "complete": complete, "partial": not complete,
            "truncated": False, "reused": True, "cache_hit": True, "shared_read": True,
            "reused_source_lines": reused, "new_source_lines": 0,
            "source_evidence": {
                "path": row.identity.path, "sha256": row.digest,
                "start_line": start if end >= start else None,
                "end_line": end if end >= start else None,
            },
            "artifact_ref": row.artifact_ref, "observation_id": row.observation_id,
            "producer": row.producer, "source_view": row.identity.source_view,
        }

    def missing(self, identity: SourceIdentity, start: int, end: int, *, digest: str = "",
                revision: tuple[int, ...] = ()) -> list[tuple[int, int]]:
        return missing_intervals((start, end), self.covered_ranges(identity, digest=digest, revision=revision))

    def symbol_range(self, identity: SourceIdentity, symbol: str) -> tuple[int, int] | None:
        for row in self.observations(identity):
            if symbol in row.symbols:
                return row.symbols[symbol]
        return None

    def remember_symbol(self, identity: SourceIdentity, symbol: str, start: int, end: int) -> None:
        with self._lock:
            for row in self._files.get(identity, ()):
                row.symbols[symbol] = (start, end)

    def single_flight(self, key: tuple, runner: Callable[[], dict[str, Any]]) -> dict[str, Any]:
        with self._lock:
            waiter = self._inflight.get(key)
            if waiter is None:
                waiter = Event()
                self._inflight[key] = waiter
                owner = True
            else:
                owner = False
                self.coalesced += 1
        if not owner:
            waiter.wait(timeout=30)
            return runner()
        try:
            result = runner()
        finally:
            with self._lock:
                current = self._inflight.get(key) is waiter
                if current:
                    del self._inflight[key]
                self.misses += 1
            waiter.set()
        if not current:
            return {"ok": False, "stale": True, "error_code": "STALE_SOURCE_OBSERVATION",
                    "error": "The selected source was invalidated while the read was in flight."}
        return result

    def read_snapshot(self, identity, revision, operation, read, *, current_revision):
        """Share the underlying current source, keeping the tool response with its owner."""
        from concurrent.futures import TimeoutError as FutureTimeout
        from mana_agent.execution_supervisor.errors import StaleLeaseError
        from mana_agent.observability.events import emit

        request = operation.request
        key = identity, revision
        operation.validate_live()
        with self._lock:
            claim = self._physical_claims.get(key)
            owner = claim is None
            if owner:
                claim = SourceReadClaim(operation, monotonic(), Future())
                self._physical_claims[key] = claim
                self.physical_reads += 1
            else:
                self.coalesced += 1
        kind = "physical" if owner else "inflight_join"
        emit("coding.source_read", task_id=request.task_id, operation_id=request.operation_id,
             source_read=kind, **claim.provenance())
        try:
            if owner:
                snapshot = read()
                operation.validate_live()
                if snapshot.revision != revision or current_revision() != revision:
                    raise ValueError("Source changed while the shared snapshot was being captured")
                claim.result.set_result(snapshot)
                return snapshot

            remaining = min(30.0, max(0.0, request.timeout_seconds - (monotonic() - operation.started)))
            try:
                snapshot = claim.result.result(timeout=remaining)
                if not operation.runner.producer_observation_is_current(claim.operation.request.model_dump(mode="json")):
                    raise PermissionError("Source producer authority changed")
                operation.validate_live()
                if current_revision() != revision:
                    raise ValueError("Source changed before shared snapshot delivery")
                return snapshot
            except FutureTimeout:
                operation.validate_live()
                raise TimeoutError("Shared source read did not settle within the follower's wait budget") from None
            except (InterruptedError, StaleLeaseError) as exc:
                operation.validate_live()
                if current_revision() != revision:
                    raise ValueError("Source changed before independent snapshot recovery") from exc
                emit("coding.source_read", task_id=request.task_id, operation_id=request.operation_id,
                     source_read="fallback", source_read_reason=type(exc).__name__, **claim.provenance())
                with self._lock:
                    self.physical_reads += 1
                return read()
        except BaseException as exc:
            if owner and not claim.result.done():
                claim.result.set_exception(exc)
            raise
        finally:
            if owner:
                with self._lock:
                    self._physical_claims.pop(key, None)

    def invalidate(self, *, worktree: str, paths: list[str] | None = None) -> None:
        with self._lock:
            self._generation += 1
            for identity in list(self._files):
                if identity.worktree != worktree:
                    continue
                if not paths or identity.path in paths:
                    del self._files[identity]
                    self._snapshots.pop(identity, None)
            for identity in list(self._snapshots):
                if identity.worktree == worktree and (not paths or identity.path in paths):
                    del self._snapshots[identity]
            for key in list(self._discovered):
                if key[0] == worktree and (not paths or key[1] in paths):
                    del self._discovered[key]
            for key in list(self._inflight):
                if not key or key[0] != worktree:
                    continue
                scope = key[1] if len(key) > 1 else ()
                targets = scope if isinstance(scope, tuple) else (scope,)
                if not paths or set(paths).intersection(targets):
                    event = self._inflight.pop(key, None)
                    if event is not None:
                        event.set()

    def snapshot(self) -> dict[str, Any]:
        with self._lock:
            files = []
            for identity, rows in self._files.items():
                files.append({
                    "path": identity.path, "source_view": identity.source_view,
                    "digest": rows[-1].digest if rows else "",
                    "revision": list(rows[-1].revision) if rows else [],
                    "ranges": merge_intervals([(row.start_line, row.end_line) for row in rows]),
                    "authorization": identity.authorization,
                })
            return {
                "files": files[-32:], "hits": self.hits, "misses": self.misses,
                "physical_reads": self.physical_reads, "reused_lines": self.reused_lines,
                "coalesced": self.coalesced, "generation": self._generation,
                "discovered": list(self._discovered.values())[-32:],
            }

    def publish_delta(self, observation: SourceObservation) -> dict[str, Any]:
        return {
            "path": observation.identity.path,
            "source_revision": list(observation.revision),
            "digest": observation.digest,
            "ranges": [[observation.start_line, observation.end_line]],
            "artifact_ref": observation.artifact_ref,
            "producer": observation.producer,
            "observation_id": observation.observation_id,
            "freshness": observation.freshness,
            "source_view": observation.identity.source_view,
            "worktree": observation.identity.worktree,
            "authorization_scope": observation.identity.authorization,
        }


_CACHES: dict[str, SharedReadCache] = {}
_INDEXES: dict[tuple[str, str], SourceCoverageIndex] = {}
_CACHES_LOCK = RLock()


def cache_for(worktree: str) -> SharedReadCache:
    with _CACHES_LOCK:
        cache = _CACHES.get(worktree)
        if cache is None:
            cache = SharedReadCache()
            _CACHES[worktree] = cache
        return cache


def coverage_for(worktree: str, conversation_id: str = "") -> SourceCoverageIndex:
    key = (str(worktree), str(conversation_id or ""))
    with _CACHES_LOCK:
        index = _INDEXES.get(key)
        if index is None:
            index = SourceCoverageIndex()
            _INDEXES[key] = index
        return index


def invalidate_worktree(worktree: str, paths: list[str] | None = None) -> None:
    cache_for(worktree).invalidate(worktree=worktree, paths=paths)
    with _CACHES_LOCK:
        indexes = [index for (root, _), index in _INDEXES.items() if root == worktree]
    for index in indexes:
        index.invalidate(worktree=worktree, paths=paths)


def reset_shared_state() -> None:
    """Test helper: drop process-local caches without touching durable evidence."""
    with _CACHES_LOCK:
        _CACHES.clear()
        _INDEXES.clear()
