"""Deterministic execution boundary. No model calls, planning, or hidden retries.

Bindings are host-owned capabilities, never fields supplied by a tool caller.
TaskBoard remains the task record; supervisor action receipts remain recovery
authority; the event hub and context artifacts remain the public trace stores.
"""
from __future__ import annotations

from collections import OrderedDict
from collections.abc import Callable, Collection, Iterator, Mapping
from contextlib import contextmanager, nullcontext
from contextvars import ContextVar
from dataclasses import dataclass, field, replace
from datetime import datetime, timedelta, timezone
from functools import partial
import difflib
import copy
import hashlib
import json
import logging
import os
from pathlib import Path
from stat import S_ISDIR, S_ISREG
import subprocess
import threading
import time
from typing import Any
from types import MappingProxyType
import uuid

from mana_agent.chat.activity import safe_text
from mana_agent.coding.evidence_activity import evidence_activity_summary
from mana_agent.coding.models import AgentEvent, ISOLATED_CHECK_TOOL, WorkspaceContext
from mana_agent.multi_agent.core.types import AgentRole, AgentState
from mana_agent.multi_agent.queue.locks import LockTable
from mana_agent.multi_agent.tools.operation_policy import OperationPolicy, validate_arguments
from mana_agent.tools.repository import normalize_discovery_tool_arguments
from mana_agent.multi_agent.tools.tool_request import ToolOperationRequest
from mana_agent.multi_agent.tools.tool_result import (
    FileMutationEvidence,
    PreExecutionRejection,
    ReadOnlyCommandFailure,
    ToolOperationResult,
)
from mana_agent.repository_evidence.tasks import is_shallow_investigation
from mana_agent.services.activity_context import activity_scope

logger = logging.getLogger(__name__)
_LOCKS = LockTable()
_ACTIVE: ContextVar["RunningOperation | None"] = ContextVar("mana_running_operation", default=None)
_SEAL = object()
_MAX_MUTATION_HASH_BYTES = 100 * 1024 * 1024
_POST_COMMAND_OBSERVATION_SECONDS = 5.0


class ExecutionAuthorityError(PermissionError):
    pass


_INVESTIGATION_READ_TOOLS = frozenset({
    "read_file", "repo_read", "repo_batch_read", "batch_read_files", "ls",
    "list_files", "repo_search", "find_symbols", "call_graph", "read_symbol", "navigate_symbol", "repository_map",
})
_EVIDENCE_CONTEXT_TOOLS = frozenset({
    "repository_evidence_query", "repository_evidence_get",
    "evidence_read", "evidence_list", "evidence_query",
})


@dataclass(frozen=True)
class ToolExecutionAuthority:
    """Nonserializable host binding; deserializing a request cannot create one."""
    task_id: str
    actor_id: str
    actor_role: AgentRole
    worker_id: str
    workspace: WorkspaceContext
    policies: Mapping[str, OperationPolicy]
    schemas: Mapping[str, dict[str, Any] | Callable[[], dict[str, Any]]]
    registrations: Mapping[str, Any] = field(default_factory=dict, repr=False)
    invocation_mode: str = "direct"
    activity: Any = field(default=None, repr=False)
    cancel: Callable[[], bool] = field(default=lambda: False, repr=False)
    authorize: Callable[[str], Any] | None = field(default=None, repr=False)
    taskboard: Any = field(default=None, repr=False, compare=False)
    record_taskboard_evidence: bool = True
    coding_assignment: dict = field(default_factory=dict, repr=False, compare=False)
    registry: Any = field(default=None, repr=False, compare=False)
    externally_locked: bool = field(default=False, repr=False)
    scope_id: str = field(default_factory=lambda: uuid.uuid4().hex)
    seal: object = field(default=None, repr=False)


def bind_tool_authority(*, registry, actor_id: str, task_id: str, workspace: WorkspaceContext,
                        policies: Mapping[str, OperationPolicy],
                        schemas: Mapping[str, dict[str, Any] | Callable[[], dict[str, Any]]],
                        registrations: Mapping[str, Any] | None = None, invocation_mode: str = "direct",
                        cancel: Callable[[], bool] = lambda: False,
                        authorize: Callable[[str], Any] | None = None, taskboard=None,
                        worker_id: str = "", externally_locked: bool = False,
                        record_taskboard_evidence: bool = True) -> ToolExecutionAuthority:
    """Host-only binding after lane admission, with exact registered identities."""
    node = registry.agents.get(actor_id)
    if node is None or node.state == AgentState.DONE or node.role in {AgentRole.MAIN, AgentRole.HEAD_DECISION, AgentRole.TOOL_WORKER}:
        raise ExecutionAuthorityError("Tool execution requires an assigned specialist, not MainAgent or a worker decision")
    if not task_id:
        raise ExecutionAuthorityError("Tool execution requires an authoritative task identity")
    if any(not policy.capability or policy.effect not in {"read_only", "mutation", "command", "external"}
           or name not in schemas for name, policy in policies.items()):
        raise ExecutionAuthorityError("Registered tools require explicit effect, capability, and argument schema")
    if node.role != AgentRole.CODING and any(p.repository for p in policies.values()):
        raise ExecutionAuthorityError("Repository operations must be delegated through CodingAgent")
    if any(p.repository and "coding" not in node.capabilities and p.capability not in node.capabilities for p in policies.values()):
        raise ExecutionAuthorityError("Assigned CodingAgent lacks repository execution capability")
    parent = node.parent_agent_id
    visited = {actor_id}
    while parent:
        if parent in visited or parent not in registry.agents:
            raise ExecutionAuthorityError("Invalid or circular delegation lineage")
        visited.add(parent)
        parent_node = registry.agents[parent]
        parent = parent_node.parent_agent_id
    if not any(registry.agents[identity].role == AgentRole.MAIN for identity in visited):
        raise ExecutionAuthorityError("Specialist has no MainAgent supervision lineage")
    if taskboard is not None:
        assigned = taskboard.get_task(task_id)
        if actor_id not in {getattr(assigned, "owner_agent_id", None), *getattr(assigned, "assigned_agent_ids", []), *getattr(assigned, "assigned_subagent_ids", [])}:
            raise ExecutionAuthorityError("Specialist is not assigned to this TaskBoard task")
        execution_root = getattr(assigned, "execution_repo_root", None) or getattr(assigned, "managed_worktree_path", None)
        if execution_root and Path(execution_root).resolve() != workspace.worktree_path.resolve():
            raise ExecutionAuthorityError("Workspace differs from the TaskBoard execution assignment")
        if getattr(assigned, "task_kind", None) in {"investigation", "understanding"}:
            reads = {"ls", "list_files"} if is_shallow_investigation(assigned) else _INVESTIGATION_READ_TOOLS
            policies = {name: policy for name, policy in policies.items()
                        if policy.effect == "read_only" and name in reads | _EVIDENCE_CONTEXT_TOOLS}
            schemas = {name: schemas[name] for name in policies}
    worker = registry.agents.get(worker_id) if worker_id else next((candidate for candidate in registry.agents.values()
        if candidate.role == AgentRole.TOOL_WORKER and candidate.parent_agent_id == actor_id and candidate.state != AgentState.DONE), None)
    if worker_id and (worker is None or worker.role != AgentRole.TOOL_WORKER or worker.parent_agent_id != actor_id or worker.state == AgentState.DONE):
        raise ExecutionAuthorityError("ToolRunner is not registered under the assigned specialist")
    if worker is None:
        worker = registry.register(AgentRole.TOOL_WORKER, parent_agent_id=actor_id)
    from mana_agent.services.activity_context import current_activity_context

    context = current_activity_context()
    if context is not None and context.task_id and context.task_id != task_id:
        raise ExecutionAuthorityError("Tool task does not match the admitted execution")
    return ToolExecutionAuthority(task_id=task_id, actor_id=actor_id, actor_role=node.role, worker_id=worker.agent_id,
        workspace=workspace, policies=MappingProxyType(dict(policies)), schemas=MappingProxyType(dict(schemas)),
        registrations=MappingProxyType(dict(registrations or {})), invocation_mode=invocation_mode,
        activity=context, cancel=cancel, authorize=authorize, taskboard=taskboard, registry=registry,
        coding_assignment=dict(getattr(assigned, "coding_assignment", None) or {}) if taskboard is not None else {},
        externally_locked=externally_locked, record_taskboard_evidence=record_taskboard_evidence, seal=_SEAL)


def current_operation() -> "RunningOperation | None":
    return _ACTIVE.get()


def assert_tool_runner(tool_name: str = "") -> None:
    operation = current_operation()
    if operation is None or tool_name and operation.request.tool_name != tool_name:
        raise ExecutionAuthorityError("Native tool implementations require ToolRunner execution")


def _public_value(value: Any, protected: tuple[str, ...]) -> Any:
    from mana_agent.utils.redaction import REDACTED, _is_sensitive_key
    if isinstance(value, dict):
        public = {str(k): _public_value(REDACTED if _is_sensitive_key(k) and v not in (None, "") else v, protected)
                  for k, v in value.items()
                  if str(k).lower() not in {"environment", "env", "lease_token", "protected_context", "prompt", "messages"}}
        if isinstance(value.get("source_evidence"), dict) and isinstance(content := value.get("content"), str):
            # Only restore CRLF when it is the sole difference after redaction.
            # Escaped CRLF is safe in the serialized result artifact.
            if content.replace("\r\n", "\n") == public.get("content"):
                public["content"] = content
            elif content != public.get("content"):
                public.pop("bytes_read", None)
                public.pop("byte_range", None)
        return public
    if isinstance(value, (list, tuple, set, frozenset)):
        return [_public_value(item, protected) for item in value]
    return safe_text(value, None, protected=protected) if isinstance(value, str) else value


def _protected_text(authority: ToolExecutionAuthority) -> tuple[str, ...]:
    import os
    from mana_agent.utils.redaction import SENSITIVE_KEYS
    environment = tuple(value for key, value in os.environ.items()
        if value and len(value) >= 8 and (key.lower() in SENSITIVE_KEYS or any(key.lower().endswith("_" + suffix) for suffix in SENSITIVE_KEYS)))
    return (*tuple(getattr(authority.activity, "protected_text", ())), *environment)


