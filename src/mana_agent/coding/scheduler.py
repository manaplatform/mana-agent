"""Intelligent dependency-aware operation scheduler and parallel tool executor.

Constructs an execution DAG from model-generated tool calls, prioritizes:
- Independent reads & searches: executed in parallel.
- Host-proven read-only commands: scheduled as reads when effects are established.
- Non-conflicting writes: executed concurrently when targeting disjoint paths.
- Conflicting writes: serialized in turn order.
- Output-dependent operations: executed sequentially.
- Tests and verification commands: executed after relevant edits finish.

Features:
- Bounded concurrency with a ready-queue worker cap.
- Typed dependency edges with provenance.
- Effect scopes derived from registered tool policies and host command classification.
- In-memory read caching with workspace/task identity, capacity bounds, and write invalidation.
- Partial failure handling without cancelling independent branches.
- Bounded local DAG repair that preserves current completed receipts.
- Real-time event streaming and timeout/cancellation propagation.

The scheduler coordinates already-selected operations. It does not invent tools,
grant admission, or replace model decisions. Unknown effects remain serialized.
ToolRunner keeps the exclusive workspace lock for non-read-only repository work.
"""

from __future__ import annotations

import asyncio
import copy
import json
import logging
import ntpath
import posixpath
import re
import threading
import time
from collections import Counter, deque
from collections.abc import Awaitable, Callable, Iterable, Mapping, Sequence
from concurrent.futures import Future, ThreadPoolExecutor
from contextvars import ContextVar, copy_context
from dataclasses import dataclass, field
from enum import Enum
from functools import partial
from pathlib import Path
from typing import Any

logger = logging.getLogger(__name__)

POLICY = "p1-e1-v1"
READY_POLICIES = ("fifo", "dependency", "critical_path", "adaptive")
# Frozen after calibration: FIFO ready order beat critical-path and adaptive
# variants on the independent fixture set, so the simpler policy is retained.
DEFAULT_READY_POLICY = "fifo"
_CACHE_MAX_ENTRIES = 256
_SHELL_TOOLS = {"run_command", "run_script_once", "shell"}
_SCHEDULABLE_SHELL_READS = {"cat", "head", "ls", "pwd", "stat", "tail", "wc"}
_native_tool_worker: ContextVar[object | None] = ContextVar("native_tool_worker", default=None)


class NativeToolWorkers:
    """Gateway-owned capacity for already selected deterministic operations."""

    def __init__(self, limit: int) -> None:
        self.limit = limit
        self._pool = ThreadPoolExecutor(max_workers=limit, thread_name_prefix="mana-native-tool")
        self._lock = threading.Lock()
        self._queued = 0
        self._active = 0
        self._peak = 0
        self._outcomes = Counter()
        self._queue_delay = 0.0
        self._dispatch_idle = 0.0
        self._dispatch_idle_at = None
        self._read_flights: dict[str, Future] = {}
        self._read_waiters: dict[str, str] = {}
        self._closed = False

    def _observe_capacity(self, now):
        if self._dispatch_idle_at is not None:
            self._dispatch_idle += now - self._dispatch_idle_at
        self._dispatch_idle_at = now if self._queued and self._active < self.limit else None

    def submit(self, operation):
        context = copy_context()
        enqueued = time.monotonic()

        def execute():
            with self._lock:
                self._queued -= 1
                self._active += 1
                self._peak = max(self._peak, self._active)
                now = time.monotonic()
                self._queue_delay += now - enqueued
                self._observe_capacity(now)
            token = _native_tool_worker.set(self)
            status, reused = "interrupted", False
            try:
                result = operation()
                status = getattr(result, "status", "success")
                body = getattr(result, "result", {})
                reused = bool(isinstance(body, dict) and (body.get("reused") or body.get("cache_hit")))
                return result
            finally:
                _native_tool_worker.reset(token)
                with self._lock:
                    self._active -= 1
                    self._outcomes[status] += 1
                    if reused:
                        self._outcomes["reused"] += 1
                    self._observe_capacity(time.monotonic())

        with self._lock:
            if self._closed:
                raise RuntimeError("Native tool workers are shutting down")
            self._queued += 1
            self._observe_capacity(time.monotonic())
            try:
                future = self._pool.submit(context.run, execute)
            except RuntimeError:
                self._queued -= 1
                self._observe_capacity(time.monotonic())
                raise

        def cancelled(future):
            if future.cancelled():
                with self._lock:
                    self._queued -= 1
                    self._outcomes["cancelled_before_start"] += 1
                    self._observe_capacity(time.monotonic())

        future.add_done_callback(cancelled)
        return future

    def run(self, operation):
        if _native_tool_worker.get() is self:
            return operation()
        return self.submit(operation).result()

    def schedule_read(self, job_id, admit, execute, abandon, *, watch_producer=None, recover_producer=None):
        """Attach followers to a durable producer without parking a tool worker."""
        context = copy_context()
        result = Future()
        with self._lock:
            if self._closed:
                raise RuntimeError("Native tool workers are shutting down")
            if job_id in self._read_flights:
                raise ValueError("The selected read is already admitted under this operation ID")
            self._read_flights[job_id] = result

        def forget(_):
            with self._lock:
                self._read_flights.pop(job_id, None)
                self._read_waiters.pop(job_id, None)

        result.add_done_callback(forget)
        try:
            producer = admit()
        except BaseException as exc:
            result.set_exception(exc)
            raise
        result.add_done_callback(lambda done: context.copy().run(abandon) if done.cancelled() else None)

        def settle(worker):
            try:
                if worker.cancelled():
                    context.run(abandon)
                value = worker.result()
            except BaseException as exc:
                result.set_exception(exc)
            else:
                result.set_result(value)

        def failed(exc):
            if result.set_running_or_notify_cancel():
                try:
                    context.run(abandon)
                finally:
                    result.set_exception(exc)

        def ready(owner):
            if result.cancelled():
                return
            if owner and recover_producer is not None:
                try:
                    replacement = context.copy().run(recover_producer, owner)
                except Exception as exc:
                    failed(exc)
                    return
                if replacement and replacement != owner:
                    bind(replacement)
                    return
                owner = replacement
            with self._lock:
                self._read_waiters.pop(job_id, None)
            if not result.set_running_or_notify_cancel():
                return
            if _native_tool_worker.get() is self:
                try:
                    result.set_result(context.run(execute, owner))
                except BaseException as exc:
                    result.set_exception(exc)
                return
            try:
                worker = context.run(self.submit, partial(execute, owner))
            except RuntimeError as exc:
                try:
                    context.run(abandon)
                finally:
                    result.set_exception(exc)
            else:
                worker.add_done_callback(settle)

        def bind(owner):
            with self._lock:
                if result.cancelled():
                    return
                pending = self._read_flights.get(owner)
                if owner and _native_tool_worker.get() is not self:
                    self._read_waiters[job_id] = owner
            if _native_tool_worker.get() is self:
                # A nested operation cannot suspend its own execution pool.
                ready(owner)
            elif pending is not None:
                pending.add_done_callback(lambda _: ready(owner))
            elif owner and watch_producer is not None:
                try:
                    unsubscribe = watch_producer(owner, partial(ready, owner))
                except Exception as exc:
                    failed(exc)
                else:
                    result.add_done_callback(lambda _: unsubscribe())
            else:
                ready(owner)

        bind(producer)
        return result

    def status(self) -> dict[str, int]:
        with self._lock:
            return {"limit": self.limit, "queued": self._queued, "active": self._active, "peak": self._peak}

    def diagnostics(self) -> dict[str, Any]:
        with self._lock:
            self._observe_capacity(time.monotonic())
            return {
                "limit": self.limit, "queued": self._queued, "active": self._active, "peak": self._peak,
                "queue_delay_total_ms": round(self._queue_delay * 1000),
                "runnable_with_free_worker_ms": round(self._dispatch_idle * 1000),
                "awaiting_shared_reads": len(self._read_waiters),
                "outcomes": dict(self._outcomes),
                "state": "capacity" if self._queued and self._active >= self.limit else
                         "dispatching" if self._queued else "executing" if self._active else
                         "shared_read" if self._read_waiters else "idle",
            }

    def shutdown(self) -> None:
        with self._lock:
            self._closed = True
            flights = list(self._read_flights.values())
        for flight in flights:
            flight.cancel()
        self._pool.shutdown(wait=True)


