"""OpenAI Programmatic Tool Calling integration for Mana-Agent.

Enables models to orchestrate registered tools through generated JavaScript
running in OpenAI's hosted isolated V8 sandbox runtime. Client-side tools
are executed locally against the workspace and returned via the documented
Responses API continuation lifecycle.
"""

from __future__ import annotations

import hashlib
import json
import logging
import os
import re
import subprocess
import threading
import time
import uuid
from collections.abc import Callable
from concurrent.futures import FIRST_COMPLETED, Future, wait
from contextvars import ContextVar
from functools import partial
from dataclasses import dataclass, field
from datetime import datetime, timezone
from itertools import islice
from pathlib import Path as FilePath
from typing import Any, Sequence

from mana_agent.coding.evidence_tools import CodingEvidenceTools, INTEGRATE, INVESTIGATE
from mana_agent.coding.live_events import publish_coding_event
from mana_agent.coding.models import AgentEvent, ISOLATED_CHECK_TOOL, WorkspaceContext
from mana_agent.multi_agent.tools.tool_result import PreExecutionRejection, ReadOnlyCommandFailure
from mana_agent.tools.contracts import ToolContract, coding_tool_contracts

logger = logging.getLogger(__name__)
_invocation_mode = ContextVar("coding_tool_invocation_mode", default="direct")
_COORDINATION_TOOLS = frozenset({
    INVESTIGATE, "repo_batch_search", "batch_search_files", "repo_batch_read", "batch_read_files",
    "consult_peer", "analyze_tool_output",
    "approval_request", "request_user_approval", "wait_for_approval",
})


@dataclass(frozen=True)
class _PendingToolResult:
    future: Future
    project: Callable[[], dict[str, Any]]


def operation_fingerprint(tool_name: str, arguments: dict[str, Any]) -> str:
    return hashlib.sha256(json.dumps({"tool": tool_name.replace(".", "_"), "arguments": arguments}, sort_keys=True, default=str).encode()).hexdigest()


def _reject_command(message: str) -> PreExecutionRejection:
    return PreExecutionRejection(ok=False, error_code="TOOL_EXECUTION_ERROR", error=message)


def execute_coding_shell_action(action_runtime, safe_adapter, *, approval_id: str = "",
                                wait_for_approval: bool = True) -> dict[str, Any]:
    """Execute the exact shell action and surface the shared durable approval flow."""
    from mana_agent.services.activity_context import current_activity_context
    from mana_agent.transactional_actions.gateway import ApprovalRequired

    try:
        safe_outcome = action_runtime.execute(safe_adapter, approval_id=approval_id)
    except ApprovalRequired as pending:
        is_test_env = "PYTEST_CURRENT_TEST" in os.environ or "MANA_TESTING" in os.environ
        timeout = float(os.environ.get("MANA_APPROVAL_TIMEOUT", "120.0" if not is_test_env else "0.01"))
        activity = current_activity_context()
        if wait_for_approval and timeout > 0 and not (activity and activity.defer_action_approval):
            from mana_agent.human_inbox import default_human_inbox_service
            from mana_agent.human_inbox.models import InboxStatus
            inbox_service = action_runtime.inbox_service or default_human_inbox_service()
            inbox_item_id = pending.inbox_item_id or pending.action.inbox_item_id
            start_time = time.monotonic()
            poll_interval = 0.25
            while time.monotonic() - start_time < timeout:
                if inbox_item_id:
                    item = inbox_service.repository.get(inbox_item_id)
                    if item is not None and item.status == InboxStatus.APPROVED:
                        grant = action_runtime.grant_for_approved_inbox(pending.action, item)
                        safe_outcome = action_runtime.execute(safe_adapter, approval_id=grant.approval_id)
                        return {
                            "ok": safe_outcome.action.state.value == "committed",
                            **safe_outcome.result,
                            "action_id": safe_outcome.action.action_id,
                        }
                    elif item is not None and item.status in {
                        InboxStatus.DENIED,
                        InboxStatus.CANCELLED,
                        InboxStatus.SUPERSEDED,
                        InboxStatus.EXPIRED,
                    }:
                        return {
                            "ok": False,
                            "approved": False,
                            "status": "denied",
                            "error": f"Command approval {item.status.value}.",
                            "action_id": pending.action.action_id,
                        }
                time.sleep(poll_interval)
        return {"ok": False, "approved": False, "status": "awaiting_approval",
                "permission_required": True, "error": "Command requires human approval.",
                "inbox_item_id": pending.inbox_item_id, "action_id": pending.action.action_id,
                "preview": pending.action.preview.redacted() if pending.action.preview else {}}
    return {"ok": safe_outcome.action.state.value == "committed", **safe_outcome.result,
            "action_id": safe_outcome.action.action_id}


@dataclass(frozen=True)
class ProgrammaticToolCall:
    call_id: str
    tool_name: str
    arguments: dict[str, Any]
    caller_program_id: str | None = None


@dataclass
class ProgrammaticExecutionState:
    task_id: str
    program_id: str | None = None
    program_code: str = ""
    tool_calls_executed: int = 0
    max_tool_calls: int = 50
    changed_files: list[str] = field(default_factory=list)
    commands_run: list[str] = field(default_factory=list)
    errors: list[str] = field(default_factory=list)
    total_tokens: dict[str, int] = field(default_factory=dict)
    verification_results: list[dict[str, Any]] = field(default_factory=list)
    verification_recommendation: dict[str, Any] | None = None
    executed_operations: list[dict[str, Any]] = field(default_factory=list)
    native_continuation: dict[str, Any] | None = None
    native_messages: list[dict[str, Any]] = field(default_factory=list)
    native_pending_calls: list[str] = field(default_factory=list)
    native_recovery: dict[str, Any] = field(default_factory=dict)
    native_model_requests: int = 0
    native_model_wait_ms: int = 0
    native_evidence_elapsed_ms: int = 0
    active: bool = True