def model_result(result: ToolOperationResult, authority: ToolExecutionAuthority, *, compact: bool = False) -> dict[str, Any]:
    """Bound/redact model context; full execution evidence stays in scoped artifacts."""
    from mana_agent.repository_evidence.observations import (
        SOURCE_OBSERVATION_TOOLS, SOURCE_OUTPUT_BYTES, project_source_observations,
    )

    remaining = 64_000
    truncated = False
    source_read = result.tool_name in {"read_file", "batch_read_files", "repo_batch_read", "investigate_repository", "read_symbol"}
    def bounded(value, depth=0, key=""):
        nonlocal remaining, truncated
        if depth > 12 or remaining <= 0:
            truncated = True
            return "[retained detail omitted from model context]"
        if isinstance(value, str):
            limit = SOURCE_OUTPUT_BYTES if source_read and key == "content" else 16_000
            length = min(len(value), remaining, limit)
            remaining -= length
            if length < len(value):
                truncated = True
            return value[:length] + ("\n[open retained details for remaining content]" if length < len(value) else "")
        if isinstance(value, dict):
            truncated = truncated or len(value) > 100
            return {key: bounded(item, depth + 1, key) for key, item in list(value.items())[:100]}
        if isinstance(value, list):
            truncated = truncated or len(value) > 100
            return [bounded(item, depth + 1) for item in value[:100]]
        return value
    payload = _public_value(result.result, _protected_text(authority))
    if result.tool_name in SOURCE_OBSERVATION_TOOLS:
        payload = project_source_observations(payload)
    if compact and isinstance(payload.get("execution"), dict):
        execution = payload["execution"]
        payload["execution"] = {key: execution[key] for key in (
            "operation_id", "operation_attempt_id", "status", "duration_ms", "exit_code", "trace_complete"
        ) if key in execution and execution[key] is not None}
        if not execution.get("trace_complete", True):
            payload["execution"]["omitted_bytes"] = execution.get("omitted_bytes", 0)
    if result.tool_name == "verify_coding_change" and payload.get("diagnostics"):
        # The persisted receipt keeps the preview. The model gets the observed
        # diagnostic groups and a direct reference to the full available log.
        payload["output"] = str(payload.get("output") or "")[-400:]
        payload["diagnostics"] = payload["diagnostics"][:3]
        if "setup_receipts" in payload:
            payload["setup_receipts"] = [{key: row[key] for key in
                ("exit_code", "action_id", "output_artifact_ref", "capture_truncated") if key in row}
                for row in payload["setup_receipts"]]
    if source_read:
        # Keep the stamp, but don't duplicate the returned source in model context.
        rows = payload.get("files", [payload])
        if result.tool_name == "investigate_repository":
            rows = [item.get("result", {}) for item in payload.get("observations", [])]
        for row in rows:
            if isinstance(row.get("source_evidence"), dict):
                row["source_evidence"].pop("excerpt", None)
    public = bounded(payload)
    if result.trace_complete and (artifacts := result.output_references.get("result")):
        reference = artifacts[0].get("reference")
        if reference:
            public["artifact_ref"] = reference
    if truncated:
        public["model_context_truncated"] = True
        public["retained_detail_identity"] = {"execution_id": result.execution_id,
            "operation_id": result.operation_id, "operation_attempt_id": result.operation_attempt_id,
            "attempt_id": result.attempt_id}
    return public


class RunningOperation:
    def __init__(self, request: ToolOperationRequest, authority: ToolExecutionAuthority, runner: "ToolRunnerAgent"):
        self.request, self.authority, self.runner = request, authority, runner
        self.sequence = 0
        self.offsets: dict[str, int] = {}
        self.references: dict[str, list[dict[str, Any]]] = {}
        self.source_snapshots = {}
        self.revalidated_source_ranges = {}
        self.retained_bytes = 0
        self.omitted_bytes = 0
        self.trace_complete = True
        self.lock = threading.RLock()
        self.protected = _protected_text(authority)
        def argument_secrets(value):
            from mana_agent.utils.redaction import SENSITIVE_KEYS
            if isinstance(value, dict):
                for key, item in value.items():
                    if isinstance(item, str) and (str(key).lower() in SENSITIVE_KEYS or any(str(key).lower().endswith("_" + suffix) for suffix in SENSITIVE_KEYS)):
                        yield item
                    else:
                        yield from argument_secrets(item)
            elif isinstance(value, list):
                for item in value:
                    yield from argument_secrets(item)
        self.protected = (*self.protected, *tuple(argument_secrets(request.arguments)))
        self.started = time.monotonic()
        self.started_at = datetime.now(timezone.utc)
        self.public = self._details()

    def _details(self) -> dict[str, Any]:
        from mana_agent.utils.shell_argv import local_shell_argv
        from mana_agent.coding.models import CodingActivity, ISOLATED_CHECK_TOOL
        from mana_agent.coding.scheduler import classify_tool_operation, OperationKind
        import shlex
        args = self.request.arguments
        action = args.get("action") if isinstance(args.get("action"), dict) else {}
        commands = action.get("commands", args.get("commands", []))
        command = args.get("command") or args.get("script") or args.get("cmd") or (commands[0] if len(commands) == 1 else "")
        argv = args.get("argv")
        if isinstance(argv, list):
            command = shlex.join(str(arg) for arg in argv)
        elif command:
            argv = local_shell_argv(str(command))
        cwd = (Path(self.request.workspace_root) / str(args.get("cwd") or ".")).resolve()
        path = args.get("path") or args.get("file_path") or ""
        tool = self.request.tool_name
        kind = classify_tool_operation(tool)
        activity = (
            CodingActivity.VERIFYING if tool in {ISOLATED_CHECK_TOOL, "verify_project"}
            else CodingActivity.INVESTIGATING if tool in {"investigate_repository", "integrate_repository_evidence"}
            else CodingActivity.REVIEWING if tool == "git_diff"
            else CodingActivity.SEARCHING if "search" in tool or tool in {"list_files", "batch_list_files", "find_symbols", "call_graph", "navigate_symbol", "repository_map"}
            else {
                OperationKind.READ: CodingActivity.READING, OperationKind.WRITE: CodingActivity.EDITING,
                OperationKind.EXECUTE: CodingActivity.EXECUTING,
            }.get(kind)
        )
        return _public_value({"command": str(command), "display_argv": argv or [], "cwd": str(cwd),
            "path": str(path), "coding_activity": activity.value if activity else "",
            "display_arguments": {key: value for key, value in args.items() if key in {
                "path", "paths", "file_path", "files", "query", "glob", "globs", "exclude_dirs", "regex", "case_sensitive",
                "context", "start_line", "end_line", "limit",
                "command", "script", "cwd", "argv", "timeout", "timeout_ms", "revision", "staged"}}, "timeout_seconds": self.request.timeout_seconds,
            "provenance": "native_tool_runner", "streaming": True,
            "delegation_path": [self.request.requested_by_agent_id, self.request.agent_id]}, self.protected)

    def check_active(self, *, observation_deadline: datetime | None = None) -> None:
        from mana_agent.coding.scheduler import dispatch_stopping

        if self.authority.cancel() or dispatch_stopping():
            raise InterruptedError("Execution cancelled by its owner")
        deadline = observation_deadline or self.request.deadline
        if deadline and datetime.now(timezone.utc) >= deadline:
            raise TimeoutError("Execution deadline expired")

    def validate_live(self, *, observation_deadline: datetime | None = None) -> None:
        registry = self.authority.registry
        owner, worker = registry.agents.get(self.authority.actor_id), registry.agents.get(self.authority.worker_id)
        if owner is None or worker is None or owner.role != self.authority.actor_role or worker.role != AgentRole.TOOL_WORKER or owner.state == AgentState.DONE or worker.state == AgentState.DONE or worker.parent_agent_id != owner.agent_id:
            raise ExecutionAuthorityError("Execution owner or ToolRunner registration was revoked")
        self.check_active(observation_deadline=observation_deadline)
        if self.authority.taskboard is not None and hasattr(self.authority.taskboard, "store"):
            from mana_agent.repository_evidence.tasks import validate_assignment
            validate_assignment(self.authority.taskboard, self.request.task_id,
                                expected=self.authority.coding_assignment)
            assigned = self.authority.taskboard.get_task(self.request.task_id)
            if self.authority.actor_id not in {assigned.owner_agent_id, *assigned.assigned_agent_ids, *assigned.assigned_subagent_ids}:
                raise ExecutionAuthorityError("Execution task assignment was revoked")
            root = assigned.execution_repo_root or assigned.managed_worktree_path
            if root and Path(root).resolve() != Path(self.request.workspace_root):
                raise ExecutionAuthorityError("Execution workspace assignment changed")
        context = self.authority.activity
        if context is not None:
            with context.publication():
                pass

    def snapshot_lock(self):
        """Serialize acquisition of a private source snapshot with ToolRunner writes."""
        return _LOCKS.workspace_lock(self.request.workspace_root, validate=self.validate_live)

    @contextmanager
    def scope(self) -> Iterator[None]:
        token = _ACTIVE.set(self)
        context = self.authority.activity
        scoped = replace(context, agent_id=self.request.agent_id, parent_agent_id=self.request.requested_by_agent_id) if context else None
        try:
            with activity_scope(scoped) if scoped else nullcontext():
                yield
        finally:
            _ACTIVE.reset(token)

    def emit(self, event_type: str, *, status: str = "running",
             evidence_result: dict[str, Any] | None = None, **details: Any) -> None:
        from mana_agent.coding.live_events import current_coding_execution, publish_coding_event
        details = _public_value(details, self.protected)
        coding = current_coding_execution() or {}
        backend = str(coding.get("backend") or "internal") if coding.get("task_id") == self.request.task_id else "internal"
        summary = ""
        if backend == "internal" and event_type in {
            "tool.requested", "tool.started", "tool.completed", "tool.waiting", "tool.cancelled", "tool.failed", "tool.interrupted",
        }:
            summary = evidence_activity_summary(self.request.tool_name,
                _public_value(self.public["display_arguments"], self.protected), status, evidence_result or {})
        if summary:
            details["public_summary"] = summary
            if "result_summary" in details:
                details["result_summary"] = summary
        with self.lock:
            self.sequence += 1
            metadata = {**self.public, **details, "parent_execution_id": self.request.parent_execution_id,
                "tool_identity": self.request.tool_identity, "registration_revision": self.request.registration_revision,
                "decision_id": self.request.decision_id, "invocation_mode": self.request.invocation_mode,
                "started_at": self.started_at.isoformat(),
                "workspace_id": self.runner.workspace_id,
                "execution_level": 3, "agent_role": "tool_worker", "operation_attempt_id": self.request.operation_attempt_id,
                "operation_sequence": self.sequence, "tool_call_id": self.request.tool_call_id,
                "trace_complete": self.trace_complete, "retained_bytes": self.retained_bytes,
                "omitted_bytes": self.omitted_bytes}
            if evidence_result is not None and event_type in {"tool.completed", "tool.failed"}:
                counts = evidence_result.get("files", [evidence_result])
                if isinstance(counts, list):
                    for key in ("reused_source_lines", "new_source_lines"):
                        values = [row[key] for row in counts if isinstance(row, dict) and type(row.get(key)) is int]
                        if values:
                            metadata[key] = sum(values)
                    if self.request.tool_name in {"read_file", "batch_read_files", "repo_batch_read"}:
                        metadata["new_source_lines"] = sum(
                            row.get("new_source_lines", row["end_line"] - row["start_line"] + 1)
                            for row in counts if isinstance(row, dict) and row.get("ok")
                            and type(row.get("start_line")) is int and type(row.get("end_line")) is int
                        )
                try:
                    from mana_agent.coding.adaptive_progress import action_identity
                    from mana_agent.human_inbox.models import canonical_digest
                    witnesses = {key: evidence_result[key] for key in (
                        "source_versions", "source_stamps", "observations", "matches", "search_status",
                        "content", "output", "exit_code", "mutations", "verification_progress_digest",
                    ) if key in evidence_result}
                    if witnesses:
                        metadata.update(action_fingerprint=action_identity(self.request.tool_name, self.request.arguments),
                                        evidence_fingerprint=canonical_digest(witnesses))
                except (ValueError, TypeError):
                    pass
            event = AgentEvent(event_type=event_type, task_id=self.request.task_id,
                backend=backend if self.authority.actor_role == AgentRole.CODING else "tools",
                operation_id=self.request.operation_id, operation_attempt_id=self.request.operation_attempt_id,
                agent_id=self.request.agent_id, parent_agent_id=self.request.requested_by_agent_id,
                root_task_id=self.request.root_task_id, parent_task_id=self.request.parent_task_id,
                attempt_id=self.request.attempt_id, attempt_generation=self.request.attempt_generation,
                producer_sequence=self.sequence, status=status,
                title=summary or str(self.public.get("command") or self.public.get("path") or self.request.tool_name),
                summary=summary,
                tool_name=self.request.tool_name, command=str(self.public.get("command") or ""),
                path=str(self.public.get("path") or ""), output_preview=str(details.get("output_preview") or ""),
                duration_ms=int((time.monotonic() - self.started) * 1000),
                visibility="progress", semantic_kind="tool_execution", payload={**metadata, "status": status})
            if publish_coding_event(event) is False:
                self.trace_complete = False
            if (self.authority.taskboard is not None and self.authority.record_taskboard_evidence
                    and event_type in {"tool.completed", "tool.failed", "tool.interrupted", "tool.cancelled", "tool.waiting"}):
                try:
                    context = self.authority.activity
                    with context.publication() if context else nullcontext():
                        self.authority.taskboard.add_evidence(self.request.task_id,
                            f"ToolRunner {self.request.operation_id}: {self.request.tool_name} {status}; execution evidence does not establish goal verification.")
                        changed = details.get("changed_files") or []
                        if changed:
                            self.authority.taskboard.add_files_touched(self.request.task_id, list(changed))
                except Exception:
                    self.trace_complete = False
                    logger.warning("TaskBoard execution evidence publication unavailable")

    def retain(self, channel: str, text: str) -> str:
        """Only sanitized content enters context artifacts or public journal events."""
        from mana_agent.context_cost.artifact_store import ContextArtifactStore
        text = str(_public_value(text, self.protected))
        with self.lock:
            body = text.encode("utf-8")
            room = self.runner.trace_budget.claim(min(len(body), max(0, self.runner.capture_limit - self.retained_bytes)), self.runner.trace_limit)
            retained = body[:room].decode("utf-8", errors="ignore")
            byte_count = len(retained.encode("utf-8"))
            self.omitted_bytes += len(body) - byte_count
            if self.omitted_bytes:
                self.trace_complete = False
            if not retained:
                return text
            offset = self.offsets.get(channel, 0)
            reference = None
            context = self.authority.activity
            if context and context.conversation_id and context.repository_id:
                try:
                    reference = ContextArtifactStore(retention_days=self.runner.retention_days).put(retained,
                        session_id=context.conversation_id, repository_id=context.repository_id,
                        workspace_id=self.runner.workspace_id, content_type=f"execution/{channel}").artifact_id
                except Exception:
                    self.trace_complete = False
                    logger.warning("Execution trace persistence unavailable")
            else:
                self.trace_complete = False
            entry = {"reference": reference or "", "offset": offset, "length": len(retained), "bytes": byte_count}
            self.references.setdefault(channel, []).append(entry)
            self.offsets[channel] = offset + len(retained)
            self.retained_bytes += byte_count
            self.emit(f"tool.{channel}" if channel in {"stdout", "stderr"} else "tool.output",
                stream_channel=channel, stream_offset=offset, output_preview="" if channel == "verification" else retained[:3000],
                content_reference=reference or "", content_length=len(retained), content_bytes=byte_count,
                preview_truncated=len(retained) > 3000)
        return text


