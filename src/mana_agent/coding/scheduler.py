"""Intelligent dependency-aware operation scheduler and parallel tool executor.

Constructs an execution DAG from model-generated tool calls, prioritizes:
- Independent reads & searches: executed in parallel.
- Non-conflicting writes: executed concurrently when targeting disjoint paths.
- Conflicting writes: serialized in turn order.
- Output-dependent operations: executed sequentially.
- Tests and verification commands: executed after relevant edits finish.

Features:
- Bounded concurrency with asyncio.Semaphore.
- In-flight deduplication of concurrent identical reads (single-flight).
- In-memory read caching with automatic write-triggered invalidation.
- Partial failure handling without cancelling independent branches.
- Real-time event streaming and timeout/cancellation propagation.
"""

from __future__ import annotations

import asyncio
import json
import logging
import ntpath
import posixpath
import threading
from contextvars import ContextVar
import re
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from enum import Enum
from typing import Any, Sequence

logger = logging.getLogger(__name__)


class OperationKind(str, Enum):
    READ = "read"
    WRITE = "write"
    EXECUTE = "execute"
    OTHER = "other"


READ_TOOL_NAMES = frozenset({
    "read_file",
    "repo_search",
    "repo_batch_read",
    "repo_batch_search",
    "batch_read_files",
    "batch_search_files",
    "list_files",
    "batch_list_files",
    "find_symbols",
    "read_symbol",
    "call_graph",
    "navigate_symbol",
    "repository_map",
    "context_read_artifact",
    "git_status",
    "git_diff",
    "git_log",
    "read_skill",
        "conversation_context_read",
    "memory_read",
    "ls",
})

WRITE_TOOL_NAMES = frozenset({
    "write_file",
    "create_file",
    "delete_file",
    "edit_file",
    "multi_edit_file",
    "apply_patch",
    "apply_patch_batch",
    "batch_write_files",
    "batch_apply_patches",
    "batch_move_files",
    "batch_delete_files",
})

EXECUTE_TOOL_NAMES = frozenset({
    "run_command",
    "run_script_once",
    "shell",
    "verify_project",
    "verify_coding_change",
})


def classify_tool_operation(tool_name: str) -> OperationKind:
    normalized = re.sub(r"[^a-zA-Z0-9_-]", "_", str(tool_name or "").strip())
    if normalized in READ_TOOL_NAMES:
        return OperationKind.READ
    if normalized in WRITE_TOOL_NAMES:
        return OperationKind.WRITE
    if normalized in EXECUTE_TOOL_NAMES:
        return OperationKind.EXECUTE
    return OperationKind.OTHER


def _normalize_path_key(path: str) -> str:
    cleaned = str(path or "").strip().replace("\\", "/")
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

    if normalized in {"list_files", "repo_search", "find_symbols", "call_graph", "navigate_symbol", "repository_map"}:
        paths.update(_normalize_path_key(path) for path in (arguments.get("paths") or ()) if isinstance(path, str))

    if normalized == "read_symbol" and isinstance(arguments.get("location"), dict):
        location = arguments["location"].get("path")
        if isinstance(location, str):
            paths.add(_normalize_path_key(location))

    # Globs conservatively claim their literal directory prefix.
    if normalized in READ_TOOL_NAMES and not paths:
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
    dependents: set[str] = field(default_factory=set)
    status: str = "pending"  # pending, running, completed, failed, skipped
    result: dict[str, Any] | None = None
    duration_ms: int = 0
    error: str | None = None