class OperationKind(str, Enum):
    READ = "read"
    WRITE = "write"
    EXECUTE = "execute"
    OTHER = "other"


class DependencyKind(str, Enum):
    ORDERING = "ordering"
    SUCCESS = "success"
    OUTPUT = "output"
    READ = "read"
    MUTATION = "mutation"
    VERIFICATION = "verification"
    APPROVAL = "approval"
    RESOURCE = "resource"
    CANCELLATION = "cancellation"
    EXTERNAL = "external"


def classify_tool_operation(tool_name: str) -> OperationKind:
    from mana_agent.multi_agent.tools.operation_policy import builtin_policy

    policy = builtin_policy(tool_name)
    return {
        "read_only": OperationKind.READ,
        "mutation": OperationKind.WRITE,
        "command": OperationKind.EXECUTE,
    }.get(policy.effect if policy else "", OperationKind.OTHER)


def _normalize_path_key(path: str) -> str:
    cleaned = str(path or "").strip().replace("\\", "/")
    if ".." in cleaned.split("/"):
        return "."
    return posixpath.normpath(cleaned) if cleaned else ""


def _scope_key(path: str) -> str:
    cleaned = _normalize_path_key(path)
    if not cleaned or cleaned.startswith("/") or ntpath.splitdrive(cleaned)[0] or ".." in cleaned.split("/"):
        return "."
    # Case aliases can occur on Windows and on case-insensitive macOS volumes.
    # A conservative ordering on case-sensitive volumes is also safe.
    parts = posixpath.normpath(cleaned).casefold().split("/")
    exact = []
    for part in parts:
        if any(marker in part for marker in "*?[{"):
            break
        exact.append(part)
    return "/".join(exact) or "."


def _paths_overlap(left: set[str], right: set[str]) -> bool:
    return any(a == "." or b == "." or a == b or a.startswith(b + "/") or b.startswith(a + "/")
               for a in left for b in right)


def repository_scopes_overlap(left: list[str], right: list[str]) -> bool:
    """Use the same conservative resource aliases as host tool scheduling."""
    return _paths_overlap({_scope_key(path) for path in left} or {"."},
                          {_scope_key(path) for path in right} or {"."})


def _command_tokens(arguments: dict[str, Any]) -> list[str] | str | None:
    if sum(key in arguments for key in ("argv", "command", "cmd", "script", "commands", "action")) != 1:
        return None
    argv = arguments.get("argv")
    if isinstance(argv, (list, tuple)) and argv and all(isinstance(item, str) for item in argv):
        return list(argv)
    for key in ("command", "cmd", "script"):
        value = arguments.get(key)
        if isinstance(value, str) and value.strip():
            return value
    commands = arguments.get("commands")
    if isinstance(commands, (list, tuple)) and commands:
        if all(isinstance(item, str) for item in commands):
            return " && ".join(commands)
    return None


def host_read_only_command(tool_name: str, arguments: dict[str, Any]) -> bool:
    """Return True only when the host classifier proves a non-verification command is read-only."""
    name = re.sub(r"[^a-zA-Z0-9_-]", "_", str(tool_name or "").strip())
    if name not in _SHELL_TOOLS:
        return False
    tokens = _command_tokens(arguments)
    if tokens is None:
        return False
    try:
        from mana_agent.tools.shell_exec import is_plan_mode_read_only_command, split_shell_command
    except Exception:
        return False
    if not is_plan_mode_read_only_command(tokens):
        return False
    if isinstance(tokens, str):
        try:
            parts = split_shell_command(tokens)
        except ValueError:
            return False
    else:
        parts = list(tokens)
    if not parts:
        return False
    executable = parts[0].lower().removesuffix(".exe")
    # An arbitrary checkout executable named cat, or a Git command with an
    # external helper, cannot inherit the concurrency policy of a host read.
    return executable in _SCHEDULABLE_SHELL_READS or (executable == "git" and parts[1:] == ["status"])


def _resolve_scope_key(path: str, workspace_root: str | Path | None) -> str:
    key = _scope_key(path)
    if key == "." or workspace_root is None:
        return key
    try:
        root = Path(workspace_root).resolve()
        candidate = Path(path)
        target = candidate if candidate.is_absolute() else (root / path)
        relative = target.resolve().relative_to(root)
        return _scope_key(relative.as_posix())
    except (OSError, RuntimeError, ValueError):
        return "."


_APPROVAL_TOOLS = {"approval_request", "request_user_approval", "wait_for_approval"}
_CHECK_TOOLS = {"verify_project", "verify_coding_change"}
_FILE_EFFECTS = {
    "create_file": "create", "delete_file": "delete", "batch_delete_files": "delete",
    "batch_move_files": "move", "apply_patch": "patch", "apply_patch_batch": "patch", "batch_apply_patches": "patch",
}
_DISPATCH_STOP: ContextVar[threading.Event | None] = ContextVar("coding_dispatch_stop", default=None)


def dispatch_stopping() -> bool:
    stop = _DISPATCH_STOP.get()
    return stop is not None and stop.is_set()