class ToolRunnerAgent:
    """One scoped execution service, sharing existing state and recovery machinery."""
    def __init__(self, authority: ToolExecutionAuthority, *, capture_limit: int = 10_485_760,
                 trace_limit: int = 104_857_600, retention_days: int = 30, workspace_id: str = ""):
        if authority.seal is not _SEAL:
            raise ExecutionAuthorityError("Execution authority was not bound by the runtime")
        self.authority = authority
        self.capture_limit, self.trace_limit, self.retention_days = capture_limit, trace_limit, retention_days
        self.workspace_id = workspace_id
        from mana_agent.services.operation_trace import execution_trace_budget
        self.trace_budget = execution_trace_budget(authority.activity)
        self.lock = threading.RLock()
        self.results: OrderedDict[str, tuple[str, ToolOperationResult]] = OrderedDict()

    def request(self, name: str, arguments: dict[str, Any], *, call_id: str, decision_id: str,
                timeout_seconds: float = 120, invocation_mode: str | None = None) -> ToolOperationRequest:
        policy = self.authority.policies.get(name)
        if policy is None:
            raise ExecutionAuthorityError(f"Unregistered execution capability: {name}")
        registration = self.authority.registrations.get(name)
        context = self.authority.activity
        execution_id = str(getattr(context, "execution_id", "") or self.authority.task_id)
        parent = current_operation()
        parent_operation_id = (parent.request.operation_id
                               if parent is not None and parent.request.task_id == self.authority.task_id
                               and parent.request.attempt_id == str(getattr(context, "attempt_id", "") or "")
                               else "")
        return ToolOperationRequest(task_id=self.authority.task_id,
            root_task_id=str(getattr(context, "root_task_id", "") or self.authority.task_id),
            parent_task_id=str(getattr(context, "parent_task_id", "") or ""), execution_id=execution_id,
            parent_execution_id=execution_id, parent_operation_id=parent_operation_id,
            requested_by_agent_id=self.authority.actor_id,
            agent_id=self.authority.worker_id, decision_id=decision_id, tool_call_id=call_id,
            operation_id=call_id, operation_attempt_id=call_id,
            attempt_id=str(getattr(context, "attempt_id", "") or ""),
            attempt_generation=int(getattr(context, "attempt_generation", 0)), tool_name=name,
            arguments=copy.deepcopy(normalize_discovery_tool_arguments(name, arguments)),
            tool_identity=registration.identity if registration else "",
            registration_revision=registration.revision if registration else "",
            invocation_mode=invocation_mode or self.authority.invocation_mode,
            required_capability=policy.capability, authorization_scope=self.authority.scope_id,
            workspace_root=str(self.authority.workspace.worktree_path.resolve()), timeout_seconds=timeout_seconds,
            deadline=datetime.now(timezone.utc) + timedelta(seconds=timeout_seconds), cancellation_id=execution_id)

    def _validate_request(self, request: ToolOperationRequest) -> OperationPolicy:
        a = self.authority
        policy = a.policies.get(request.tool_name)
        registration = a.registrations.get(request.tool_name)
        if os.environ.get("MANA_BENCH_RESTRICT_TOOLS") == "1":
            from mana_agent.tool_runtime.registry import benchmark_tool_available
            if registration is None or not benchmark_tool_available(registration):
                raise ExecutionAuthorityError("Tool is outside the offline benchmark scope")
        if (request.authorization_scope != a.scope_id or request.task_id != a.task_id
                or request.requested_by_agent_id != a.actor_id or request.agent_id != a.worker_id
                or request.workspace_root != str(a.workspace.worktree_path.resolve())
                or policy is None or request.required_capability != policy.capability):
            raise ExecutionAuthorityError("Tool request differs from its bound execution authority")
        if registration is not None and (request.tool_identity != registration.identity
                or request.registration_revision != registration.revision
                or request.invocation_mode not in registration.modes):
            raise ExecutionAuthorityError("Tool request differs from the admitted registration")
        context = a.activity
        execution_id = str(getattr(context, "execution_id", "") or a.task_id)
        if (request.execution_id != execution_id or request.parent_execution_id != execution_id
                or request.root_task_id != str(getattr(context, "root_task_id", "") or a.task_id)
                or request.parent_task_id != str(getattr(context, "parent_task_id", "") or "")
                or request.cancellation_id != execution_id or request.execution_level != 3):
            raise ExecutionAuthorityError("Tool correlation differs from its admitted execution")
        if a.taskboard is not None:
            task = a.taskboard.get_task(a.task_id)
            if a.actor_id not in {task.owner_agent_id, *task.assigned_agent_ids, *task.assigned_subagent_ids}:
                raise ExecutionAuthorityError("Specialist task assignment was revoked")
            if request.tool_name in task.forbidden_tools or task.allowed_tools and request.tool_name not in task.allowed_tools:
                raise ExecutionAuthorityError("Tool is outside the TaskBoard capability scope")
        node = a.registry.agents.get(a.actor_id)
        if node is None or node.allowed_tools and request.tool_name not in node.allowed_tools:
            raise ExecutionAuthorityError("Tool is outside the registered actor capability scope")
        if request.attempt_id != str(getattr(context, "attempt_id", "") or "") or request.attempt_generation != int(getattr(context, "attempt_generation", 0)):
            raise ExecutionAuthorityError("Tool request belongs to another execution attempt")
        schema = a.schemas[request.tool_name]
        validate_arguments(request.arguments, schema() if callable(schema) else schema, redact_keys=True)
        if a.authorize is not None:
            try:
                a.authorize(request.tool_name)
            except ExecutionAuthorityError:
                raise
            except Exception as exc:
                raise ExecutionAuthorityError(str(exc)) from exc
        if policy.effect == "command" and request.tool_name in {"git", "git_generic"}:
            from mana_agent.multi_agent.tools.git_tools import classify_git_risk
            arguments = request.arguments.get("args")
            argv = arguments.get("args") if isinstance(arguments, dict) else arguments
            if isinstance(argv, list) and classify_git_risk(argv).value == "READ_ONLY":
                policy = OperationPolicy(policy.capability, "read_only")
        if a.workspace.sandbox == "readOnly" and (policy.effect not in {"read_only", "external"} or policy.repository and policy.effect != "read_only"):
            raise ExecutionAuthorityError("Tool capability is not allowed in the read-only execution scope")
        cwd = (a.workspace.worktree_path / str(request.arguments.get("cwd") or ".")).resolve()
        if not cwd.is_relative_to(a.workspace.worktree_path.resolve()):
            raise ExecutionAuthorityError("Tool cwd escapes its assigned workspace")
        assigned_task = a.taskboard.get_task(request.task_id) if a.taskboard else None
        investigation = assigned_task is not None and getattr(assigned_task, "task_kind", None) in {"investigation", "understanding"}
        if investigation and not policy.repository and request.tool_name not in _EVIDENCE_CONTEXT_TOOLS:
            raise ExecutionAuthorityError("Investigation cannot run unrelated tools or access external services")
        if policy.repository:
            allowed_scope = (list(getattr(assigned_task, "investigation_scope", [])) if investigation else
                list((getattr(assigned_task, "coding_assignment", {}) or {}).get("allowed_scope", []))
                if assigned_task is not None and policy.effect != "read_only" else [])
            if investigation and request.tool_name not in _INVESTIGATION_READ_TOOLS:
                raise ExecutionAuthorityError("Investigation only permits registered repository read tools")
            if investigation and is_shallow_investigation(assigned_task):
                paths = request.arguments.get("paths") or []
                if (request.tool_name not in {"ls", "list_files"} or request.arguments.get("repository_reason")
                        or any(path != "." for path in paths)):
                    raise ExecutionAuthorityError("The initial dot scope permits only shallow layout discovery")
            if investigation and request.tool_name not in {"ls"} and not (request.arguments.get("paths") or request.arguments.get("path") or request.arguments.get("files")):
                raise ExecutionAuthorityError("Investigation calls require explicit bounded paths")
            def validate_paths(value):
                if isinstance(value, dict):
                    for key, item in value.items():
                        if key in {"path", "file_path", "repo_path", "repo_root", "execution_repo_root", "source", "destination", "src", "dst"} and isinstance(item, str) and item:
                            requested = a.workspace.worktree_path / item
                            target = requested.resolve()
                            if not target.is_relative_to(a.workspace.worktree_path.resolve()):
                                raise ExecutionAuthorityError("Tool target escapes its assigned workspace")
                            if allowed_scope and "." not in allowed_scope and not any(
                                target == (a.workspace.worktree_path / scope).resolve() or target.is_relative_to((a.workspace.worktree_path / scope).resolve())
                                for scope in allowed_scope):
                                raise ExecutionAuthorityError("Repository target exceeds its assigned scope")
                            if policy.effect == "mutation" and requested != target:
                                raise ExecutionAuthorityError("Mutation targets cannot use symlinks or noncanonical paths")
                            if any(part.startswith(".env") or part in {".git", ".mana", ".ssh", "secrets.toml", "credentials.json", "id_rsa", "id_ed25519"} for part in target.relative_to(a.workspace.worktree_path.resolve()).parts):
                                raise ExecutionAuthorityError("Tool target is protected credential material")
                        elif key in {"paths", "files"} and isinstance(item, list):
                            for entry in item:
                                validate_paths({"path": entry} if isinstance(entry, str) else entry)
                        elif key in {"writes", "moves", "patches", "args", "patterns", "queries"}:
                            validate_paths(item)
                        elif key == "patch" and isinstance(item, str):
                            for line in item.splitlines():
                                for prefix in ("*** Add File: ", "*** Update File: ", "*** Delete File: ", "*** Move to: "):
                                    if line.startswith(prefix):
                                        validate_paths({"path": line[len(prefix):]})
                elif isinstance(value, list):
                    for item in value:
                        validate_paths(item)
            validate_paths(request.arguments)
        return policy

    def observation_authority_is_current(self) -> bool:
        from mana_agent.execution_supervisor.errors import StaleLeaseError
        from mana_agent.repository_evidence.tasks import validate_assignment

        authority = self.authority
        if authority.taskboard is None or authority.activity is None:
            return False
        node = authority.registry.agents.get(authority.actor_id)
        if node is None or node.state == AgentState.DONE or node.role != AgentRole.CODING:
            return False
        try:
            with authority.activity.publication():
                validate_assignment(authority.taskboard, authority.task_id, expected=authority.coding_assignment)
                task = authority.taskboard.get_task(authority.task_id)
                return authority.actor_id in {task.owner_agent_id, *task.assigned_agent_ids, *task.assigned_subagent_ids}
        except (StaleLeaseError, PermissionError, KeyError, ValueError):
            return False

    def producer_observation_is_current(self, request: dict[str, Any], *, status_only=False) -> bool:
        authority = self.authority
        context = authority.activity
        if context is None or context.supervisor is None:
            return False
        record = context.supervisor.store.get_task_or_none(request["task_id"])
        if (record is None or record.attempt_id != request["attempt_id"]
                or record.attempt_generation != request["attempt_generation"] or record.cancellation_status and not status_only):
            return False
        task = authority.taskboard.store.repository.get_task_or_none(request["task_id"])
        actor = request["requested_by_agent_id"]
        node = authority.registry.agents.get(actor)
        return bool(task and task.root_task_id == context.root_task_id
                    and node and node.state != AgentState.DONE
                    and (not node.allowed_tools or request["tool_name"] in node.allowed_tools)
                    and request["tool_name"] not in task.forbidden_tools
                    and (not task.allowed_tools or request["tool_name"] in task.allowed_tools)
                    and actor in {task.owner_agent_id, *task.assigned_agent_ids, *task.assigned_subagent_ids})

    def validate_observation_recipient(self, producer_request: dict[str, Any], arguments: dict[str, Any],
                                       *, source_content: bool = True) -> None:
        if not self.observation_authority_is_current():
            raise ExecutionAuthorityError("Observation recipient lost its Coding assignment")
        request = self.request(producer_request["tool_name"], arguments,
                               call_id=producer_request["tool_call_id"], decision_id=producer_request["decision_id"],
                               invocation_mode=producer_request["invocation_mode"])
        if (request.tool_identity != producer_request["tool_identity"]
                or request.registration_revision != producer_request["registration_revision"]):
            raise ExecutionAuthorityError("Observation was produced under another tool registration")
        policy = self._validate_request(request)
        if source_content and (not policy.repository or policy.effect != "read_only"):
            raise ExecutionAuthorityError("Observation is outside the permitted source read capabilities")

    def validate_source_projection_scope(self, request, sharing) -> None:
        """Keep shared observations inside the recipient's effective repository scope."""
        from mana_agent.coding.runtime_observations import observation_scope_is_allowed

        scope = self.authority.coding_assignment.get("allowed_scope") or ()
        if not observation_scope_is_allowed(request, sharing, scope):
            raise ExecutionAuthorityError("Shared source exceeds the effective assignment scope")

    def validate_receipt_recipient(self, request, sharing):
        """Admit bounded repository facts using the recipient's current read authority."""
        from mana_agent.coding.adaptive import verification_registration
        from mana_agent.repository_evidence.models import relative_source
        from mana_agent.tool_runtime.providers import builtin_tools

        name = request["tool_name"]
        facts = sharing["facts"]
        authority = self.authority
        registration = authority.registrations.get(name)
        if registration and registration.revision == request["registration_revision"] and (
            authority.workspace.sandbox != "readOnly" or registration.effect == "read_only"
        ):
            if registration.observation_policy not in {"mutation", "command", "verification"}:
                self.validate_observation_recipient(request, sharing["arguments"], source_content=False)
                return registration
        registration = builtin_tools().resolve(name)
        if request["registration_revision"] == "1-snapshot" and name == ISOLATED_CHECK_TOOL:
            registration = verification_registration(read_only=True)
        if (registration is None or registration.identity != request["tool_identity"]
                or registration.revision != request["registration_revision"]
                or request["invocation_mode"] not in registration.modes
                or registration.observation_policy not in {"mutation", "command", "verification"}
                or not self.observation_authority_is_current()):
            raise ExecutionAuthorityError("The producer's receipt binding is unavailable")
        task = authority.taskboard.get_task(authority.task_id)
        actor = authority.registry.agents[authority.actor_id]
        if (name in task.forbidden_tools or task.allowed_tools and name not in task.allowed_tools
                or actor.allowed_tools and name not in actor.allowed_tools):
            raise ExecutionAuthorityError("Receipt is outside the recipient's capability scope")
        paths = set(facts.get("verification_inputs") or facts.get("command_inputs") or ())
        paths.update(path for row in facts.get("changes", ()) for key in ("path", "old_path") if (path := row.get(key)))
        root = authority.workspace.worktree_path
        if not paths:
            # A command with no safe source binding can only be inspected by
            # an assignment with the command's own permission.
            self.validate_observation_recipient(request, sharing["arguments"], source_content=False)
            return registration
        for path in paths:
            path = relative_source(path)
            if (root / path).resolve() != root / path:
                raise ExecutionAuthorityError("Receipt input is outside the canonical checkout")
            read = self.request("read_file", {"path": path},
                                call_id=request["tool_call_id"], decision_id=request["decision_id"])
            self._validate_request(read)
        return registration

    def submit_job(self, request: ToolOperationRequest) -> str:
        """Register authorized work before it competes for a worker."""
        return self.admit_job(request)[0]

    def admit_job(self, request: ToolOperationRequest, *, read_key="") -> tuple[str, str]:
        from mana_agent.repository_evidence.tool_queue import ToolQueueStore

        authority = self.authority
        policy = self._validate_request(request)
        if read_key and (policy.effect != "read_only" or not policy.repository):
            raise ExecutionAuthorityError("Only repository observations can share an execution")
        context = authority.activity
        if context is None or authority.taskboard is None:
            raise ExecutionAuthorityError("Native tool jobs require a supervised TaskBoard assignment")
        running = RunningOperation(request, authority, self)
        running.validate_live()
        store = ToolQueueStore(authority.taskboard.store.db)

        with context.publication():
            key, producer = store.admit_operation(
                request, broadcast_hub=context.broadcast_hub, read_key=read_key,
                read_owner_retired=partial(self._read_owner_retired, request),
            )
        running.emit("tool.requested", status="queued", joined_producer=producer)
        return key, producer

    def _read_owner_retired(self, request, previous):
        from mana_agent.execution_supervisor.models import TERMINAL_STATES

        supervisor = self.authority.activity.supervisor
        if (supervisor is None or previous["root_task_id"] != request.root_task_id
                or previous["workspace_root"] != request.workspace_root
                or previous["tool_identity"] != request.tool_identity
                or previous["registration_revision"] != request.registration_revision):
            return False
        attempt = supervisor.store.get_attempt(previous["attempt_id"])
        task = supervisor.store.get_task_or_none(previous["task_id"])
        if (task is None or attempt is None or attempt.task_id != task.task_id
                or attempt.attempt_id not in task.attempt_ids
                or attempt.generation != previous["attempt_generation"]):
            return False
        return (task.attempt_generation > attempt.generation or task.state in TERMINAL_STATES
                or bool(task.lease_expires_at and task.lease_expires_at <= supervisor.clock()))

    def recover_joined_read(self, request, producer, *, read_key, output_bytes):
        from mana_agent.repository_evidence.tool_queue import ToolQueueStore

        context = self.authority.activity
        if request.deadline and request.deadline <= datetime.now(timezone.utc):
            return producer
        store = ToolQueueStore(self.authority.taskboard.store.db)
        state = store.shared_read_status(producer, root_task_id=request.root_task_id)
        if state is None or state[1] not in {"ready", "claimed", "running", "expired"}:
            return producer
        if self.shared_read_key(request, output_bytes=output_bytes) != read_key:
            return producer
        with context.publication():
            return store.recover_joined_read(
                request, producer, read_key=read_key, broadcast_hub=context.broadcast_hub,
                read_owner_retired=partial(self._read_owner_retired, request),
            )

    def shared_read_key(self, request: ToolOperationRequest, *, output_bytes: int) -> str:
        """Use the effective binding, excluding the caller's retry and attempt identities."""
        from mana_agent.coding.runtime_observations import equivalent_read_arguments, observation_input_versions
        from mana_agent.human_inbox.models import canonical_digest
        from mana_agent.tool_runtime.providers import builtin_tools

        authority = self.authority
        context = authority.activity
        registration = authority.registrations.get(request.tool_name)
        if (not context or not context.broadcast_hub or not context.supervisor or not authority.taskboard
                or not context.conversation_id or not context.repository_id
                or registration is None or (registration is not builtin_tools().resolve(request.tool_name)
                                            and not registration.observation_input_fields)):
            return ""
        self._validate_request(request)
        if not self.observation_authority_is_current():
            return ""
        versions = observation_input_versions(
            Path(request.workspace_root), registration, request.arguments, repository_root=authority.workspace.repository_path,
        )
        if not versions:
            return ""
        task = authority.taskboard.get_task(request.task_id)
        actor = authority.registry.agents[authority.actor_id]
        return canonical_digest([
            authority.taskboard.store.db.workspace_id, context.repository_id, context.conversation_id,
            request.root_task_id, request.workspace_root, authority.workspace.sandbox, "working_tree",
            request.tool_identity, request.registration_revision, request.invocation_mode,
            equivalent_read_arguments(registration, request.arguments),
            versions, output_bytes, sorted(authority.coding_assignment.get("allowed_scope") or ()),
            sorted(task.allowed_tools or ()), sorted(task.forbidden_tools or ()), sorted(actor.allowed_tools or ()),
            sorted(str(value) for value in actor.capabilities), _protected_text(authority),
        ])

    def consume_joined_read(self, request: ToolOperationRequest, producer: str, *, read_key: str, output_bytes: int):
        from mana_agent.coding.runtime_observations import (
            equivalent_read_arguments, read_result_fragments, result_artifact_ranges, versions_are_current,
        )
        from mana_agent.repository_evidence.tool_queue import ToolQueueStore

        context = self.authority.activity
        store = ToolQueueStore(self.authority.taskboard.store.db)
        unavailable = {"ok": False, "executed": 0, "error_code": "SHARED_READ_UNAVAILABLE",
                       "error": "The producer has no current authorized complete result. Reconcile its receipt."}
        origin_state = store.shared_read_status(producer, root_task_id=request.root_task_id)
        if origin_state and origin_state[1] in {"ready", "claimed", "running"}:
            return unavailable
        # An unusable receipt may allow an independent read. Revoked producer
        # authority must end this join without reading or sharing its result.
        receipt = store.retained_observation(producer, root_task_id=request.root_task_id)
        if not receipt or self.shared_read_key(request, output_bytes=output_bytes) != read_key:
            return None
        origin, result, sharing = receipt
        if not self.producer_observation_is_current(origin):
            return unavailable
        fragments, spans, complete = result_artifact_ranges(result)
        registration = self.authority.registrations[request.tool_name]
        if (not sharing.get("source_versions") or result["status"] != "success" or not complete
                or sharing.get("selector", {}).get("partial")
                or origin["workspace_root"] != request.workspace_root
                or origin["tool_identity"] != request.tool_identity
                or origin["registration_revision"] != request.registration_revision
                or equivalent_read_arguments(registration, sharing["arguments"]) != equivalent_read_arguments(
                    registration, request.arguments,
                )):
            return None
        try:
            self.validate_observation_recipient({**origin, "tool_name": request.tool_name}, request.arguments)
            self.validate_source_projection_scope(origin, sharing)
            body = read_result_fragments(
                fragments, session_id=context.conversation_id, repository_id=context.repository_id,
                workspace_id=self.workspace_id, offset=0, end=spans[0][1],
            )
            raw = json.loads(body) if body is not None else None
            if not self.producer_observation_is_current(origin):
                return unavailable
            if (not isinstance(raw, dict) or not raw.get("ok") or raw.get("truncated") or raw.get("model_context_truncated")
                    or (registration.name == "repo_search" and raw.get("search_status") == "no_matches"
                        and "@scope" in sharing["source_versions"] and raw.get("exhaustive") is not True)
                    or not versions_are_current(Path(request.workspace_root),
                                                self.authority.registrations[request.tool_name], sharing,
                                                repository_root=self.authority.workspace.repository_path)):
                return None
            self.validate_observation_recipient({**origin, "tool_name": request.tool_name}, request.arguments)
        except (OSError, ValueError):
            return None
        from mana_agent.repository_evidence.observations import exact_source_rows

        operation = current_operation()
        if operation is not None and operation.request == request:
            for row in exact_source_rows(request.tool_name, raw):
                stamp = row["source_evidence"]
                operation.revalidated_source_ranges[stamp["path"]] = (tuple(row["source_revision"]), stamp["sha256"])
        retained = store.is_retained_read_join(request)
        return {**raw, "reused": True, "cache_hit": True, "joined_inflight": not retained,
                "retained_read_reuse": retained, "executed": 0}

    def watch_joined_read(self, request: ToolOperationRequest, producer: str, ready):
        """Wait on the existing cross-process journal without holding a tool worker."""
        from mana_agent.execution_supervisor.models import TERMINAL_STATES
        from mana_agent.repository_evidence.tool_queue import ToolQueueStore
        from mana_agent.services.execution_event_hub import get_execution_event_hub

        context = self.authority.activity
        store = ToolQueueStore(self.authority.taskboard.store.db)
        pending_status = {"ready", "claimed", "running"}
        state = store.shared_read_status(producer, root_task_id=request.root_task_id)
        if state is None or state[1] not in pending_status:
            ready()
            return lambda: None
        task_id = state[0]
        generation = state[2]
        lock = threading.Lock()
        active = True
        timer = None
        timeout_at = request.deadline or (datetime.now(timezone.utc) + timedelta(seconds=request.timeout_seconds))

        def stop():
            nonlocal active
            with lock:
                if not active:
                    return False
                active = False
                if timer is not None:
                    timer.cancel()
            unsubscribe()
            return True

        def inspect(event=None):
            nonlocal timer
            if event is not None and event.get("type") != "activity.backpressure":
                if event.get("task_id") != task_id or event.get("type") not in {
                    "tool.receipt_committed", "task.failed", "task.completed", "task.cancelled", "task.heartbeat",
                    "worker.claimed",
                }:
                    return
            current = store.shared_read_status(producer, root_task_id=request.root_task_id)
            origin = context.supervisor.store.get_task_or_none(task_id)
            remaining = (timeout_at - datetime.now(timezone.utc)).total_seconds()
            if origin is not None and origin.lease_expires_at is not None:
                remaining = min(remaining, (origin.lease_expires_at - context.supervisor.clock()).total_seconds())
            if (remaining <= 0 or current is None or current[1] not in pending_status or origin is None
                    or origin.state in TERMINAL_STATES or origin.attempt_generation > generation):
                if stop():
                    ready()
                return
            with lock:
                if not active:
                    return
                if timer is not None:
                    timer.cancel()
                timer = threading.Timer(remaining, inspect)
                timer.daemon = True
                timer.start()

        # Subscribe before checking the durable job again. A receipt committed
        # in between is found by the check even if its journal hint arrived first.
        with lock:
            unsubscribe = get_execution_event_hub().subscribe(
                context.conversation_id, inspect, repository_id=context.repository_id,
            )
        inspect()
        return stop

    def consultation_source_is_current(self, reference: str) -> bool:
        from mana_agent.coding.runtime_observations import literal_source_versions
        from mana_agent.human_inbox.models import canonical_digest
        from mana_agent.repository_evidence.tool_queue import ToolQueueStore

        authority = self.authority
        context = authority.activity
        try:
            _, generation_text, revision, operation_id = reference.split(":", 3)
            generation = int(generation_text)
            if (not context or not context.supervisor or not context.conversation_id
                    or not 0 < generation <= context.attempt_generation
                    or not self.observation_authority_is_current()):
                return False
            store = ToolQueueStore(authority.taskboard.store.db)
            receipt = store.retained_observation(
                f"{context.task_id}:{generation}:{operation_id}", root_task_id=context.root_task_id,
            )
            if receipt is None:
                return False
            request, result, sharing = receipt
            attempt = context.supervisor.store.get_attempt(request["attempt_id"])
            active = context.supervisor.get_task(context.task_id)
            if (not sharing or not result.get("trace_complete") or result["status"] != "success"
                    or request["requested_by_agent_id"] != authority.actor_id
                    or request["workspace_root"] != str(authority.workspace.worktree_path.resolve())
                    or attempt is None or attempt.task_id != context.task_id
                    or attempt.generation != generation or attempt.attempt_id not in active.attempt_ids):
                return False
            self.validate_observation_recipient(request, sharing["arguments"])
            current = literal_source_versions(Path(request["workspace_root"]), request["tool_name"], sharing["arguments"])
            return current == sharing["source_versions"] and revision == canonical_digest(current)
        except (KeyError, ValueError, OSError):
            return False

    def abandon_job(self, request: ToolOperationRequest) -> None:
        from mana_agent.repository_evidence.tool_queue import ToolQueueStore

        context = self.authority.activity
        ToolQueueStore(self.authority.taskboard.store.db).abandon_unstarted_operation(
            request, reason="Operation could not start under its admitted authority",
            broadcast_hub=context.broadcast_hub,
        )

    def execute(self, request: ToolOperationRequest, implementation: Callable[[dict[str, Any]], dict[str, Any]],
                *, queued: bool = False) -> ToolOperationResult:
        a = self.authority
        context = a.activity
        policy = self._validate_request(request)
        fingerprint = hashlib.sha256(json.dumps(
            {"tool": request.tool_name, "arguments": request.arguments}, sort_keys=True, default=str,
        ).encode()).hexdigest()
        # Duplicate delivery is serialized with execution, including read calls.
        with _LOCKS.lock_for(f"request:{a.scope_id}:{request.tool_call_id}"):
            if request.tool_call_id in self.results:
                old_fingerprint, result = self.results[request.tool_call_id]
                if old_fingerprint != fingerprint:
                    raise ExecutionAuthorityError("A tool-call identity cannot be reused with different arguments")
                replay = RunningOperation(request, a, self)
                replay.validate_live()
                if request.tool_name == "read_file" and result.result.get("source_evidence"):
                    from mana_agent.repository_evidence.observations import source_digest

                    source = result.result["source_evidence"]
                    try:
                        current = source_digest(Path(request.workspace_root), source["path"]) == source["sha256"]
                    except (OSError, ValueError, KeyError):
                        current = False
                    if not current:
                        raise ExecutionAuthorityError("The prior read is stale. Select a new call for current source.")
                if request.tool_name == "retrieve_repository_evidence":
                    from mana_agent.tools.hybrid_retrieval import revalidate_replay

                    result = result.model_copy(deep=True)
                    revalidate_replay(Path(request.workspace_root), a.workspace.repository_path,
                                      result.result, request.arguments, replay.check_active)
                return result
            running = RunningOperation(request, a, self)
            with running.scope():
                running.validate_live()
                if queued:
                    from mana_agent.repository_evidence.tool_queue import ToolQueueStore

                    store = ToolQueueStore(a.taskboard.store.db)
                    with context.publication():
                        store.claim_operation(request, broadcast_hub=context.broadcast_hub)
                else:
                    running.emit("tool.requested", status="queued")
                lock = nullcontext()
                file_path = ""
                if policy.repository and policy.effect != "read_only" and not a.externally_locked:
                    file_path = self._scoped_edit_path(request) if queued and policy.effect == "mutation" else ""
                    lock = _LOCKS.workspace_lock(request.workspace_root, validate=running.validate_live,
                                                 file_path=file_path)
                with lock:
                    running.validate_live()
                    if file_path and self._scoped_edit_path(request) != file_path:
                        raise ExecutionAuthorityError("The selected file changed its lock scope before execution")
                    try:
                        result = self._execute(running, implementation, policy, fingerprint, queued=queued)
                    except Exception as exc:
                        running.emit("tool.interrupted", status="interrupted", error=safe_text(str(exc), protected=running.protected),
                            termination_reason="Execution stopped; reconcile any durable action receipt before retry")
                        raise
            if (result.status == "success" or policy.effect != "read_only"
                    and (result.status in {"interrupted", "timed_out", "cancelled"}
                         or result.status == "failed" and result.mutations)):
                self.results[request.tool_call_id] = (fingerprint, result)
            return result

    def _scoped_edit_path(self, request: ToolOperationRequest) -> str:
        """Only canonical, existing, single-link files admit concurrent native edits."""
        from mana_agent.tool_runtime.providers import builtin_tools

        if (request.tool_name not in {"write_file", "edit_file", "multi_edit_file"}
                or self.authority.registrations.get(request.tool_name) is not builtin_tools().resolve(request.tool_name)):
            return ""
        root = Path(request.workspace_root)
        path = request.arguments.get("path")
        if not isinstance(path, str) or not path:
            return ""
        target = root / path
        try:
            if target.resolve() != target or not target.is_relative_to(root):
                return ""
            info = target.stat()
        except (OSError, ValueError):
            return ""
        if not S_ISREG(info.st_mode) or info.st_nlink != 1:
            return ""
        return str(target).casefold()

    def _execute(self, operation: RunningOperation, implementation, policy, fingerprint: str,
                 *, queued: bool = False) -> ToolOperationResult:
        from mana_agent.execution_supervisor.models import ActionRequestState, SideEffectClassification
        request, context = operation.request, self.authority.activity
        from mana_agent.coding.supervision import SUBMIT_CODING_FOLLOWUP

        observe_mutations = (
            policy.effect == "mutation" and request.tool_name != SUBMIT_CODING_FOLLOWUP
        ) or (
            policy.effect == "command" and (
                not _is_read_only_observation(request.tool_name, request.arguments)
                or _is_read_only_search_command(request.tool_name, request.arguments)
            )
        )
        root = Path(request.workspace_root)
        share_args = None
        source_before = None
        registration = self.authority.registrations.get(request.tool_name)
        if (context is not None and context.broadcast_hub is not None and registration is not None
                and (policy.repository or registration.broadcast_fields)):
            from mana_agent.coding.runtime_observations import observation_input_versions
            from mana_agent.utils.redaction import redact_secrets

            candidate = json.dumps(request.arguments, ensure_ascii=False, sort_keys=True)
            clean = safe_text(json.dumps(redact_secrets(request.arguments), ensure_ascii=False, sort_keys=True),
                              limit=None, protected=operation.protected)
            if candidate == clean:
                share_args = request.arguments
                if policy.repository and policy.effect == "read_only":
                    source_before = observation_input_versions(
                        root, registration, share_args, repository_root=self.authority.workspace.repository_path,
                    )
        source_candidates = policy.repository and policy.effect == "command" and (root / ".git").exists()
        before = FileSnapshot()
        baseline_error = None
        try:
            if observe_mutations:
                before = _snapshot(root, request.arguments, self.capture_limit,
                                   source_candidates=source_candidates,
                                   check_active=operation.check_active, discovery_deadline=request.deadline)
            operation.validate_live()
        except (TimeoutError, subprocess.TimeoutExpired) as exc:
            baseline_error = TimeoutError(f"Tool did not execute: {exc}")
        supervisor = getattr(context, "supervisor", None)
        action = None
        if supervisor is not None and policy.effect != "read_only" and baseline_error is None:
            attempt_id = request.attempt_id
            lease_token = context.lease_token
            coordinator = getattr(context, "coordinator", None)
            if coordinator is not None and hasattr(coordinator, "inspect_task"):
                try:
                    lane_exec = coordinator.inspect_task(request.task_id)
                    if lane_exec and lane_exec.supervisor_attempt_id and lane_exec.supervisor_lease_token:
                        attempt_id = lane_exec.supervisor_attempt_id
                        lease_token = lane_exec.supervisor_lease_token
                except Exception:
                    pass
            is_read_only = False
            if request.tool_name in {"run_command", "shell", "run_script_once"}:
                try:
                    from mana_agent.tools.shell_exec import is_read_only_command
                    cmd = (request.arguments or {}).get("cmd") or (request.arguments or {}).get("command") or (request.arguments or {}).get("script")
                    commands = (request.arguments or {}).get("commands") or ([cmd] if cmd else [])
                    if commands and all(is_read_only_command(c) for c in commands):
                        is_read_only = True
                except Exception:
                    pass
            classification = (
                SideEffectClassification.READ_ONLY
                if policy.effect == "read_only" or is_read_only
                else SideEffectClassification.NON_IDEMPOTENT
                if policy.effect == "external" or request.tool_name in {"git_push", "cloud_deploy", "send_payment", "send_email", "webhook_trigger", "external_api_call"}
                else SideEffectClassification.IDEMPOTENT
            )
            action = supervisor.prepare_action(request.task_id, attempt_id=attempt_id,
                lease_token=lease_token, tool_name=request.tool_name,
                action_fingerprint=fingerprint, classification=classification,
                idempotency_key=request.tool_call_id)
        queue_store = None
        operation_key = ""
        if self.authority.taskboard is not None and hasattr(self.authority.taskboard, "store"):
            from mana_agent.repository_evidence.tool_queue import ToolQueueStore
            queue_store = ToolQueueStore(self.authority.taskboard.store.db)
            with context.publication() if context else nullcontext():
                operation_key = queue_store.begin_operation(
                    request, queued=queued, broadcast_hub=context.broadcast_hub if context and queued else None,
                )
        raw: dict[str, Any]
        execution_started = False
        try:
            if baseline_error is not None:
                raise baseline_error
            operation.validate_live()
            if action is not None:
                supervisor.update_action(action.action_id, request_state=ActionRequestState.STARTED,
                    attempt_id=attempt_id, lease_token=lease_token)
            operation.emit("tool.started")
            operation.check_active()
            execution_started = True
            raw = implementation(copy.deepcopy(request.arguments))
            if not observe_mutations:
                operation.check_active()
            if not isinstance(raw, dict):
                raw = {"ok": True, "result": raw}
            if request.tool_name == "retrieve_repository_evidence":
                from mana_agent.tools.hybrid_retrieval import validate_retrieval

                validate_retrieval(root, raw, operation.check_active)
                operation.validate_live()
            if raw.get("permission_required") or raw.get("status") in {"awaiting_approval", "waiting_approval"}:
                status = "waiting_approval"
            elif raw.get("cancelled") or raw.get("error_code") == "CANCELLED":
                status = "cancelled"
            elif raw.get("timed_out"):
                status = "timed_out"
            else:
                observed_ok = not bool(raw.get("error")) and raw.get("returncode", raw.get("exit_code")) in {None, 0}
                status = "success" if raw.get("ok", observed_ok) else "failed"
            raw.setdefault("ok", status == "success")
        except (InterruptedError, TimeoutError) as exc:
            status = "cancelled" if isinstance(exc, InterruptedError) else "timed_out"
            raw = {"ok": False, "error": str(exc), status: True,
                   "stdout": getattr(exc, "stdout", ""), "stderr": getattr(exc, "stderr", "")}
        except Exception as exc:
            status = "interrupted" if getattr(exc, "outcome_unknown", False) else "timed_out" if isinstance(exc, subprocess.TimeoutExpired) else "failed"
            raw = {"ok": False, "error": safe_text(str(exc), protected=operation.protected), "error_code": type(exc).__name__,
                   "stdout": str(getattr(exc, "stdout", "") or ""), "stderr": str(getattr(exc, "stderr", "") or "")}
        after = FileSnapshot()
        if observe_mutations and execution_started:
            observation_deadline = request.deadline
            if policy.effect == "command":
                # A returned command cannot consume the time needed to observe its effects.
                # Keep the same workspace lock, task deadline, lease and cancellation checks.
                recovery_deadline = datetime.now(timezone.utc) + timedelta(seconds=_POST_COMMAND_OBSERVATION_SECONDS)
                observation_deadline = max(observation_deadline, recovery_deadline) if observation_deadline else recovery_deadline
            check_observation = partial(operation.check_active, observation_deadline=observation_deadline)
            try:
                operation.validate_live(observation_deadline=observation_deadline)
                after = _snapshot(root, request.arguments, self.capture_limit,
                                  source_candidates=source_candidates, previous_paths=before,
                                  check_active=check_observation, discovery_deadline=observation_deadline)
                operation.validate_live(observation_deadline=observation_deadline)
            except (InterruptedError, TimeoutError, subprocess.TimeoutExpired) as exc:
                # Preserve the command result without claiming its writes were observed.
                after.complete = False
                status = "cancelled" if isinstance(exc, InterruptedError) else "timed_out"
                raw["ok"] = False
                raw[status] = True
                raw.setdefault("error", str(exc))
            except (OSError, subprocess.CalledProcessError) as exc:
                after.complete = False
                status = "interrupted"
                raw.update(ok=False, error_code="RECOVERY_RECONCILIATION_REQUIRED")
                raw.setdefault("error", f"Checkout observation failed: {exc}")
        mutations = _mutations(before, after, partial=status != "success") if execution_started else []
        if (request.tool_name in {"apply_patch", "apply_patch_batch", "batch_apply_patches"}
                and isinstance(raw.get("files_changed"), list) and isinstance(raw.get("verification"), dict)):
            applied = set(raw["files_changed"])
            expected = {row["path"]: "missing" if row["check"] == "deleted" else row["expected"]
                        for row in raw["verification"].get("checks", ())
                        if row.get("check") in {"deleted", "content_sha256"} and row.get("path")}
            for mutation in mutations:
                if mutation.path not in applied or expected.get(mutation.path) != (mutation.after_sha256 or "missing"):
                    mutation.status = "unknown"
            if status == "success" and any(mutation.status == "unknown" for mutation in mutations):
                status = "interrupted"
                raw.update(ok=False, error_code="RECOVERY_RECONCILIATION_REQUIRED",
                           error="Observed checkout changes did not match the patch's applied-file receipt.")
        if not before.complete or not after.complete or any(
            version is None or version.content is None
            for snapshot in (before, after) for version in snapshot.values()
        ):
            operation.trace_complete = False
        for mutation in mutations:
            if mutation.status == "unknown":
                continue
            operation.retain("diff", mutation.diff)
            operation.emit("file.edit.applied", status="running",
                mutation=mutation.model_dump(exclude={"diff"}), path=mutation.path,
                changed_files=[mutation.path], diff=mutation.diff[:3000], evidence_status="observed")
        # Streaming runners already recorded these channels; buffered adapters get
        # truthful terminal output, never a fabricated live stream.
        for channel in ("stdout", "stderr"):
            if raw.get(channel) and not operation.offsets.get(channel) and not operation.public.get("child_operation_ids"):
                operation.retain(channel, str(raw[channel]))
        public_result = _public_value(raw, operation.protected)
        serialized = None
        if request.tool_name not in {"context_read_artifact", "retrieve_repository_evidence"}:
            serialized = operation.retain("result", json.dumps(public_result, ensure_ascii=False, default=str))
        result = ToolOperationResult(tool_call_id=request.tool_call_id, operation_id=request.operation_id,
            operation_attempt_id=request.operation_attempt_id, task_id=request.task_id, attempt_id=request.attempt_id,
            root_task_id=request.root_task_id, parent_task_id=request.parent_task_id,
            execution_id=request.execution_id, parent_execution_id=request.parent_execution_id,
            requested_by_agent_id=request.requested_by_agent_id, agent_id=request.agent_id,
            decision_id=request.decision_id, tool_name=request.tool_name,
            started_at=operation.started_at, ended_at=datetime.now(timezone.utc), output_references=operation.references,
            attempt_generation=request.attempt_generation, status=status, result=public_result,
            duration_ms=int((time.monotonic() - operation.started) * 1000),
            exit_code=raw.get("returncode", raw.get("exit_code")),
            termination_reason=str(raw.get("error") or "") if status != "success" else "",
            mutations=mutations, retained_bytes=operation.retained_bytes, omitted_bytes=operation.omitted_bytes,
            trace_complete=operation.trace_complete)
        deferred_approval = (status == "waiting_approval" and context and context.defer_action_approval
                             and not mutations and before.complete and after.complete
                             and raw.get("action_id") and raw.get("inbox_item_id"))
        if action is not None and (status != "waiting_approval" or deferred_approval):
            action_state = ActionRequestState.FAILED
            verification_state: dict[str, Any] = {"operation_attempt_id": request.operation_attempt_id, "status": status}
            if not execution_started:
                action_state = ActionRequestState.RECONCILED
                verification_state["execution_started"] = False
            elif status == "success":
                action_state = ActionRequestState.SUCCEEDED
            elif status in {"cancelled", "timed_out", "interrupted"} or mutations:
                action_state = ActionRequestState.OUTCOME_UNKNOWN
                if policy.effect == "command" and observe_mutations:
                    verification_state["checkout_observation_complete"] = (
                        before.complete and after.complete and not any(item.status == "unknown" for item in mutations)
                    )
            elif deferred_approval:
                action_state = ActionRequestState.RECONCILED
                verification_state.update(execution_started=False, approval_inbox_id=raw["inbox_item_id"])
            elif (isinstance(raw, PreExecutionRejection) and policy.repository
                    and policy.effect in {"mutation", "command"}):
                action_state = ActionRequestState.RECONCILED
                verification_state["execution_started"] = False
            elif (isinstance(raw, ReadOnlyCommandFailure) and policy.repository and policy.effect == "command"
                    and observe_mutations and before.complete and after.complete):
                action_state = ActionRequestState.RECONCILED
                verification_state.update(operation_id=request.operation_id, exit_code=result.exit_code,
                                          transactional_action_id=raw["action_id"], checkout_observation_complete=True)
            elif (request.tool_name == ISOLATED_CHECK_TOOL and policy.effect == "command"
                    and before.complete and after.complete and raw.get("passed") is False
                    and raw.get("operation_id") == request.operation_id and raw.get("verification_progress_digest")):
                exit_code = raw.get("exit_code")
                if exit_code is None and raw.get("setup_receipts"):
                    setup_exit_code = raw["setup_receipts"][-1].get("exit_code")
                    if type(setup_exit_code) is int and setup_exit_code > 0:
                        exit_code = setup_exit_code
                if type(exit_code) is int and exit_code >= 0:
                    # The check failed, but its recorded exit and unchanged source settle the action.
                    action_state = ActionRequestState.RECONCILED
                    verification_state.update(operation_id=request.operation_id, exit_code=exit_code)
            supervisor.update_action(action.action_id,
                attempt_id=attempt_id, lease_token=lease_token,
                request_state=action_state,
                result_reference=next((item["reference"] for item in operation.references.get("result", []) if item["reference"]), ""),
                verification_state=verification_state)
        activity_update = {"coding_activity": "debugging"} if status == "failed" and operation.public.get("coding_activity") == "verifying" else {}
        output_preview = public_result.get("output", "") if operation.public.get("coding_activity") == "verifying" else ""
        if public_result.get("search_status") in {"matches", "no_matches"}:
            rows = public_result.get("matches", [])
            output_preview = "\n".join(
                f"{row['file']}:{row['line']}: {row['text']}" for row in rows[:4]
            ) if rows else "\n".join(public_result.get("files", [])[:4])
        operation.emit("tool.completed" if status == "success" else "tool.waiting" if status == "waiting_approval" else "tool.cancelled" if status == "cancelled" else "tool.failed",
            status=status, exit_code=result.exit_code, termination_reason=result.termination_reason,
            reason_code=public_result.get("error_code") or ("no_matches" if public_result.get("search_status") == "no_matches" else None),
            result_summary=str(public_result.get("summary") or public_result.get("error") or status),
            output_preview=output_preview, evidence_result=public_result,
            changed_files=[m.path for m in mutations if m.status != "unknown"], output_references=operation.references, **activity_update)
        result.trace_complete = operation.trace_complete
        result.result["execution"] = result.model_dump(mode="json", exclude={"result", "mutations"})
        result.result["mutations"] = _public_value([m.model_dump() for m in mutations], operation.protected)
        broadcast_hub = context.broadcast_hub if context else None
        if queue_store is not None and request.tool_name != "retrieve_repository_evidence":
            from mana_agent.coding.runtime_observations import settlement_sharing

            command_inputs = None
            if (policy.effect == "command" and 0 < len(after) <= 128 and before.complete and after.complete
                    and not mutations and all(stamp is not None for stamp in after.values())):
                command_inputs = {path: stamp.sha256 for path, stamp in after.items()}
            sharing = settlement_sharing(
                root, registration, result, public_result, share_args, source_before,
                action_id=action.action_id if action else "", repository_root=self.authority.workspace.repository_path,
                command_inputs=command_inputs, serialized=serialized, raw_body=raw,
            )
            with context.publication() if context else nullcontext():
                published = queue_store.finish_operation(operation_key, result, broadcast_hub=broadcast_hub, sharing=sharing)
            if published is not None and published.event_type == "tool.settled":
                from mana_agent.repository_evidence.observations import remember_settled_snapshots
                from mana_agent.services.activity_context import emit_activity

                if status == "success" and sharing and sharing.get("source_versions"):
                    remember_settled_snapshots(operation)

                emit_activity("tool.receipt_committed", title="Repository observation committed",
                              operation_id=request.operation_id, status=status,
                              metadata={"job_id": operation_key, "tool_call_id": request.tool_call_id})
            if (sharing and sharing.get("source_versions") and registration.observation_policy == "source"
                    and result.trace_complete and result.status == "success"):
                from mana_agent.coding.runtime_observations import source_receipt_reference

                result.result["consultation_evidence_ref"] = source_receipt_reference(
                    request.attempt_generation, request.operation_id, sharing["source_versions"],
                )
        from mana_agent.repository_evidence.observations import FILE_EVIDENCE_READS

        managed_evidence = self.authority.taskboard is not None and context is not None and context.attempt_id
        coding_source = self.authority.actor_role == AgentRole.CODING and (
            request.tool_name in FILE_EVIDENCE_READS or mutations
        )
        if (self.authority.record_taskboard_evidence and (managed_evidence or coding_source)
                and (policy.repository or mutations or policy.effect == "command")):
            import sqlite3
            from mana_agent.repository_evidence.observations import SourceSnapshot, ingest_operation
            from mana_agent.coding.file_evidence import EvidenceConflict as FileEvidenceConflict
            from mana_agent.repository_evidence.service import EvidenceConflict, StaleEvidenceSource
            with context.publication() if context else nullcontext():
                try:
                    for mutation in mutations:
                        version = after.get(mutation.path)
                        if version is not None and version.content is not None and version.revision:
                            operation.source_snapshots[mutation.path] = SourceSnapshot(
                                root, mutation.path, version.revision, version.content, version.sha256,
                            )
                    ingest_operation(self.authority, result, snapshots=operation.source_snapshots,
                                     revalidated_ranges=operation.revalidated_source_ranges)
                except (EvidenceConflict, FileEvidenceConflict, StaleEvidenceSource, OSError, ValueError, sqlite3.Error) as exc:
                    if isinstance(exc, StaleEvidenceSource) and request.tool_name == "retrieve_repository_evidence":
                        from mana_agent.tools.hybrid_retrieval import mark_stale

                        mark_stale(result.result, [], len(result.result.get("candidates", ())))
                    result.result["repository_evidence_warning"] = (
                        "Evidence could not be saved. The executed tool result is available on this turn."
                    )
                    logger.warning("Could not record repository evidence for %s", request.operation_id)
        if request.tool_name == "retrieve_repository_evidence":
            settled_body = {key: value for key, value in result.result.items() if key not in {"execution", "mutations"}}
            serialized = operation.retain("result", json.dumps(settled_body, ensure_ascii=False, default=str))
            result.output_references = operation.references
            result.retained_bytes = operation.retained_bytes
            result.omitted_bytes = operation.omitted_bytes
            result.trace_complete = operation.trace_complete
            result.result["execution"] = result.model_dump(mode="json", exclude={"result", "mutations"})
            if queue_store is not None:
                from mana_agent.coding.runtime_observations import settlement_sharing

                sharing = settlement_sharing(
                    root, registration, result, settled_body, share_args, source_before,
                    repository_root=self.authority.workspace.repository_path, serialized=serialized,
                )
                with context.publication() if context else nullcontext():
                    published = queue_store.finish_operation(
                        operation_key, result, broadcast_hub=broadcast_hub, sharing=sharing,
                    )
                if published is not None and published.event_type == "tool.settled":
                    from mana_agent.services.activity_context import emit_activity

                    emit_activity("tool.receipt_committed", title="Repository evidence committed",
                                  operation_id=request.operation_id, status=status,
                                  metadata={"job_id": operation_key, "tool_call_id": request.tool_call_id})
            coverage = result.result.get("coverage", {})
            operation.emit("repository.retrieval", status=status,
                retrieval={**result.result.get("retrieval_metrics", {}),
                           "outcome": result.result.get("retrieval_status"),
                           "scope_kind": "literal" if result.result.get("scope") else
                           "repository" if request.arguments.get("repository_reason") else "filtered",
                           "candidates": len(result.result.get("candidates", [])),
                           "coverage_complete": coverage.get("complete"),
                           "files_examined": coverage.get("files_examined"), "indexed_files": coverage.get("indexed_files"),
                           **{f"{channel}_{suffix}": values.get(key)
                              for channel, values in result.result.get("channels", {}).items()
                              for suffix, key in (("ms", "duration_ms"), ("status", "status"))}})
        return result