class DependencyGraph:
    """Builds and manages an execution DAG for tool calls in a turn."""

    def __init__(self) -> None:
        self.nodes: dict[str, ToolOperationNode] = {}
        self.order: list[str] = []

    def add_node(self, node: ToolOperationNode) -> None:
        self.nodes[node.call_id] = node
        self.order.append(node.call_id)

    def add_dependency(self, node, predecessor, *, requires_success=False):
        node.dependencies.add(predecessor.call_id)
        predecessor.dependents.add(node.call_id)
        if requires_success:
            node.success_dependencies.add(predecessor.call_id)

    @classmethod
    def build(cls, tool_calls: Sequence[dict[str, Any]], *, policies=None) -> DependencyGraph:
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
            # Even a verifier using an isolated snapshot reads workspace source.
            targets = {_scope_key(path) for path in extract_target_paths(name, arguments)} or {"."}
            if kind in {OperationKind.EXECUTE, OperationKind.OTHER} or name in _CHECK_TOOLS:
                targets = {"."}
            effect = kind.value if kind != OperationKind.OTHER else getattr(policy, "effect", "unknown")
            if kind == OperationKind.WRITE:
                effect = _FILE_EFFECTS.get(name, "source_mutation")
            elif name in _CHECK_TOOLS:
                effect = "verification"
            elif kind == OperationKind.EXECUTE and getattr(policy, "capability", "") == "git_execution":
                effect = "git_state"
            graph.add_node(ToolOperationNode(call_id, name, arguments, caller, idx, kind, targets, effect))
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
                    graph.add_dependency(node, graph.nodes[predecessor], requires_success=field == "depends_on")

        ordered = list(graph.nodes.values())
        for index, previous in enumerate(ordered):
            for current in ordered[index + 1:]:
                if previous.tool_name in _APPROVAL_TOOLS or current.tool_name in _APPROVAL_TOOLS:
                    if previous.tool_name in _APPROVAL_TOOLS and current.kind != OperationKind.READ:
                        graph.add_dependency(current, previous, requires_success=True)
                        current.approval_dependencies.add(previous.call_id)
                    continue
                both_read = previous.kind == current.kind == OperationKind.READ
                if not both_read and _paths_overlap(previous.target_paths, current.target_paths):
                    # A diagnostic can proceed after a failed command. An edit using
                    # the result of a preceding overlapping mutation cannot.
                    needs_success = (
                        current.tool_name in _CHECK_TOOLS
                        and current.arguments.get("purpose", "acceptance") == "acceptance"
                        and (previous.kind == OperationKind.WRITE or previous.kind == OperationKind.OTHER
                             or previous.kind == OperationKind.EXECUTE and previous.tool_name not in _CHECK_TOOLS)
                        or current.kind == OperationKind.WRITE and previous.kind in {OperationKind.WRITE, OperationKind.OTHER}
                    )
                    graph.add_dependency(current, previous, requires_success=needs_success)

        resolved: set[str] = set()
        ready = [node for node in ordered if not node.dependencies]
        remaining = {node.call_id: set(node.dependencies) for node in ordered}
        while ready:
            node = ready.pop()
            resolved.add(node.call_id)
            for child in node.dependents:
                remaining[child].remove(node.call_id)
                if not remaining[child]:
                    ready.append(graph.nodes[child])
        if len(resolved) != len(ordered):
            raise ValueError("Cyclic tool dependencies: " + ", ".join(cid for cid in graph.order if cid not in resolved))
        return graph


class OperationReadCache:
    """In-memory cache for immutable or version-validated file reads with automatic write invalidation."""

    def __init__(self, ttl_seconds: int = 300) -> None:
        self.ttl_seconds = ttl_seconds
        self._cache: dict[str, tuple[float, dict[str, Any], set[str]]] = {}

    def _make_key(self, tool_name: str, args: dict[str, Any]) -> str:
        try:
            serialized = json.dumps(args, sort_keys=True, default=str)
        except Exception:
            serialized = str(args)
        return f"{tool_name}:{serialized}"

    def get(self, tool_name: str, args: dict[str, Any]) -> dict[str, Any] | None:
        key = self._make_key(tool_name, args)
        entry = self._cache.get(key)
        if not entry:
            return None
        t_stamp, result, _ = entry
        if time.time() - t_stamp > self.ttl_seconds:
            self._cache.pop(key, None)
            return None
        return dict(result)

    def put(self, tool_name: str, args: dict[str, Any], result: dict[str, Any], touched_paths: set[str]) -> None:
        if not result.get("ok"):
            return
        key = self._make_key(tool_name, args)
        self._cache[key] = (time.time(), dict(result), set(touched_paths))

    def invalidate_paths(self, modified_paths: set[str]) -> int:
        """Invalidate any cached reads overlapping with modified paths."""
        if not modified_paths:
            return 0
        norm_modified = {_scope_key(p) for p in modified_paths if p}
        evicted = 0
        for k in list(self._cache.keys()):
            _, _, paths = self._cache[k]
            if _paths_overlap(paths or {"."}, norm_modified):
                self._cache.pop(k, None)
                evicted += 1
        return evicted

    def clear(self) -> None:
        self._cache.clear()