def dispatch_cancellation() -> threading.Event | None:
    return _DISPATCH_STOP.get()


async def settled_thread(function, *args, **kwargs):
    """Request cooperative cancellation and retain the owner until the worker settles."""
    stop = threading.Event()
    token = _DISPATCH_STOP.set(stop)
    try:
        worker = asyncio.create_task(asyncio.to_thread(function, *args, **kwargs))
    finally:
        _DISPATCH_STOP.reset(token)
    try:
        return await asyncio.shield(worker)
    except asyncio.CancelledError:
        stop.set()
        while not worker.done():
            try:
                await asyncio.shield(worker)
            except asyncio.CancelledError:
                continue
            except Exception:
                break
        if not worker.cancelled():
            worker.exception()
        raise


def extract_target_paths(tool_name: str, arguments: dict[str, Any]) -> set[str]:
    """Extract affected target file paths from tool arguments."""
    normalized = re.sub(r"[^a-zA-Z0-9_-]", "_", str(tool_name or "").strip())
    paths: set[str] = set()

    # Direct single-path arguments
    for key in ("path", "file_path", "filePath", "target", "source", "destination", "src", "dst"):
        val = arguments.get(key)
        if isinstance(val, str) and val.strip():
            paths.add(_normalize_path_key(val))

    if normalized in {"list_files", "repo_search", "find_symbols", "call_graph", "navigate_symbol", "repository_map",
                      "retrieve_repository_evidence"}:
        if normalized == "retrieve_repository_evidence" and arguments.get("mode") == "exact_path":
            return {str(arguments.get("query") or ".")}
        paths.update(_normalize_path_key(path) for path in (arguments.get("paths") or ()) if isinstance(path, str))

    if normalized == "read_symbol" and isinstance(arguments.get("location"), dict):
        location = arguments["location"].get("path")
        if isinstance(location, str):
            paths.add(_normalize_path_key(location))

    # Globs conservatively claim their literal directory prefix.
    if classify_tool_operation(normalized) is OperationKind.READ and not paths:
        for pattern in (arguments.get("glob"), *(arguments.get("globs") or ())):
            if isinstance(pattern, str):
                paths.add(pattern if "/" in pattern else ".")

    if normalized in {"repo_batch_search", "batch_search_files", "batch_list_files"}:
        return {"."}

    # Batch read files
    if normalized in {"batch_read_files", "repo_batch_read"}:
        for item in arguments.get("files") or []:
            if isinstance(item, str):
                paths.add(_normalize_path_key(item))
            elif isinstance(item, dict):
                p = item.get("path") or item.get("file_path")
                if p:
                    paths.add(_normalize_path_key(str(p)))

    # Batch write files
    if normalized == "batch_write_files":
        for item in arguments.get("writes") or []:
            if isinstance(item, dict) and item.get("path"):
                paths.add(_normalize_path_key(str(item["path"])))

    # Batch delete files
    if normalized == "batch_delete_files":
        for item in arguments.get("paths") or []:
            if isinstance(item, str):
                paths.add(_normalize_path_key(item))
            elif isinstance(item, dict) and item.get("path"):
                paths.add(_normalize_path_key(str(item["path"])))

    # Batch move files
    if normalized == "batch_move_files":
        for item in arguments.get("moves") or []:
            if isinstance(item, dict):
                if item.get("source") or item.get("src"):
                    paths.add(_normalize_path_key(str(item.get("source") or item.get("src"))))
                if item.get("destination") or item.get("dst"):
                    paths.add(_normalize_path_key(str(item.get("destination") or item.get("dst"))))

    # Apply patch: extract target file lines
    if normalized in {"apply_patch", "batch_apply_patches", "apply_patch_batch"}:
        text = str(arguments.get("patch") or "")
        for match in re.finditer(r"\*\*\*\s+(?:Update File|Add File|Delete File|Move to):\s*([^\n\r]+)", text):
            paths.add(_normalize_path_key(match.group(1).strip()))
        for item in arguments.get("patches") or []:
            if isinstance(item, dict):
                if item.get("path"):
                    paths.add(_normalize_path_key(str(item["path"])))
                p_text = str(item.get("patch") or "")
                for match in re.finditer(r"\*\*\*\s+(?:Update File|Add File|Delete File|Move to):\s*([^\n\r]+)", p_text):
                    paths.add(_normalize_path_key(match.group(1).strip()))

    return {p for p in paths if p}


def _read_like(node: "ToolOperationNode") -> bool:
    return node.kind == OperationKind.READ or node.read_only_effect


@dataclass(frozen=True)
class DependencyEdge:
    predecessor: str
    successor: str
    kind: str
    requires_success: bool
    provenance: str


@dataclass
class ToolOperationNode:
    call_id: str
    tool_name: str
    arguments: dict[str, Any]
    caller: dict[str, Any] | None = None
    index: int = 0
    kind: OperationKind = field(default=OperationKind.OTHER)
    target_paths: set[str] = field(default_factory=set)
    effect: str = "unknown"
    dependencies: set[str] = field(default_factory=set)
    success_dependencies: set[str] = field(default_factory=set)
    approval_dependencies: set[str] = field(default_factory=set)
    failed_prerequisites: set[str] = field(default_factory=set)
    dependents: set[str] = field(default_factory=set)
    status: str = "pending"  # pending, running, completed, failed, rejected, skipped, cancelled, superseded
    result: dict[str, Any] | None = None
    duration_ms: int = 0
    error: str | None = None
    read_only_effect: bool = False
    scope_complete: bool = True
    reused: bool = False