class ToolExecutionDispatcher:
    """Dispatches tool calls generated by JS programs to registered local Mana tools."""

    owns_read_cache = True

    @classmethod
    def for_coding_task(cls, *args, task_id: str, **kwargs):
        """Explicit host embedding API; never exposed as a model tool."""
        from mana_agent.multi_agent.registry.agent_registry import AgentRegistry
        from mana_agent.multi_agent.core.types import AgentRole
        dispatcher = cls(*args, task_id=task_id, **kwargs)
        from mana_agent.services.activity_context import current_activity_context
        context = current_activity_context()
        registry = getattr(context, "execution_registry", None) or AgentRegistry()
        owner = registry.resolve_coding_owner(str(getattr(context, "coding_actor_id", "") or ""))
        board = getattr(context, "taskboard", None)
        if board is not None:
            board.assign(task_id, owner.agent_id)
        dispatcher.bind_runtime(registry=registry, actor_id=owner.agent_id, task_id=task_id,
            authorize=getattr(context, "authorize_tool", None), taskboard=board)
        return dispatcher

    def __init__(
        self,
        workspace: WorkspaceContext | None = None,
        *,
        repo_root: str | FilePath | None = None,
        extra_tools: dict[str, Callable[..., Any]] | None = None,
        task_id: str = "",
        model: str = "",
        provider: str = "openai",
        llm: Any = None,
        completed_operations: list[dict[str, Any]] | None = None,
        execution_authority: Any = None,
        cache_enabled: bool = True,
        cache_ttl_seconds: int = 300,
    ) -> None:
        if workspace is not None:
            self.workspace = workspace
            self.repo_root = FilePath(getattr(workspace, "worktree_path", None) or getattr(workspace, "repo_root", ".") or ".").resolve()
        else:
            resolved_path = FilePath(repo_root or ".").resolve()
            self.workspace = WorkspaceContext(
                repository_path=resolved_path,
                worktree_path=resolved_path,
                allow_in_place_write=True,
            )
            self.repo_root = resolved_path
        self.extra_tools = extra_tools or {}
        self.task_id = task_id
        self.model = model
        self.provider = provider
        self.llm = llm
        self.native_tool_workers = None
        self.native_observation_inbox = None
        from mana_agent.repository_evidence.observations import SOURCE_OUTPUT_BYTES
        self.source_output_bytes = SOURCE_OUTPUT_BYTES
        from mana_agent.coding.scheduler import OperationReadCache

        self.read_cache = (
            OperationReadCache(
                ttl_seconds=cache_ttl_seconds,
                workspace_id=str(self.repo_root),
                task_id=task_id,
            )
            if cache_enabled else None
        )
        self._read_locks: dict[str | tuple, threading.Lock] = {}
        self._structural_cache = None
        self._language_server = None
        self.language_servers = {}
        self._structural_lock = threading.Lock()
        self._search_generation = 0
        self._completed_searches: dict[tuple, str] = {}
        self._current_search_results: dict[str, tuple[tuple, dict[str, Any]]] = {}
        self._search_lock = threading.Lock()
        self._coverage_cursor = 0
        self.runner = None
        self.tool_contracts: dict[str, ToolContract] = {}
        self.allowed_tools: frozenset[str] | None = None
        self.evidence_tools: CodingEvidenceTools | None = None
        if execution_authority is not None:
            from mana_agent.multi_agent.agents.tool_runner_agent import ToolRunnerAgent
            self.runner = ToolRunnerAgent(execution_authority)
        self._previous_operation_fingerprints = {
            operation.get("fingerprint") or operation_fingerprint(operation["tool"], operation.get("arguments") or {})
            for operation in (completed_operations or [])
        }
        from mana_agent.tool_runtime.utility import ObservationStore, resolve_utility_mode

        self.utility_mode = resolve_utility_mode()
        binding = f"{task_id or ''}:{self.workspace.repository_path}:{self.workspace.worktree_path}"
        self.utility_observations = ObservationStore(binding=binding)

    def bind_runtime(self, *, registry, actor_id: str, task_id: str, cancel=lambda: False, authorize=None, taskboard=None):
        """Bind only at a host-owned CodingAgent or specialist admission boundary."""
        from mana_agent.tool_runtime.gateway import bind_runner
        from mana_agent.tool_runtime.providers import builtin_tools
        from mana_agent.tool_runtime.registry import ToolRegistration, ToolSnapshot, tool_key

        from mana_agent.coding.adaptive import verification_registration
        from mana_agent.coding.supervision import SUBMIT_CODING_FOLLOWUP

        registrations = {tool_key(item.name): item for item in builtin_tools().list(surface="coding")}
        if SUBMIT_CODING_FOLLOWUP not in self.extra_tools:
            registrations.pop(SUBMIT_CODING_FOLLOWUP, None)
        if self.evidence_tools is not None:
            if self.evidence_tools.realtime:
                for name in (INTEGRATE, "repository_evidence_get", "repository_evidence_query"):
                    registrations.pop(name, None)
            for name in self.evidence_tools.definitions:
                registrations[name] = self.evidence_tools.registration(name)
        for name, implementation in self.extra_tools.items():
            name = tool_key(name)
            declared = getattr(implementation, "tool_registration", None)
            registered = builtin_tools().resolve(name)
            if declared is not None and tool_key(declared.name) == name:
                snapshot_verifier = (name == ISOLATED_CHECK_TOOL and self.workspace.sandbox == "readOnly"
                                     and declared is verification_registration(read_only=True))
                if name in registrations and declared is not registered and not snapshot_verifier:
                    raise ValueError(f"An assignment extension cannot replace registered tool {name!r}")
                registrations[name] = declared
                continue
            contract = getattr(implementation, "tool_contract", None)
            if name in registrations:
                canonical = registrations[name]
                if (contract is None or tool_key(contract.name) != name
                        or (contract.required_capability, contract.effect, contract.repository_operation)
                        != (canonical.capability, canonical.effect, canonical.repository)):
                    raise ValueError(f"An assignment extension cannot replace registered tool {name!r}")
                # A trusted host can supply the implementation for an existing
                # definition. The published schema and execution policy still apply.
                continue
            if contract is not None and tool_key(contract.name) == name:
                registrations[name] = ToolRegistration(
                    name=name, description=contract.description, provider="coding", category="verify",
                    capability=contract.required_capability, effect=contract.effect,
                    schema=contract.input_schema, output=contract.output_schema, error=contract.error_format,
                    repository=contract.repository_operation, revision=f"1-{contract.effect}",
                )
        ToolSnapshot.build(0, registrations.values())
        if registry.agents[actor_id].role.value != "coding":
            registrations = {name: item for name, item in registrations.items() if not item.repository}
        contracts = {name: item.contract() for name, item in registrations.items() if item.policy() is not None}
        schemas = {}
        for name, contract in contracts.items():
            schemas[name] = dict(contract.input_schema)
            if name in {"shell", "run_command", "run_script_once"}:
                schemas[name]["properties"] = {
                    **schemas[name].get("properties", {}),
                    "cmd": {"type": "string"},
                    "command": {"type": "string"},
                    "script": {"type": "string"},
                    "action": {"type": "object"},
                    "commands": {"type": "array", "items": {"type": "string"}},
                    "action_approval_id": {"type": "string"},
                    "cwd": {"type": "string"},
                    "timeout": {"type": "number"},
                    "timeout_ms": {"type": "number"},
                    "expected_outputs": {"type": "array", "items": {"type": "string"}},
                    "reason": {"type": "string"},
                    "summary": {"type": "string"},
                    "description": {"type": "string"},
                    "args": {"type": "object"},
                    "arguments": {"type": "object"},
                    "env": {"type": "object"},
                    "environment": {"type": "object"},
                }
                schemas[name].pop("required", None)
            elif name == "navigate_symbol":
                schemas[name]["properties"] = {**schemas[name].get("properties", {}),
                                                "action_approval_id": {"type": "string"}}
            elif name == "approval_request":
                schemas[name]["properties"] = {
                    **schemas[name].get("properties", {}),
                    "workspace_root": {"type": "string"},
                    "repo_path": {"type": "string"},
                    "cwd": {"type": "string"},
                }
        self.tool_contracts = contracts
        from mana_agent.config.settings import Settings
        settings = Settings()
        self._structural_cache_files = settings.mana_structural_cache_files
        self.language_servers = settings.mana_language_servers
        self.runner = bind_runner(registry=registry, actor_id=actor_id, task_id=task_id,
            workspace=self.workspace, registrations={name: registrations[name] for name in contracts},
            schemas=schemas, cancel=cancel, authorize=authorize, taskboard=taskboard,
            runner_options={"trace_limit": settings.mana_execution_trace_max_bytes,
                            "retention_days": settings.mana_context_artifact_retention_days,
                            "workspace_id": "coding:" + hashlib.sha256(os.fsencode(self.repo_root)).hexdigest()})
        return self.runner

    def is_tool_allowed(self, tool_name: str) -> bool:
        name = tool_name.replace(".", "_")
        if self.allowed_tools is not None and name not in self.allowed_tools:
            return False
        if self.runner is None or name not in self.runner.authority.policies:
            return False
        policy = self.runner.authority.policies[name]
        if name == "context_read_artifact":
            context = self.runner.authority.activity
            if context is None or not context.conversation_id or not context.repository_id:
                return False
        return self.workspace.sandbox != "readOnly" or policy.effect == "read_only"

    def eligible_tool_names(self) -> tuple[str, ...]:
        return tuple(name for name in self.tool_contracts if self.is_tool_allowed(name))

    def invalidate_searches(self) -> None:
        with self._search_lock:
            self._search_generation += 1
            self._completed_searches.clear()
            self._current_search_results.clear()
        try:
            from mana_agent.coding.read_share import invalidate_worktree
            invalidate_worktree(str(self.repo_root))
        except Exception:
            pass

    def can_use_language_server(self) -> bool:
        return bool(self.language_servers and self.workspace.sandbox == "workspaceWrite"
                    and self.is_tool_allowed("run_command") and self.runner.authority.authorize is not None)

    def close(self) -> None:
        if self._language_server is not None:
            self._language_server.close()

    def reset_repository_context(self) -> None:
        self.invalidate_searches()
        if self.read_cache is not None:
            self.read_cache.clear()
        self.close()
        if self._structural_cache is not None:
            self._structural_cache.clear()

    def scheduling_revision(self, tool_name: str, arguments: dict[str, Any]) -> str:
        if (tool_name != "read_file" or tool_name in self.extra_tools
                or not self.runner or not self.runner.authority.activity
                or getattr(self, "count_admitted_tools", False)):
            return ""
        from mana_agent.tools.repository import selected_file_versions

        versions = selected_file_versions(self.repo_root, [arguments.get("path")])
        return operation_fingerprint(tool_name, {
            "versions": versions, "source_output_bytes": self.source_output_bytes,
        }) if versions else ""

    def dispatch_selected(self, node, **cache) -> dict[str, Any]:
        caller = node.caller if isinstance(node.caller, dict) else {}
        mode = "programmatic" if caller.get("caller_id") or caller.get("call_id") else "direct"
        token = _invocation_mode.set(mode)
        try:
            return self.dispatch(node.tool_name, node.arguments, call_id=node.call_id, **cache)
        finally:
            _invocation_mode.reset(token)

    def publish_undispatched(self, name: str, call_id: str, result: dict) -> None:
        """Publish a host decision without manufacturing a ToolRunner execution receipt."""
        from mana_agent.coding.runtime_observations import observation_grant
        from mana_agent.multi_agent.communication.broadcast import BroadcastEvent, BroadcastScope

        activity = self.runner.authority.activity
        if activity is None or activity.broadcast_hub is None or not activity.root_task_id:
            return
        hub = activity.broadcast_hub
        reason = result.get("error_code")
        if reason not in {"DEPENDENCY_FAILED", "WAITING_FOR_APPROVAL", "CANCELLED", "TOOL_GROUP_TIMEOUT",
                          "SCOPED_EVIDENCE_REQUIRED", "INVALID_TOOL_DEPENDENCIES", "TOOL_NOT_AUTHORIZED",
                          "TOOL_NOT_OFFERED", "SELECTION_CONTEXT_CHANGED", "BUDGET_EXCEEDED",
                          "MAIN_REVIEW", "MAIN_REVIEW_UNAVAILABLE"}:
            reason = "SELECTION_REJECTED"
        status = "skipped" if reason == "DEPENDENCY_FAILED" else "blocked" if reason == "WAITING_FOR_APPROVAL" else (
            "cancelled" if reason in {"CANCELLED", "TOOL_GROUP_TIMEOUT"} else "rejected"
        )
        with activity.publication():
            hub.publish(BroadcastEvent(
                event_id=f"tool-not-dispatched:{activity.task_id}:{activity.attempt_generation}:{call_id}",
                producer="coding", task_id=activity.task_id, attempt_id=activity.attempt_id,
                attempt_generation=activity.attempt_generation, owner=self.runner.authority.actor_id,
                scope=BroadcastScope(hub.workspace_id, activity.root_task_id, assignment_id=activity.task_id),
                sequence=0, topic="tool.result", event_type="tool.not_dispatched", priority="terminal",
                correlation_id=call_id, causation_id=call_id, revision="", payload_ref="", status=status,
                required_grant=observation_grant(activity.root_task_id),
                payload={"tool": name if name in self.tool_contracts else "", "executed": 0, "reason": reason,
                         "parent_task_id": activity.parent_task_id},
            ))

    def _exact_search_sources(self, key: tuple) -> tuple:
        """A directory's matching files do not attest to the rest of its search scope."""
        from mana_agent.coding.runtime_observations import observation_input_versions

        paths = key[1] if key[0] == "repo_search" else None
        registration = self.runner.authority.registrations.get("repo_search")
        if not paths or not registration:
            return ()
        versions = observation_input_versions(self.repo_root, registration, {"paths": list(paths)},
                                              repository_root=self.workspace.repository_path)
        return tuple(sorted(versions.items())) if versions else ()

    def dispatch(self, tool_name: str, arguments: dict[str, Any], *, call_id: str = "",
                 _cached_result: dict[str, Any] | None = None, _cached_source_revision: str = "",
                 approval_id: str = "", _defer: bool = False,
                 _timeout: float | None = None) -> dict[str, Any] | _PendingToolResult:
        """Submit exactly one selected operation to the deterministic worker."""
        from mana_agent.multi_agent.agents.tool_runner_agent import ExecutionAuthorityError
        name = str(tool_name or "").replace(".", "_")
        if self.runner is None:
            return {"ok": False, "error_code": "EXECUTION_AUTHORITY_REQUIRED", "error": "Tool execution requires a host-bound specialist task."}
        policy = self.runner.authority.policies.get(name)
        if self.allowed_tools is not None and name not in self.allowed_tools:
            return {"ok": False, "error_code": "TOOL_NOT_AUTHORIZED", "error": "Tool is unavailable in this assignment"}
        if policy is None:
            return {"ok": False, "error_code": "UNKNOWN_TOOL", "error": f"Tool has no registered execution capability: {tool_name}"}
        if (approval_id and name != ISOLATED_CHECK_TOOL
                and "action_approval_id" not in self.runner.authority.schemas[name].get("properties", {})):
            return {"ok": False, "error_code": "UNSUPPORTED_OPERATION", "error": "This tool cannot resume an exact action grant."}
        if (policy.effect != "read_only" and name != ISOLATED_CHECK_TOOL
                and operation_fingerprint(tool_name, arguments) in self._previous_operation_fingerprints):
            return {"ok": False, "error_code": "RECOVERY_RECONCILIATION_REQUIRED",
                    "error": "Reconcile the completed operation instead of replaying its side effect."}
        cid = call_id or uuid.uuid4().hex
        charge = getattr(self, "charge_tool", None) if not approval_id and name != INVESTIGATE else None
        count_admitted = getattr(self, "count_admitted_tools", False)

        def execute_once(selected_arguments):
            if approval_id:
                selected_arguments["action_approval_id"] = approval_id
            if (_cached_result is not None and policy.effect == "read_only"
                    and (not _cached_source_revision
                         or _cached_source_revision == self.scheduling_revision(name, selected_arguments))):
                from mana_agent.multi_agent.agents.tool_runner_agent import current_operation
                from mana_agent.repository_evidence.observations import source_snapshot

                snapshot = None
                try:
                    if _cached_source_revision:
                        snapshot = source_snapshot(self.repo_root, selected_arguments["path"])
                    current = snapshot is None or _cached_result.get("sha256") == snapshot.digest
                except (OSError, ValueError):
                    current = False
                if current:
                    # ToolRunner admits this selection and issues its own receipt.
                    cached = {key: value for key, value in _cached_result.items() if key not in {
                        "execution", "mutations", "artifact_ref", "repository_evidence_refs", "retained_detail_identity",
                    }} | {"cache_hit": True, "reused": True}
                    if snapshot is not None:
                        operation = current_operation()
                        if operation is not None:
                            operation.source_snapshots[snapshot.path] = snapshot
                        cached["source_revision"] = list(snapshot.revision)
                    if isinstance(cached.get("source_evidence"), dict) and isinstance(cached.get("content"), str):
                        cached["source_evidence"] = {**cached["source_evidence"], "excerpt": cached["content"][:12000]}
                    return cached
            if self.evidence_tools is not None and name in self.evidence_tools.definitions:
                try:
                    return self.evidence_tools.invoke(name, selected_arguments, call_id=cid)
                except (ValueError, PermissionError) as exc:
                    return {"ok": False, "error_code": "EVIDENCE_SELECTION_REJECTED", "error": str(exc)}
            for candidate in (tool_name, name):
                if candidate in self.extra_tools:
                    value = self.extra_tools[candidate](**selected_arguments)
                    return value if isinstance(value, dict) else {"ok": True, "result": value}
            if name in {"shell", "run_command", "run_script_once"}:
                selected_arguments["_mana_call_id"] = cid
            try:
                return self._execute_builtin_tool(name, selected_arguments)
            except (InterruptedError, TimeoutError, subprocess.TimeoutExpired):
                raise
            except PermissionError as exc:
                return {"ok": False, "error": str(exc), "error_code": "PERMISSION_DENIED"}
            except Exception as exc:
                return {"ok": False, "error": str(exc), "error_code": "TOOL_EXECUTION_ERROR"}

        def execute(selected_arguments):
            if count_admitted and callable(charge):
                charge()
            if policy.effect != "read_only" or _cached_source_revision:
                if name in {"shell", "run_command", "run_script_once"}:
                    from mana_agent.coding.scheduler import host_read_only_command
                    if host_read_only_command(name, selected_arguments):
                        reused_shell = self._reuse_shell_source(selected_arguments)
                        if reused_shell is not None:
                            return reused_shell
                return execute_once(selected_arguments)
            if name in self.extra_tools or tool_name in self.extra_tools:
                return execute_once(selected_arguments)
            if name in {"git_status", "git_diff", "git_branch", "git_log", "git_show"}:
                activity = self.runner.authority.activity
                if activity and activity.broadcast_hub and self.native_tool_workers is not None:
                    return execute_once(selected_arguments)
                from mana_agent.coding.read_share import GIT_DIFF, GIT_HISTORY, STAGED, WORKING_TREE, cache_for
                from mana_agent.multi_agent.tools.git_tools import git_read_revision

                revision = git_read_revision(self.repo_root)
                if not revision:
                    return execute_once(selected_arguments)
                view = {"git_log": GIT_HISTORY, "git_show": GIT_HISTORY, "git_diff": (
                    STAGED if selected_arguments.get("staged") else GIT_DIFF
                )}.get(name, WORKING_TREE)
                cache = cache_for(str(self.repo_root))
                key = cache.key(
                    name=name, arguments=selected_arguments, scope=str(selected_arguments.get("path") or "."),
                    authorization=self._authorization_id(), worktree=str(self.repo_root), revision=revision,
                    source_view=view, conversation_id=self._conversation_id(),
                )
                # Worktree changes can occur without an index update. Join only
                # concurrently requested identical reads, never a previous turn.
                return cache.reuse_or_run(key, lambda: execute_once(selected_arguments), retain=False)
            if name in {"shell", "run_command", "run_script_once"}:
                reused_shell = self._reuse_shell_source(selected_arguments)
                if reused_shell is not None:
                    return reused_shell
            from mana_agent.tools.repository_search import search_selection_key

            search_key = search_selection_key(name, selected_arguments)
            if search_key is not None:
                from mana_agent.coding.adaptive_progress import action_identity

                semantic_key = ("semantic", action_identity(name, selected_arguments))
                with self._read_locks.setdefault(semantic_key, threading.Lock()):
                    if count_admitted:
                        from mana_agent.coding.read_share import SEARCH, cache_for

                        versions = self._exact_search_sources(search_key)
                        identity = operation_fingerprint(name, selected_arguments)
                        with self._search_lock:
                            generation = self._search_generation
                            prior = self._current_search_results.get(identity)
                            if versions and prior and versions == prior[0]:
                                return {**prior[1], "cache_hit": True, "reused": True}
                        if versions:
                            shared = cache_for(str(self.repo_root))
                            key = shared.key(
                                name=name, arguments=selected_arguments, scope=",".join(path for path, _ in versions),
                                authorization=self._authorization_id(), worktree=str(self.repo_root),
                                revision=str(versions), source_view=SEARCH, conversation_id=self._conversation_id(),
                                paths=(path for path, _ in versions),
                            )

                            def execute_current_search():
                                result = execute_once(selected_arguments)
                                if versions != self._exact_search_sources(search_key):
                                    return {"ok": False, "stale": True, "error_code": "STALE_SOURCE_OBSERVATION",
                                            "error": "The selected source changed during the search."}
                                return result

                            # Bounded directory receipts are retained by ToolQueue only after
                            # it has checked exhaustive coverage and final source versions.
                            result = shared.reuse_or_run(key, execute_current_search,
                                                         retain=not any(path == "@scope" for path, _ in versions))
                        else:
                            result = execute_once(selected_arguments)
                        if (versions and result.get("ok") and not result.get("truncated")
                                and result.get("search_status") in {"matches", "no_matches"}
                                and (result.get("search_status") != "no_matches"
                                     or not any(path == "@scope" for path, _ in versions)
                                     or result.get("exhaustive") is True)
                                and versions == self._exact_search_sources(search_key)):
                            with self._search_lock:
                                if generation == self._search_generation:
                                    self._current_search_results.pop(identity, None)
                                    self._current_search_results[identity] = (versions, result)
                                    if len(self._current_search_results) > 64:
                                        del self._current_search_results[next(iter(self._current_search_results))]
                        return result
                    with self._search_lock:
                        generation = self._search_generation
                        previous = self._completed_searches.get(semantic_key) or self._completed_searches.get(search_key)
                    if previous is not None:
                        return {"ok": False, "search_status": "repeated_search",
                                "error_code": "REPEATED_SEARCH",
                                "error": f"Equivalent search already ran ({previous}). Use its result, change scope "
                                         "or query, or read a relevant file directly."}
                    result = execute_once(selected_arguments)
                    rows = result.get("results") or [result]
                    successful = result.get("ok") and all(row.get("ok") and row.get("search_status") in {
                        "matches", "no_matches", "output_limited",
                    } for row in rows)
                    if successful:
                        status = result.get("search_status") or "batch completed"
                        with self._search_lock:
                            if self._search_generation == generation:
                                self._completed_searches[search_key] = status
                                if not any(row.get("truncated") or row.get("search_status") == "output_limited" for row in rows):
                                    self._completed_searches[semantic_key] = status
                    return result
            if name in {"read_file", "repo_batch_read", "batch_read_files", "read_symbol",
                        "context_read_artifact", "retrieve_repository_evidence", "find_symbols",
                        "navigate_symbol", "call_graph"}:
                return self._reuse_source_operation(name, selected_arguments, execute_once)
            if self.read_cache is None:
                return execute_once(selected_arguments)
            return execute_once(selected_arguments)
        def project(obtain_result):
            try:
                return self._project_dispatch_result(obtain_result(), name, arguments, policy.effect)
            except (ExecutionAuthorityError, ValueError) as exc:
                return self._dispatch_error(exc)

        try:
            from mana_agent.tool_runtime.gateway import invoke_admitted, schedule_admitted

            if not count_admitted and callable(charge):
                charge()
            scheduling = self.native_tool_workers is not None and name not in _COORDINATION_TOOLS
            options = {"call_id": cid, "decision_id": cid,
                       "timeout_seconds": _timeout if _timeout is not None else float(arguments.get("timeout") or 120),
                       "invocation_mode": _invocation_mode.get()}
            if not scheduling:
                if _defer:
                    raise ValueError("Batch children require deterministic worker admission")
                return project(lambda: invoke_admitted(self.runner, name, arguments, execute, **options))
            registration = self.runner.authority.registrations.get(name)
            if ((name not in self.extra_tools or registration and registration.observation_input_fields)
                    and not _cached_result and not _cached_source_revision):
                options["read_output_bytes"] = self.source_output_bytes
                if count_admitted and callable(charge):
                    options["charge_join"] = charge
            if _defer:
                future = schedule_admitted(self.native_tool_workers, self.runner, name, arguments, execute,
                                           defer=True, **options)
                return _PendingToolResult(future, partial(project, future.result))
            return project(lambda: schedule_admitted(
                self.native_tool_workers, self.runner, name, arguments, execute, **options,
            ))
        except (ExecutionAuthorityError, ValueError) as exc:
            return self._dispatch_error(exc)

    def _dispatch_error(self, exc: Exception) -> dict[str, Any]:
        code = "SANDBOX_VIOLATION" if self.workspace.sandbox == "readOnly" else "EXECUTION_AUTHORITY_REJECTED"
        return {"ok": False, "error_code": code, "error": str(exc)}

    def _project_dispatch_result(self, result, name, arguments, effect) -> dict[str, Any]:
        from mana_agent.multi_agent.agents.tool_runner_agent import model_result

        if effect == "mutation" or result.mutations:
            self.invalidate_searches()
            self.utility_observations.reset(mutated=True)
        if result.mutations:
            changed = [path for mutation in result.mutations for path in (mutation.path, mutation.old_path) if path]
            try:
                from mana_agent.coding.read_share import invalidate_worktree
                invalidate_worktree(str(self.repo_root), None if any(
                    mutation.status == "unknown" for mutation in result.mutations) else changed)
            except Exception:
                pass
        if self.read_cache is not None and result.mutations:
            if any(mutation.status == "unknown" for mutation in result.mutations):
                self.read_cache.clear()
            else:
                self.read_cache.invalidate_paths({
                    path for mutation in result.mutations for path in (mutation.path, mutation.old_path) if path
                })
        if self._structural_cache is not None and result.mutations:
            if any(mutation.status == "unknown" for mutation in result.mutations):
                self._structural_cache.clear()
            else:
                self._structural_cache.invalidate({
                    path for mutation in result.mutations for path in (mutation.path, mutation.old_path) if path
                })
        compact = getattr(self, "compact_results", False)
        observation = model_result(result, self.runner.authority, compact=compact)
        from mana_agent.repository_evidence.observations import exact_source_rows

        registration = self.runner.authority.registrations.get(name)
        for row in exact_source_rows(name, result.result):
            if self.read_cache is not None:
                self.read_cache.remember_source(row)
            self._remember_shared_source(row, tool_name=name, observation=observation, producer_request={
                "task_id": result.task_id, "attempt_id": result.attempt_id, "attempt_generation": result.attempt_generation,
                "tool_name": result.tool_name, "requested_by_agent_id": result.requested_by_agent_id,
                "tool_identity": registration.identity if registration else "",
                "registration_revision": registration.revision if registration else "",
            })
        if (compact and name == "repo_search" and str(arguments.get("query", "")).isidentifier()
                and not arguments.get("regex") and len(observation.get("matches") or ()) > 1
                and self.is_tool_allowed("find_symbols")):
            observation["navigation_hint"] = (
                "These are text occurrences. For a declaration, use find_symbols in a matching file or "
                "package. Use read_symbol with the qualified name to read only its body."
            )
        if self.utility_mode != "disabled":
            try:
                from mana_agent.tool_runtime.utility import observation_from_receipt

                payload = observation if isinstance(observation, dict) else {}
                self.utility_observations.observe(observation_from_receipt(name, arguments, payload))
            except Exception:
                pass
        return observation

    def settle_children(self, calls, *, deadline: float | None = None, max_pending: int | None = None):
        """Admit each selected child, then observe completion in settlement order."""
        from mana_agent.multi_agent.agents.tool_runner_agent import current_operation

        parent = current_operation()
        if parent and parent.request.deadline:
            parent_end = time.monotonic() + (parent.request.deadline - datetime.now(timezone.utc)).total_seconds()
            deadline = min(deadline, parent_end) if deadline is not None else parent_end
        items = iter(enumerate(calls))
        pending = {}
        exhausted = False
        queue_limit = max(1, min(max_pending if max_pending is not None else 100, 100))
        try:
            while not exhausted or pending:
                while not exhausted and len(pending) < queue_limit:
                    item = next(items, None)
                    if item is None:
                        exhausted = True
                        break
                    index, (name, arguments, call_id) = item
                    remaining = deadline - time.monotonic() if deadline is not None else None
                    if remaining is not None and remaining <= 0:
                        yield index, {"ok": False, "error_code": "BATCH_DEADLINE_EXCEEDED", "executed": 0}
                        continue
                    child = self.dispatch(name, arguments, call_id=call_id, _defer=True, _timeout=remaining)
                    if isinstance(child, _PendingToolResult):
                        pending[child.future] = (index, child.project)
                    else:
                        yield index, child
                if pending:
                    completed, _ = wait(pending, return_when=FIRST_COMPLETED)
                    for future in completed:
                        index, project = pending.pop(future)
                        yield index, project()
        finally:
            wait(pending)

    def execute_tool(self, tool_name: str, arguments: dict[str, Any]) -> dict[str, Any]:
        """Execute a tool locally and return a JSON-serializable dict (alias for dispatch)."""
        return self.dispatch(tool_name, arguments)

    def _authorization_scope(self) -> tuple[str, ...]:
        runner = self.runner
        if runner is None or runner.authority.taskboard is None:
            return ()
        try:
            task = runner.authority.taskboard.get_task(self.task_id)
        except Exception:
            return ()
        return tuple((getattr(task, "coding_assignment", None) or {}).get("allowed_scope") or ())

    def _conversation_id(self) -> str:
        activity = getattr(getattr(self.runner, "authority", None), "activity", None)
        return str(getattr(activity, "conversation_id", "") or "")

    def _authorization_id(self) -> str:
        from mana_agent.coding.read_share import authorization_identity

        activity = getattr(getattr(self.runner, "authority", None), "activity", None)
        return authorization_identity(
            worktree=str(self.repo_root), sandbox=str(self.workspace.sandbox or ""),
            scope=self._authorization_scope(), conversation_id=self._conversation_id(),
            root_task_id=getattr(activity, "root_task_id", "") or self.task_id,
        )

    def _source_identity(self, path: str, *, source_view: str = "working_tree"):
        from mana_agent.coding.read_share import SourceIdentity
        from mana_agent.workspaces.paths import repository_id_for_path

        return SourceIdentity(
            workspace=str(self.workspace.repository_path),
            repository=repository_id_for_path(self.workspace.repository_path),
            worktree=str(self.repo_root), path=path, source_view=source_view,
            authorization=self._authorization_id(), conversation_id=self._conversation_id(),
        )

    def _coverage_index(self):
        from mana_agent.coding.read_share import coverage_for
        return coverage_for(str(self.repo_root), self._conversation_id())

    def _current_coverage_producer(self, request, *, path):
        from mana_agent.coding.read_share import path_authorized
        from mana_agent.coding.runtime_observations import observation_registration

        activity = getattr(getattr(self.runner, "authority", None), "activity", None)
        if activity is None or activity.supervisor is None:
            return True
        if not request:
            return False
        name = request["tool_name"]
        authority = self.runner.authority
        own = request["task_id"] == activity.task_id
        registration = (authority.registrations.get(name) if own or not request.get("registration_revision")
                        else observation_registration(name, request))
        if (registration is None or request.get("tool_identity") != registration.identity
                or request.get("registration_revision") != registration.revision):
            return False
        if authority.taskboard is None:
            # An execution with only a Supervisor can reuse its own receipt
            # within the same live operation authority.
            from mana_agent.execution_supervisor.errors import StaleLeaseError
            from mana_agent.multi_agent.agents.tool_runner_agent import current_operation

            operation = current_operation()
            actor = authority.registry.agents.get(authority.actor_id)
            if (not own or operation is None or operation.authority is not authority
                    or request.get("requested_by_agent_id") != authority.actor_id
                    or request.get("attempt_id") != activity.attempt_id
                    or request.get("attempt_generation") != activity.attempt_generation
                    or not self.is_tool_allowed(name)
                    or actor is None or actor.allowed_tools and name not in actor.allowed_tools):
                return False
            try:
                operation.validate_live()
            except (StaleLeaseError, KeyError, ValueError, PermissionError, InterruptedError, TimeoutError):
                return False
            return True
        task = authority.taskboard.store.repository.get_task_or_none(request["task_id"])
        if task is None or not path_authorized(path, (task.coding_assignment or {}).get("allowed_scope")
                                              or task.investigation_scope):
            return False
        if not own:
            return self.runner.producer_observation_is_current(request)
        return (self.is_tool_allowed(name) and name not in task.forbidden_tools
                and (not task.allowed_tools or name in task.allowed_tools)
                and request["requested_by_agent_id"] == authority.actor_id
                and self.runner.observation_authority_is_current())

    def _retained_rows(self, path: str) -> tuple[dict, ...]:
        from mana_agent.coding.read_share import path_authorized

        if not path_authorized(path, self._authorization_scope()):
            return ()
        rows = []
        if self.read_cache is not None:
            rows.extend(self.read_cache.source_ranges(path))
        identity = self._source_identity(path)
        rows.extend(self._coverage_index().retained_rows(identity, validate_origin=lambda origin: self._current_coverage_producer(origin, path=path)))
        return tuple(rows)

    def _cached_snapshot(self, path: str):
        from mana_agent.repository_evidence.observations import source_revision

        if self.read_cache is not None:
            cached = self.read_cache.get("source_snapshot", {"path": path})
            if cached and cached.get("snapshot") is not None:
                return cached["snapshot"]
        try:
            revision = source_revision(self.repo_root, path)
        except (OSError, ValueError):
            return None
        activity = getattr(getattr(self.runner, "authority", None), "activity", None)
        if activity is not None and activity.supervisor is not None:
            # Managed cross-assignment snapshots go through the source claim
            # so a follower can revalidate the producer before using bytes.
            return None
        return self._coverage_index().current_snapshot(self._source_identity(path), tuple(revision))

    def _ingest_coverage_deltas(self) -> None:
        from mana_agent.coding.read_share import path_authorized
        from mana_agent.multi_agent.communication.broadcast import BroadcastScope, existing_hub

        activity = getattr(getattr(self.runner, "authority", None), "activity", None)
        root_task_id = str(getattr(activity, "root_task_id", "") or self.task_id or "")
        if not root_task_id:
            return
        try:
            # Coverage ingest must not register a repository or walk the checkout.
            # Localized reads stay on the selected file unless a hub already exists.
            hub = existing_hub(self.repo_root)
            if hub is None:
                return
            snapshot = hub.snapshot(BroadcastScope(hub.workspace_id, root_task_id), after=self._coverage_cursor)
        except Exception:
            return
        self._coverage_cursor = int(snapshot.get("cursor") or self._coverage_cursor)
        index = self._coverage_index()
        authorization = self._authorization_id()
        for event in snapshot.get("events") or ():
            if event.get("event_type") != "coding.source_coverage":
                continue
            payload = event.get("payload") if isinstance(event.get("payload"), dict) else {}
            path = str(payload.get("path") or "")
            if payload.get("worktree") and payload.get("worktree") != str(self.repo_root):
                continue
            if not path or not path_authorized(path, self._authorization_scope()):
                continue
            scope = str(payload.get("authorization_scope") or "")
            if scope and scope != authorization:
                continue
            index.note_delta({**payload, "worktree": str(self.repo_root), "authorization_scope": authorization})

    def _remember_shared_source(self, row: dict, *, tool_name: str, observation: dict | None = None,
                                publish: bool = True, producer_request=None) -> None:
        from mana_agent.coding.read_share import SourceObservation, WORKING_TREE, path_authorized
        from mana_agent.repository_evidence.observations import source_byte_boundaries, source_revision

        stamp = row.get("source_evidence") if isinstance(row, dict) else None
        if not isinstance(stamp, dict):
            return
        path = stamp.get("path") or row.get("path")
        if not isinstance(path, str) or not path_authorized(path, self._authorization_scope()):
            return
        digest = stamp.get("sha256") or row.get("sha256")
        revision = row.get("source_revision")
        content = row.get("content")
        start, end = stamp.get("start_line"), stamp.get("end_line")
        if (not isinstance(digest, str) or len(digest) != 64 or not isinstance(content, str)
                or not isinstance(revision, (list, tuple)) or len(revision) != 5):
            return
        try:
            if tuple(revision) != source_revision(self.repo_root, path):
                return
        except (OSError, ValueError):
            return
        empty = row.get("complete") is True and row.get("total_lines") == 0 and content == ""
        if empty:
            start, end = 1, 0
        elif type(start) is not int or type(end) is not int or start < 1 or end < start:
            return
        identity = self._source_identity(path, source_view=WORKING_TREE)
        observation_id = ""
        artifact_ref = ""
        if isinstance(observation, dict):
            artifact_ref = str(observation.get("artifact_ref") or "")
            execution = observation.get("execution") if isinstance(observation.get("execution"), dict) else {}
            observation_id = str(execution.get("operation_id") or observation.get("operation_id") or "")
        boundaries = source_byte_boundaries({**row, "start_line": start, "end_line": end})
        stored = SourceObservation(
            identity=identity, digest=digest, revision=tuple(int(value) for value in revision),
            start_line=int(start or 1), end_line=int(end or 0), content=content,
            complete=bool(row.get("complete")), truncated=bool(row.get("truncated")),
            total_lines=int(row.get("total_lines") or (end or 0)),
            producer=str(getattr(getattr(self.runner, "authority", None), "actor_id", "") or tool_name),
            observation_id=observation_id, artifact_ref=artifact_ref, bytes_read=row.get("bytes_read"),
            byte_range=(boundaries[start], boundaries[end + 1]) if boundaries else None,
            producer_request=producer_request,
        )
        index = self._coverage_index()
        generation = index.generation
        index.remember(stored)
        try:
            from mana_agent.multi_agent.agents.tool_runner_agent import current_operation
            operation = current_operation()
            snapshot = operation.source_snapshots.get(path) if operation is not None else None
            if snapshot is None and self.read_cache is not None:
                cached = self.read_cache.get("source_snapshot", {"path": path})
                snapshot = cached.get("snapshot") if cached else None
            if snapshot is not None:
                index.remember_snapshot(identity, snapshot)
        except Exception:
            pass
        if index.generation != generation:
            index.invalidate(worktree=str(self.repo_root), paths=[path])
            return
        symbol = stamp.get("symbol") or row.get("symbol")
        if isinstance(symbol, str) and symbol and not empty:
            index.remember_symbol(identity, symbol, stored.start_line, stored.end_line)
        if not publish:
            return
        try:
            from mana_agent.multi_agent.communication.broadcast import publish_board_change
            activity = getattr(getattr(self.runner, "authority", None), "activity", None)
            root_task_id = str(getattr(activity, "root_task_id", "") or self.task_id or "internal-coding")
            publish_board_change(
                root=self.repo_root, producer="coding", topic="coding",
                event_type="coding.source_coverage", task_id=self.task_id or "internal-coding",
                root_task_id=root_task_id,
                payload=index.publish_delta(stored), revision=digest, discover_workspace=False,
            )
        except Exception:
            pass

    def _reuse_source_operation(self, name: str, arguments: dict, execute_once):
        from mana_agent.coding.read_share import cache_for, path_authorized
        from mana_agent.repository_evidence.observations import bind_source_reuse, reset_source_reuse
        from mana_agent.tools.repository import selected_file_versions

        if name == "read_file":
            paths = [arguments.get("path")]
        elif name in {"repo_batch_read", "batch_read_files"}:
            paths = [item.get("path") if isinstance(item, dict) else item for item in arguments.get("files", [])]
        elif name == "read_symbol":
            paths = [arguments.get("path")] if arguments.get("path") else []
        elif name in {"find_symbols", "navigate_symbol", "call_graph", "retrieve_repository_evidence"}:
            selected = arguments.get("paths") or ([arguments["path"]] if arguments.get("path") else [])
            paths = [item.get("path") if isinstance(item, dict) else item for item in selected]
        else:
            paths = [arguments.get("path")] if arguments.get("path") else []
        paths = [str(path) for path in paths if path]
        if any(not path_authorized(path, self._authorization_scope()) for path in paths):
            return execute_once(arguments)
        self._ingest_coverage_deltas()
        tokens = bind_source_reuse(retained=self._retained_rows, snapshot=self._cached_snapshot)
        try:
            if name == "context_read_artifact" and arguments.get("path"):
                reused = self._reuse_retained_artifact(arguments)
                if reused is not None:
                    return reused
            version = selected_file_versions(self.repo_root, paths) if paths else None
            if version is None:
                return execute_once(arguments)
            shared = cache_for(str(self.repo_root))
            share_key = shared.key(
                name=name, arguments={"arguments": arguments, "source_output_bytes": self.source_output_bytes},
                scope=",".join(paths) or ".",
                authorization=self._authorization_id(), worktree=str(self.repo_root),
                revision=str(version or ""), conversation_id=self._conversation_id(), paths=paths,
            )

            def read_once():
                if self.read_cache is not None and version is not None:
                    cache_args = {"arguments": arguments, "versions": version,
                                  "source_output_bytes": self.source_output_bytes}
                    cached = self.read_cache.get(name, cache_args)
                    if cached is not None:
                        return {**cached, "cache_hit": True, "reused": True}
                result = execute_once(arguments)
                if version != selected_file_versions(self.repo_root, paths):
                    return {"ok": False, "stale": True, "error_code": "STALE_SOURCE_OBSERVATION",
                            "error": "The selected source changed during the read."}
                if self.read_cache is not None:
                    self.read_cache.put(name, cache_args, result, set(paths))
                return result

            # Distinct result shapes can proceed independently. Their physical
            # reads meet at the admitted, revision-bound snapshot boundary.
            return shared.reuse_or_run(share_key, read_once)
        finally:
            reset_source_reuse(tokens)

    def _reuse_shell_source(self, arguments: dict) -> dict | None:
        from mana_agent.coding.read_share import path_authorized
        from mana_agent.coding.scheduler import _command_tokens
        from mana_agent.tools.repository import normalize_discovery_path
        from mana_agent.tools.shell_exec import split_shell_command

        tokens = _command_tokens(arguments)
        try:
            argv = split_shell_command(tokens) if isinstance(tokens, str) else tokens
            if not argv or len(argv) != 2 or argv[0] != "cat" or argv[1].startswith("-"):
                return None
            if arguments.get("cwd") not in (None, "", ".") or not self.is_tool_allowed("read_file"):
                return None
            path = normalize_discovery_path(argv[1])
        except ValueError:
            return None
        if path != argv[1] or not path_authorized(path, self._authorization_scope()):
            return None
        rows = self._retained_rows(path)
        if not rows:
            return None
        from mana_agent.repository_evidence.observations import source_revision

        try:
            result = self._coverage_index().lookup(
                self._source_identity(path), 1, rows[-1]["total_lines"], revision=source_revision(self.repo_root, path),
                validate_origin=lambda origin: self._current_coverage_producer(origin, path=path),
            )
        except (OSError, ValueError):
            return None
        if not result or not result.get("complete") or len(result["content"].encode("utf-8")) > self.source_output_bytes:
            return None
        return {
            "ok": True, "stdout": result.get("content") or "", "returncode": 0,
            "reused": True, "cache_hit": True, "path": path,
            "start_line": result.get("start_line"), "end_line": result.get("end_line"),
            "sha256": result.get("sha256"), "source_revision": result.get("source_revision"),
            "source_evidence": result.get("source_evidence"),
            "summary": "Equivalent source inspection reused retained current coverage.",
        }

    def _reuse_retained_artifact(self, arguments: dict) -> dict | None:
        from mana_agent.repository_evidence.observations import source_revision

        path = str(arguments.get("path") or "")
        if not path:
            return None
        try:
            revision = source_revision(self.repo_root, path)
        except (OSError, ValueError):
            return None
        start = arguments.get("line_start") or arguments.get("start_line") or 1
        end = arguments.get("line_end") or arguments.get("end_line")
        rows = self._retained_rows(path)
        if not rows:
            return None
        total = next((row.get("total_lines") for row in rows if type(row.get("total_lines")) is int), None)
        if end is None:
            end = total or max((row.get("end_line") or 0) for row in rows)
        identity = self._source_identity(path)
        hit = self._coverage_index().lookup(
            identity, int(start), int(end), revision=tuple(revision), validate_origin=lambda origin: self._current_coverage_producer(origin, path=path),
        )
        if hit is None:
            from mana_agent.repository_evidence.observations import read_source
            reconstructed = read_source(
                self.repo_root, path, start_line=start, end_line=end, retained=rows,
            )
            if reconstructed.get("ok") and reconstructed.get("reused"):
                hit = reconstructed
        if hit is None:
            return None
        return {**hit, "freshness": "current", "reused": True,
                "summary": "Retained current source was restored from coverage without another artifact recovery."}

    def _read_source(self, path: str, *, start_line=None, end_line=None, max_chars=None) -> dict:
        from mana_agent.repository_evidence.observations import bind_source_reuse, read_source, reset_source_reuse

        cache = self.read_cache

        def remember(snapshot):
            if cache is not None:
                cache.put("source_snapshot", {"path": path}, {"ok": True, "snapshot": snapshot}, {path})

        tokens = bind_source_reuse(retained=self._retained_rows, snapshot=self._cached_snapshot)
        try:
            with self._read_locks.setdefault(("source", path), threading.Lock()):
                cached = cache.get("source_snapshot", {"path": path}) if cache is not None else None
                retained = cache.source_ranges(path) if cache is not None else ()
                return read_source(self.repo_root, path, start_line=start_line, end_line=end_line, max_chars=max_chars,
                                   retained=retained, snapshot=cached["snapshot"] if cached else None,
                                   remember_snapshot=remember)
        finally:
            reset_source_reuse(tokens)

    def _batch_search_children(self, name: str, args: dict[str, Any], parent_call: str) -> dict[str, Any]:
        from mana_agent.tools.repository import _selected_discovery_scope
        from mana_agent.tools.repository_search import SEARCH_TIMEOUT_SECONDS, text_search_default_limit

        patterns = args.get("patterns") or []
        if len(patterns) > 50:
            return {"ok": False, "error_code": "BATCH_LIMIT_EXCEEDED", "limit": 50, "executed": 0}
        rows = []
        operations = {}
        deadline = time.monotonic() + SEARCH_TIMEOUT_SECONDS

        for index, pattern in enumerate(patterns):
            row = {"index": index, "query": str(pattern.get("query") or ""),
                   "glob": str(pattern.get("glob") or "**/*"), "regex": bool(pattern.get("regex")),
                   "matches": [], "truncated": False}
            rows.append(row)
            try:
                _selected_discovery_scope(pattern)
            except (TypeError, ValueError) as exc:
                row.update(ok=False, error=str(exc), error_code="INVALID_DISCOVERY_SELECTION",
                           search_status="invalid_selection")
                continue
            selection = {**pattern, "limit": int(pattern.get("limit") or text_search_default_limit(name))}
            operations[index] = ("repo_search", selection, f"{parent_call}:search:{index}")
        positions = list(operations)
        for offset, result in self.settle_children(operations.values(), deadline=deadline):
            rows[positions[offset]].update(result)
        errors = [row for row in rows if not row["ok"]]
        result = {"ok": not errors, "results": rows, "errors": errors,
                  "summary": f"{sum(len(row['matches']) for row in rows)} matching lines across {len(rows)} queries"
                             + (f", {len(errors)} failed" if errors else "")}
        if name == "batch_search_files":
            result["total_queries"] = len(rows)
        return result

    @staticmethod
    def _limit_batch_read_row(row: dict[str, Any], limit: int) -> None:
        content = row.get("content")
        if not isinstance(content, str) or len(content.encode("utf-8")) <= limit:
            return
        retained = []
        remaining = max(0, limit)
        for line in content.splitlines(keepends=True):
            size = len(line.encode("utf-8"))
            if size > remaining:
                break
            remaining -= size
            retained.append(line)
        end = int(row.get("start_line") or 1) + len(retained) - 1
        bounded = "".join(retained)
        row.update(content=bounded, end_line=end, next_start_line=end + 1, complete=False, partial=True,
                   truncated=True, content_truncated=True, bytes_read=len(bounded.encode("utf-8")))
        if isinstance(row.get("byte_range"), (list, tuple)) and retained:
            row["byte_range"] = [row["byte_range"][0], row["byte_range"][0] + row["bytes_read"]]
        else:
            row.pop("byte_range", None)
        if isinstance(row.get("source_evidence"), dict):
            row["source_evidence"] = {**row["source_evidence"], "excerpt": bounded[:12000],
                                      "end_line": end if retained else None,
                                      "start_line": row.get("start_line") if retained else None}

    def _execute_builtin_tool(self, tool_name: str, args: dict[str, Any]) -> dict[str, Any]:
        from mana_agent.multi_agent.agents.tool_runner_agent import assert_tool_runner, current_operation
        assert_tool_runner(tool_name)
        from mana_agent.tools.apply_patch import PatchFormatError, combine_disjoint_patches, safe_apply_patch
        from mana_agent.tools.edit_file import safe_edit_file, safe_multi_edit_file
        from mana_agent.tools.repository import (
            apply_patch_batch,
            execute_repository_discovery,
            list_repository_directories,
            run_script_once,
            verify_project,
        )
        from mana_agent.tools.write_file import safe_create_file, safe_delete_file, safe_write_file

        name = re.sub(r"[^a-zA-Z0-9_-]", "_", tool_name)

        if name == "read_file":
            rel_path = str(args.get("path") or args.get("file_path") or "").strip()
            target = (self.repo_root / rel_path).resolve()
            if not target.is_relative_to(self.repo_root):
                return {"ok": False, "error_code": "SANDBOX_VIOLATION", "error": "File is outside the assigned workspace."}
            if not target.is_file():
                return {"ok": False, "error_code": "file_not_found", "error": f"File not found: {rel_path}"}
            return self._read_source(rel_path, start_line=args.get("start_line"),
                                     end_line=args.get("end_line"), max_chars=self.source_output_bytes)

        elif name == "context_read_artifact":
            from mana_agent.coding.working_context import CodingContextSelection, retrieve_coding_context
            from mana_agent.context_cost.artifact_store import ArtifactScopeError
            from mana_agent.multi_agent.agents.tool_runner_agent import current_operation
            from mana_agent.evals.recorder import record_current

            operation = current_operation()
            outcome = "failed"
            try:
                selection = CodingContextSelection.model_validate(args)
                if selection.observation_event_id:
                    if (self.native_observation_inbox is None or set(selection.model_dump(exclude_defaults=True))
                            - {"observation_event_id", "offset", "limit"}):
                        raise ArtifactScopeError("Observation pages require an active scoped recipient and a page selector")
                    operation.validate_live()
                    result = self.native_observation_inbox.read_page(
                        selection.observation_event_id, offset=selection.offset, limit=selection.limit,
                    )
                    operation.validate_live()
                else:
                    result = retrieve_coding_context(operation, selection)
                outcome = "retrieved" if result.get("ok") else "unavailable"
                return result
            except ArtifactScopeError:
                return {"ok": False, "error_code": "ARTIFACT_SCOPE_MISMATCH",
                        "error": "Artifact outside the active coding scope. Select retained source by path and lines."}
            finally:
                activity = operation.authority.activity
                record_current("context.artifact.retrieval", {
                    "task_id": operation.request.task_id, "attempt_id": activity.attempt_id if activity else "",
                    "operation_id": operation.request.operation_id, "outcome": outcome,
                })

        elif name == "read_skill":
            from mana_agent.skills.manager import read_skill
            skill_name = str(args.get("skill_name") or args.get("name") or "")
            try:
                content = read_skill(skill_name, project_root=self.repo_root)
                return {"ok": True, "content": content}
            except Exception as exc:
                return {"ok": False, "error": str(exc), "error_code": "SKILL_READ_FAILED"}

        elif name == "ls":
            from mana_agent.repository_evidence.observations import read_directory
            return read_directory(self.repo_root)

        elif (name == "list_files" and args.get("paths") == ["."] and not args.get("repository_reason")
              and not args.get("globs") and not args.get("exclude_dirs") and args.get("glob", "**/*") == "**/*"):
            from mana_agent.repository_evidence.observations import read_directory
            manifest = read_directory(self.repo_root)
            limit = max(1, min(int(args.get("limit") or 200), 5000))
            selected = manifest.get("files", [])
            return {**manifest, "files": selected[:limit], "limit": limit,
                    "truncated": bool(manifest.get("truncated") or len(selected) >= limit)}

        elif name == "navigate_symbol" and args.get("backend") == "lsp":
            if not self.can_use_language_server():
                return {"ok": False, "error_code": "UNSUPPORTED_OPERATION",
                        "error": "Language-server navigation is unavailable in this assignment."}
            from mana_agent.coding.language_server import LanguageServerError, LanguageServerNavigation
            from mana_agent.multi_agent.agents.tool_runner_agent import current_operation

            with self._structural_lock:
                if self._language_server is None:
                    self._language_server = LanguageServerNavigation(self.language_servers)
            try:
                return self._language_server.run(current_operation(), args)
            except TimeoutError as exc:
                return {"ok": False, "backend": "lsp", "timed_out": True,
                        "error_code": "LSP_TIMEOUT", "error": str(exc),
                        "guidance": "Select structural navigation or scoped text search."}
            except (LanguageServerError, UnicodeError) as exc:
                return {"ok": False, "backend": "lsp", "error_code": "LSP_UNAVAILABLE", "error": str(exc),
                        "guidance": "Select structural navigation or scoped text search."}

        elif name in {"find_symbols", "call_graph", "read_symbol", "navigate_symbol", "repository_map",
                      "retrieve_repository_evidence"}:
            from mana_agent.tools.structural_analysis import StructuralAnalysis

            with self._structural_lock:
                if self._structural_cache is None:
                    self._structural_cache = StructuralAnalysis(
                        self.repo_root, cache_files=getattr(self, "_structural_cache_files", 32),
                        repository_root=self.workspace.repository_path)
            from mana_agent.multi_agent.agents.tool_runner_agent import current_operation

            operation = current_operation()
            taskboard = operation.authority.taskboard
            allowed = ()
            if taskboard is not None:
                task = taskboard.get_task(operation.request.task_id)
                allowed = (task.coding_assignment or {}).get("allowed_scope") or ()
            if name == "retrieve_repository_evidence":
                from mana_agent.tools.hybrid_retrieval import RetrievalSelection, retrieve

                activity = operation.authority.activity
                repository_id = getattr(activity, "repository_id", None) or (
                    getattr(task, "primary_repository_id", None) if taskboard is not None else None)
                return retrieve(self._structural_cache, RetrievalSelection.model_validate(args),
                                authority_scope=allowed, check_active=operation.check_active,
                                repository_id=repository_id or "", workspace_id=operation.runner.workspace_id,
                                defer_validation=True)
            if allowed and "." not in allowed:
                selected = args.get("paths") or ([args["path"]] if args.get("path") else [])
                if not selected or any(not any(path == prefix or path.startswith(prefix + "/") for prefix in allowed)
                                       for path in selected):
                    return {"ok": False, "error_code": "TOOL_NOT_AUTHORIZED",
                            "error": "Select explicit source paths within the current assignment scope."}
            result = execute_repository_discovery(self.repo_root, name, args, structural_cache=self._structural_cache,
                                                  max_output_bytes=self.source_output_bytes)
            if name == "read_symbol" and result.get("ok") and self.read_cache is not None:
                from mana_agent.repository_evidence.observations import SOURCE_OUTPUT_BYTES

                snapshot = operation.source_snapshots.get(result.get("path"))
                if snapshot is not None and len(snapshot.data) <= SOURCE_OUTPUT_BYTES:
                    self.read_cache.put("source_snapshot", {"path": snapshot.path},
                                        {"ok": True, "snapshot": snapshot}, {snapshot.path})
            return result

        elif name in {"repo_batch_search", "batch_search_files"} and self.native_tool_workers is not None:
            return self._batch_search_children(name, args, current_operation().request.tool_call_id)

        elif name in {"list_files", "repo_search", "repo_batch_search", "batch_search_files", "batch_list_files"}:
            return execute_repository_discovery(self.repo_root, name, args)

        elif name in {"repo_batch_read", "batch_read_files"}:
            selected_files = args.get("files")
            if not isinstance(selected_files, list) or not selected_files:
                return {"ok": False, "error_code": "EMPTY_FILE_SELECTION",
                        "error": "Select at least one repository-relative file path in files.",
                        "files": [], "errors": [], "total_files": 0, "successful_count": 0, "truncated": False}
            if self.native_tool_workers is not None and len(selected_files) > 100:
                return {"ok": False, "error_code": "BATCH_LIMIT_EXCEEDED", "limit": 100, "executed": 0}
            room = min(self.source_output_bytes, int(args.get("max_bytes") or self.source_output_bytes))
            cap = min(room, int(args.get("max_bytes_per_file") or room))
            rows = []
            seen = set()
            pending = {}
            parent_call = current_operation().request.tool_call_id
            for index, selected in enumerate(selected_files[:100]):
                if not isinstance(selected, (str, dict)):
                    rows.append({"ok": False, "path": "", "error": "Select a path or a file range object"})
                    continue
                spec = {"path": selected} if isinstance(selected, str) else selected
                path = spec.get("path") or spec.get("file_path") or ""
                start, end = spec.get("start_line"), spec.get("end_line")
                if not isinstance(path, str) or any(value is not None and type(value) is not int for value in (start, end)):
                    rows.append({"ok": False, "path": "", "error": "Select a file path and integer range bounds"})
                    continue
                identity = (path, start or 1, end)
                if identity in seen:
                    continue
                seen.add(identity)
                if self.native_tool_workers is not None:
                    child = {key: value for key, value in {"path": path, "start_line": start, "end_line": end}.items()
                             if value is not None}
                    pending[len(rows)] = ("read_file", child, f"{parent_call}:read:{index}")
                    rows.append({"path": path})
                    continue
                try:
                    row = self._read_source(path, start_line=start, end_line=end, max_chars=min(room, cap))
                except (OSError, ValueError) as exc:
                    row = {"ok": False, "path": path, "error": str(exc)}
                rows.append(row)
                room -= row.get("bytes_read", 0)
            if pending:
                positions = list(pending)
                for index, row in self.settle_children(pending.values(), max_pending=args.get("concurrency")):
                    position = positions[index]
                    rows[position] = {**rows[position], **row}
                for row in rows:
                    self._limit_batch_read_row(row, min(room, cap))
                    room -= row.get("bytes_read", 0)
            errors = [row for row in rows if not row["ok"]]
            return {"ok": not errors, "files": rows, "errors": [
                {"path": row["path"], "error": row["error"]} for row in errors],
                "total_files": len(rows), "successful_count": len(rows) - len(errors),
                "truncated": any(row.get("truncated") for row in rows)}

        elif name == "write_file":
            path = str(args.get("path") or "")
            content = str(args.get("content") or "")
            res = safe_write_file(repo_root=self.repo_root, path=path, content=content, force=bool(args.get("force", True)))
            return res.to_dict() if hasattr(res, "to_dict") else res

        elif name == "create_file":
            path = str(args.get("path") or "")
            content = str(args.get("content") or "")
            res = safe_create_file(repo_root=self.repo_root, path=path, content=content)
            return res.to_dict() if hasattr(res, "to_dict") else res

        elif name == "delete_file":
            path = str(args.get("path") or "")
            res = safe_delete_file(repo_root=self.repo_root, path=path,
                                   action_approval_id=args.get("action_approval_id") or "")
            return res.to_dict() if hasattr(res, "to_dict") else res

        elif name == "edit_file":
            path = str(args.get("path") or "")
            old_str = str(args.get("old_string") or "")
            new_str = str(args.get("new_string") or "")
            replace_all = bool(args.get("replace_all", False))
            res = safe_edit_file(repo_root=self.repo_root, path=path, old_string=old_str, new_string=new_str, replace_all=replace_all)
            return res.to_dict() if hasattr(res, "to_dict") else res

        elif name == "multi_edit_file":
            path = str(args.get("path") or "")
            edits = list(args.get("edits") or [])
            res = safe_multi_edit_file(repo_root=self.repo_root, path=path, edits=edits)
            return res.to_dict() if hasattr(res, "to_dict") else res

        elif name == "apply_patch":
            patch = str(args.get("patch") or "")
            res = safe_apply_patch(repo_root=self.repo_root, patch=patch, check_only=bool(args.get("check_only")),
                                   expected_sha256=args.get("expected_sha256"),
                                   enable_recovery=not getattr(self, "require_exact_patch", False),
                                   action_approval_id=args.get("action_approval_id") or "")
            return res.to_dict() if hasattr(res, "to_dict") else res

        elif name in {"apply_patch_batch", "batch_apply_patches"} and getattr(self, "require_exact_patch", False):
            try:
                patch, versions = combine_disjoint_patches(args["patches"])
            except (PatchFormatError, TypeError, KeyError, ValueError) as exc:
                return PreExecutionRejection(ok=False, error_code="INVALID_PATCH_FORMAT", error=str(exc))
            return safe_apply_patch(repo_root=self.repo_root, patch=patch, check_only=bool(args.get("check_only")),
                                    expected_sha256=versions, enable_recovery=False,
                                    rollback_on_failure=bool(args.get("rollback_on_failure", True)),
                                    action_approval_id=args.get("action_approval_id") or "")

        elif name == "apply_patch_batch":
            patches = list(args.get("patches") or [])
            res = apply_patch_batch(self.repo_root, patches=patches)
            return json.loads(res) if isinstance(res, str) else res

        elif name == "batch_write_files":
            from mana_agent.tools.batch_file_ops import batch_write_files
            writes = list(args.get("writes") or [])
            rollback = bool(args.get("rollback_on_failure", True))
            check_only = bool(args.get("check_only", False))
            return batch_write_files(
                self.repo_root,
                writes=writes,
                rollback_on_failure=rollback,
                check_only=check_only,
            )

        elif name == "batch_apply_patches":
            from mana_agent.tools.batch_file_ops import batch_apply_patches
            patches = list(args.get("patches") or [])
            rollback = bool(args.get("rollback_on_failure", True))
            check_only = bool(args.get("check_only", False))
            return batch_apply_patches(
                self.repo_root,
                patches=patches,
                rollback_on_failure=rollback,
                check_only=check_only,
            )

        elif name == "batch_move_files":
            from mana_agent.tools.batch_file_ops import batch_move_files
            moves = list(args.get("moves") or [])
            rollback = bool(args.get("rollback_on_failure", True))
            return batch_move_files(
                self.repo_root,
                moves=moves,
                rollback_on_failure=rollback,
            )

        elif name == "batch_delete_files":
            from mana_agent.tools.batch_file_ops import batch_delete_files
            paths = list(args.get("paths") or [])
            rollback = bool(args.get("rollback_on_failure", True))
            return batch_delete_files(
                self.repo_root,
                paths=paths,
                rollback_on_failure=rollback,
            )

        elif name in {"run_command", "run_script_once", "shell"}:
            direct_argv = args.get("argv") if name == "run_command" else None
            if direct_argv is not None and any(
                args.get(key) not in (None, "", [], {})
                for key in ("cmd", "command", "script", "commands", "action")
            ):
                return _reject_command("Select argv or a shell command string")
            shell_action = args.get("action") if name == "shell" else None
            if shell_action is not None and not isinstance(shell_action, dict):
                return _reject_command("shell action must be an object")
            shell_action = shell_action or {}
            if name == "shell" and ("commands" in shell_action or "commands" in args):
                if ("commands" in shell_action and "commands" in args
                        and shell_action["commands"] != args["commands"]):
                    return _reject_command(
                        "Conflicting shell commands. Supply one command in action.commands or top-level commands."
                    )
                if any(key in args for key in ("command", "script", "cmd")):
                    return _reject_command("cannot combine shell commands with a command string")
                commands = shell_action.get("commands", args.get("commands"))
                if not isinstance(commands, list) or len(commands) != 1 or not isinstance(commands[0], str):
                    return _reject_command("shell requires exactly one command per call")
                cmd = commands[0]
            else:
                cmd = str(args.get("command") or args.get("script") or args.get("cmd") or "")
            if direct_argv is None and not cmd.strip():
                return _reject_command("command must not be empty")
            cwd = args.get("cwd")
            if ("timeout_ms" in shell_action and "timeout_ms" in args
                    and shell_action["timeout_ms"] != args["timeout_ms"]):
                return _reject_command("Conflicting shell timeouts. Supply timeout_ms in one location.")
            timeout_ms = shell_action.get("timeout_ms", args.get("timeout_ms"))
            timeout_s = int(args.get("timeout") or (int(timeout_ms) // 1000 if timeout_ms is not None else 120))
            if timeout_s <= 0:
                return _reject_command("command timeout must be at least one second")
            from mana_agent.transactional_actions.adapters import ShellActionAdapter
            from mana_agent.transactional_actions.runtime import default_action_gateway
            from mana_agent.utils.shell_argv import local_shell_argv
            working = (self.repo_root / str(cwd or ".")).resolve()
            if not working.is_relative_to(self.repo_root) or not working.is_dir():
                return _reject_command("Command cwd escapes the assigned workspace")
            from mana_agent.services.activity_context import current_activity_context
            activity = current_activity_context()
            admitted_inspection = False
            read_only_search = False
            if activity and activity.defer_action_approval and isinstance(direct_argv, list) and direct_argv:
                from mana_agent.coding.adaptive import ADVANCED_SEARCH_EXECUTABLES, validate_advanced_inspection
                try:
                    direct_argv = validate_advanced_inspection(direct_argv, self.repo_root, working)
                    admitted_inspection = True
                except ValueError as exc:
                    return PreExecutionRejection(ok=False, error_code="SEARCH_SCOPE_REJECTED", error=str(exc))
                # Only the validated bare utility names qualify. An explicit
                # executable path can select a different program with the same name.
                read_only_search = (direct_argv[0] in ADVANCED_SEARCH_EXECUTABLES
                                    and not args.get("expected_outputs"))
            action_runtime = default_action_gateway(self.repo_root)
            approval_id = str(args.get("action_approval_id") or "").strip()
            current_task_id = self.task_id or "internal-coding"
            operation_key = hashlib.sha256(json.dumps({"task_id": self.task_id,
                "call_id": args["_mana_call_id"], "command": cmd if direct_argv is None else direct_argv,
                "cwd": str(working)}, sort_keys=True).encode()).hexdigest()
            # Resume only the original action. Never translate a foreign grant,
            # retry a rejected grant without it, or let a model impersonate a reviewer.
            approved_action = None
            if approval_id:
                grant = action_runtime.approvals.get(approval_id)
                approved_action = action_runtime.store.get_action(grant.action_id) if grant else None
                if approved_action is None or approved_action.parent_task_id != current_task_id:
                    return {"ok": False, "error_code": "INVALID_APPROVAL", "error": "Approval is missing or belongs to a different task."}
                operation_key = approved_action.idempotency_key
            safe_adapter = ShellActionAdapter(
                argv=local_shell_argv(cmd) if direct_argv is None else direct_argv, cwd=working, environment={},
                parent_task_id=current_task_id, actor="user",
                originating_agent="internal_coding", policy_context={"tool": name},
                idempotency_key=operation_key, timeout_seconds=timeout_s,
                expected_outputs=list(args.get("expected_outputs") or []),
                allow_command_result_verification=True,
            )
            if approved_action is not None and approved_action.intent_digest() != safe_adapter.build_intent().intent_digest():
                return {"ok": False, "error_code": "INVALID_APPROVAL", "error": "Approval does not match the exact command and execution context."}
            outcome = execute_coding_shell_action(action_runtime, safe_adapter, approval_id=approval_id,
                                                 wait_for_approval=getattr(self, "wait_for_approval", True))
            returncode = outcome.get("returncode")
            if (read_only_search and outcome.get("ok") is False and outcome.get("action_id")
                    and type(returncode) is int and returncode > 0):
                return ReadOnlyCommandFailure(outcome)
            if admitted_inspection and outcome.get("ok") and isinstance(outcome.get("stdout"), str):
                from mana_agent.tools.repository_search import admitted_search_matches

                matches = admitted_search_matches(direct_argv, outcome["stdout"], cwd=working, root=self.repo_root)
                if matches:
                    outcome = {**outcome, "inspection_matches": matches}
            return outcome

        elif name == "conversation_context_read":
            from mana_agent.chat.history import get_history
            from mana_agent.tools.context_retrieval import execute_conversation_context_read
            query = args.get("query")
            max_turns = int(args.get("max_turns") or 5)
            max_tokens = int(args.get("max_tokens") or 2000)
            before_turn_id = args.get("before_turn_id")
            try:
                hist = get_history()
                res = execute_conversation_context_read(
                    session_id=getattr(hist, "session_id", "default_session"),
                    conversation_id=getattr(hist, "conversation_id", "default_conversation"),
                    authenticated_user_id="default_user",
                    history_store=hist,
                    query=query,
                    max_turns=max_turns,
                    max_tokens=max_tokens,
                    before_turn_id=before_turn_id,
                )
                return {"ok": True, "result": res}
            except Exception as exc:
                return {"ok": False, "error": str(exc), "error_code": "CONTEXT_READ_FAILED"}

        elif name == "memory_read":
            from mana_agent.memory.capsules.service import CapsuleService
            from mana_agent.tools.context_retrieval import execute_memory_read
            query = str(args.get("query") or "")
            max_capsules = int(args.get("max_capsules") or 3)
            max_tokens = int(args.get("max_tokens") or 1000)
            tags = list(args.get("tags") or [])
            try:
                res = execute_memory_read(
                    capsule_service=CapsuleService(self.repo_root),
                    authenticated_user_id="default_user",
                    session_id="default_session",
                    repository_id=str(self.repo_root),
                    query=query,
                    max_capsules=max_capsules,
                    max_tokens=max_tokens,
                    tags=tags,
                )
                return {"ok": True, "result": res}
            except Exception as exc:
                return {"ok": False, "error": str(exc), "error_code": "MEMORY_READ_FAILED"}

        elif name.startswith("email_"):
            from mana_agent.connectors.email.runtime_tools import build_email_tools
            try:
                tools = {t.name: t for t in build_email_tools()}
                if name in tools:
                    res = tools[name].call(args)
                    return json.loads(res) if isinstance(res, str) else {"ok": True, "result": res}
                return {"ok": False, "error": f"Email tool not found: {name}", "error_code": "UNKNOWN_TOOL"}
            except Exception as exc:
                return {"ok": False, "error": str(exc), "error_code": "EMAIL_TOOL_ERROR"}

        elif name == "verify_project":
            res = verify_project(self.repo_root)
            return json.loads(res) if isinstance(res, str) else res

        elif name.startswith("git_") or tool_name.startswith("git."):
            from contextlib import nullcontext
            from mana_agent.multi_agent.tools.git_tools import (
                GitRiskLevel, classify_git_risk, execute_tool as execute_git_tool, selected_read,
            )
            requested_root = args.get("repo_path")
            if requested_root and FilePath(str(requested_root)).expanduser().resolve() != self.repo_root:
                raise ValueError("Git repository differs from the assigned workspace")
            git_args = {**args, "repo_path": self.repo_root}
            policy = self.runner.authority.policies[name]
            read_only = policy.effect == "read_only" or (
                name == "git_generic" and classify_git_risk(args.get("args") or []) is GitRiskLevel.READ_ONLY
            )
            with selected_read() if read_only else nullcontext():
                res = execute_git_tool(tool_name, git_args, repo_path=self.repo_root, action_context={
                    "parent_task_id": self.task_id or "internal-coding",
                    "actor": "user",
                    "originating_agent": "internal_coding",
                })
            return res if isinstance(res, dict) else (json.loads(res) if isinstance(res, str) else {"ok": True, "result": res})

        elif name.startswith("document_"):
            from mana_agent.multi_agent.tools.tool_manager import ToolsManager
            mgr = ToolsManager(self.repo_root)
            res = mgr._execute_document_tool({"tool": name, "args": args}, root=self.repo_root)
            return res if isinstance(res, dict) else (json.loads(res) if isinstance(res, str) else {"ok": True, "result": res})

        elif name in {"web_search", "search"}:
            query = str(args.get("query") or "")
            try:
                from mana_agent.search.models import SearchDecision, SearchQuery
                from mana_agent.search.router import SearchConfig, SearchRouter
                config = SearchConfig.from_env()
                router = SearchRouter(root=str(self.repo_root), config=config)
                decision = SearchDecision(
                    needs_search=True,
                    targets=["web"],
                    reason="Model web search query",
                    confidence=0.9,
                    queries=[SearchQuery(query=query, target="web")],
                    max_results=config.max_results,
                    mode="web",
                )
                search_res = router.run(user_query=query, repo_context="", decision_override=decision)
                return {
                    "ok": True,
                    "results": [item.model_dump() if hasattr(item, "model_dump") else item for item in search_res.web_results],
                    "summary": search_res.context_block(),
                }
            except Exception as exc:
                return {"ok": False, "error": str(exc), "error_code": "SEARCH_FAILED"}

        elif name in {"approval_request", "request_user_approval"}:
            from mana_agent.human_inbox.approval_tools import approval_request
            cmd = str(args.get("command") or args.get("cmd") or args.get("action") or "").strip()
            title = str(args.get("title") or (f"Approval required for command: {cmd}" if cmd else "User approval required"))
            reason = str(args.get("reason") or args.get("summary") or args.get("description") or "")
            inbox_item_id = str(args.get("inbox_item_id") or "").strip()
            action_id = str(args.get("action_id") or "").strip()
            risk_level = str(args.get("risk_level") or "medium")
            timeout_seconds = float(args.get("timeout_seconds") or 120.0)
            for key in ("workspace_root", "repo_path", "cwd"):
                requested_root = args.get(key)
                if requested_root and FilePath(str(requested_root)).expanduser().resolve() != self.repo_root:
                    raise ValueError("Approval workspace differs from the assigned workspace")

            if not cmd and not inbox_item_id and not action_id:
                cmd = title or reason or "approval_action"

            try:
                res = approval_request(
                    command=cmd,
                    title=title,
                    reason=reason,
                    inbox_item_id=inbox_item_id,
                    action_id=action_id,
                    risk_level=risk_level,
                    timeout_seconds=timeout_seconds,
                    workspace_root=self.repo_root,
                    task_id=self.task_id,
                    agent_id="internal_coding",
                    llm=self.llm,
                    enable_model_judgment=False,
                )
                if isinstance(res, dict):
                    if "ok" not in res:
                        res["ok"] = bool(res.get("approved", True))
                    return res
                return {"ok": True, "result": res}
            except Exception as exc:
                return {"ok": False, "error": str(exc), "error_code": "APPROVAL_REQUEST_FAILED"}

        elif name == "wait_for_approval":
            from mana_agent.human_inbox.approval_tools import wait_for_approval
            try:
                res = wait_for_approval(
                    inbox_item_id=str(args.get("inbox_item_id") or ""),
                    source_decision_id=str(args.get("source_decision_id") or "decision_wait"),
                    task_id=str(args.get("task_id") or "task_wait"),
                    agent_id=str(args.get("agent_id") or "ask_agent"),
                    timeout_seconds=float(args.get("timeout_seconds") or 300.0),
                    poll_interval_seconds=float(args.get("poll_interval_seconds") or 0.25),
                )
                res_dict = dict(res) if hasattr(res, "items") else {"ok": True, "result": res}
                if "ok" not in res_dict:
                    res_dict["ok"] = bool(res_dict.get("may_continue", True))
                return res_dict
            except Exception as exc:
                return {"ok": False, "error": str(exc), "error_code": "WAIT_FOR_APPROVAL_FAILED"}

        elif name in {"batch_create_job", "batch_submit_requests"}:
            from mana_agent.batch.tools import batch_create_job
            reqs = args.get("requests")
            if reqs is None:
                reqs = [args]
            target_model = str(args.get("model") or self.model or "").strip()
            target_task_id = str(args.get("task_id") or self.task_id or "").strip()
            target_provider = str(args.get("provider") or self.provider or "openai").strip()
            return batch_create_job(
                requests=reqs,
                endpoint=str(args.get("endpoint") or "/v1/responses"),
                completion_window=str(args.get("completion_window") or "24h"),
                model=target_model,
                task_id=target_task_id,
                idempotency_key=str(args.get("idempotency_key") or ""),
                metadata=args.get("metadata") if isinstance(args.get("metadata"), dict) else None,
                mode=str(args.get("mode") or "auto"),
                provider=target_provider,
            )

        elif name in {"batch_get_status", "batch_check_status"}:
            from mana_agent.batch.tools import batch_get_status
            return batch_get_status(batch_id=str(args.get("batch_id") or ""))

        elif name == "batch_list_jobs":
            from mana_agent.batch.tools import batch_list_jobs
            return batch_list_jobs(
                limit=int(args.get("limit") or 20),
                status=str(args.get("status") or ""),
                task_id=str(args.get("task_id") or ""),
                sync_platform=bool(args.get("sync_platform", False)),
            )

        elif name == "batch_cancel_job":
            from mana_agent.batch.tools import batch_cancel_job
            return batch_cancel_job(batch_id=str(args.get("batch_id") or ""))

        elif name in {"batch_download_results", "batch_retrieve_results"}:
            from mana_agent.batch.tools import batch_download_results
            return batch_download_results(batch_id=str(args.get("batch_id") or ""))

        return {"ok": False, "error": f"Unknown tool: {tool_name}", "error_code": "UNKNOWN_TOOL"}


def build_programmatic_tool_definitions(
    *,
    allowed_callers: Sequence[str] = ("direct", "programmatic"),
    contracts: list[ToolContract] | None = None,
) -> list[dict[str, Any]]:
    """Build OpenAI-compatible tool schemas including the programmatic_tool_calling host tool."""
    tool_defs: list[dict[str, Any]] = [
        {"type": "programmatic_tool_calling"}
    ]

    seen_names: set[str] = set()
    resolved_contracts = coding_tool_contracts() if contracts is None else contracts
    for contract in resolved_contracts:
        tool_name = re.sub(r"[^a-zA-Z0-9_-]", "_", contract.name)
        if tool_name in seen_names:
            continue
        seen_names.add(tool_name)
        tool_entry: dict[str, Any] = {
            "type": "function",
            "name": tool_name,
            "description": contract.description,
            "parameters": contract.input_schema,
            "allowed_callers": list(allowed_callers),
        }
        if contract.output_schema:
            tool_entry["output_schema"] = contract.output_schema
        tool_defs.append(tool_entry)

    return tool_defs


class ProgrammaticExecutionSession:
    """Manages the full request/response continuation lifecycle for Programmatic Tool Calling."""

    def __init__(
        self,
        *,
        task_id: str,
        dispatcher: ToolExecutionDispatcher,
        max_tool_calls: int = 50,
        backend_name: str = "internal",
        enforce_tool_limit: bool = True,
    ) -> None:
        self.task_id = task_id
        self.dispatcher = dispatcher
        self.backend_name = backend_name
        self.enforce_tool_limit = enforce_tool_limit
        self.state = ProgrammaticExecutionState(
            task_id=task_id,
            max_tool_calls=max_tool_calls,
        )
        self._sequence = 0

    def _next_sequence(self) -> int:
        self._sequence += 1
        return self._sequence

    def handle_program_item(self, item: dict[str, Any]) -> None:
        """Handle incoming 'program' item from OpenAI Responses API."""
        program_id = str(item.get("call_id") or item.get("id") or "")
        code = str(item.get("code") or "")
        self.state.program_id = program_id
        self.state.program_code = code

        publish_coding_event(AgentEvent(
            event_type="program.started",
            task_id=self.task_id,
            backend=self.backend_name,
            sequence=self._next_sequence(),
            title="Hosted JavaScript program selected",
            summary=f"Observed hosted program with {len(code.splitlines())} lines; client tools remain guarded",
            visibility="progress",
            semantic_kind="program_execution",
            payload={"call_id": program_id, "line_count": len(code.splitlines())},
        ))

    def handle_function_call(self, item: dict[str, Any], *, approval_id: str = "", prepared_result=None) -> dict[str, Any]:
        """Execute client-side function call requested by the running program and format function_call_output."""
        call_id = str(item.get("call_id") or "")
        tool_name = str(item.get("name") or "")
        raw_args = item.get("arguments", {})
        arguments = json.loads(raw_args) if isinstance(raw_args, str) else raw_args
        if not call_id or not tool_name or not isinstance(arguments, dict):
            raise ValueError("Programmatic calls require an original call ID, registered name and complete JSON arguments")

        caller = item.get("caller")
        caller_prog_id = str(caller.get("caller_id") or caller.get("call_id") or "") if isinstance(caller, dict) else None

        compound = tool_name == INVESTIGATE and getattr(self.dispatcher, "evidence_tools", None) is not None
        if (self.enforce_tool_limit and not approval_id and not compound
                and self.state.tool_calls_executed >= self.state.max_tool_calls):
            err_msg = f"Maximum tool calls budget ({self.state.max_tool_calls}) exceeded for program"
            self.state.errors.append(err_msg)
            return {
                "type": "function_call_output",
                "call_id": call_id,
                "output": json.dumps({"ok": False, "error": err_msg, "error_code": "BUDGET_EXCEEDED"}),
            }

        if not approval_id and not compound:
            self.state.tool_calls_executed += 1

        logger.info("Tool call [%s]: %s", call_id, tool_name)
        publish_coding_event(AgentEvent(
            event_type="tool.call.started",
            task_id=self.task_id,
            backend=self.backend_name,
            sequence=self._next_sequence(),
            status="running",
            title=f"Tool call: {tool_name}",
            summary=f"Executing {tool_name}",
            visibility="progress",
            semantic_kind="tool_execution",
            payload={"call_id": call_id, "tool_name": tool_name, "arguments": arguments},
        ))

        t0 = time.perf_counter()
        mode_token = _invocation_mode.set("programmatic" if caller_prog_id else "direct")
        try:
            result = prepared_result(tool_name, arguments, call_id) if prepared_result is not None else None
            if result is None:
                options = {"approval_id": approval_id} if approval_id else {}
                result = self.dispatcher.dispatch(tool_name, arguments, call_id=call_id, **options)
        finally:
            _invocation_mode.reset(mode_token)
        duration_ms = int((time.perf_counter() - t0) * 1000)
        if result.get("ok") and tool_name in {"write_file", "create_file", "edit_file", "multi_edit_file", "delete_file",
                "apply_patch", "apply_patch_batch", "batch_apply_patches", "batch_write_files", "batch_move_files", "batch_delete_files"}:
            from mana_agent.coding.verification_intelligence import retain_unaffected_receipts

            changed = [str(row.get("path") or "") for row in (result.get("mutations") or ()) if isinstance(row, dict)]
            if arguments.get("path"):
                changed.append(str(arguments["path"]))
            self.state.verification_results = retain_unaffected_receipts(self.state.verification_results, changed)
        if tool_name in {"verify_project", ISOLATED_CHECK_TOOL, "run_command", "run_script_once", "shell"}:
            self.state.verification_results.append({"tool": tool_name, "arguments": arguments, "result": result})
            if tool_name == ISOLATED_CHECK_TOOL and result.get("verification_policy_scope"):
                self.state.verification_recommendation = result["verification_policy_scope"]

        # Track mutations and commands
        if result.get("ok"):
            if tool_name in {"write_file", "create_file", "edit_file", "multi_edit_file", "delete_file"}:
                changed_path = str(arguments.get("path") or "")
                if changed_path and changed_path not in self.state.changed_files:
                    self.state.changed_files.append(changed_path)
            elif tool_name in {"apply_patch", "apply_patch_batch", "batch_apply_patches", "batch_write_files", "batch_move_files"}:
                touched = result.get("touched_files") or result.get("changed_files") or result.get("files_changed") or []
                for p in touched:
                    if p not in self.state.changed_files:
                        self.state.changed_files.append(str(p))
            elif tool_name == "batch_delete_files":
                deleted = result.get("deleted_files") or []
                for p in deleted:
                    if p not in self.state.changed_files:
                        self.state.changed_files.append(str(p))
            elif tool_name in {"run_command", "run_script_once", "shell"}:
                cmd = str(arguments.get("command") or arguments.get("script") or "")
                if cmd:
                    self.state.commands_run.append(cmd)
            elif tool_name.startswith("git_") or tool_name.startswith("git."):
                git_cmd = tool_name.replace("git_", "").replace("git.", "")
                self.state.commands_run.append(f"git {git_cmd}")

        status = "success" if result.get("ok", True) else "failed"

        output_preview = ""
        if isinstance(result, dict):
            output_preview = str(result.get("stdout") or result.get("output") or result.get("result") or result.get("summary") or "")[:300]
        elif isinstance(result, str):
            output_preview = result[:300]
        self.state.executed_operations.append({
            "tool": tool_name,
            "fingerprint": operation_fingerprint(tool_name, arguments),
            "call_id": call_id,
            "arguments": arguments,
            "ok": bool(result.get("ok", True)) if isinstance(result, dict) else True,
            "status": "waiting_approval" if result.get("permission_required") else status,
            "output_preview": output_preview,
            "duration_ms": duration_ms,
        })
        if status != "success" and isinstance(result, dict):
            err_str = str(result.get("error") or "")
            if err_str and f"{tool_name}: {err_str}" not in self.state.errors:
                self.state.errors.append(f"{tool_name}: {err_str}")

        logger.info(
            "✓ Tool finished [%s]: %s (status=%s, duration=%dms)",
            call_id,
            tool_name,
            status,
            duration_ms,
        )
        publish_coding_event(AgentEvent(
            event_type="tool.call.completed" if status == "success" else "tool.call.failed",
            task_id=self.task_id,
            backend=self.backend_name,
            sequence=self._next_sequence(),
            status=status,
            title=f"Tool call completed: {tool_name}",
            summary=f"Finished {tool_name} ({duration_ms}ms)",
            duration_ms=duration_ms,
            visibility="progress",
            semantic_kind="tool_execution",
            payload={"call_id": call_id, "tool_name": tool_name, "output_preview": output_preview},
        ))

        output_json = json.dumps(result, ensure_ascii=False)
        return {
            "type": "function_call_output",
            "call_id": call_id,
            "output": output_json,
        }

    def handle_program_output(self, item: dict[str, Any]) -> None:
        """Handle incoming 'program_output' item when JS execution completes."""
        output = item.get("output")
        publish_coding_event(AgentEvent(
            event_type="program.completed",
            task_id=self.task_id,
            backend=self.backend_name,
            sequence=self._next_sequence(),
            status="success",
            title="Programmatic Execution Completed",
            summary=f"Completed {self.state.tool_calls_executed} tool call(s)",
            visibility="progress",
            semantic_kind="program_execution",
            payload={"output": output},
        ))


__all__ = [
    "ProgrammaticExecutionSession",
    "ProgrammaticExecutionState",
    "ProgrammaticToolCall",
    "ToolExecutionDispatcher",
    "build_programmatic_tool_definitions",
]