class ParallelToolExecutor:
    """Executes tool dependency graphs concurrently with bounded semaphore and streaming events."""

    def __init__(
        self,
        *,
        max_concurrency: int = 10,
        cache_enabled: bool = True,
        cache_ttl_seconds: int = 300,
    ) -> None:
        self.max_concurrency = max(1, min(max_concurrency, 32))
        self.cache_enabled = cache_enabled
        self.cache = OperationReadCache(ttl_seconds=cache_ttl_seconds)

    async def execute_turn(
        self,
        graph: DependencyGraph,
        dispatcher: Any,
        *,
        on_event: Callable[[str, dict[str, Any]], None] | None = None,
        cancel_ev: asyncio.Event | None = None,
        timeout_seconds: float = 120.0,
    ) -> dict[str, dict[str, Any]]:
        """Execute all nodes in the DependencyGraph according to dependency order and concurrency bounds."""
        semaphore = asyncio.Semaphore(self.max_concurrency)
        completed_nodes: set[str] = set()
        failed_nodes: set[str] = set()
        pending_dependencies: dict[str, set[str]] = {
            cid: set(node.dependencies) for cid, node in graph.nodes.items()
        }

        ready_queue: asyncio.Queue[str] = asyncio.Queue()
        for cid, deps in pending_dependencies.items():
            if not deps:
                ready_queue.put_nowait(cid)

        total_nodes = len(graph.nodes)
        processed_count = 0
        deadline = time.monotonic() + timeout_seconds
        running_tasks: set[asyncio.Task] = set()
        active_concurrency = 0

        # Notify active parallel group started
        if on_event is not None and total_nodes > 1:
            on_event(
                "group.started",
                {
                    "total_operations": total_nodes,
                    "max_concurrency": self.max_concurrency,
                    "nodes": [
                        {"call_id": n.call_id, "tool_name": n.tool_name, "kind": n.kind.value, "effect": n.effect}
                        for n in graph.nodes.values()
                    ],
                },
            )

        async def _run_single_node(node: ToolOperationNode) -> None:
            nonlocal active_concurrency
            if cancel_ev is not None and cancel_ev.is_set():
                node.status = "cancelled"
                node.error = "Cancelled by user request"
                node.result = {"ok": False, "error": node.error, "error_code": "CANCELLED"}
                return

            # Check if any dependency failed
            parent_failures = [p for p in node.success_dependencies if p not in completed_nodes]
            if parent_failures:
                node.status = "skipped"
                node.error = f"Skipped due to upstream failure in tool call(s): {', '.join(parent_failures)}"
                node.result = {"ok": False, "error": node.error, "error_code": "DEPENDENCY_FAILED"}
                failed_nodes.add(node.call_id)
                if on_event is not None:
                    on_event(
                        "tool.skipped",
                        {"call_id": node.call_id, "tool_name": node.tool_name, "error": node.error},
                    )
                return

            async with semaphore:
                if (cancel_ev is not None and cancel_ev.is_set()) or time.monotonic() >= deadline:
                    node.status = "cancelled"
                    node.result = {"ok": False, "error_code": "CANCELLED", "executed": 0}
                    return
                active_concurrency += 1
                node.status = "running"

                if on_event is not None:
                    on_event(
                        "tool.started",
                        {
                            "call_id": node.call_id,
                            "tool_name": node.tool_name,
                            "arguments": node.arguments,
                            "active_concurrency": active_concurrency,
                            "queue_wait_ms": round((time.monotonic() - (deadline - timeout_seconds)) * 1000),
                            "dependency_count": len(node.dependencies),
                            "success_dependency_count": len(node.success_dependencies),
                            "approval_dependency_count": len(node.approval_dependencies),
                        },
                    )

                t0 = time.perf_counter()
                try:
                    # In-flight read deduplication & caching for read operations
                    result: dict[str, Any]
                    is_cached = False
                    cache_key = ""

                    if self.cache_enabled and node.kind == OperationKind.READ and not getattr(dispatcher, "owns_read_cache", False):
                        cached = self.cache.get(node.tool_name, node.arguments)
                        if cached is not None:
                            result = cached
                            is_cached = True

                    if is_cached:
                        result = await settled_thread(dispatcher.dispatch, node.tool_name, node.arguments, call_id=node.call_id, _cached_result=result)
                    if not is_cached:
                        # Dispatch tool call asynchronously in worker thread
                        result = await settled_thread(dispatcher.dispatch, node.tool_name, node.arguments, call_id=node.call_id)

                        # Write-invalidation or cache storage
                        if node.kind != OperationKind.READ:
                            # Invalidate cached reads for touched paths
                            modified = node.target_paths | set(result.get("files_changed") or result.get("changed_files") or [])
                            self.cache.invalidate_paths(modified)
                        elif (self.cache_enabled and node.kind == OperationKind.READ and result.get("ok")
                              and not getattr(dispatcher, "owns_read_cache", False)):
                            self.cache.put(node.tool_name, node.arguments, result, node.target_paths)

                    node.duration_ms = int((time.perf_counter() - t0) * 1000)
                    node.result = result

                    is_ok = result.get("ok") is True and not result.get("permission_required")
                    if node.tool_name in {"approval_request", "request_user_approval", "wait_for_approval"}:
                        if not bool(result.get("approved", False)):
                            is_ok = False

                    if is_ok:
                        node.status = "completed"
                        completed_nodes.add(node.call_id)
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
            while processed_count < total_nodes:
                if cancel_ev is not None and cancel_ev.is_set():
                    break
                if time.monotonic() >= deadline:
                    stop_reason = "TOOL_GROUP_TIMEOUT"
                    break
                while not ready_queue.empty():
                    ready_cid = ready_queue.get_nowait()
                    pending_dependencies.pop(ready_cid, None)
                    running_tasks.add(asyncio.create_task(_run_single_node(graph.nodes[ready_cid])))
                if not running_tasks:
                    break
                waiting = running_tasks | ({cancel_wait} if cancel_wait is not None else set())
                done, _ = await asyncio.wait(waiting, return_when=asyncio.FIRST_COMPLETED,
                                             timeout=max(0, deadline - time.monotonic()))
                if cancel_wait in done:
                    break
                if not done:
                    stop_reason = "TOOL_GROUP_TIMEOUT"
                    break
                running_tasks.difference_update(done)
                processed_count += len(done)
                for finished in done:
                    await finished
                for cid, remaining_deps in pending_dependencies.items():
                    remaining_deps.difference_update(
                        parent for parent in tuple(remaining_deps) if graph.nodes[parent].result is not None)
                    if not remaining_deps:
                        ready_queue.put_nowait(cid)
        finally:
            if cancel_wait is not None:
                cancel_wait.cancel()
            for running in running_tasks:
                running.cancel()
            await asyncio.gather(*running_tasks, *([cancel_wait] if cancel_wait is not None else []),
                                 return_exceptions=True)
            for node in graph.nodes.values():
                if node.result is None or node.status == "cancelled":
                    uncertain = node.status == "cancelled" and node.duration_ms > 0 and node.kind != OperationKind.READ
                    node.status = "cancelled"
                    node.result = {"ok": False, "error_code": stop_reason,
                                   "error": "Tool group stopped before a publishable result.",
                                   "reconciliation_required": uncertain}
        # Notify parallel group finished
        if on_event is not None and total_nodes > 1:
            on_event(
                "group.completed",
                {
                    "total_operations": total_nodes,
                    "completed_count": len(completed_nodes),
                    "failed_count": len(failed_nodes),
                },
            )

        # Build output mapping in original order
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
    "DependencyGraph",
    "OperationKind",
    "OperationReadCache",
    "ParallelToolExecutor",
    "ToolOperationNode",
    "classify_tool_operation",
    "extract_target_paths",
]