@dataclass
class SchedulingLedger:
    """Completed scoped reads bound to the workspace and the current execution grant."""

    policy: str = POLICY
    workspace_id: str = ""
    authority_id: str = ""
    completed: dict[str, dict[str, Any]] = field(default_factory=dict)

    def bind(self, *, workspace_id: str, authority_id: str) -> None:
        if (self.policy, self.workspace_id, self.authority_id) != (POLICY, workspace_id, authority_id):
            self.completed.clear()
        self.policy = POLICY
        self.workspace_id = workspace_id
        self.authority_id = authority_id

    def record(self, node: ToolOperationNode, *, fingerprint: str, source_revision: str) -> None:
        if (not self.workspace_id or not self.authority_id or not fingerprint or not source_revision
                or node.kind != OperationKind.READ or node.dependencies or not node.scope_complete
                or node.status != "completed" or not (node.result or {}).get("ok")
                or node.result.get("model_context_truncated")):
            return
        self.completed.pop(fingerprint, None)
        self.completed[fingerprint] = {
            "tool_name": node.tool_name,
            "paths": sorted(node.target_paths),
            "source_revision": source_revision,
            "result": copy.deepcopy(node.result),
        }
        while len(self.completed) > _CACHE_MAX_ENTRIES:
            del self.completed[next(iter(self.completed))]

    def invalidate_paths(self, paths: Iterable[str]) -> list[str]:
        modified = {_scope_key(path) for path in paths if path}
        dropped = []
        for identity, receipt in list(self.completed.items()):
            bound = {_scope_key(path) for path in receipt.get("paths") or ()} or {"."}
            if _paths_overlap(bound, modified or {"."}):
                del self.completed[identity]
                dropped.append(identity)
        return dropped

    def reusable(self, node: ToolOperationNode, *, fingerprint: str, source_revision: str) -> dict[str, Any] | None:
        if (not self.workspace_id or not self.authority_id or not fingerprint or not source_revision
                or node.kind != OperationKind.READ or node.dependencies or not node.scope_complete):
            return None
        receipt = self.completed.get(fingerprint) or {}
        if (receipt.get("tool_name") != node.tool_name or receipt.get("paths") != sorted(node.target_paths)
                or receipt.get("source_revision") != source_revision):
            return None
        result = receipt.get("result")
        return copy.deepcopy(result) if isinstance(result, dict) and result.get("ok") is True else None

    def checkpoint(self) -> dict[str, Any]:
        return {
            "policy": self.policy,
            "workspace_id": self.workspace_id,
            "authority_id": self.authority_id,
            "completed": dict(self.completed),
        }

    @classmethod
    def restore(cls, payload: dict[str, Any] | None) -> "SchedulingLedger":
        data = payload or {}
        return cls(
            policy=str(data.get("policy") or ""),
            workspace_id=str(data.get("workspace_id") or ""),
            authority_id=str(data.get("authority_id") or ""),
            completed=dict(data.get("completed") or {}),
        )