def _is_read_only_observation(tool_name: str, arguments: dict[str, Any]) -> bool:
    """Skip mutation snapshots only for unambiguous, strictly read-only commands.

    This does not change the command's permission, lock, or durable receipt.
    """
    if tool_name not in {"run_command", "shell", "run_script_once"}:
        return False
    action = arguments.get("action")
    if action is not None and not isinstance(action, dict):
        return False
    action = action or {}
    forms = [arguments[key] for key in ("argv", "command", "cmd", "script") if key in arguments]
    forms.extend(scope["commands"] for scope in (arguments, action) if "commands" in scope)
    if len(forms) != 1:
        return False
    cmd = forms[0]
    if isinstance(cmd, list):
        if not cmd or not all(isinstance(item, str) for item in cmd):
            return False
        from mana_agent.tools.shell_exec import is_plan_mode_read_only_command
        return is_plan_mode_read_only_command(cmd)
    from mana_agent.tools.shell_exec import is_plan_mode_read_only_command
    return isinstance(cmd, str) and "\n" not in cmd and "\r" not in cmd and is_plan_mode_read_only_command(cmd)


def _is_read_only_search_command(tool_name: str, arguments: dict[str, Any]) -> bool:
    """Scoped search stays read-only, but checkout observation is still required.

    Invalid patterns, no-match exits, and unexpected writes during `rg`/`grep`
    are reconciled from before/after snapshots. Git inspections do not need
    that search-exit settlement.
    """
    if not _is_read_only_observation(tool_name, arguments):
        return False
    action = arguments.get("action") if isinstance(arguments.get("action"), dict) else {}
    forms = [arguments[key] for key in ("argv", "command", "cmd", "script") if key in arguments]
    forms.extend(scope["commands"] for scope in (arguments, action) if "commands" in scope)
    if len(forms) != 1:
        return False
    cmd = forms[0]
    if isinstance(cmd, str):
        tokens = cmd.split()
    elif isinstance(cmd, list):
        tokens = cmd
    else:
        return False
    if not tokens or not isinstance(tokens[0], str):
        return False
    from mana_agent.coding.adaptive import ADVANCED_SEARCH_EXECUTABLES
    return tokens[0] in ADVANCED_SEARCH_EXECUTABLES