class DependencyGraph:
    """Builds and manages an execution DAG for tool calls in a turn."""

    def __init__(self) -> None:
        self.nodes: dict[str, ToolOperationNode] = {}
        self.order: list[str] = []
        self.edges: list[DependencyEdge] = []
        self.policy = POLICY

    def add_node(self, node: ToolOperationNode) -> None:
        self.nodes[node.call_id] = node
        self.order.append(node.call_id)

    def add_dependency(self, node, predecessor, *, requires_success=False, kind: str | None = None,
                       provenance: str = "implicit"):
        already = predecessor.call_id in node.dependencies
        node.dependencies.add(predecessor.call_id)
        predecessor.dependents.add(node.call_id)
        if requires_success:
            node.success_dependencies.add(predecessor.call_id)
        edge_kind = kind or (DependencyKind.SUCCESS.value if requires_success else DependencyKind.ORDERING.value)
        if already:
            for index, edge in enumerate(self.edges):
                if edge.predecessor == predecessor.call_id and edge.successor == node.call_id:
                    if requires_success and not edge.requires_success:
                        self.edges[index] = DependencyEdge(
                            predecessor.call_id, node.call_id, DependencyKind.SUCCESS.value, True, edge.provenance,
                        )
                    return
        self.edges.append(DependencyEdge(
            predecessor.call_id, node.call_id, edge_kind, requires_success, provenance,
        ))

    def validate(self) -> None:
        resolved: set[str] = set()
        ready = [node for node in self.nodes.values() if not node.dependencies]
        remaining = {node.call_id: set(node.dependencies) for node in self.nodes.values()}
        while ready:
            node = ready.pop()
            resolved.add(node.call_id)
            for child in node.dependents:
                remaining[child].discard(node.call_id)
                if not remaining[child]:
                    ready.append(self.nodes[child])
        if len(resolved) != len(self.nodes):
            raise ValueError("Cyclic tool dependencies: " + ", ".join(cid for cid in self.order if cid not in resolved))

    def critical_path_length(self, call_id: str, memo: dict[str, int] | None = None) -> int:
        cache = memo if memo is not None else {}
        if call_id in cache:
            return cache[call_id]
        node = self.nodes[call_id]
        length = 1 + max((self.critical_path_length(child, cache) for child in node.dependents), default=0)
        cache[call_id] = length
        return length

    def repair(
        self,
        *,
        failed: str | None = None,
        invalidated: Iterable[str] = (),
        running: Iterable[str] = (),
        supersede_pending: bool = False,
        success_only: bool = False,
    ) -> dict[str, Any]:
        """Repair the affected subgraph without inventing replacement operations."""
        started = time.perf_counter()
        running_ids = set(running)
        seeds = {item for item in invalidated if item in self.nodes}
        if failed and failed in self.nodes:
            seeds.add(failed)
        affected: set[str] = set()
        stack = list(seeds)
        while stack:
            call_id = stack.pop()
            if call_id in affected:
                continue
            affected.add(call_id)
            node = self.nodes[call_id]
            if node.status == "running" or call_id in running_ids:
                continue
            for child in node.dependents:
                if not success_only or call_id in self.nodes[child].success_dependencies:
                    stack.append(child)
        preserved = []
        superseded = []
        for call_id, node in self.nodes.items():
            if success_only and failed and call_id in affected and node.status == "pending":
                node.failed_prerequisites.add(failed)
            if node.status == "completed" and call_id not in affected:
                preserved.append(call_id)
                continue
            if (
                supersede_pending
                and call_id in affected
                and node.status == "pending"
                and call_id not in running_ids
            ):
                node.status = "superseded"
                node.result = {
                    "ok": False,
                    "executed": 0,
                    "error_code": "OPERATION_SUPERSEDED",
                    "error": "Pending operation was superseded by local graph repair.",
                }
                superseded.append(call_id)
        self.validate()
        return {
            "affected": sorted(affected),
            "preserved": sorted(preserved),
            "superseded": sorted(superseded),
            "duration_ms": int((time.perf_counter() - started) * 1000),
        }

    @classmethod
    def build(cls, tool_calls: Sequence[dict[str, Any]], *, policies=None,
              workspace_root: str | Path | None = None) -> DependencyGraph:
        graph = cls()
        explicit = {}
        for idx, call in enumerate(tool_calls):
            call_id = str(call.get("call_id") or call.get("id") or f"call_{idx}")
            if call_id in graph.nodes:
                raise ValueError(f"Duplicate tool call ID {call_id}.")
            name = str(call.get("name") or call.get("tool_name") or "")
            raw_args = call.get("arguments") or call.get("args") or {}
            arguments = json.loads(raw_args) if isinstance(raw_args, str) else dict(raw_args)
            caller = call.get("caller")
            policy = policies.get(name) if policies is not None else None
            kind = classify_tool_operation(name) if policies is None else {
                "read_only": OperationKind.READ, "mutation": OperationKind.WRITE, "command": OperationKind.EXECUTE,
            }.get(getattr(policy, "effect", ""), OperationKind.OTHER)
            read_only_command = kind == OperationKind.EXECUTE and host_read_only_command(name, arguments)
            extracted = extract_target_paths(name, arguments)
            targets = {_resolve_scope_key(path, workspace_root) for path in extracted} or {"."}
            scope_complete = bool(extracted) and "." not in targets
            # Even a verifier using an isolated snapshot reads workspace source.
            if name in _CHECK_TOOLS or kind == OperationKind.OTHER or (
                kind == OperationKind.EXECUTE and not read_only_command
            ):
                targets = {"."}
                scope_complete = False
            elif read_only_command:
                # The command classifier establishes effect, not a complete read set.
                targets = {"."}
                scope_complete = False
            effect = kind.value if kind != OperationKind.OTHER else getattr(policy, "effect", "unknown")
            if kind == OperationKind.WRITE:
                effect = _FILE_EFFECTS.get(name, "source_mutation")
            elif name in _CHECK_TOOLS:
                effect = "verification"
            elif kind == OperationKind.EXECUTE and getattr(policy, "capability", "") == "git_execution":
                effect = "git_state"
            elif read_only_command:
                effect = "read_only_command"
            elif getattr(policy, "effect", "") == "external":
                effect = "external"
            graph.add_node(ToolOperationNode(
                call_id, name, arguments, caller, idx, kind, targets, effect,
                read_only_effect=read_only_command or kind == OperationKind.READ,
                scope_complete=scope_complete,
            ))
            declared = caller if isinstance(caller, dict) else {}
            explicit[call_id] = {
                field: call.get(field, declared.get(field, arguments.pop(field, None)))
                for field in ("depends_on", "after")
            }

        for node in graph.nodes.values():
            for field, ids in explicit[node.call_id].items():
                if ids is None:
                    continue
                if isinstance(ids, str):
                    ids = [ids]
                if not isinstance(ids, (list, tuple)) or any(not isinstance(value, str) for value in ids):
                    raise ValueError(f"{field} for {node.call_id} must contain tool call IDs.")
                for predecessor in ids:
                    if predecessor not in graph.nodes or predecessor == node.call_id:
                        raise ValueError(f"Unresolved {field} reference {predecessor!r} for {node.call_id}.")
                    graph.add_dependency(
                        node, graph.nodes[predecessor], requires_success=field == "depends_on",
                        kind=DependencyKind.SUCCESS.value if field == "depends_on" else DependencyKind.ORDERING.value,
                        provenance=f"explicit_{field}",
                    )

        ordered = list(graph.nodes.values())
        for index, previous in enumerate(ordered):
            for current in ordered[index + 1:]:
                if previous.tool_name in _APPROVAL_TOOLS or current.tool_name in _APPROVAL_TOOLS:
                    if previous.tool_name in _APPROVAL_TOOLS and current.kind != OperationKind.READ:
                        graph.add_dependency(
                            current, previous, requires_success=True,
                            kind=DependencyKind.APPROVAL.value, provenance="approval_gate",
                        )
                        current.approval_dependencies.add(previous.call_id)
                    continue
                both_read = (_read_like(previous) and _read_like(current)
                             and not previous.kind == current.kind == OperationKind.EXECUTE)
                if not both_read and _paths_overlap(previous.target_paths, current.target_paths):
                    # A diagnostic can proceed after a failed command. An edit using
                    # the result of a preceding overlapping mutation cannot.
                    needs_success = (
                        current.tool_name in _CHECK_TOOLS
                        and current.arguments.get("purpose", "acceptance") == "acceptance"
                        and (previous.kind == OperationKind.WRITE or previous.kind == OperationKind.OTHER
                             or previous.kind == OperationKind.EXECUTE and previous.tool_name not in _CHECK_TOOLS
                             and not previous.read_only_effect)
                        or current.kind == OperationKind.WRITE and previous.kind in {OperationKind.WRITE, OperationKind.OTHER}
                    )
                    if current.tool_name in _CHECK_TOOLS:
                        edge_kind = DependencyKind.VERIFICATION.value
                        provenance = "verification_after_overlap"
                    elif previous.kind == OperationKind.WRITE or current.kind == OperationKind.WRITE:
                        edge_kind = DependencyKind.MUTATION.value
                        provenance = "path_overlap"
                    elif previous.effect == "external" or current.effect == "external":
                        edge_kind = DependencyKind.EXTERNAL.value
                        provenance = "external_side_effect"
                    elif not previous.scope_complete or not current.scope_complete or "." in previous.target_paths | current.target_paths:
                        edge_kind = DependencyKind.RESOURCE.value
                        provenance = "unknown_or_repository_scope"
                    elif _read_like(current) and previous.kind == OperationKind.WRITE:
                        edge_kind = DependencyKind.READ.value
                        provenance = "read_after_write"
                    else:
                        edge_kind = DependencyKind.ORDERING.value
                        provenance = "path_overlap"
                    graph.add_dependency(
                        current, previous, requires_success=needs_success, kind=edge_kind, provenance=provenance,
                    )

        graph.validate()
        return graph


class OperationReadCache:
    """In-memory cache for immutable or version-validated file reads with automatic write invalidation."""

    def __init__(self, ttl_seconds: int = 300, *, max_entries: int = _CACHE_MAX_ENTRIES,
                 workspace_id: str = "", task_id: str = "") -> None:
        self.ttl_seconds = ttl_seconds
        self.max_entries = max(1, max_entries)
        self.workspace_id = workspace_id
        self.task_id = task_id
        self._cache: dict[str, tuple[float, dict[str, Any], set[str]]] = {}
        self._lock = threading.RLock()

    def bind(self, *, workspace_id: str = "", task_id: str = "") -> None:
        with self._lock:
            if workspace_id != self.workspace_id or task_id != self.task_id:
                self._cache.clear()
            self.workspace_id = workspace_id
            self.task_id = task_id

    def _make_key(self, tool_name: str, args: dict[str, Any]) -> str:
        try:
            serialized = json.dumps(args, sort_keys=True, default=str)
        except Exception:
            serialized = str(args)
        return f"{self.workspace_id}:{self.task_id}:{tool_name}:{serialized}"

    def get(self, tool_name: str, args: dict[str, Any]) -> dict[str, Any] | None:
        with self._lock:
            key = self._make_key(tool_name, args)
            entry = self._cache.get(key)
            if not entry:
                return None
            t_stamp, result, _ = entry
            # The native source reader checks the snapshot's stat revision
            # after ToolRunner admits the read, so age alone cannot invalidate it.
            if tool_name != "source_snapshot" and time.time() - t_stamp > self.ttl_seconds:
                self._cache.pop(key, None)
                return None
            return dict(result)

    def put(self, tool_name: str, args: dict[str, Any], result: dict[str, Any], touched_paths: set[str]) -> None:
        if not result.get("ok"):
            return
        with self._lock:
            key = self._make_key(tool_name, args)
            self._cache[key] = (time.time(), dict(result), set(touched_paths))
            while len(self._cache) > self.max_entries:
                oldest = min(self._cache, key=lambda item: self._cache[item][0])
                self._cache.pop(oldest, None)

    def remember_source(self, row: dict[str, Any]) -> None:
        stamp = row.get("source_evidence")
        if (not row.get("ok") or row.get("truncated") or row.get("model_context_truncated")
                or row.get("stale") or not isinstance(stamp, dict)):
            return
        path, digest = stamp.get("path"), stamp.get("sha256")
        first, last = stamp.get("start_line"), stamp.get("end_line")
        content = row.get("content")
        empty = (row.get("complete") is True and row.get("total_lines") == 0 and content == ""
                 and (first, last) in {(None, None), (1, 0), (0, 0)})
        if not isinstance(path, str) or not path or not isinstance(digest, str) or len(digest) != 64:
            return
        if empty:
            first, last = 1, 0
        elif (type(first) is not int or type(last) is not int or not 0 < first <= last
                or not isinstance(content, str) or len(content.splitlines()) != last - first + 1):
            return
        revision = row.get("source_revision")
        stored = {"ok": True, "path": path, "sha256": digest, "start_line": first, "end_line": last,
                  "content": content, "bytes_read": row.get("bytes_read"), "byte_range": row.get("byte_range"),
                  "repository_evidence_refs": row.get("repository_evidence_refs", []),
                  "complete": bool(row.get("complete")), "truncated": False,
                  "total_lines": row.get("total_lines") if type(row.get("total_lines")) is int else last}
        if isinstance(revision, (list, tuple)) and len(revision) == 5:
            stored["source_revision"] = list(revision)
        self.put("source_range", {"path": path, "sha256": digest, "first": first, "last": last}, stored, {path})

    def source_ranges(self, path: str) -> tuple[dict[str, Any], ...]:
        """Return bounded assignment-local ranges for digest validation by the source reader."""
        with self._lock:
            prefix = f"{self.workspace_id}:{self.task_id}:source_range:"
            return tuple(row for key, (_, row, paths) in self._cache.items()
                         if key.startswith(prefix) and path in paths)

    def invalidate_paths(self, modified_paths: set[str]) -> int:
        """Invalidate any cached reads overlapping with modified paths."""
        if not modified_paths:
            return 0
        norm_modified = {_scope_key(p) for p in modified_paths if p}
        evicted = 0
        with self._lock:
            for k, (_, _, paths) in list(self._cache.items()):
                if _paths_overlap(paths or {"."}, norm_modified):
                    self._cache.pop(k, None)
                    evicted += 1
        return evicted

    def clear(self) -> None:
        with self._lock:
            self._cache.clear()


def _select_ready(ready: list[str], graph: DependencyGraph, policy: str, ready_at: dict[str, float],
                  utility: dict[str, float] | None = None) -> str:
    if policy not in READY_POLICIES:
        policy = DEFAULT_READY_POLICY
    if policy == "fifo" or len(ready) == 1:
        return min(ready, key=lambda cid: graph.nodes[cid].index)
    memo: dict[str, int] = {}
    now = time.monotonic()

    def key(cid: str):
        node = graph.nodes[cid]
        dependents = len(node.dependents)
        critical = graph.critical_path_length(cid, memo)
        waited = max(0.0, now - ready_at.get(cid, now))
        if policy == "dependency":
            return (-dependents, node.index)
        if policy == "critical_path":
            return (-critical, -dependents, node.index)
        contention = 1 if "." in node.target_paths or not node.scope_complete else 0
        uncertainty = 1 if node.effect in {"unknown", "git_state", "external"} else 0
        utility_score = float((utility or {}).get(cid, 0.0))
        score = (3 * critical) + (2 * dependents) + waited + utility_score - contention - uncertainty
        return (-score, node.index)

    return min(ready, key=key)