@dataclass(frozen=True)
class _FileVersion:
    sha256: str
    content: bytes | None
    revision: tuple[int, ...] = ()


class FileSnapshot(dict[str, _FileVersion | None]):
    # Whether discovery covered the candidate paths. A None value means an
    # individual path was seen but could not be fingerprinted.
    complete: bool = True


def _file_version(path: Path, size: int, *, capture_content: bool,
                  check_active: Callable[[], None] | None) -> _FileVersion | None:
    with path.open("rb") as stream:
        if capture_content:
            content = stream.read(size + 1)
            return _FileVersion(hashlib.sha256(content).hexdigest(), content) if len(content) == size else None
        digest = hashlib.sha256()
        remaining = size
        while remaining:
            if check_active is not None:
                check_active()
            block = stream.read(min(remaining, 65_536))
            if not block:
                return None
            digest.update(block)
            remaining -= len(block)
        if stream.read(1):
            return None
    return _FileVersion(digest.hexdigest(), None)


def _snapshot(root: Path, arguments: dict[str, Any], limit: int, *, source_candidates: bool = False,
              previous_paths: Collection[str] = (), check_active: Callable[[], None] | None = None,
              discovery_deadline: datetime | None = None) -> FileSnapshot:
    """Bounded observation within the worker lock; never execute another tool."""
    import os
    if check_active is not None:
        check_active()
    paths: set[str] = set()
    complete = True
    def collect(value):
        if isinstance(value, dict):
            for key, item in value.items():
                if key in {"path", "file_path", "source", "destination", "src", "dst", "from", "to"} and isinstance(item, str):
                    paths.add(item)
                elif key == "paths" and isinstance(item, list):
                    paths.update(p for p in item if isinstance(p, str))
                elif key in {"writes", "moves", "patches"}:
                    collect(item)
                elif key == "patch" and isinstance(item, str):
                    collect(item)
        elif isinstance(value, list):
            for item in value:
                collect(item)
        elif isinstance(value, str):
            for line in value.splitlines():
                for prefix in ("*** Add File: ", "*** Update File: ", "*** Delete File: ", "*** Move to: "):
                    if line.startswith(prefix):
                        paths.add(line[len(prefix):])
    collect(arguments)
    source_listing = not paths and source_candidates
    if source_listing:
        from mana_agent.tools.repository import checkout_file_candidates

        listing_timeout = 15.0
        if discovery_deadline is not None:
            listing_timeout = min(listing_timeout, (discovery_deadline - datetime.now(timezone.utc)).total_seconds())
            if listing_timeout <= 0:
                raise TimeoutError("Checkout observation deadline expired")
        paths.update(checkout_file_candidates(root, timeout=listing_timeout))
        # The command can change Git's index or ignore rules without deleting a file.
        paths.update(previous_paths)
    if not paths and not source_candidates:
        for directory, dirs, files in os.walk(root, followlinks=False):
            if check_active is not None:
                check_active()
            dirs[:] = [d for d in dirs if d not in {".git", ".mana", "node_modules", "venv", ".venv", "__pycache__"} and not (Path(directory) / d).is_symlink()]
            for name in files:
                paths.add((Path(directory) / name).relative_to(root).as_posix())
                if check_active is None and len(paths) >= 5000:
                    complete = False
                    break
            if not complete:
                break
    snapshot = FileSnapshot()
    snapshot.complete = complete
    content_remaining = limit
    # Native tools already have a deadline and cancellation. Only unguarded
    # callers need a separate byte ceiling for hashing.
    hash_remaining = None if check_active is not None else _MAX_MUTATION_HASH_BYTES
    for path in sorted(paths):
        if check_active is not None:
            check_active()
        target = (root / path).resolve()
        if not target.is_relative_to(root) or any(p in {".git", ".mana"} or p.startswith(".env") for p in Path(path).parts):
            snapshot.complete = False
            continue
        relative = target.relative_to(root).as_posix()
        try:
            info = target.stat()
        except FileNotFoundError:
            continue
        except OSError:
            snapshot[relative] = None
            continue
        if source_listing and S_ISDIR(info.st_mode) and relative not in previous_paths:
            # Git can list a submodule or a nested repository as one directory entry.
            continue
        size = info.st_size
        if not S_ISREG(info.st_mode) or (hash_remaining is not None and size > hash_remaining):
            snapshot[relative] = None
            continue
        if hash_remaining is not None:
            hash_remaining -= size
        try:
            version = _file_version(target, size, capture_content=size <= content_remaining, check_active=check_active)
            if version is not None:
                from mana_agent.repository_evidence.observations import stat_revision

                revision = stat_revision(info)
                version = (replace(version, revision=revision)
                           if stat_revision(target.stat()) == revision else None)
        except (InterruptedError, TimeoutError):
            raise
        except OSError:
            version = None
        snapshot[relative] = version
        if version is not None and version.content is not None:
            content_remaining -= size
    if check_active is not None:
        check_active()
    return snapshot