class ParallelToolExecutor:
    """Executes tool dependency graphs concurrently with bounded workers and streaming events."""

    def __init__(
        self,
        *,
        max_concurrency: int = 10,
        cache_enabled: bool = True,
        cache_ttl_seconds: int = 300,
        ready_policy: str = DEFAULT_READY_POLICY,
        workspace_id: str = "",
        task_id: str = "",
    ) -> None:
        self.max_concurrency = max(1, min(max_concurrency, 32))
        self.cache_enabled = cache_enabled
        self.ready_policy = ready_policy if ready_policy in READY_POLICIES else DEFAULT_READY_POLICY
        self.cache = OperationReadCache(
            ttl_seconds=cache_ttl_seconds, workspace_id=workspace_id, task_id=task_id,
        )

    async def execute_turn(
        self,
        graph: DependencyGraph,
        dispatcher: Any,
        *,
        on_event: Callable[[str, dict[str, Any]], None] | None = None,
        cancel_ev: asyncio.Event | None = None,
        timeout_seconds: float | None = 120.0,
        ledger: SchedulingLedger | None = None,
        fingerprints: dict[str, str] | None = None,
        source_revision: Callable[[ToolOperationNode], str] | None = None,
        utility: dict[str, float] | None = None,
        ready_policy: str | None = None,
        awaiting_approval: Callable[[dict[str, Any]], bool] | None = None,
        concurrency_limit: int | None = None,
        prepared_result: Callable[[str, dict[str, Any], str], dict[str, Any] | None] | None = None,
        before_dispatch: Mapping[str, Callable[[], Awaitable[dict | None]]] | None = None,
    ) -> dict[str, dict[str, Any]]:
        """Execute all nodes in the DependencyGraph according to dependency order and concurrency bounds."""
        policy = ready_policy if ready_policy in READY_POLICIES else self.ready_policy
        concurrency = min(self.max_concurrency, max(1, concurrency_limit)) if concurrency_limit is not None else self.max_concurrency
        approval_wait = False
        completed_nodes: set[str] = {cid for cid, node in graph.nodes.items() if node.status == "completed"}
        failed_nodes: set[str] = {cid for cid, node in graph.nodes.items() if node.status == "rejected"}
        unresolved = {
            cid: len(node.dependencies - completed_nodes)
            for cid, node in graph.nodes.items()
        }
        waiting_statuses = {"pending", "rejected"}
        ready_queue = [cid for cid in graph.order if not unresolved[cid] and graph.nodes[cid].status in waiting_statuses]
        ready_at = {cid: time.monotonic() for cid in ready_queue}

        total_nodes = len(graph.nodes)
        started = time.monotonic()
        deadline = started + timeout_seconds if timeout_seconds is not None else None
        running_tasks: dict[asyncio.Task, str] = {}
        review_tasks: dict[asyncio.Task, str] = {}
        cleared_reviews: set[str] = set()
        active_concurrency = 0
        peak_concurrency = 0
        construction_ms = 0

        if on_event is not None and total_nodes > 1:
            on_event(
                "group.started",
                {
                    "total_operations": total_nodes,
                    "max_concurrency": concurrency,
                    "ready_policy": policy,
                    "dependency_count": len(graph.edges),
                    "reused_count": 0,
                    "nodes": [
                        {"call_id": n.call_id, "tool_name": n.tool_name, "kind": n.kind.value, "effect": n.effect}
                        for n in graph.nodes.values()
                    ],
                },
            )

        async def _run_single_node(node: ToolOperationNode) -> None:
            nonlocal active_concurrency, peak_concurrency, approval_wait
            if node.status == "rejected":
                return
            if node.status == "completed" and node.reused:
                completed_nodes.add(node.call_id)
                return
            if cancel_ev is not None and cancel_ev.is_set():
                node.status = "cancelled"
                node.error = "Cancelled by user request"
                node.result = {"ok": False, "error": node.error, "error_code": "CANCELLED"}
                return

            parent_failures = node.failed_prerequisites | (node.success_dependencies - completed_nodes)
            if parent_failures:
                node.status = "skipped"
                node.error = f"Skipped due to upstream failure in tool call(s): {', '.join(sorted(parent_failures))}"
                node.result = {"ok": False, "error": node.error, "error_code": "DEPENDENCY_FAILED"}
                failed_nodes.add(node.call_id)
                if on_event is not None:
                    on_event(
                        "tool.skipped",
                        {"call_id": node.call_id, "tool_name": node.tool_name, "error": node.error},
                    )
                return

            if (cancel_ev is not None and cancel_ev.is_set()) or deadline is not None and time.monotonic() >= deadline:
                node.status = "cancelled"
                node.result = {"ok": False, "error_code": "CANCELLED", "executed": 0}
                return
            active_concurrency += 1
            peak_concurrency = max(peak_concurrency, active_concurrency)
            node.status = "running"

            if on_event is not None:
                on_event(
                    "tool.started",
                    {
                        "call_id": node.call_id,
                        "tool_name": node.tool_name,
                        "arguments": node.arguments,
                        "active_concurrency": active_concurrency,
                        "queue_wait_ms": round((time.monotonic() - started) * 1000),
                        "dependency_count": len(node.dependencies),
                        "success_dependency_count": len(node.success_dependencies),
                        "approval_dependency_count": len(node.approval_dependencies),
                    },
                )

            t0 = time.perf_counter()
            try:
                selected_dispatch = getattr(dispatcher, "dispatch_selected", None)
                dispatch = partial(selected_dispatch, node) if callable(selected_dispatch) else partial(
                    dispatcher.dispatch, node.tool_name, node.arguments, call_id=node.call_id,
                )
                result: dict[str, Any]
                is_cached = False
                identity = (fingerprints or {}).get(node.call_id, "")
                revision = source_revision(node) if ledger is not None and source_revision is not None else ""
                retained = ledger.reusable(node, fingerprint=identity, source_revision=revision) if revision else None

                if self.cache_enabled and _read_like(node) and node.kind == OperationKind.READ and not getattr(dispatcher, "owns_read_cache", False):
                    cached = self.cache.get(node.tool_name, node.arguments)
                    if cached is not None:
                        result = cached
                        is_cached = True

                prepared = await settled_thread(prepared_result, node.tool_name, node.arguments, node.call_id) if prepared_result else None
                if prepared is not None:
                    result = prepared
                elif retained is not None:
                    result = await settled_thread(
                        dispatch,
                        _cached_result=retained, _cached_source_revision=revision,
                    )
                elif is_cached:
                    result = await settled_thread(dispatch, _cached_result=result)
                else:
                    result = await settled_thread(dispatch)

                    if node.kind != OperationKind.READ and not node.read_only_effect:
                        modified = node.target_paths | set(result.get("files_changed") or result.get("changed_files") or [])
                        self.cache.invalidate_paths(modified)
                        if ledger is not None:
                            ledger.invalidate_paths(modified)
                    elif (self.cache_enabled and node.kind == OperationKind.READ and result.get("ok")
                          and not getattr(dispatcher, "owns_read_cache", False)):
                        self.cache.put(node.tool_name, node.arguments, result, node.target_paths)

                node.duration_ms = int((time.perf_counter() - t0) * 1000)
                node.result = result
                node.reused = result.get("cache_hit") is True
                if awaiting_approval is not None and awaiting_approval(result):
                    approval_wait = True
                    node.status = "waiting_approval"
                    if on_event is not None:
                        on_event("tool.waiting", {"call_id": node.call_id, "tool_name": node.tool_name,
                                                  "duration_ms": node.duration_ms, "result": result})
                    return

                is_ok = result.get("ok") is True and not result.get("permission_required")
                if node.tool_name in {"approval_request", "request_user_approval", "wait_for_approval"}:
                    if not bool(result.get("approved", False)):
                        is_ok = False

                if is_ok:
                    node.status = "completed"
                    completed_nodes.add(node.call_id)
                    if revision and source_revision(node) == revision:
                        ledger.record(node, fingerprint=identity, source_revision=revision)
                    if on_event is not None:
                        on_event(
                            "tool.completed",
                            {
                                "call_id": node.call_id,
                                "tool_name": node.tool_name,
                                "status": "success",
                                "duration_ms": node.duration_ms,
                                "active_concurrency": active_concurrency - 1,
                                "result": result,
                            },
                        )
                else:
                    node.status = "failed"
                    node.error = str(result.get("error") or result.get("message") or "Tool execution returned not ok")
                    failed_nodes.add(node.call_id)
                    if on_event is not None:
                        on_event(
                            "tool.failed",
                            {
                                "call_id": node.call_id,
                                "tool_name": node.tool_name,
                                "status": "failed",
                                "duration_ms": node.duration_ms,
                                "error": node.error,
                                "active_concurrency": active_concurrency - 1,
                            },
                        )

            except asyncio.CancelledError:
                node.duration_ms = max(1, int((time.perf_counter() - t0) * 1000))
                node.status = "cancelled"
                node.error = "Operation cancelled"
                node.result = {"ok": False, "error": node.error, "error_code": "CANCELLED"}
                failed_nodes.add(node.call_id)
                raise
            except Exception as exc:
                node.duration_ms = int((time.perf_counter() - t0) * 1000)
                node.status = "failed"
                node.error = str(exc)
                node.result = {"ok": False, "error": str(exc), "error_code": "TOOL_EXCEPTION"}
                failed_nodes.add(node.call_id)
                if on_event is not None:
                    on_event(
                        "tool.failed",
                        {
                            "call_id": node.call_id,
                            "tool_name": node.tool_name,
                            "status": "failed",
                            "duration_ms": node.duration_ms,
                            "error": node.error,
                            "active_concurrency": active_concurrency - 1,
                        },
                    )
            finally:
                active_concurrency -= 1

        cancel_wait = asyncio.create_task(cancel_ev.wait()) if cancel_ev is not None else None
        stop_reason = "CANCELLED"
        try:
            while ready_queue or running_tasks or review_tasks:
                if cancel_ev is not None and cancel_ev.is_set():
                    break
                if deadline is not None and time.monotonic() >= deadline:
                    stop_reason = "TOOL_GROUP_TIMEOUT"
                    break
                while ready_queue and len(running_tasks) < concurrency:
                    candidates = ready_queue
                    if awaiting_approval is not None:
                        # Only registered reads with a known scope can pass an approval boundary.
                        readers = [cid for cid in ready_queue if graph.nodes[cid].kind == OperationKind.READ
                                   and graph.nodes[cid].scope_complete]
                        if any(graph.nodes[cid].kind != OperationKind.READ or not graph.nodes[cid].scope_complete
                               for cid in running_tasks.values()):
                            break
                        if running_tasks or review_tasks or approval_wait:
                            candidates = readers
                        else:
                            first = min(ready_queue, key=lambda cid: graph.nodes[cid].index)
                            candidates = readers if first in readers else [first]
                    if not candidates:
                        break
                    ready_cid = _select_ready(candidates, graph, policy, ready_at, utility)
                    ready_queue.remove(ready_cid)
                    review = (before_dispatch or {}).get(ready_cid)
                    node = graph.nodes[ready_cid]
                    if (review is not None and ready_cid not in cleared_reviews and node.status == "pending"
                            and not (node.failed_prerequisites or node.success_dependencies - completed_nodes)):
                        review_tasks[asyncio.create_task(review())] = ready_cid
                        continue
                    running_tasks[asyncio.create_task(_run_single_node(node))] = ready_cid
                if not running_tasks and not review_tasks:
                    break
                waiting = set(running_tasks) | set(review_tasks) | ({cancel_wait} if cancel_wait is not None else set())
                done, _ = await asyncio.wait(waiting, return_when=asyncio.FIRST_COMPLETED,
                                             timeout=None if deadline is None else max(0, deadline - time.monotonic()))
                if cancel_wait in done:
                    break
                if not done:
                    stop_reason = "TOOL_GROUP_TIMEOUT"
                    break
                for finished in sorted(done & review_tasks.keys(), key=lambda task: graph.nodes[review_tasks[task]].index):
                    cid = review_tasks.pop(finished)
                    if rejection := finished.result():
                        graph.nodes[cid].status = "rejected"
                        graph.nodes[cid].result = rejection
                        failed_nodes.add(cid)
                    cleared_reviews.add(cid)
                    ready_queue.append(cid)
                for finished in sorted(done & running_tasks.keys(), key=lambda task: graph.nodes[running_tasks[task]].index):
                    await finished
                    node = graph.nodes[running_tasks.pop(finished)]
                    if node.status == "waiting_approval":
                        continue
                    if node.status in {"failed", "rejected"} and node.dependents:
                        repair = graph.repair(failed=node.call_id, success_only=True)
                        if on_event is not None and len(repair["affected"]) > 1:
                            on_event("group.repaired", repair)
                    for child in sorted(node.dependents, key=lambda cid: graph.nodes[cid].index):
                        unresolved[child] -= 1
                        if not unresolved[child] and graph.nodes[child].status in waiting_statuses:
                            ready_queue.append(child)
                            ready_at[child] = time.monotonic()
        finally:
            if cancel_wait is not None:
                cancel_wait.cancel()
            inflight = [*running_tasks, *review_tasks]
            for running in inflight:
                running.cancel()
            await asyncio.gather(*inflight, *([cancel_wait] if cancel_wait is not None else []),
                                 return_exceptions=True)
            for node in graph.nodes.values():
                never_started = node.status in {"pending", "skipped", "rejected"} or (
                    node.status == "cancelled" and node.result and node.result.get("executed") == 0
                )
                if node.result is None or node.status == "cancelled":
                    if approval_wait and node.status == "pending":
                        node.status = "deferred"
                        node.result = {"ok": False, "executed": 0, "error_code": "WAITING_FOR_APPROVAL",
                                       "error": "This call was not dispatched while an action awaits approval."}
                    else:
                        uncertain = node.status == "cancelled" and node.duration_ms > 0 and node.kind != OperationKind.READ
                        node.status = "cancelled"
                        node.result = {"ok": False, "error_code": stop_reason,
                                       "error": "Tool group stopped before a publishable result.",
                                       "reconciliation_required": uncertain}
                if never_started and callable(getattr(dispatcher, "publish_undispatched", None)):
                    dispatcher.publish_undispatched(node.tool_name, node.call_id, node.result)
        makespan_ms = int((time.monotonic() - started) * 1000)
        if on_event is not None and total_nodes > 1:
            on_event(
                "group.completed",
                {
                    "total_operations": total_nodes,
                    "completed_count": len(completed_nodes),
                    "failed_count": len(failed_nodes),
                    "peak_concurrency": peak_concurrency,
                    "makespan_ms": makespan_ms,
                    "ready_policy": policy,
                    "reused_count": sum(node.reused for node in graph.nodes.values()),
                    "construction_ms": construction_ms,
                },
            )

        results_map: dict[str, dict[str, Any]] = {}
        for cid in graph.order:
            node = graph.nodes[cid]
            output_json = json.dumps(node.result or {"ok": False, "error": "No output"}, ensure_ascii=False)
            results_map[cid] = {
                "type": "function_call_output",
                "call_id": cid,
                "name": node.tool_name,
                "output": output_json,
                "status": node.status,
                "duration_ms": node.duration_ms,
                "error": node.error,
            }

        return results_map


__all__ = [
    "DEFAULT_READY_POLICY",
    "DependencyEdge",
    "DependencyGraph",
    "DependencyKind",
    "OperationKind",
    "OperationReadCache",
    "POLICY",
    "ParallelToolExecutor",
    "READY_POLICIES",
    "SchedulingLedger",
    "ToolOperationNode",
    "classify_tool_operation",
    "extract_target_paths",
    "host_read_only_command",
]