def _mutations(before: FileSnapshot, after: FileSnapshot, *, partial: bool) -> list[FileMutationEvidence]:
    result = []
    for path in sorted(before.keys() | after.keys()):
        existed, exists = path in before, path in after
        old, new = before.get(path), after.get(path)
        old_digest, new_digest = old.sha256 if old else "", new.sha256 if new else ""
        unknown = (old is None and (existed or not before.complete)
                   or new is None and (exists or not after.complete))
        if not unknown and old_digest == new_digest:
            continue
        old_body, new_body = old.content if old else b"", new.content if new else b""
        binary, diff = True, ""
        if not unknown and old_body is not None and new_body is not None and b"\0" not in old_body and b"\0" not in new_body:
            try:
                old_lines = old_body.decode("utf-8").splitlines(keepends=True)
                new_lines = new_body.decode("utf-8").splitlines(keepends=True)
            except UnicodeDecodeError:
                pass
            else:
                binary = False
                diff = "".join(difflib.unified_diff(old_lines, new_lines,
                    fromfile=f"a/{path}" if existed else "/dev/null", tofile=f"b/{path}" if exists else "/dev/null"))
        result.append(FileMutationEvidence(path=path, operation="delete" if not exists else "create" if not existed else "edit",
            before_sha256=old_digest, after_sha256=new_digest,
            diff=diff, added_lines=sum(line.startswith("+") and not line.startswith("+++") for line in diff.splitlines()),
            removed_lines=sum(line.startswith("-") and not line.startswith("---") for line in diff.splitlines()),
            binary=binary, status="unknown" if unknown else "partial" if partial else "applied"))
    deleted = [item for item in result if item.operation == "delete" and item.status != "unknown"]
    for created in list(result):
        if created.operation != "create" or created.status == "unknown":
            continue
        match = next((item for item in deleted if item.before_sha256 == created.after_sha256), None)
        if match is not None:
            created.operation = "move"
            created.old_path = match.path
            created.before_sha256 = match.before_sha256
            created.diff = f"rename from {match.path}\nrename to {created.path}\n"
            created.added_lines = created.removed_lines = 0
            result.remove(match)
            deleted.remove(match)
    return result
