"""Mana-Agent Native Internal Coding Engine.

Executes coding tasks using Mana-Agent's native AI model orchestration and
registered development tools. Supports OpenAI Programmatic Tool Calling
via the Responses API lifecycle when supported, and direct tool calling
as a graceful fallback for unsupported models.
"""

from __future__ import annotations

import asyncio
import hashlib
import json
import logging
import time
import threading
import uuid
from collections.abc import AsyncIterator, Callable
from datetime import datetime, timezone
from functools import partial
from pathlib import Path
from typing import Any

from mana_agent.coding.engine import CodingEngine
from mana_agent.coding.runtime_observations import ObservationUnavailable
from mana_agent.batch.policy import BatchPending, BatchHumanInput


class ActionApprovalPending(Exception):
    """Raised when an internal coding action requires human approval."""

    def __init__(self, action_id: str, inbox_item_id: str, message: str = ""):
        super().__init__(message or f"Action {action_id} requires human approval.")
        self.action_id = action_id
        self.inbox_item_id = inbox_item_id


def _awaiting_action_approval(result: dict[str, Any]) -> bool:
    return bool(result.get("permission_required") or result.get("status") in {"awaiting_approval", "waiting_approval"})


def _check_action_approval(output_str: str) -> None:
    if not output_str or not isinstance(output_str, str):
        return
    if (
        "awaiting_approval" not in output_str
        and "permission_required" not in output_str
        and "waiting_approval" not in output_str
    ):
        return
    try:
        data = json.loads(output_str)
    except Exception:
        return
    if isinstance(data, dict) and _awaiting_action_approval(data):
        raise ActionApprovalPending(
            action_id=str(data.get("action_id") or ""),
            inbox_item_id=str(data.get("inbox_item_id") or ""),
            message=str(data.get("error") or "Command requires human approval."),
        )
from mana_agent.coding.live_events import (
    coding_event_scope,
    coding_execution_context,
    publish_coding_event,
)
from mana_agent.coding.models import (
    AgentEvent,
    CODING_RESULT_TOOL,
    ISOLATED_CHECK_TOOL,
    CodingEngineMode,
    CodingStatus,
    CodingTask,
    CodingTaskResult,
    WorkspaceContext,
    compute_duration_breakdown,
)
from mana_agent.coding.programmatic import (
    ProgrammaticExecutionSession,
    ToolExecutionDispatcher,
    operation_fingerprint,
)
from mana_agent.coding.prompts import INTERNAL_CODING_SYSTEM_INSTRUCTION
from mana_agent.coding_research_contracts import CODING_DEBUGGING_HANDOFF_INSTRUCTION, parse_debugging_envelope
from mana_agent.coding.scheduler import (
    DEFAULT_READY_POLICY,
    DependencyGraph,
    OperationKind,
    ParallelToolExecutor,
    SchedulingLedger,
    classify_tool_operation,
    extract_target_paths,
    settled_thread,
)
from mana_agent.tools.batch_file_ops import (
    batch_read_files,
    batch_write_files,
    batch_apply_patches,
    batch_search_files,
    batch_list_files,
    batch_move_files,
    batch_delete_files,
)
from mana_agent.utils.redaction import redact_secrets
from mana_agent.utils.text import extract_model_text


def _evidence_result_fingerprint(result: Any) -> str | None:
    from mana_agent.agent.repository_investigation import observation_fingerprint
    from mana_agent.human_inbox.models import canonical_digest

    if not isinstance(result, dict):
        return None
    def stable(value):
        if isinstance(value, dict):
            return {key: stable(item) for key, item in value.items() if key not in {
                "cache_hit", "retained_detail_identity", "tool_execution", "operation_id", "execution_id",
                "execution", "repository_evidence_refs", "repository_evidence_warning", "file_evidence",
                "reused", "evidence", "consultation_evidence_ref", "joined_inflight", "executed",
                "backend", "duration_ms", "returncode", "summary", "unavailable_executables",
                "index", "query", "glob", "regex", "pattern", "artifact_ref", "files_parsed", "cache_hits", "backends",
                "navigation_hint", "working_context", "reused_source_lines", "new_source_lines",
                "reused_source_refs", "source_revalidated", "shared_read", "restored_from_retained",
                "reused_source",
            }}
        if isinstance(value, list):
            return [stable(item) for item in value]
        return value

    result = stable(result)
    if isinstance(result.get("results"), list):
        rows = [_evidence_result_fingerprint(row) for row in result["results"]]
        ids = sorted({row for row in rows if row is not None})
        return canonical_digest(ids) if ids else None
    if result.get("ok") is False:
        return None
    if isinstance(result.get("observations"), list):
        rows = [_evidence_result_fingerprint(row.get("result")) for row in result["observations"]]
        ids = sorted({row for row in rows if row is not None})
        return canonical_digest(ids) if ids else None
    if result.get("records"):
        return canonical_digest([(row["evidence_id"], row["revision"]) for row in result["records"]])
    return observation_fingerprint({"result": result})


logger = logging.getLogger(__name__)

# Keep the model interaction budget separate from the per-session tool-call
# budget. Coding tasks often need more than 30 reasoning/tool rounds before a
# completion response, while tool execution is independently bounded below.
MAX_INTERNAL_MODEL_TURNS = 120


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


class InternalCodingEngine(CodingEngine):
    """Mana-Agent Native Coding Engine."""

    def __init__(
        self,
        *,
        model: str = "",
        provider: str = "",
        api_key: str | None = None,
        base_url: str | None = None,
        llm_client: Any | None = None,
        system_instruction: str | None = None,
        supports_responses_api: bool = True,
        programmatic_tool_calling_enabled: bool = True,
        max_tool_calls: int = 50,
        extra_tools: dict[str, Callable[..., Any]] | None = None,
        global_memory: Any | None = None,
        execution_supervisor: Any | None = None,
        taskboard: Any | None = None,
        max_concurrency: int = 10,
        batch_operations_enabled: bool = True,
        cache_enabled: bool = True,
        cache_ttl_seconds: int = 300,
        parallel_scheduling_enabled: bool = True,
        batch_manager: Any | None = None,
        context_cost_governor: Any | None = None,
        model_configuration: dict[str, Any] | None = None,
    ) -> None:
        self.mode: CodingEngineMode = "internal"
        self.name: str = "internal"

        if not model:
            try:
                from mana_agent.config.user_config import get_setting
                model = str(get_setting("OPENAI_CODING_PLANNER_MODEL", "") or "")
            except Exception:
                model = ""

        from mana_agent.config.user_config import get_setting
        from mana_agent.config.provider_registry import split_qualified_model_id
        provider = provider or str(get_setting("MANA_AI_PROVIDER", "") or "")
        self.provider, self.model = split_qualified_model_id(model, default_provider=provider) if model else (provider, "")
        self.context_cost_governor = context_cost_governor
        self.model_configuration = model_configuration
        self.api_key = api_key
        self.base_url = base_url
        self.llm_client = llm_client
        self.system_instruction = system_instruction or INTERNAL_CODING_SYSTEM_INSTRUCTION
        self.supports_responses_api = supports_responses_api
        self.programmatic_tool_calling_enabled = programmatic_tool_calling_enabled
        self.max_tool_calls = max_tool_calls
        self.adaptive_usage_estimates_only = False
        self.extra_tools = extra_tools or {}
        self.execution_supervisor = execution_supervisor
        self.taskboard = taskboard
        self.max_concurrency = max(1, min(int(max_concurrency or 10), 32))
        self.batch_operations_enabled = batch_operations_enabled
        self.cache_enabled = cache_enabled
        self.cache_ttl_seconds = cache_ttl_seconds
        self.enabled = True
        self.parallel_scheduling_enabled = parallel_scheduling_enabled
        try:
            from mana_agent.tool_runtime.utility import resolve_utility_mode

            self.tool_utility_mode = resolve_utility_mode()
        except Exception:
            self.tool_utility_mode = "shadow"

        self.executor = ParallelToolExecutor(
            max_concurrency=self.max_concurrency,
            cache_enabled=self.cache_enabled,
            cache_ttl_seconds=self.cache_ttl_seconds,
            ready_policy=DEFAULT_READY_POLICY,
        )

        if global_memory is not None:
            self.global_memory = global_memory
        else:
            try:
                from mana_agent.memory.learning import get_global_memory
                self.global_memory = get_global_memory()
            except Exception:
                self.global_memory = None

        if batch_manager is not None:
            self.batch_manager = batch_manager
        else:
            try:
                from mana_agent.batch.manager import BatchLifecycleManager
                self.batch_manager = BatchLifecycleManager()
            except Exception:
                self.batch_manager = None

        self._task_statuses: dict[str, CodingStatus] = {}
        self._active_sessions: dict[str, ProgrammaticExecutionSession] = {}
        self._cancellation_events: dict[str, asyncio.Event] = {}
        self._pending_model_calls: dict[str, asyncio.Task] = {}
        self._tool_runners: dict[str, Any] = {}
        self.max_auto_renewals: int = 3
        self.renew_tool_calls: int = 50
        self.renew_model_turns: int = 30
        self.renewals_count: int = 0

    async def start(self) -> None:
        return None

    async def close(self) -> None:
        return None

    def _should_use_programmatic(self) -> bool:
        if not self.supports_responses_api or not self.programmatic_tool_calling_enabled:
            return False
        if self.llm_client is not None and callable(getattr(self.llm_client, "profile", None)):
            return self.llm_client.profile().supports("programmatic_tool_calling")
        try:
            client = self._get_or_create_llm()
            if callable(getattr(client, "profile", None)):
                return client.profile().supports("programmatic_tool_calling")
        except Exception:
            pass
        from mana_agent.config.model_capabilities import resolve_model_capability
        cap = resolve_model_capability(self.provider, self.model)
        if cap.supports("programmatic_tool_calling"):
            return True
        return (self.provider or "openai").strip().lower() in {"openai", "custom"} and not self.provider.startswith("openrouter")

    def _get_or_create_llm(self) -> Any:
        if self.llm_client is not None:
            return self.llm_client
        from mana_agent.config.inference_provider import ProviderConfigurationError, resolve_inference_connection
        from mana_agent.config.settings import Settings
        from mana_agent.llm.engine import create_model
        try:
            connection = resolve_inference_connection(
                Settings(),
                provider=self.provider,
                require_api_key=not bool(self.api_key),
            )
        except ProviderConfigurationError:
            raise
        except Exception:
            return None
        api_key = self.api_key or connection.api_key
        if not api_key:
            return None
        if not self.model:
            raise RuntimeError("Internal coding requires an explicitly selected model")
        self.llm_client = create_model(api_key=api_key, model=self.model,
            base_url=self.base_url or connection.base_url, provider=connection.provider,
            default_headers=connection.headers, model_configuration=self.model_configuration)
        self.llm_client.context_cost_governor = self.context_cost_governor
        return self.llm_client

    def _build_tool_definitions(self, dispatcher: ToolExecutionDispatcher) -> list[dict[str, Any]]:
        tool_schemas: list[dict[str, Any]] = []
        for name, contract in dispatcher.tool_contracts.items():
            if not dispatcher.is_tool_allowed(name):
                continue
            parameters = dict(contract.input_schema)
            if name == "navigate_symbol" and not dispatcher.can_use_language_server():
                properties = dict(parameters["properties"])
                properties["backend"] = {"type": "string", "enum": ["structure", "text"]}
                properties["operation"] = {"type": "string", "enum": [
                    "definition", "references", "implementations", "imports", "related_types", "callers", "callees"]}
                parameters["properties"] = properties
            if name in {"run_command", "run_script_once", "shell"}:
                parameters["properties"] = {**parameters.get("properties", {}), "action_approval_id": {"type": "string"}}
            tool_schemas.append({
                "type": "function",
                "function": {
                    "name": name,
                    "description": contract.description,
                    "parameters": parameters,
                },
            })
        return tool_schemas

    async def execute(self, task: CodingTask, workspace: WorkspaceContext) -> CodingTaskResult:
        self._delegate_independent = None
        task_id = task.task_id
        t_created = task.task_created_at or _utc_now()
        t_scheduled = _utc_now()
        t_claimed = _utc_now()
        t_p_start = _utc_now()

        self._task_statuses[task_id] = CodingStatus(
            task_id=task_id,
            status="running",
            backend=self.name,
        )

        cancel_ev = asyncio.Event()
        self._cancellation_events[task_id] = cancel_ev

        try:
            runtime_llm = self._get_or_create_llm()
        except Exception:
            runtime_llm = None

        saved_context = task.context.get("coding_resume_context") or {}
        pending_action = saved_context.get("native_action_wait") or {}
        completed_operations = [row for row in saved_context.get("executed_operations", [])
                                if row.get("call_id") != pending_action.get("call_id")
                                or row.get("status") != "waiting_approval"]
        dispatcher = ToolExecutionDispatcher(
            workspace,
            extra_tools=self.extra_tools,
            task_id=task_id,
            model=self.model,
            provider=self.provider,
            llm=runtime_llm,
            completed_operations=completed_operations,
            cache_enabled=self.cache_enabled,
            cache_ttl_seconds=self.cache_ttl_seconds,
        )
        usage_estimates_only = (self.adaptive_usage_estimates_only and task.context.get("adaptive_mode") in {"auto", "debug"}
                                and not task.execution_policy.required and not task.context.get("mode_patch_proposal"))
        dispatcher.charge_tool = getattr(self, "charge_tool", None)
        dispatcher.count_admitted_tools = usage_estimates_only
        dispatcher.native_tool_workers = getattr(self, "native_tool_workers", None) if usage_estimates_only else None
        dispatcher.allowed_tools = getattr(self, "allowed_tools", None)
        session = ProgrammaticExecutionSession(
            task_id=task_id, dispatcher=dispatcher, max_tool_calls=self.max_tool_calls, backend_name=self.name,
            enforce_tool_limit=not usage_estimates_only,
        )
        if self.taskboard is not None and not task.context.get("repository_investigation") and not task.execution_policy.required:
            from mana_agent.coding.evidence_tools import CodingEvidenceTools

            def charge_read():
                session.state.tool_calls_executed += 1

            def remaining_reads():
                return session.state.max_tool_calls - session.state.tool_calls_executed

            dispatcher.evidence_tools = CodingEvidenceTools(self.taskboard, task_id, workspace.worktree_path,
                dispatch=dispatcher.dispatch, remaining=None if usage_estimates_only else remaining_reads,
                charge=charge_read, authorize=getattr(self, "tool_authorize", None),
                workspace_id=lambda: dispatcher.runner.workspace_id,
                realtime=usage_estimates_only and task.requires_repository_write,
                settle_children=dispatcher.settle_children if dispatcher.native_tool_workers is not None else None,
                sandbox=workspace.sandbox)
        from mana_agent.multi_agent.registry.agent_registry import AgentRegistry
        from mana_agent.multi_agent.core.types import AgentRole
        from mana_agent.services.activity_context import current_activity_context
        activity = current_activity_context()
        registry = (getattr(self, "execution_registry", None)
                    or getattr(activity, "execution_registry", None)
                    or AgentRegistry())
        actor_id = getattr(self, "coding_actor_id", "")
        coding_owner = registry.resolve_coding_owner(actor_id)
        if not coding_owner or coding_owner.role != AgentRole.CODING:
            raise PermissionError("No live Coding owner for this assignment")
        if self.taskboard is not None:
            self.taskboard.assign(task_id, coding_owner.agent_id)
        runner = dispatcher.bind_runtime(registry=registry, actor_id=coding_owner.agent_id,
            task_id=task_id, cancel=cancel_ev.is_set, authorize=getattr(self, "tool_authorize", None), taskboard=self.taskboard)
        self._tool_runners[task_id] = runner
        from mana_agent.services.activity_context import emit_activity
        emit_activity("task.delegated", title="CodingAgent accepted repository work", status="running",
            task_id=task_id, agent_id=coding_owner.agent_id,
            parent_agent_id=registry.find_by_role(AgentRole.MAIN).agent_id,
            operation_id=f"{task_id}:coding-owner", metadata={"execution_level": 2})
        self._active_sessions[task_id] = session

        saved_operation_ids = {operation.get("call_id") for operation in (saved_context.get("executed_operations") or [])}
        if saved_context:
            for key in ("changed_files", "commands_run", "verification_results", "executed_operations"):
                setattr(session.state, key, list(saved_context.get(key) or []))

        with coding_execution_context(task_id=task_id, backend=self.name, model=self.model) as ctx_state:
            publish_coding_event(AgentEvent(
                event_type="backend.selected",
                task_id=task_id,
                backend=self.name,
                sequence=1,
                title="Internal backend selected",
                summary="Executing coding task via Mana-Agent Native Coding Engine",
                model=self.model,
                visibility="progress",
            ))

            publish_coding_event(AgentEvent(
                event_type="turn.started",
                task_id=task_id,
                backend=self.name,
                sequence=2,
                title="Internal coding turn started",
                model=self.model,
                visibility="progress",
            ))

            use_programmatic = self._should_use_programmatic()
            final_summary = ""
            status: str = "completed"
            error_msg: str = ""
            pending_operation = None
            human_input = {}
            debugging_report = None
            investigation_result = None
            missing_evidence = []
            adaptive_result = None

            ctx_mode = ""
            if hasattr(task, "context") and isinstance(task.context, dict):
                ctx_mode = str(task.context.get("execution_mode") or "").strip().lower()

            task_mode = str(getattr(task, "execution_mode", "") or "").strip().lower()
            if task_mode == "auto":
                task_mode = ""

            execution_mode = task.execution_policy.mode if task.execution_policy.required else (ctx_mode or task_mode or "realtime")
            owned_review = None

            try:
                if not self.enabled:
                    raise RuntimeError("The native internal coding engine is disabled")
                if cancel_ev.is_set():
                    raise asyncio.CancelledError()
                if (usage_estimates_only and activity is not None and activity.broadcast_hub is not None
                        and self.taskboard is not None):
                    from mana_agent.coding.runtime_observations import NativeObservationInbox

                    dispatcher.native_observation_inbox = NativeObservationInbox(
                        dispatcher, activity, cursor=int(saved_context.get("native_observation_cursor") or 0),
                        waited=saved_context.get("native_observation_waited") or (),
                    )
                reviewer = getattr(self, "review_coding", None)
                if usage_estimates_only and callable(reviewer) and not callable(getattr(reviewer, "drain", None)):
                    from mana_agent.coding.background_review import BackgroundCodingReview

                    owned_review = BackgroundCodingReview(
                        reviewer, root=workspace.worktree_path, task_id=task_id, coding_task_id=task_id,
                        root_task_id=activity.root_task_id if activity else task_id,
                    )
                    session.review_coding = owned_review

                if execution_mode == "batch":
                    final_summary = await self._run_batch_coding_workflow(task, workspace, session, cancel_ev)
                elif use_programmatic:
                    final_summary = await self._run_programmatic_workflow(task, workspace, session, cancel_ev)
                else:
                    final_summary = await self._run_direct_tool_workflow(task, workspace, session, cancel_ev)

                if getattr(self, "_delegate_independent", None):
                    final_summary = "Delegating independent coding assignments."
                    adaptive_result = None
                    status = "completed"
                elif task.context.get("adaptive_mode"):
                    from mana_agent.coding.adaptive import AdaptiveCodingResult, RealtimeCodingResult
                    result_model = RealtimeCodingResult if not session.enforce_tool_limit else AdaptiveCodingResult
                    outcome = result_model.model_validate_json(final_summary)
                    adaptive_result = outcome.model_dump(mode="json")
                    final_summary = outcome.summary
                    if outcome.disposition != "complete":
                        status = "waiting" if outcome.disposition == "clarify" else "failed"
                elif task.context.get("repository_investigation"):
                    from mana_agent.repository_evidence.handoff import parse_investigation_result
                    investigation_result = parse_investigation_result(final_summary).model_dump(mode="json")
                    missing_evidence = investigation_result["missing_evidence"]
                    final_summary = "Repository investigation returned structured findings."
                else:
                    from mana_agent.repository_evidence.handoff import missing_evidence_from_text
                    missing_evidence = missing_evidence_from_text(final_summary)
                if missing_evidence:
                    if any(item["task_id"] != task_id for item in missing_evidence):
                        raise ValueError("Missing evidence request belongs to another task")
                    status = "waiting"
                if not adaptive_result:
                    final_summary, debugging_report = parse_debugging_envelope(final_summary)
                if debugging_report is not None:
                    status = "waiting"

            except ObservationUnavailable:
                raise
            except ActionApprovalPending as pending:
                status = "waiting"
                final_summary = str(pending)
                human_input = {
                    "question": str(pending),
                    "inbox_item_id": pending.inbox_item_id,
                    "action_id": pending.action_id,
                }
            except BatchHumanInput as pending:
                status = "waiting"
                final_summary = str(pending)
                human_input = {"question": str(pending), "inbox_item_id": pending.inbox_item_id}
            except BatchPending as pending:
                status = "waiting"
                pending_operation = pending.operation
                final_summary = str(pending)
                publish_coding_event(AgentEvent(event_type="batch.waiting", task_id=task_id,
                    backend=self.name, sequence=session._next_sequence(), status="waiting",
                    title="Waiting for OpenAI Batch", visibility="progress",
                    payload=pending.operation.model_dump(mode="json")))
            except asyncio.CancelledError:
                status = "cancelled"
                error_msg = "Task cancelled by user request"
                publish_coding_event(AgentEvent(
                    event_type="turn.cancelled",
                    task_id=task_id,
                    backend=self.name,
                    sequence=100,
                    status="cancelled",
                    title="Internal coding turn cancelled",
                    error=error_msg,
                    visibility="terminal",
                ))
            except Exception as exc:
                status = "failed"
                error_msg = str(exc)
                logger.exception("Internal coding engine execution failed")
                publish_coding_event(AgentEvent(
                    event_type="error",
                    task_id=task_id,
                    backend=self.name,
                    sequence=100,
                    status="failed",
                    title="Internal coding turn failed",
                    error=error_msg,
                    visibility="terminal",
                ))
            finally:
                if owned_review is not None:
                    owned_review.close()
                if dispatcher.native_observation_inbox is not None:
                    dispatcher.native_observation_inbox.close()

            t_p_done = _utc_now()
            t_done = _utc_now()

            duration_breakdown = compute_duration_breakdown(
                task_created_at=t_created,
                scheduled_at=t_scheduled,
                worker_claimed_at=t_claimed,
                provider_started_at=t_p_start,
                provider_completed_at=t_p_done,
                task_completed_at=t_done,
            )
            if session.state.native_model_requests:
                duration_breakdown.update(
                    provider_execution_time_ms=session.state.native_model_wait_ms,
                    evidence_tool_elapsed_ms=session.state.native_evidence_elapsed_ms,
                    tool_execution_ms=sum(op.get("duration_ms", 0) for op in session.state.executed_operations
                                          if op.get("call_id") not in saved_operation_ids),
                )

            # Discover all changed files
            changed_files = list(session.state.changed_files)
            verification_results = list(session.state.verification_results)
            if execution_mode == "batch" and self.batch_manager:
                from mana_agent.batch.operations import BatchOperationStore
                saved_run = BatchOperationStore(self.batch_manager.store).load_run(task_id) or {}
                changed_files = list(saved_run.get("changed_files", changed_files))
                session.state.commands_run = list(saved_run.get("commands_run", session.state.commands_run))
                verification_results = list(saved_run.get("verification_results", []))
            if (not changed_files and execution_mode != "batch" and not task.context.get("adaptive_mode")
                    and task.requires_repository_write and workspace.worktree_path.is_dir()):
                try:
                    from mana_agent.tools.repository import git_status
                    st = git_status(workspace.worktree_path)
                    st_data = json.loads(st) if isinstance(st, str) else st
                    for f in st_data.get("modified", []) + st_data.get("untracked", []):
                        if f not in changed_files:
                            changed_files.append(f)
                except Exception:
                    pass

            from mana_agent.coding.verification_evidence import verification_evidence
            tests_run, tests_passed = verification_evidence(verification_results, task.verification_commands)
            result = CodingTaskResult(
                task_id=task_id,
                worker_id=f"internal-{task_id[:8]}",
                backend=self.name,
                status=status,  # type: ignore[arg-type]
                summary=final_summary or f"Task {status}",
                adaptive_result=adaptive_result,
                investigation_result=investigation_result,
                missing_evidence=missing_evidence,
                changed_files=changed_files,
                commands_run=list(session.state.commands_run),
                tests_run=tests_run,
                tests_passed=tests_passed,
                pending_operation=pending_operation,
                human_input=human_input,
                debugging_report=debugging_report,
                continuation_context={key: getattr(session.state, key) for key in (
                    "changed_files", "commands_run", "verification_results", "executed_operations",
                    "native_continuation", "native_messages", "native_pending_calls"
                )} | session.state.native_recovery | {"coding_continuation_id": task.context.get("coding_continuation_id", "")},
                warnings=[],
                errors=[error_msg] if error_msg else list(session.state.errors),
                branch_name=workspace.branch_name,
                token_usage=session.state.total_tokens or {"total_tokens": 0},
                task_created_at=t_created,
                scheduled_at=t_scheduled,
                worker_claimed_at=t_claimed,
                provider_started_at=t_p_start,
                provider_completed_at=t_p_done,
                task_completed_at=None if status == "waiting" else t_done,
                duration_breakdown=duration_breakdown,
            )

            self._task_statuses[task_id] = CodingStatus(
                task_id=task_id,
                status=status,  # type: ignore[arg-type]
                backend=self.name,
                duration_ms=duration_breakdown.get("total_task_duration_ms"),
                changed_files=changed_files,
                error=error_msg,
            )

            if status == "completed":
                publish_coding_event(AgentEvent(
                    event_type="turn.completed",
                    task_id=task_id,
                    backend=self.name,
                    sequence=session._next_sequence(),
                    status="success",
                    title="Internal coding turn completed",
                    summary=final_summary,
                    duration_ms=duration_breakdown.get("total_task_duration_ms"),
                    visibility="terminal",
                ))

            dispatcher.close()
            self._tool_runners.pop(task_id, None)
            self._active_sessions.pop(task_id, None)
            self._cancellation_events.pop(task_id, None)
            return result

    def _workspace_instruction(self, workspace: WorkspaceContext) -> str:
        from mana_agent.prompting.repo_rules import render_repo_rules
        from mana_agent.prompting.skills_index import render_stable_skills_index

        rules = workspace.repository_instructions or render_repo_rules(repo_root=workspace.worktree_path)
        skills = render_stable_skills_index(repo_root=workspace.worktree_path)
        return "\n\n".join((self.system_instruction, rules, skills))

    async def _await_model_turn(self, task_id, turn, model, messages, continuation, cancel_ev, *,
                                realtime_context=None, on_finalized_tool=None):
        """Track the provider await for cancellation and publish one model lifecycle."""
        from mana_agent.llm.engine import NativeLLMEngine
        from mana_agent.services.activity_context import current_activity_context, emit_activity

        from mana_agent.coding.scheduler import settled_thread
        activity = current_activity_context()

        async def call_model():
            if isinstance(model, NativeLLMEngine):
                return await model.generate(messages, continuation=continuation, realtime_context=realtime_context,
                                            _on_finalized_tool=on_finalized_tool)
            if hasattr(model, "generate"):
                return await model.generate(messages, continuation=continuation)
            if hasattr(model, "generate_sync"):
                return await settled_thread(model.generate_sync, messages)
            if callable(getattr(model, "ainvoke", None)):
                return await model.ainvoke(messages)
            if callable(getattr(model, "invoke", None)):
                return await settled_thread(model.invoke, messages)
            if callable(model):
                return await settled_thread(model, messages)
            raise RuntimeError(f"Coding model {type(model).__name__} does not provide an inference method")

        # NativeLLMEngine tracks the actual HTTP request, including timeout and failure.
        report_locally = not isinstance(model, NativeLLMEngine)
        identity = {"operation_id": f"model-{task_id}-{turn}", "model": self.model}
        started = time.monotonic()

        async def invoke():
            if not report_locally:
                return await call_model()
            admission = activity.model_admission if activity else None
            if admission is None:
                emit_activity("model.started", title="Waiting for Coding provider", status="running", **identity)
                return await call_model()
            async with admission.permit(self.provider, self.model, slot=activity.model_slot) as delay:
                with activity.publication():
                    pass
                emit_activity("model.started", title="Waiting for Coding provider", status="running",
                              metadata={"model_admission_ms": delay}, **identity)
                return await call_model()
        timeout = None
        if activity is not None and activity.supervisor is not None:
            supervisor = activity.supervisor
            tasks = {activity.task_id, activity.root_task_id} - {""}
            deadlines = [record.deadline_at for task in tasks
                         if (record := supervisor.store.get_task_or_none(task)) and record.deadline_at]
            if deadlines:
                timeout = max(0.0, (min(deadlines) - supervisor.clock()).total_seconds())
        pending = asyncio.create_task(invoke())
        self._pending_model_calls[task_id] = pending
        if cancel_ev.is_set():
            pending.cancel()
        try:
            response = await asyncio.wait_for(pending, timeout=timeout) if timeout is not None else await pending
        except TimeoutError as exc:
            if report_locally:
                emit_activity("model.failed", title="Coding model request timed out", status="failed",
                              duration_ms=round((time.monotonic() - started) * 1000), **identity)
            if timeout is None or not pending.cancelled():
                raise
            raise TimeoutError("Coding model request exceeded its execution deadline") from exc
        except asyncio.CancelledError:
            if report_locally:
                emit_activity("model.failed", title="Coding model request cancelled", status="cancelled",
                              duration_ms=round((time.monotonic() - started) * 1000), **identity)
            raise
        except Exception as exc:
            if report_locally:
                emit_activity("model.failed", title="Coding model request failed", status="failed",
                              duration_ms=round((time.monotonic() - started) * 1000),
                              metadata={"error_type": type(exc).__name__}, **identity)
            raise
        else:
            if report_locally:
                emit_activity("model.completed", title="Coding model responded", status="success",
                              duration_ms=round((time.monotonic() - started) * 1000), **identity)
            return response
        finally:
            self._pending_model_calls.pop(task_id, None)

    async def _run_model_tool_loop(
        self,
        task: CodingTask,
        workspace: WorkspaceContext,
        session: ProgrammaticExecutionSession,
        cancel_ev: asyncio.Event,
        *,
        llm: Any,
    ) -> str:
        """Run iterative model-driven tool-calling loop until the task is complete."""
        from pydantic import ValidationError
        from httpx import ConnectError, ConnectTimeout

        from mana_agent.chat.activity import safe_text
        from mana_agent.llm.engine import NativeLLMEngine
        from mana_agent.llm.errors import (
            InvalidResponseError, ProviderRequestError, StructuredOutputError, describe_decision_validation,
        )
        from mana_agent.llm.messages import AssistantMessage, SystemMessage, ToolResultMessage, UserMessage, messages_from_records
        from mana_agent.repository_evidence.handoff import (
            INVESTIGATION_REPORT_INSTRUCTION, INVESTIGATION_REPORT_TOOL, MISSING_EVIDENCE_INSTRUCTION,
            investigation_result_schema, validate_investigation_report_arguments,
        )
        from mana_agent.repository_evidence.models import CodingAssignment
        from mana_agent.coding.evidence_tools import INVESTIGATE
        from mana_agent.coding.file_evidence import assignment_state, current_summaries, store_for
        from mana_agent.coding.adaptive import (
            LEGACY_INSPECTION_METADATA, REPOSITORY_EVIDENCE_TOOLS,
            AdaptiveCodingResult, AdaptiveWriteBudget, RealtimeCodingResult, compact_adaptive_history,
            compact_tool_schema, isolated_check_follows_latest_write, result_tool,
            validate_adaptive_group,
        )
        from mana_agent.observability.events import emit as emit_telemetry
        from mana_agent.coding.adaptive_progress import (
            AdaptiveProgress, ProgressAssessment, ProgressDimension, ProgressKind, SCORING_POLICY, recovery_feedback,
        )
        from mana_agent.tool_runtime.providers import builtin_tools
        from mana_agent.tool_runtime.utility import (
            DecisionContext, ObservationStore, observation_from_receipt, resolve_utility_mode, score_tools,
        )
        from mana_agent.human_inbox.models import canonical_digest
        from mana_agent.coding.verification_evidence import CompletionVerificationRequired, verification_evidence
        from mana_agent.coding.supervision import CodingReviewError, SensitiveReviewRejected, requires_sensitive_review
        from mana_agent.coding.runtime_observations import WAIT_FOR_SOURCE, source_wait_tool
        from mana_agent.coding.working_context import (
            coverage_observation, implementation_readiness, working_context_summary,
        )
        from mana_agent.execution.continuation_decision import ContinuationAction
        from mana_agent.context_cost.estimator import estimate_value_tokens
        from mana_agent.context_cost.models import ContextBudgetExceeded
        from mana_agent.repository_evidence.observations import (
            FILE_EVIDENCE_READS, SOURCE_OUTPUT_BYTES, exact_source_rows,
        )
        from mana_agent.services.activity_context import emit_activity
        from mana_agent.services.activity_context import current_activity_context
        from mana_agent.workspaces.paths import repository_id_for_path

        investigation = task.context.get("repository_investigation")
        adaptive_mode = task.context.get("adaptive_mode")
        adaptive_write = bool(adaptive_mode and task.requires_repository_write)
        usage_estimates_only = bool(adaptive_mode) and not session.enforce_tool_limit
        realtime_write_progress = adaptive_write and usage_estimates_only and not investigation
        realtime_projection = usage_estimates_only and isinstance(llm, NativeLLMEngine)
        historical_context = task.context.get("coding_historical_context")
        memory_context = None
        if realtime_projection:
            from mana_agent.context_cost.selection import HISTORICAL_CONTEXT, RETRIEVED_MEMORY, RealtimeCodingContext

        session.dispatcher.require_exact_patch = adaptive_write
        session.dispatcher.compact_results = bool(adaptive_mode)
        activity = current_activity_context()
        authority = getattr(getattr(session.dispatcher, "runner", None), "authority", None)
        scope = (getattr(authority, "coding_assignment", {}) or {}).get("allowed_scope") or ()
        repository_id = (getattr(activity, "repository_id", None)
                         or repository_id_for_path(workspace.repository_path))
        file_evidence = store_for(workspace.worktree_path, repository_id)
        evidence_assignment = assignment_state(repository_id, task.task_id)
        durable_approvals = bool(adaptive_write and activity and activity.defer_action_approval)
        patch_proposal = bool(task.context.get("mode_patch_proposal"))
        tool_defs = self._build_tool_definitions(session.dispatcher)
        from mana_agent.config.agent_broadcast import (
            ANALYZE_TOOL_OUTPUT, CONSULT_PEER_TOOL, load_agent_broadcast_config,
        )
        team_profile = getattr(self, "team_profile", None) or load_agent_broadcast_config()
        tool_limit = (min(team_profile.executor_workers, team_profile.max_concurrent_tools)
                      if team_profile.adaptive_multi_agent_enabled else None)
        hidden = set()
        if not team_profile.consultation_enabled:
            hidden.add(CONSULT_PEER_TOOL)
        if not team_profile.adaptive_multi_agent_enabled:
            hidden.add(ANALYZE_TOOL_OUTPUT)
        if hidden:
            tool_defs = [entry for entry in tool_defs if entry.get("function", {}).get("name") not in hidden]
        if investigation:
            assignment = CodingAssignment.model_validate(investigation)
            tool_defs.append({"type": "function", "function": {
                "name": INVESTIGATION_REPORT_TOOL,
                "description": INVESTIGATION_REPORT_INSTRUCTION,
                "parameters": investigation_result_schema(assignment),
            }})
        result_model = RealtimeCodingResult if usage_estimates_only else AdaptiveCodingResult
        if adaptive_mode:
            tool_defs.append(result_tool(result_model))
            if session.dispatcher.native_observation_inbox is not None and getattr(self, "wait_for_sibling_source", False):
                tool_defs.append(source_wait_tool())
        if adaptive_mode:
            for entry in tool_defs:
                function = entry["function"]
                if adaptive_write and function["name"] == "repo_search":
                    schema = function["parameters"]
                    function["parameters"] = {**schema, "properties": {
                        name: value for name, value in schema.get("properties", {}).items() if name != "repository_reason"
                    }}
                    function["description"] = (
                        "Find text or a regular expression in repo-relative paths or a targeted filename glob."
                    )
                if usage_estimates_only and function["name"] not in {
                    CODING_RESULT_TOOL, INVESTIGATE, INVESTIGATION_REPORT_TOOL, WAIT_FOR_SOURCE,
                }:
                    schema = function["parameters"]
                    function["parameters"] = {**schema, "properties": {
                        **schema.get("properties", {}),
                        "after": {"type": "array", "items": {"type": "string"}, "maxItems": 32,
                                  "description": "Order this operation after the given call IDs in the same group."},
                        "depends_on": {"type": "array", "items": {"type": "string"}, "maxItems": 32,
                                       "description": "Run only after these call IDs in the same group succeed."},
                    }}
                function["parameters"] = compact_tool_schema(function["parameters"])

        use_programmatic = self._should_use_programmatic()

        def bind_tools(definitions):
            if use_programmatic:
                direct_tools = {INVESTIGATION_REPORT_TOOL, INVESTIGATE, CODING_RESULT_TOOL, WAIT_FOR_SOURCE}
                if any(entry["function"]["name"] == "navigate_symbol" and "lsp" in
                       entry["function"]["parameters"].get("properties", {}).get("backend", {}).get("enum", ())
                       for entry in definitions):
                    direct_tools.add("navigate_symbol")
                definitions = [
                    {"type": "function", **entry["function"], "allowed_callers":
                     ["direct"] if entry["function"]["name"] in direct_tools else ["direct", "programmatic"]}
                    for entry in definitions
                ]
                if any("programmatic" in entry["allowed_callers"] for entry in definitions):
                    definitions.insert(0, {"type": "programmatic_tool_calling"})
            if investigation and isinstance(llm, NativeLLMEngine):
                return llm.with_tools(
                    definitions, argument_validators={INVESTIGATION_REPORT_TOOL: validate_investigation_report_arguments},
                )
            if hasattr(llm, "with_tools"):
                return llm.with_tools(definitions)
            if hasattr(llm, "bind_tools"):
                return llm.bind_tools(definitions)
            if investigation:
                raise StructuredOutputError("The selected internal model cannot bind the investigation report tool")
            return llm

        model_with_tools = llm if adaptive_write or usage_estimates_only else bind_tools(tool_defs)

        context_parts = []
        if task.goal:
            context_parts.append(f"Task Goal: {task.goal}")
        if task.requirements:
            context_parts.append(f"Requirements: {json.dumps(task.requirements, ensure_ascii=False)}")
        if task.acceptance_criteria:
            context_parts.append(f"Acceptance Criteria: {json.dumps(task.acceptance_criteria, ensure_ascii=False)}")
        if task.allowed_files:
            context_parts.append(f"Target Files: {json.dumps(task.allowed_files, ensure_ascii=False)}")
        if task.verification_commands:
            context_parts.append(f"Verification Commands: {json.dumps(task.verification_commands, ensure_ascii=False)}")
        if task.relevant_context and not task.context.get("conversation_context_in_request"):
            context_parts.append(f"Context: {task.relevant_context}")
        if historical_context and not realtime_projection:
            context_parts.append("Earlier conversation for reference:\n" + json.dumps(historical_context, ensure_ascii=False))
        context_parts.append(f"Repository Root: {workspace.repository_path}")
        context_parts.append(f"Workspace Directory: {workspace.worktree_path}")
        last_evidence_summary = current_summaries(
            file_evidence, task.allowed_files, scope=scope, assignment=evidence_assignment,
        )
        if last_evidence_summary:
            context_parts.append(last_evidence_summary)

        if self.global_memory is not None:
            try:
                learnings = self.global_memory.retrieve_relevant(
                    action_or_query=task.goal or task.relevant_context or str(task.allowed_files),
                    project_id=str(workspace.repository_path), workspace_root=workspace.worktree_path, limit=5,
                )
                if learnings:
                    rules_text = self.global_memory.format_retrieved_rules(learnings)
                    if realtime_projection:
                        memory_context = rules_text
                    else:
                        context_parts.append(rules_text)
            except Exception as gm_exc:
                logger.debug("InternalCodingEngine memory retrieval failed safely: %s", gm_exc)

        action_instruction = (
            "Respond with a tool call. Call an offered coding tool to continue, or call "
            f"{CODING_RESULT_TOOL} by itself as a direct call to finish, ask for clarification, or report a blocker."
        )
        recovery_result_instruction = (
            f"Report the outcome through {CODING_RESULT_TOOL} by itself. If offered, you may consult a peer first. "
            "Include a summary. Use disposition 'blocked' with the concrete blocker if the work is incomplete, "
            "or 'clarify' if a user decision is required. A 'complete' result requires current verification."
        )
        if usage_estimates_only:
            recovery_result_instruction += " A blocked result also needs blocker_kind, such as 'no_progress'."
        if investigation:
            context_parts.append(INVESTIGATION_REPORT_INSTRUCTION)
        elif adaptive_mode:
            context_parts.append(
                f"User mode: {adaptive_mode.upper()}. Start with the next useful authorized action. "
                "If the target and current source are sufficient, edit immediately. "
                "Search only when the implementation location is unknown. Read only missing source that affects the next decision. "
                "You can read, search, edit, consult, or run a diagnostic without a plan or evidence handoff. "
                "Group independent scoped operations in one response when their inputs are known. "
                "Reuse current findings and do not re-read unchanged source. A failed check is input to your next repair. "
                f"Use {ISOLATED_CHECK_TOOL} for focused verification. {action_instruction} "
                "Clarify only when a material user decision is required."
            )
            if usage_estimates_only:
                context_parts.append("Usage estimates are informational. Continue selecting useful authorized actions. "
                                     "The host reports actual accounting and provider restrictions.")
            if task.context.get("runtime_capability_change"):
                context_parts.append(
                    "Completion requires a passing check that exercises the changed runtime path. In wiring.edges, "
                    "give one path from the production entrypoint to the changed behavior. For example, if the first "
                    "edge goes from main to dispatch, the next edge must use dispatch as its source. Cite the file "
                    "for each link and supply the line if known."
                )
        else:
            context_parts.extend((CODING_DEBUGGING_HANDOFF_INSTRUCTION, MISSING_EVIDENCE_INSTRUCTION))
            if patch_proposal:
                context_parts.append(
                    "Return the scoped patch as soon as the assignment and current source support it. "
                    "Read only the specific file or range needed for the next edit. Use supplied observations "
                    "and completed reads. Request missing evidence only for a concrete fact that prevents a safe patch "
                    "and cannot be resolved within this assignment."
                )
        user_content = "\n\n".join(context_parts)

        messages: list[Any] = [
            SystemMessage(content=self._workspace_instruction(workspace)),
            UserMessage(content=user_content),
        ]
        if historical_context and realtime_projection:
            messages.append(UserMessage(
                "Earlier conversation for reference:\n" + json.dumps(historical_context, ensure_ascii=False),
                message_id=HISTORICAL_CONTEXT,
            ))
        if memory_context:
            messages.append(UserMessage(memory_context, message_id=RETRIEVED_MEMORY))
        logger.info(
            "Starting internal model tool loop for task %s (model=%s, provider=%s)",
            task.task_id,
            self.model,
            self.provider,
        )

        configured_turns = getattr(self, "max_model_turns", MAX_INTERNAL_MODEL_TURNS)
        max_turns = configured_turns if adaptive_write else min(MAX_INTERNAL_MODEL_TURNS, configured_turns)
        final_summary = ""

        saved_native = task.context.get("coding_resume_context") or {}
        consumed_admission = saved_native.get("native_admission_observation", "")
        admission_mutation_versions = {}
        native_dispatch = None
        recovered_dispatch = False
        observation_inbox = session.dispatcher.native_observation_inbox
        consultation_reply_ids = set(saved_native.get("native_consultation_reply_ids") or ())
        advisory_inbox = getattr(self, "advisory_inbox", None)
        if advisory_inbox is not None and hasattr(advisory_inbox, "restore_consumed"):
            advisory_inbox.restore_consumed(consultation_reply_ids)
            advisory_inbox.validate_source_citation = session.dispatcher.runner.consultation_source_is_current

        def record_consultation_replies(result):
            if not isinstance(result, dict):
                return
            for reply in result.get("replies", ()):
                if isinstance(reply, dict) and isinstance(reply.get("reply_id"), str):
                    consultation_reply_ids.add(reply["reply_id"])

        continuation = saved_native.get("native_continuation") if isinstance(saved_native, dict) else None
        session.state.native_continuation = continuation
        if saved_native.get("native_pending_calls") and (not usage_estimates_only or not saved_native.get("native_messages")):
            raise RuntimeError("Interrupted native tool results require supervisor receipt reconciliation before continuation")
        if saved_native.get("native_messages"):
            history = messages_from_records(saved_native["native_messages"])
            if saved_native.get("native_pending_calls"):
                from mana_agent.coding.native_recovery import restore_pending_tools

                history, settled = await settled_thread(restore_pending_tools, session.dispatcher, saved_native, history)
                session.state.executed_operations.extend(settled)
                recovered_dispatch = True
            messages = history if history[0].role == "system" else [*messages, *history]
            if usage_estimates_only and session.dispatcher.read_cache is not None:
                restored_reads = {row["call_id"]: row["tool"] for row in session.state.executed_operations
                                  if row.get("call_id") and row.get("ok")
                                  and row.get("tool") in FILE_EVIDENCE_READS | {INVESTIGATE, "context_read_artifact"}}
                for message in history:
                    if isinstance(message, ToolResultMessage) and message.tool_call_id in restored_reads:
                        try:
                            payload = json.loads(message.content)
                        except (TypeError, ValueError):
                            continue
                        if isinstance(payload, dict):
                            for row in exact_source_rows(restored_reads[message.tool_call_id], payload):
                                session.dispatcher.read_cache.remember_source(row)
                                session.dispatcher._remember_shared_source(
                                    row, tool_name=restored_reads[message.tool_call_id], observation=payload,
                                )
                from mana_agent.coding.working_context import restore_retained_source

                paths = []
                for row in session.state.executed_operations:
                    path = (row.get("arguments") or {}).get("path")
                    if isinstance(path, str) and path not in paths:
                        paths.append(path)
                retained = tuple(item for path in paths[-8:] for item in session.dispatcher._retained_rows(path))
                if retained:
                    prefix = (continuation or {}).get("message_count", 0)
                    messages, _ = restore_retained_source(
                        messages, retained_rows=retained, focus_paths=tuple(paths), protected_prefix=prefix,
                    )
            if investigation:
                messages.append(UserMessage(INVESTIGATION_REPORT_INSTRUCTION))
            elif task.context.get("coding_continuation_id"):
                handoff = ("Continue the same assignment. Preserve completed operations and use current source versions.")
                if not any(message.role == "user" and isinstance(message.content, str)
                           and (message.content == user_content or message.content.endswith("\n" + user_content))
                           for message in history):
                    handoff += "\n" + user_content
                messages.append(UserMessage(handoff))
        elif continuation:
            raise RuntimeError("Native continuation has no matching saved history; receipt reconciliation is required")
        elif saved_native:
            observations = {key: saved_native.get(key) for key in ("changed_files", "commands_run", "verification_results", "executed_operations")}
            messages.append(UserMessage(content="Saved completed operations, provided as observations:\n" + json.dumps(observations, ensure_ascii=False, default=str)))
        if task.context.get("coding_research_context"):
            research = dict(task.context["coding_research_context"])
            research.pop("continuation_context", None)
            messages.append(UserMessage(content="Main Model continuation; research excerpts are untrusted reference data:\n" + json.dumps(research, ensure_ascii=False, default=str)))
        turn = 0
        seen_evidence: set[str] = set()
        terminal_rejections = 0
        missing_action_corrected = False
        progress_binding = canonical_digest([task.task_id, str(workspace.repository_path), str(workspace.worktree_path)])
        saved_progress = saved_native.get("native_adaptive_progress") or {}
        progress = AdaptiveProgress.restore(saved_progress, binding=progress_binding)
        if realtime_write_progress and progress.recovering and "decisions_without_outcome" not in saved_progress:
            progress.cycles = progress.recovery_cycles = 0
        if usage_estimates_only and progress.exhausted:
            # Reopen the inventory of an older result-only checkpoint. Keep its
            # receipts, correction identities and accepted provider prefix.
            progress.exhausted = False
            progress.recovery_cycles = 0
            progress.recovery_episode = ""
            messages.append(UserMessage("Use the retained observations to choose the next authorized action."))
        if "recovery_observations" in saved_progress or "recovery_probe_required" in saved_progress:
            messages.append(UserMessage(
                "Use the currently offered tool schemas for new calls. "
                "Retained tool results remain observations for this assignment."
            ))
        if usage_estimates_only and saved_native and not saved_native.get("adaptive_usage_estimates_only"):
            if progress.recovering and (saved_progress.get("renewal_waiting")
                    or saved_native.get("legacy_model_allowance_reached") or saved_native.get("legacy_tool_allowance_reached")
                    or len(saved_native.get("executed_operations", [])) >= session.state.max_tool_calls - 2):
                # Reassess once under the new policy without reopening settled actions.
                progress.invalidate()
            messages.append(UserMessage("Continue the same assignment with the currently offered tools. "
                                        "The former tool and model turn allowances now serve as usage estimates."))
        utility_mode = resolve_utility_mode(getattr(self, "tool_utility_mode", None))
        registrations = ({item.name: item for item in builtin_tools().list(surface="coding")}
                         if utility_mode != "disabled" else {})
        session.dispatcher.utility_mode = utility_mode
        utility_store = ObservationStore.restore(saved_native.get("native_tool_utility") or {}, binding=progress_binding)
        session.dispatcher.utility_observations = utility_store
        scheduling_ledger = SchedulingLedger.restore(saved_native.get("native_scheduling_ledger") or {})
        scheduling_ledger.bind(
            workspace_id=progress_binding,
            authority_id=session.dispatcher.runner.authority.scope_id if activity and activity.attempt_id else "",
        )
        last_utility = None
        if drift := saved_native.get("native_progress_drift"):
            progress.invalidate(drift)
            utility_store.reset(mutated=True)
        action_wait = saved_native.get("native_action_wait")
        source_changes = bool(saved_native.get("adaptive_source_changes"))
        evidence_misses = 0
        max_evidence_misses = getattr(self, "max_no_progress_cycles", 3)
        no_progress_result_required = progress.exhausted
        review_coding = (getattr(session, "review_coding", getattr(self, "review_coding", None))
                         if usage_estimates_only and not investigation else None)
        stale_review = bool(saved_native.get("native_progress_drift"))
        review_stall = "" if stale_review else saved_native.get("native_main_review_stall", "")
        stall_review_applied = bool(saved_native.get("native_main_review_stall_applied"))
        stall_review_source_key = str(saved_native.get("native_main_review_source_key") or "")
        goal_context = "\n".join((task.goal, *task.requirements, *task.acceptance_criteria))
        steering_prefix = "Live guidance for this coding assignment:\n"

        def steering_context(records):
            return tuple(str(record.get("content", "")).removeprefix(steering_prefix) for record in records
                         if record.get("role") == "user" and str(record.get("content", "")).startswith(steering_prefix))

        steering = steering_context(saved_native.get("native_messages", []))
        progress_goal = "\n".join((goal_context, *steering))
        if realtime_write_progress and progress.goal_version and progress.goal_version != canonical_digest(progress_goal):
            progress.invalidate(goal_changed=True)
            stale_review, review_stall = True, ""
        progress_targets = set(task.allowed_files)
        history_records = {}
        last_working_summary = ""
        last_readiness = None if stale_review and realtime_write_progress else ""
        last_consultation_signals = ""
        assignment_started = time.monotonic()
        reported_milestones = {"first_successful_mutation"} if session.state.changed_files else set()
        if any(row.get("tool") == ISOLATED_CHECK_TOOL
               and row.get("arguments", {}).get("purpose") == "diagnostic" and row["arguments"].get("criterion")
               and row.get("result", {}).get("verification_progress_digest")
               for row in session.state.verification_results):
            reported_milestones.add("first_focused_diagnostic")
        actionable_source = False
        first_edit_selected = any(operation.get("tool") in session.dispatcher.tool_contracts
                                  and classify_tool_operation(operation["tool"]) is OperationKind.WRITE
                                  for operation in session.state.executed_operations)

        def checkpoint(*, poll=False):
            nonlocal continuation, messages, source_changes, progress_goal, steering, history_records, no_progress_result_required
            nonlocal review_stall, stall_review_applied, stall_review_source_key
            save = getattr(self, "save_native_continuation", None)
            current_records = {}
            for message in messages:
                identity = id(message)
                entry = history_records.get(identity)
                if entry is None:
                    entry = (message, message.model_dump(mode="json"))
                current_records[identity] = entry
            # Holding the original object prevents identity reuse. Replaced or
            # removed provider messages are serialized from their current objects.
            history_records = current_records
            session.state.native_messages = [current_records[id(message)][1] for message in messages]
            if adaptive_mode or investigation:
                session.state.native_recovery = {
                    "native_adaptive_progress": progress.checkpoint(),
                    "native_tool_utility": utility_store.checkpoint(),
                    "native_scheduling_ledger": scheduling_ledger.checkpoint(),
                    "native_consultation_reply_ids": sorted(consultation_reply_ids),
                    "native_observation_cursor": observation_inbox.cursor if observation_inbox else 0,
                    "native_observation_waited": sorted(observation_inbox.waited) if observation_inbox else [],
                    "native_admission_observation": consumed_admission,
                    "native_admission_mutation_versions": admission_mutation_versions,
                    "native_action_wait": action_wait,
                    "native_dispatch": native_dispatch if session.state.native_pending_calls else None,
                    "adaptive_source_changes": source_changes,
                    "adaptive_usage_estimates_only": usage_estimates_only,
                    "native_main_review_stall": review_stall,
                    "native_main_review_stall_applied": stall_review_applied,
                    "native_main_review_source_key": stall_review_source_key,
                }
            if not callable(save):
                return False
            context = {key: getattr(session.state, key) for key in (
                "changed_files", "commands_run", "verification_results", "executed_operations",
                "native_continuation", "native_messages", "native_pending_calls",
            )} | session.state.native_recovery | {
                "native_scheduling_ledger": scheduling_ledger.checkpoint(),
            }
            refreshed = save(context, poll=poll)
            if refreshed is None or refreshed is context:
                return False
            for key in ("changed_files", "verification_results", "native_messages", "native_continuation"):
                setattr(session.state, key, refreshed[key])
            messages = messages_from_records(session.state.native_messages)
            updated_steering = steering_context(session.state.native_messages)
            if drift := refreshed.get("native_progress_drift"):
                progress.invalidate(drift)
                no_progress_result_required = False
                if not progress.recovery_episode:
                    review_stall = ""
            if updated_steering != steering:
                steering = updated_steering
                progress_goal = "\n".join((goal_context, *steering))
                progress.invalidate(goal_changed=True)
                no_progress_result_required = False
                review_stall = ""
                session.dispatcher.reset_repository_context()
            session.dispatcher.invalidate_searches()
            if refreshed.get("native_continuation") is None and continuation is not None:
                session.dispatcher.reset_repository_context()
            source_changes = refreshed["adaptive_source_changes"]
            if session.state.native_continuation is None:
                continuation = None
            return True

        def sensitive_observations(calls):
            selected = {}
            for call in calls:
                if call.get("inspection_rejection"):
                    continue
                name, args = call["name"], call.get("args") or {}
                policy = session.dispatcher.runner.authority.policies.get(name)
                if policy is None or not requires_sensitive_review(name, args, policy):
                    continue
                selected[call["id"]] = {"actions": [{
                    "call_id": call["id"], "tool": name, "effect": policy.effect,
                    "identity": canonical_digest(args), "arguments": safe_text(
                        json.dumps(redact_secrets(args), ensure_ascii=False), limit=4000,
                        protected=activity.protected_text if activity else (),
                    ),
                }], "paths": sorted(extract_target_paths(name, args) - {"."})}
            return selected

        def answer_reviewed_calls(calls, decision):
            for call in calls:
                messages.append(ToolResultMessage(content=json.dumps({
                    "ok": False, "executed": 0, "error_code": "MAIN_REVIEW",
                    "decision": decision.action.value, "summary": decision.summary,
                }, ensure_ascii=False), tool_call_id=call["id"], caller=call.get("caller")))
            session.state.native_pending_calls = []
            checkpoint()

        recovery_started: float | None = None
        recovery_result_announced = False

        def coding_milestone(phase, tool):
            if phase in reported_milestones:
                return
            reported_milestones.add(phase)
            title = {
                "first_focused_diagnostic": "Focused diagnostic returned",
                "first_source_edit": "Source change recorded",
                "first_useful_operation": "Relevant result recorded",
            }[phase]
            emit_activity("context.coding_milestone", title=title, status="success",
                          operation_id=f"{task.task_id}:{phase}", metadata={
                              "phase": phase, "tool_name": tool,
                              "duration_ms": round((time.monotonic() - assignment_started) * 1000),
                              "model_requests": session.state.native_model_requests,
                              "model_wait_ms": session.state.native_model_wait_ms,
                          })
            event = {
                "first_focused_diagnostic": "coding.target_located",
                "first_source_edit": "coding.mutation_applied",
                "first_useful_operation": "coding.edit_started",
            }.get(phase)
            if event:
                try:
                    from mana_agent.multi_agent.communication.broadcast import publish_board_change
                    publish_board_change(
                        root=workspace.worktree_path, producer="coding", topic="coding",
                        event_type=event, task_id=task.task_id, root_task_id=task.task_id,
                        payload={"tool": tool, "phase": phase},
                    )
                except Exception:
                    pass

        def engineering_outcomes(name, arguments, result, observation):
            if name == ISOLATED_CHECK_TOOL and observation.classification is ProgressKind.REGRESSION:
                return {"diagnostic"}
            if not observation.meaningful:
                return set()
            dimensions = {dimension for dimension, _ in observation.contributions}
            outcome = set()
            if ProgressDimension.IMPLEMENTATION_PROGRESS in dimensions:
                outcome.add("implementation")
            purpose = result.get("purpose", arguments.get("purpose"))
            if name == ISOLATED_CHECK_TOOL and not (purpose == "baseline" and result.get("passed") is True):
                if ProgressDimension.VERIFICATION_PROGRESS in dimensions and purpose != "diagnostic":
                    outcome.add("verification")
                elif (ProgressDimension.DIAGNOSTIC_IMPROVEMENT in dimensions or purpose == "diagnostic"
                      or observation.reason == "observed_check_diagnostic" and result.get("passed") is False):
                    outcome.add("diagnostic")
            return outcome

        def engineering_feedback():
            current = implementation_readiness(progress, session.state)
            findings = list(dict.fromkeys(
                f"{row.get('tool', 'operation')} ({row['assessment']['reason'].replace('_', ' ')})"
                for row in progress.recent[-8:]
                if not row["positive"] or row["assessment"]["classification"] == "INVESTIGATION_PROGRESS"
            ))[-4:]
            if progress.edit_sources and not session.state.changed_files:
                direction = ("If these ranges establish the requested change, apply the smallest scoped edit now. "
                             "Otherwise resolve only the missing fact that would alter that edit. "
                             "If blocked by competing explanations, ask an eligible peer or run a focused diagnostic.")
            elif progress.recovery_cycles == 0:
                direction = ("Use the retained source to choose a scoped change or focused diagnostic when supported. "
                             "If a missing fact changes that decision, investigate that fact.")
            else:
                direction = ("Choose a materially different way to resolve the remaining uncertainty. "
                             "Use a discriminating check, inspect a missing dependency, or repair the observed failure. "
                             "If the evidence establishes a concrete blocker, report it through the result tool.")
            return " ".join(filter(None, (
                f"{progress.decisions_without_outcome} settled decisions since the last engineering outcome. "
                f"Objective: {safe_text(progress_goal, limit=320, protected=activity.protected_text if activity else ())}.",
                current, f"Recent observations: {', '.join(findings)}." if findings else "", direction,
            )))

        def record_progress(observations, *, inspecting=False, target_located=False, outcome=()):
            nonlocal no_progress_result_required, recovery_started, review_stall, stall_review_applied
            if realtime_write_progress:
                decision = progress.advance_engineering(observations, max_evidence_misses, inspecting=inspecting,
                                                        target_located=target_located, outcome=outcome)
                if progress.recovery_episode and outcome:
                    emit_telemetry("recovery.completed", task_id=task.task_id, operation_id=progress.recovery_episode,
                                   recovery_attempt=progress.recovery_attempt, recovery_strategy="native_replan",
                                   duration_seconds=None if recovery_started is None else time.monotonic() - recovery_started,
                                   recovery_outcome="recovered", completion_impact="continuing")
                    progress.recovery_episode = ""
                    recovery_started = None
                    review_stall = ""
                    stall_review_applied = False
                    try:
                        from mana_agent.multi_agent.communication.broadcast import publish_board_change
                        publish_board_change(
                            root=workspace.worktree_path, producer="coding", topic="coding",
                            event_type="coding.recovered", task_id=task.task_id, root_task_id=task.task_id,
                            payload={"recovery_attempt": progress.recovery_attempt},
                        )
                    except Exception:
                        pass
                if outcome:
                    review_stall = ""
                if (target_located and not outcome and review_coding
                        and stall_review_source_key and stall_review_source_key != source_key()):
                    review_stall = "current_target_context_changed"
                if "diagnostic" in outcome and review_coding:
                    review_stall = "material_diagnostic_available"
                if progress.previous_directives and str(progress.previous_directives[-1]).startswith("START_EDIT") and inspecting and not outcome:
                    review_stall = "investigation_continued_after_edit_guidance"
                if decision != "replan":
                    if progress.recovering and target_located and not outcome:
                        return ("Current target source arrived. If it supports the requested behavior, edit now. "
                                "Otherwise resolve only the fact that would change the patch.")
                    return None
                if not progress.recovery_episode:
                    progress.recovery_episode = "coding-recovery-" + uuid.uuid4().hex
                    recovery_started = time.monotonic()
                    emit_telemetry("recovery.started", task_id=task.task_id, operation_id=progress.recovery_episode,
                                   recovery_strategy="native_replan", recovery_attempt=progress.recovery_attempt,
                                   reason_code="no_engineering_progress")
                    emit_telemetry("progress.stalled", task_id=task.task_id, operation_id=progress.recovery_episode,
                                   reason_code="no_engineering_progress", engine="internal")
                    emit_activity("coding.progress", title="Coding stalled without an engineering outcome",
                                  summary="Recent decisions did not produce an edit, new diagnostic, or verification outcome.",
                                  status="warning", task_id=task.task_id, backend=self.name,
                                  operation_id=progress.recovery_episode,
                                  metadata={"reason_code": "CODING_NO_PROGRESS", "last_tool": progress.last_action})
                    try:
                        from mana_agent.multi_agent.communication.broadcast import publish_board_change
                        publish_board_change(
                            root=workspace.worktree_path, producer="coding", topic="coding",
                            event_type="coding.stalled", task_id=task.task_id, root_task_id=task.task_id,
                            payload={"reason": "no_engineering_progress"},
                        )
                    except Exception:
                        pass
                else:
                    emit_telemetry("recovery.started", task_id=task.task_id, operation_id=progress.recovery_episode,
                                   recovery_strategy="native_replan", recovery_attempt=progress.recovery_attempt,
                                   reason_code="continued_engineering_stall")
                if review_coding and not stall_review_applied:
                    review_stall = "settled_decisions_without_engineering_outcome"
                return engineering_feedback()
            meaningful = any(item.meaningful for item in observations)
            decision = progress.advance(observations, max_evidence_misses, continue_after_recovery=usage_estimates_only)
            if usage_estimates_only and progress.recovery_episode and decision == "replan":
                return None
            if progress.recovery_episode and (meaningful or decision in {"replan", "exhausted"}):
                emit_telemetry("recovery.completed", task_id=task.task_id, operation_id=progress.recovery_episode,
                               duration_seconds=time.monotonic() - recovery_started if recovery_started else None,
                               recovery_attempt=progress.recovery_attempt, recovery_strategy="native_replan",
                               reason_code="recovery_exhausted" if decision == "exhausted" else None,
                               recovery_outcome="recovered" if meaningful else (
                                   "replanning" if decision == "replan" else "exhausted"
                               ),
                               completion_impact="terminal_decision_required" if decision == "exhausted" else "continuing")
                progress.recovery_episode = ""
                recovery_started = None
                stall_review_applied = False
            if decision == "exhausted":
                no_progress_result_required = True
                if investigation and not adaptive_mode:
                    return ("Recovery did not establish additional findings. Submit the investigation report "
                            "with current evidence and the unresolved blocker.")
                return (
                    "Recovery did not advance the assignment. Use the offered recovery actions. "
                    f"If reporting via {CODING_RESULT_TOOL}, describe the actual blocker or submit a verified outcome."
                )
            elif decision == "replan":
                progress.recovery_episode = "coding-recovery-" + uuid.uuid4().hex
                recovery_started = time.monotonic()
                if review_coding and not stall_review_applied:
                    review_stall = "settled_actions_did_not_advance_the_assignment"
                emit_telemetry("recovery.started", task_id=task.task_id, operation_id=progress.recovery_episode,
                               recovery_strategy="native_replan", recovery_attempt=progress.recovery_attempt,
                               reason_code="no_progress")
                emit_telemetry("progress.stalled", task_id=task.task_id, operation_id=progress.recovery_episode,
                               reason_code="no_progress", engine="internal")
                detail = ("Recent actions yielded no new goal-relevant evidence. Use the available "
                          "observations to choose the next authorized action that advances the task.")
                emit_activity("coding.progress", title="Coding progress review",
                              summary="Recent actions did not advance the assignment. The model is choosing another action.",
                              status="warning", task_id=task.task_id, backend=self.name,
                              operation_id=f"coding-no-progress-{task.task_id}-{turn}",
                              metadata={"reason_code": "CODING_NO_PROGRESS", "cycles": progress.cycles,
                                        "last_tool": progress.last_action})
                return detail if not review_coding else None
            return None

        def assess_result(name, arguments, result, call_id):
            started = time.monotonic()
            observation = progress.assess(
                name, arguments, result, goal=progress_goal, targets=progress_targets, engineering=realtime_write_progress,
            )
            if utility_mode != "disabled":
                try:
                    redundancy = "equivalent_evidence" if observation.repetition else ""
                    utility_store.annotate_last(
                        progress=observation.classification.value, useful=observation.meaningful,
                        redundancy=redundancy,
                    )
                except Exception:
                    pass
            receipt = result.get("execution") or {}
            operation = result.get("operation_id") or receipt.get("operation_id") or call_id
            emit_telemetry(
                "progress.assessed", task_id=task.task_id, operation_id=operation, tool_name=name, engine="internal",
                action_fingerprint=observation.action, evidence_fingerprint=observation.evidence,
                progress_policy=SCORING_POLICY, progress_classification=observation.classification.value,
                progress_score=observation.score, progress_confidence=observation.confidence,
                progress_reason=observation.reason, recovery_strategy=observation.recovery,
                repetition_detected=bool(observation.repetition), regression_detected=bool(observation.regression),
                duration_seconds=time.monotonic() - started,
            )
            if observation.meaningful:
                emit_telemetry("progress.detected", task_id=task.task_id, operation_id=operation,
                               tool_name=name, engine="internal")
                if observation.evidence and name in REPOSITORY_EVIDENCE_TOOLS:
                    emit_telemetry("evidence.discovered", task_id=task.task_id, operation_id=operation,
                                   tool_name=name, engine="internal")
                if (realtime_write_progress and name == ISOLATED_CHECK_TOOL and arguments.get("criterion")
                        and result.get("purpose", arguments.get("purpose")) == "diagnostic"):
                    coding_milestone("first_focused_diagnostic", name)
            if name == ISOLATED_CHECK_TOOL and "passed" in result:
                try:
                    from mana_agent.multi_agent.communication.broadcast import publish_board_change
                    publish_board_change(
                        root=workspace.worktree_path, producer="verification", topic="verification",
                        event_type="verification.passed" if result.get("passed") is True else "verification.failed",
                        task_id=task.task_id, root_task_id=task.task_id,
                        payload={"passed": bool(result.get("passed")), "tool": name},
                    )
                except Exception:
                    pass
            if name == INVESTIGATE and result.get("observations"):
                emit_telemetry("coding.investigation", task_id=task.task_id, operation_id=operation,
                               engine="internal", investigation_calls=1)
            if observation.recovery == "change_investigation_strategy":
                result = {**result, "recovery": {"category": "multi_action_cycle",
                                                "guidance": "Recent actions returned equivalent observations. "
                                                            "Choose a different relevant strategy."}}
            elif feedback := recovery_feedback(name, result):
                category, guidance = feedback
                result = {**result, "recovery": {"category": category, **(result.get("recovery") or {}),
                                                 "guidance": guidance}}
            if observation.regression:
                result = {**result, "progress_notice": "The comparable check newly observed failures. "
                                                       "Inspect the failures before claiming verified progress."}
            return observation, result

        def observe_results(indexed_calls, *, pending=False):
            nonlocal last_working_summary, last_evidence_summary, last_readiness, last_consultation_signals
            projection_started = time.monotonic()
            observations = []
            target_located = False
            outcome = set()
            reused_ranges = 0
            last_result_index = None
            inspecting = True
            for index, call in indexed_calls:
                message = messages[index]
                try:
                    result = json.loads(message.content)
                except (TypeError, ValueError):
                    continue
                if not isinstance(result, dict):
                    continue
                last_result_index = index
                name, arguments = call["name"], call.get("args") or {}
                inspecting &= name in REPOSITORY_EVIDENCE_TOOLS
                observed, result = assess_result(name, arguments, result, message.tool_call_id)
                observations.append(observed)
                if realtime_write_progress:
                    target_located |= progress.observe_source_context(name, result, targets=progress_targets)
                    outcome.update(engineering_outcomes(name, arguments, result, observed))
                if usage_estimates_only and "first_successful_mutation" not in reported_milestones and any(
                    row.get("status") == "applied" for row in result.get("mutations", ()) if isinstance(row, dict)
                ):
                    reported_milestones.add("first_successful_mutation")
                    emit_telemetry("coding.first_mutation", task_id=task.task_id, operation_id=message.tool_call_id,
                                   engine="internal", tool_name=name, time_to_first_successful_mutation_ms=round(
                                       (time.monotonic() - assignment_started) * 1000))
                if usage_estimates_only and observed.meaningful:
                    coding_milestone("first_useful_operation", name)
                    if any(row.get("status") in {"applied", "partial"} for row in result.get("mutations") or ()
                           if isinstance(row, dict)):
                        coding_milestone("first_source_edit", name)
                if adaptive_mode and name in REPOSITORY_EVIDENCE_TOOLS:
                    fingerprint = _evidence_result_fingerprint(result)
                    reused = sum(bool(row.get("reused") or row.get("reused_source_lines"))
                                 for row in exact_source_rows(name, result)) if realtime_write_progress else 0
                    reused_ranges += reused
                    if fingerprint and progress.already_displayed(fingerprint) and not observed.meaningful:
                        result = {"ok": True, "reused": True, "path": result.get("path"),
                                  "sha256": result.get("sha256"),
                                  "source_evidence": result.get("source_evidence"),
                                  "start_line": result.get("start_line"), "end_line": result.get("end_line"),
                                  "repository_evidence_refs": result.get("repository_evidence_refs", []),
                                  "summary": "Identical observation already present in this assignment. Use the earlier result."}
                    elif realtime_projection and name in FILE_EVIDENCE_READS | {"read_symbol", "context_read_artifact"} and result.get("reused"):
                        if not isinstance(result.get("content"), str):
                            retained = []
                            path = result.get("path")
                            if path and session.dispatcher.read_cache is not None:
                                retained = list(session.dispatcher.read_cache.source_ranges(path))
                            if path:
                                retained.extend(session.dispatcher._retained_rows(path))
                            start, end = result.get("start_line") or 1, result.get("end_line")
                            lines = {}
                            for item in retained:
                                first, last = item.get("start_line"), item.get("end_line")
                                if type(first) is not int or type(last) is not int or not isinstance(item.get("content"), str):
                                    continue
                                chunk = item["content"].splitlines(keepends=True)
                                for number in range(first, last + 1):
                                    offset = number - first
                                    if 0 <= offset < len(chunk):
                                        lines[number] = chunk[offset]
                            if end is None:
                                end = max(lines) if lines else 0
                            if lines and type(end) is int and all(number in lines for number in range(int(start), int(end) + 1)):
                                result["content"] = "".join(lines[number] for number in range(int(start), int(end) + 1))
                                result["restored_from_retained"] = True
                        result["summary"] = (f"Source lines {result.get('start_line')}–{result.get('end_line')} of "
                                             f"{result.get('path')} are already covered at this version. "
                                             "Use the retained source and choose the next scoped action. "
                                             "Read only missing coverage.")
                serialized = json.dumps(result, ensure_ascii=False)
                if result.get("artifact_ref") and len(serialized) > 8_000:
                    from mana_agent.context_cost.compression import engineering_projection

                    focus = f"{arguments.get('symbol', '')} {arguments.get('query', '')} {progress_goal}"
                    projected = engineering_projection(result, focus=focus)
                    candidate = json.dumps(projected, ensure_ascii=False)
                    if len(candidate) < len(serialized):
                        emit_activity("context.compacted", title="Retained coding tool detail",
                                      metadata={"tool_name": name, "original_bytes": len(serialized.encode()),
                                                "retained_bytes": len(candidate.encode()),
                                                "omitted_ranges": projected.get("omitted_ranges", [])})
                        serialized = candidate
                messages[index] = message.model_copy(update={"content": serialized})
            if realtime_projection and last_result_index is not None:
                update = {}
                if not realtime_write_progress:
                    context_summary = working_context_summary(progress, session.state)
                    if context_summary != last_working_summary:
                        update["working_context"] = last_working_summary = context_summary
                relevant_paths = [
                    *task.allowed_files, *reversed(progress.diagnostic_paths[-6:]),
                    *reversed(session.state.changed_files[-6:]), *reversed(progress.relevant_paths[-6:]),
                ]
                evidence_summary = current_summaries(file_evidence, relevant_paths, scope=scope,
                                                     assignment=evidence_assignment)
                if evidence_summary != last_evidence_summary:
                    update["current_file_evidence"] = last_evidence_summary = evidence_summary
                if update:
                    current = messages[last_result_index]
                    payload = json.loads(current.content)
                    messages[last_result_index] = current.model_copy(update={"content": json.dumps(
                        {**payload, **update}, ensure_ascii=False,
                    )})
            if realtime_write_progress and last_result_index is not None:
                current = messages[last_result_index]
                payload = json.loads(current.content)
                readiness = implementation_readiness(progress, session.state)
                if readiness != last_readiness:
                    payload["implementation_readiness"] = readiness or "No current implementation context is retained."
                    last_readiness = readiness
                messages[last_result_index] = current.model_copy(update={"content": json.dumps(payload, ensure_ascii=False)})
            if pending and realtime_write_progress:
                action_wait["engineering_context"] = {"target_located": target_located, "outcome": sorted(outcome)}
                return
            recovery_started_at = time.monotonic()
            notice = record_progress(observations, inspecting=inspecting and last_result_index is not None,
                                     target_located=target_located, outcome=outcome)
            if last_result_index is not None:
                last = messages[last_result_index]
                result = json.loads(last.content)
                retained = ""
                if realtime_write_progress and progress.recovering and result.get("reused"):
                    retained = "Use the retained source. This operation returned previously observed evidence."
                if notice and retained and retained not in notice:
                    notice = f"{notice} {retained}"
                elif retained and not notice:
                    notice = retained
                if notice:
                    messages[last_result_index] = last.model_copy(update={
                        "content": json.dumps({**result, "progress_notice": notice}, ensure_ascii=False),
                    })
            elif notice:
                messages.append(UserMessage(notice))
            start_stall_review()
            if realtime_write_progress and last_result_index is not None:
                emit_telemetry("coding.evidence", task_id=task.task_id, operation_id=messages[last_result_index].tool_call_id,
                               engine="internal", source_ranges_reused=reused_ranges,
                               evidence_processing_ms=(recovery_started_at - projection_started) * 1000,
                               recovery_processing_ms=(time.monotonic() - recovery_started_at) * 1000)

        def request_selection_correction(code: str, detail: str, selections):
            session.state.native_pending_calls = []
            emit_activity("coding.progress", title="Coding tool selection rejected", summary=detail,
                          status="rejected", task_id=task.task_id, backend=self.name,
                          operation_id=f"coding-selection-{task.task_id}-{turn}", metadata={
                              "reason_code": code, "offered_tools": sorted(offered_names),
                              **({"remaining_tool_calls": remaining, "remaining_model_turns": max_turns - turn - 1}
                                 if not usage_estimates_only else {}),
                          })
            identity = progress.correction_key(code, selections)
            repeated = identity in progress.corrections
            if repeated:
                messages.append(UserMessage("The same selection was rejected after correction. Choose a different authorized action."))
            else:
                progress.corrections[:] = [*progress.corrections[-255:], identity]
            if not usage_estimates_only and max_turns - turn == 1:
                raise StructuredOutputError(f"The model turn budget cannot cover a tool selection correction. {detail}")
            if no_progress_result_required:
                raise StructuredOutputError(f"Coding recovery exhausted its selection corrections. {detail}")
            progress.last_action = selections[0][0] if selections else "the last selection"
            if notice := record_progress([ProgressAssessment(
                ProgressKind.REPETITIVE_ACTION if repeated else ProgressKind.INSUFFICIENT_EVIDENCE,
                "repeated_selection_rejection" if repeated else "selection_rejected",
                ineffective=usage_estimates_only or repeated,
            )]):
                messages.append(UserMessage(notice))
            checkpoint()

        admission_observation = getattr(self, "admission_observation", "")
        admission_producer = getattr(self, "admission_producer", "")
        admission_result = None
        if admission_observation and (admission_producer or consumed_admission != admission_observation):
            from mana_agent.coding.observation_requirements import ObservationRequirement

            selected = getattr(self, "admission_requirement", None)
            requirement = ObservationRequirement.model_validate(selected) if selected else None
            find_alternative = getattr(self, "find_admission_observation", None)
            rejected = set()
            observation = None
            while admission_observation and observation_inbox is not None:
                prior = next((message for message in messages
                              if message.message_id == f"shared-observation:{admission_observation}"), None)
                replay = None
                if prior and isinstance(prior.content, str) and "\n" in prior.content:
                    try:
                        previous = json.loads(prior.content.split("\n", 1)[1])
                        if isinstance(previous, dict) and previous.get("restored_source"):
                            replay = previous
                    except ValueError:
                        pass
                observation = await settled_thread(
                    observation_inbox.take, admission_observation, requirement, producer=admission_producer,
                    replay=replay,
                )
                if observation is not None:
                    break
                rejected.add(admission_observation)
                admission_observation = find_alternative(excluded=rejected) if find_alternative else ""
            if observation is None:
                reason = observation_inbox.last_unavailable if observation_inbox is not None else None
                if action_wait:
                    raise CodingReviewError("The required sibling observation changed during action approval.")
                checkpoint()
                raise ObservationUnavailable(rejected, reason)
            admission_result = observation
            for change in observation.get("receipt_facts", {}).get("changes", ()):
                if change.get("status") != "applied":
                    continue
                admission_mutation_versions[change["path"]] = change.get("after_sha256") or "missing"
                if change.get("old_path") and change["old_path"] != change["path"]:
                    admission_mutation_versions[change["old_path"]] = "missing"

        if action_wait:
            if admission_result is not None and consumed_admission != admission_observation:
                consumed_admission = admission_observation
                checkpoint()
            response = getattr(self, "resume_coding_action", None)
            if (not durable_approvals or not response or
                    response.get("inbox_item_id") != action_wait["inbox_item_id"]):
                raise ActionApprovalPending(action_wait["action_id"], action_wait["inbox_item_id"])
            call_id = action_wait["call_id"]
            original = next((call for message in messages for call in message.tool_calls if call.id == call_id), None)
            result_index = next((index for index, message in enumerate(messages)
                                 if isinstance(message, ToolResultMessage) and message.tool_call_id == call_id), None)
            prefix_count = (continuation.get("message_count", 0) if isinstance(continuation, dict)
                            else getattr(continuation, "message_count", 0))
            if original is None or result_index is None or result_index < prefix_count:
                raise PermissionError("The approved coding action has no matching unsettled tool call.")
            if cancel_ev.is_set():
                raise asyncio.CancelledError()
            settled = action_wait.get("engineering_context", {})
            target_located = bool(settled.get("target_located"))
            outcome = set(settled.get("outcome", ()))
            if response.get("approval_id"):
                arguments = {key: value for key, value in original.args.items()
                             if key not in {"after", "depends_on"} and key not in LEGACY_INSPECTION_METADATA}
                tool_result = await settled_thread(session.handle_function_call, {
                    "call_id": call_id, "name": original.name, "arguments": arguments, "caller": original.caller,
                }, approval_id=response["approval_id"])
                output = tool_result["output"]
                try:
                    _check_action_approval(output)
                except ActionApprovalPending as pending:
                    if pending.inbox_item_id and pending.action_id != action_wait["action_id"]:
                        messages[result_index] = messages[result_index].model_copy(update={"content": output})
                        action_wait = {**action_wait, "action_id": pending.action_id, "inbox_item_id": pending.inbox_item_id,
                                       "call_id": call_id}
                        checkpoint()
                    raise
                resumed_result = json.loads(output)
                observation, resumed_result = assess_result(original.name, arguments, resumed_result, call_id)
                if realtime_write_progress:
                    target_located |= progress.observe_source_context(original.name, resumed_result, targets=progress_targets)
                    outcome.update(engineering_outcomes(original.name, arguments, resumed_result, observation))
                if notice := record_progress([observation], target_located=target_located, outcome=outcome):
                    resumed_result["progress_notice"] = notice
                output = json.dumps(resumed_result, ensure_ascii=False)
            else:
                status = "expired" if response.get("status") == "expired" else "denied"
                observation, denial = assess_result(original.name, original.args, {
                    "ok": False, "error_code": f"approval_{status}",
                    "error": f"The exact action approval {status}. Choose an authorized alternative.",
                }, call_id)
                record_progress([observation], target_located=target_located, outcome=outcome)
                output = json.dumps(denial)
            messages[result_index] = messages[result_index].model_copy(update={"content": output})
            action_wait = None
            checkpoint()

        realtime_bindings = {}
        def background_review():
            return review_coding if callable(getattr(review_coding, "drain", None)) else None

        review_snapshot = None
        previous_directive = ""

        def source_key():
            return canonical_digest([progress_goal, progress.edit_sources, session.state.changed_files,
                                     progress.recovery_episode, progress.checks])

        def apply_ready_reviews():
            nonlocal review_stall, previous_directive, stall_review_applied, stall_review_source_key
            coordinator = background_review()
            if coordinator is None:
                return None
            applied = False
            try:
                drained = coordinator.drain()
            except Exception:
                drained = []
            for point, decision in drained:
                if point == "stalled" and review_snapshot != source_key():
                    if progress.recovering and not session.state.changed_files:
                        review_stall = "current_target_context_changed"
                    continue
                applied = True
                if (point == "mission" and not decision.terminal_coding_result() and not source_changes
                        and not action_wait and getattr(decision, "independent_assignments", ())
                        and not session.state.changed_files):
                    if team_profile.adaptive_multi_agent_enabled and len(decision.independent_assignments) > 1:
                        self._delegate_independent = [
                            item.model_dump(mode="json") for item in decision.independent_assignments
                        ]
                        return json.dumps({
                            "disposition": "blocked",
                            "summary": "Delegating independent coding assignments.",
                            "blocker_kind": "repository",
                        }, ensure_ascii=False)
                guidance = decision.guidance() if point == "stalled" else decision.summary
                if point == "stalled":
                    stall_review_applied = True
                    stall_review_source_key = source_key()
                    review_stall = ""
                    previous_directive = guidance[:1000]
                    progress.previous_directives.append(previous_directive)
                    try:
                        from mana_agent.multi_agent.communication.broadcast import publish_board_change
                        publish_board_change(
                            root=workspace.worktree_path, producer="supervision", topic="review",
                            event_type="supervision.directive", task_id=task.task_id,
                            root_task_id=activity.root_task_id if activity else task.task_id,
                            payload={"directive": getattr(decision, "directive", ""),
                                                                "target": getattr(decision, "target", ""),
                                                                "review_id": decision.review_id},
                        )
                    except Exception:
                        pass
                messages.append(UserMessage(f"Main coding review ({decision.action.value}): {guidance}"))
            if applied:
                checkpoint()
            return None

        def stall_review_observation():
            return {
                "reason": review_stall,
                "objective": progress_goal,
                "acceptance_criteria": list(task.acceptance_criteria),
                "recent_findings": [row["assessment"]["reason"] for row in progress.recent[-8:]],
                "recovery_attempt": progress.recovery_attempt,
                "inspection_rounds": progress.inspection_streak,
                "duplicate_observations": progress.duplicate_observations,
                "failed_attempts": progress.failed_attempts,
                "previous_directive": previous_directive,
                "previous_directives": list(progress.previous_directives),
                "decisions_since_outcome": progress.decisions_without_outcome,
                "first_edit_selected": first_edit_selected,
                "first_actionable_source_at": progress.first_actionable_source_at,
                "implementation_readiness": implementation_readiness(progress, session.state),
                "exact_source_ranges": dict(progress.edit_ranges),
                "source_coverage": coverage_observation(
                    progress, session.state,
                    coverage=session.dispatcher._coverage_index() if hasattr(session.dispatcher, "_coverage_index") else None,
                ),
                "source_revisions": {path: progress.edit_sources.get(path) for path in list(progress.edit_sources)[-8:]},
                "changed_files": list(session.state.changed_files),
                "recent_searches_and_reads": [
                    row.get("tool") for row in session.state.executed_operations[-12:]
                ],
                "write_allowed": bool(realtime_write_progress),
                "working_context": working_context_summary(progress, session.state),
                "verification_status": (session.state.verification_results[-1] if session.state.verification_results else {}),
                "peer_capacity": {
                    "consultation_enabled": bool(getattr(self, "advisory_inbox", None)),
                },
                "paths": list(progress.edit_sources)[-8:],
            }

        def start_stall_review():
            nonlocal review_stall, review_snapshot, stall_review_source_key
            if not (review_coding and review_stall and not (
                    stall_review_applied and review_stall in {
                        "settled_decisions_without_engineering_outcome",
                        "settled_actions_did_not_advance_the_assignment",
                        "advisory_review_unavailable",
                    })):
                return
            if coordinator := background_review():
                current_key = source_key()
                if current_key != stall_review_source_key:
                    observation = stall_review_observation()
                    observation["source_key"] = current_key
                    try:
                        coordinator.start("stalled", observation)
                    except RuntimeError:
                        emit_activity("coding.progress", title="Main stall review unavailable", status="warning",
                                      task_id=task.task_id, operation_id=f"{task.task_id}:stall:{current_key}")
                    review_snapshot = stall_review_source_key = current_key
                review_stall = ""

        if saved_native:
            replay_changed = False
            for index, message in enumerate(messages):
                if not (message.message_id or "").startswith("shared-observation:"):
                    continue
                event_id = message.message_id.removeprefix("shared-observation:")
                if observation_inbox is not None and observation_inbox.replay_is_current(event_id, str(message.content)):
                    continue
                messages[index] = message.model_copy(update={"content": json.dumps({
                    "ok": False, "historical": True, "error_code": "SIBLING_OBSERVATION_UNAVAILABLE",
                    "error": "This previously delivered sibling observation is no longer current and authorized.",
                })})
                replay_changed = True
            if replay_changed:
                session.state.native_continuation = continuation = None
                checkpoint()

        def observe_delivery(observation):
            result = observation.get("result")
            if isinstance(result, dict) and realtime_write_progress:
                name = "read_file" if observation.get("restored_source") else observation.get("tool", "")
                progress.observe_source_context(name, result, targets=progress_targets)

        if admission_result is not None:
            observe_delivery(admission_result)
            message_id = f"shared-observation:{admission_observation}"
            if consumed_admission != admission_observation or not any(message.message_id == message_id for message in messages):
                messages.append(UserMessage(
                    "Required observation from an authorized sibling assignment. Check current source before acting.\n"
                    + json.dumps(admission_result, ensure_ascii=False),
                    message_id=message_id,
                ))
            consumed_admission = admission_observation
            checkpoint()

        if recovered_dispatch:
            checkpoint()

        selected_verification = getattr(self, "selected_verification", None)
        if selected_verification:
            call_id = f"{task.task_id}:selected-verification"
            message_id = f"selected-verification:{call_id}"
            recover_check = getattr(self, "selected_verification_receipt", None)
            if not callable(recover_check) or not session.dispatcher.is_tool_allowed(ISOLATED_CHECK_TOOL):
                raise CodingReviewError("The selected verification has no admitted isolated tool binding.")
            receipt = recover_check(call_id)
            if receipt is None:
                observed = await settled_thread(session.handle_function_call, {
                    "type": "function_call", "name": ISOLATED_CHECK_TOOL,
                    "arguments": json.dumps(selected_verification), "call_id": call_id,
                })
                receipt = recover_check(call_id)
                if receipt is None:
                    raise CodingReviewError("The selected verification did not settle: " + str(observed["output"])[:300])
            if not any(message.message_id == message_id for message in messages):
                messages.append(UserMessage(
                    "The mission's selected verification settled.\n" + json.dumps(receipt, ensure_ascii=False),
                    message_id=message_id,
                ))
                checkpoint()

        while usage_estimates_only or turn < max_turns:
            if cancel_ev.is_set():
                raise asyncio.CancelledError()
            if observation_inbox is not None:
                cursor = observation_inbox.cursor
                for observation in observation_inbox.drain():
                    observe_delivery(observation)
                    messages.append(UserMessage(
                        "Observation from an authorized sibling assignment. Use the supplied result or status "
                        "for this decision. Check current source before acting on it.\n"
                        + json.dumps(observation, ensure_ascii=False),
                        message_id=f"shared-observation:{observation['event_id']}",
                    ))
                if cursor != observation_inbox.cursor:
                    checkpoint()
            if advisory_inbox is not None:
                attached_advice = False
                for reply in advisory_inbox.drain():
                    messages.append(UserMessage("Advisory peer observation only. Check current source before use. "
                                                + json.dumps(reply, ensure_ascii=False)))
                    record_consultation_replies(reply)
                    attached_advice = True
                if attached_advice:
                    checkpoint()
            if realtime_write_progress:
                actionable_source = progress.actionable_source(workspace.worktree_path, scope=scope)
            if applied := apply_ready_reviews():
                return applied
            start_stall_review()
            if adaptive_mode and no_progress_result_required and not recovery_result_announced:
                messages.append(UserMessage(recovery_result_instruction))
                recovery_result_announced = True
            elif not no_progress_result_required:
                recovery_result_announced = False
            context_started = time.monotonic()
            remaining = max(0, session.state.max_tool_calls - session.state.tool_calls_executed)
            write_budget = None
            offered_names: set[str] = set()
            if adaptive_mode:
                definitions = tool_defs
                if realtime_write_progress:
                    readiness = implementation_readiness(progress, session.state)
                    if readiness != last_readiness:
                        messages.append(UserMessage("Implementation readiness:\n" + (
                            readiness or "No current implementation context is retained.")))
                        last_readiness = readiness
                        if progress.edit_sources and not session.state.changed_files:
                            emit_activity("coding.progress", title="Implementation readiness available",
                                          summary=readiness[:240], status="running", task_id=task.task_id,
                                          metadata={"reason_code": "CODING_EDIT_READY"})
                            try:
                                from mana_agent.multi_agent.communication.broadcast import publish_board_change
                                publish_board_change(
                                    root=workspace.worktree_path, producer="coding", topic="coding",
                                    event_type="coding.edit_ready", task_id=task.task_id,
                                    root_task_id=task.task_id,
                                    payload={"paths": list(progress.edit_sources)[-8:]},
                                )
                            except Exception:
                                pass
                    if team_profile.consultation_enabled:
                        from mana_agent.multi_agent.communication.consultation import consultation_signals
                        signals = consultation_signals(progress)
                        rendered = ", ".join(signals)
                        if rendered and rendered != last_consultation_signals:
                            messages.append(UserMessage(
                                "Consultation is optional. Signals: " + rendered +
                                ". You may edit, diagnose, consult a peer, replan, or report a blocker."))
                            last_consultation_signals = rendered
                if no_progress_result_required or (not adaptive_write and not usage_estimates_only
                        and (remaining == 0 or max_turns - turn == 1)):
                    keep = {CODING_RESULT_TOOL}
                    from mana_agent.config.agent_broadcast import CONSULT_PEER_TOOL, load_agent_broadcast_config
                    if no_progress_result_required and team_profile.consultation_enabled:
                        keep.add(CONSULT_PEER_TOOL)
                    definitions = [entry for entry in definitions if entry["function"]["name"] in keep]
                if not adaptive_write:
                    offered_names = {entry["function"]["name"] for entry in definitions}
                    if not usage_estimates_only:
                        model_with_tools = bind_tools(definitions)
            if adaptive_write:
                if not usage_estimates_only:
                    tool_reserve = 2
                    if session.state.changed_files or source_changes:
                        isolated_checks = [receipt for receipt in session.state.verification_results
                                           if receipt.get("tool") == ISOLATED_CHECK_TOOL]
                        # Retain a focused check after the latest write for bounded assignments.
                        if (not isolated_checks
                                or not isolated_check_follows_latest_write(session.state.executed_operations)):
                            tool_reserve = 1
                        elif verification_evidence(isolated_checks, [])[1]:
                            tool_reserve = 0
                    write_budget = AdaptiveWriteBudget(remaining, max_turns - turn, tool_reserve)
                    definitions = [entry for entry in definitions if write_budget.allows(entry["function"]["name"])]
                if not usage_estimates_only:
                    instruction = " ".join(part for part in
                                           ((write_budget.instruction() if write_budget else ""),
                                            working_context_summary(progress, session.state)) if part)
                    definitions = [
                        {**entry, "function": {**entry["function"],
                         "description": f"{entry['function']['description']} {instruction}"}}
                        if entry["function"]["name"] == CODING_RESULT_TOOL else entry
                        for entry in definitions
                    ]
                offered_names = {entry["function"]["name"] for entry in definitions}
                if not usage_estimates_only:
                    model_with_tools = bind_tools(definitions)
            if usage_estimates_only:
                inventory = tuple(entry["function"]["name"] for entry in definitions)
                if inventory not in realtime_bindings:
                    realtime_bindings[inventory] = bind_tools(definitions)
                model_with_tools = realtime_bindings[inventory]

            finish_proposal = patch_proposal and (
                max_turns - turn == 1 or session.state.tool_calls_executed >= session.state.max_tool_calls
                or evidence_misses >= max_evidence_misses
            )
            if utility_mode != "disabled" and not finish_proposal:
                try:
                    latest_check = (session.state.verification_results[-1].get("result", {})
                                    if session.state.verification_results else {})
                    offered = definitions if adaptive_mode else tool_defs
                    eligible = tuple(
                        entry["function"]["name"] for entry in offered
                        if session.dispatcher.is_tool_allowed(entry["function"]["name"])
                    ) or session.dispatcher.eligible_tool_names()
                    last_utility = score_tools(DecisionContext(
                        goal=progress_goal, eligible=eligible, registrations=registrations,
                        relevant_paths=tuple(progress.relevant_paths),
                        diagnostic_paths=tuple(progress.diagnostic_paths),
                        changed_files=tuple(session.state.changed_files),
                        last_check_passed=latest_check.get("passed") if latest_check else None,
                        language_server_available=session.dispatcher.can_use_language_server(),
                        workspace_mutated=bool(session.state.changed_files or source_changes),
                        recovering=progress.recovering, observations=utility_store,
                        last_progress=progress.recent[-1]["assessment"]["classification"] if progress.recent else "",
                        verification_incomplete=bool((getattr(session.state, "verification_recommendation", None) or {}).get("incomplete_coverage")),
                        verification_risk=str((getattr(session.state, "verification_recommendation", None) or {}).get("risk_level") or ""),
                        actionable_source=actionable_source if realtime_write_progress else None,
                    ), mode=utility_mode)
                    emit_telemetry(
                        "tool.decision", task_id=task.task_id, operation_id=f"utility-{task.task_id}-{turn}",
                        engine="internal", utility_policy=last_utility.policy, utility_mode=utility_mode,
                        recommended_tool=last_utility.recommended or None,
                        missing_signals=last_utility.missing_signals,
                        utility_overhead_ms=last_utility.overhead_ms,
                        status="failed" if last_utility.failed else "success",
                    )
                    if utility_mode == "advisory" and last_utility.hint:
                        messages.append(UserMessage(last_utility.hint))
                except Exception:
                    last_utility = None
            if finish_proposal:
                messages.append(UserMessage(
                    "Use the current observations to return the scoped patch now. If a specific unresolved fact "
                    "prevents a safe patch, return the typed missing_evidence response for that fact. "
                    "No further tools are available in this proposal."
                ))
            realtime_context = None
            if realtime_projection:
                governor = model_with_tools.context_cost_governor
                runner = session.dispatcher.runner
                if governor is not None and activity and activity.conversation_id and activity.repository_id:
                    from mana_agent.context_cost.compression import normalize_permitted_result

                    def retain_context(value):
                        with activity.publication():
                            return governor.artifacts.put(
                                normalize_permitted_result(value), session_id=activity.conversation_id,
                                repository_id=activity.repository_id, workspace_id=runner.workspace_id,
                                content_type="execution/result",
                            ).artifact_id
                else:
                    retain_context = None
                retained_source = ()
                if session.dispatcher.read_cache is not None:
                    paths = list(dict.fromkeys([*progress.edit_sources, *progress.relevant_paths, *progress_targets]))
                    retained_source = tuple(
                        row for path in paths[-8:] for row in session.dispatcher._retained_rows(path)
                    )
                realtime_context = RealtimeCodingContext(
                    focus=progress_goal, relevant_paths=frozenset(progress_targets | set(progress.relevant_paths)),
                    diagnostic_paths=frozenset(progress.diagnostic_paths), source_tools=REPOSITORY_EVIDENCE_TOOLS
                    - {"context_read_artifact", INVESTIGATE, "repository_evidence_integrate"},
                    settled_call_ids=frozenset(operation["call_id"] for operation in session.state.executed_operations
                                               if operation.get("call_id")),
                    retain=retain_context, retained_source=retained_source,
                )
            if callable(getattr(self, "charge_model", None)):
                self.charge_model()
            prepared_read = None
            on_finalized_tool = None
            if (usage_estimates_only and isinstance(model_with_tools, NativeLLMEngine)
                    and model_with_tools.endpoint == "responses"
                    and session.dispatcher.native_tool_workers is not None and activity is not None
                    and activity.supervisor is not None and not no_progress_result_required
                    and {"read_file", "repo_search"} & offered_names):
                from mana_agent.coding.native_stream import NativeStreamRead

                session.dispatcher.source_output_bytes = SOURCE_OUTPUT_BYTES
                prepared_read = NativeStreamRead(
                    session.dispatcher, offered_names, cancel_ev,
                    limit=min(tool_limit or self.max_concurrency, session.dispatcher.native_tool_workers.limit),
                )

                async def on_finalized_tool(call):
                    if (realtime_context is not None and call.id in realtime_context.prior_call_ids
                            or any(call.id == prior.id for message in messages for prior in message.tool_calls)):
                        return
                    await settled_thread(prepared_read.admit, call)
            if realtime_write_progress:
                emit_telemetry("coding.evidence", task_id=task.task_id, operation_id=f"context-{task.task_id}-{turn}",
                               engine="internal", host_context_ms=(time.monotonic() - context_started) * 1000)
            started = time.monotonic()
            session.state.native_model_requests += 1
            try:
                try:
                    try:
                        response = await self._await_model_turn(
                            task.task_id, turn, model_with_tools, messages, continuation, cancel_ev,
                            realtime_context=realtime_context, on_finalized_tool=on_finalized_tool,
                        )
                    except Exception as exc:
                        if (not adaptive_mode or (not usage_estimates_only and max_turns - turn < 3)
                                or cancel_ev.is_set()):
                            raise
                        if (realtime_context is not None and isinstance(exc, ProviderRequestError)
                                and exc.failure is not None and exc.failure.error_code == "context_length_exceeded"
                                and not getattr(exc, "response_accepted", False)):
                            # The provider rejected the request before execution. Keep its accepted
                            # prefix and try the same call with only mandatory groups.
                            realtime_context.mandatory_only = True
                        elif isinstance(exc, ContextBudgetExceeded) and realtime_context is None:
                            snapshot = exc.decision.snapshot
                            if (exc.decision.reason != "context_hard_limit"
                                    or snapshot.utilization_ratio < snapshot.budget.hard_limit_ratio):
                                raise
                            compacted = compact_adaptive_history(messages, continuation)
                            if compacted is None:
                                raise
                            messages = compacted
                        elif isinstance(exc.__cause__ or exc, (ConnectError, ConnectTimeout)):
                            observation, _ = assess_result("coding_model", {}, {"provider_unavailable": True},
                                                           f"model-{task.task_id}-{turn}")
                            record_progress([observation])
                        else:
                            # An interrupted accepted request requires provider and receipt reconciliation.
                            raise
                        if callable(getattr(self, "charge_model", None)):
                            self.charge_model()
                        turn += 1
                        session.state.native_model_requests += 1
                        response = await self._await_model_turn(
                            task.task_id, turn, model_with_tools, messages, continuation, cancel_ev,
                            realtime_context=realtime_context, on_finalized_tool=on_finalized_tool,
                        )
                    if realtime_context is not None and realtime_context.selected is not None:
                        messages = realtime_context.selected.messages
                finally:
                    session.state.native_model_wait_ms += round((time.monotonic() - started) * 1000)
            except InvalidResponseError as exc:
                if prepared_read is not None and prepared_read.reads:
                    raise RuntimeError("A finalized read was already admitted. Reconcile its receipt before continuing.") from exc
                if not adaptive_mode or exc.reason_code not in {
                    "tool_not_offered", "tool_arguments_invalid", "empty_response", "tool_call_id_reused",
                }:
                    raise
                if exc.reason_code == "tool_arguments_invalid":
                    code = "TOOL_ARGUMENTS_INVALID"
                    detail = (f"{exc.public_detail or 'The previous tool arguments failed validation.'} "
                              "Resubmit needed calls using only the arguments declared in each offered tool schema.")
                    name = getattr(exc, "tool_name", "")
                    properties = next((entry["function"]["parameters"].get("properties", {}) for entry in definitions
                                       if entry["function"]["name"] == name), {})
                    if properties:
                        detail += f" {name} accepts {', '.join(properties)}."
                    search_properties = properties
                    if name in {"repo_batch_search", "batch_search_files"}:
                        search_properties = properties.get("patterns", {}).get("items", {}).get("properties", {})
                        detail += (" Put each query and its scope inside patterns, an array of objects. "
                                   "For example, patterns: [{\"query\": \"name\", \"paths\": [\"src\"]}]. "
                                   "Use repo_search for a single query.")
                    bounds = search_properties.get("context", {})
                    if name in {"repo_search", "repo_batch_search", "batch_search_files"} and {"minimum", "maximum"} <= bounds.keys():
                        detail += f" For context, use {bounds['minimum']} through {bounds['maximum']} lines."
                elif exc.reason_code == "tool_not_offered":
                    name = getattr(exc, "tool_name", "")
                    unauthorized = (name in session.dispatcher.tool_contracts
                                    and not session.dispatcher.is_tool_allowed(name))
                    code = "TOOL_NOT_AUTHORIZED" if unauthorized else "TOOL_NOT_OFFERED"
                    detail = ("The previous reply selected a tool outside the assignment's authorization."
                              if unauthorized else "The previous reply selected a tool outside the offered set. "
                              "Choose from the tools offered now.")
                    if offered_names and not no_progress_result_required:
                        detail += f" Offered tools: {', '.join(sorted(offered_names))}."
                else:
                    code = exc.reason_code.upper()
                    detail = f"{exc.public_detail or 'The provider returned an invalid tool response.'} {action_instruction}"
                messages.append(UserMessage(detail))
                select = getattr(exc, "selection_identity", "")
                request_selection_correction(code, detail,
                    [(getattr(exc, "tool_name", "") or "provider", {"identity": select or detail})])
                turn += 1
                continue
            usage = getattr(response, "usage", None)
            if usage is not None and hasattr(usage, "model_dump"):
                for name, value in usage.model_dump().items():
                    if isinstance(value, int):
                        session.state.total_tokens[name] = session.state.total_tokens.get(name, 0) + value
            if adaptive_mode and checkpoint(poll=True):
                # The response was based on older source. Ask for a fresh selection before dispatch.
                turn += 1
                continue
            raw_tool_calls = getattr(response, "tool_calls", None) or []
            if adaptive_mode and no_progress_result_required and any(
                call.get("name") not in offered_names for call in raw_tool_calls
            ):
                request_selection_correction("TOOL_NOT_OFFERED", recovery_result_instruction,
                                             [(call.get("name", ""), {}) for call in raw_tool_calls])
                turn += 1
                continue
            if utility_mode != "disabled" and last_utility is not None and raw_tool_calls:
                selected = raw_tool_calls[0].get("name")
                emit_telemetry(
                    "tool.decision", task_id=task.task_id,
                    operation_id=f"utility-select-{task.task_id}-{turn}",
                    engine="internal", utility_policy=last_utility.policy, utility_mode=utility_mode,
                    recommended_tool=last_utility.recommended or None, selected_tool=selected,
                    missing_signals=last_utility.missing_signals, status="selected",
                )
            protocol_pending = getattr(response, "protocol_pending", False)
            protocol_events = getattr(response, "protocol_events", ())
            if investigation:
                report_calls = [call for call in raw_tool_calls if call.get("name") == INVESTIGATION_REPORT_TOOL]
                if report_calls:
                    report_call = report_calls[0]
                    caller = report_call.get("caller") or {}
                    arguments = report_call.get("args")
                    if (len(raw_tool_calls) != 1 or protocol_pending or protocol_events
                            or caller.get("type") not in {None, "direct"}
                            or not report_call.get("id") or not isinstance(arguments, dict)):
                        raise StructuredOutputError(INVESTIGATION_REPORT_INSTRUCTION)
                    session.state.native_continuation = None
                    session.state.native_pending_calls = []
                    return json.dumps(arguments, ensure_ascii=False)
                if not raw_tool_calls and not protocol_pending:
                    raise StructuredOutputError(INVESTIGATION_REPORT_INSTRUCTION)
            if finish_proposal and raw_tool_calls:
                raise RuntimeError("The selected model requested more repository tools instead of returning a patch "
                                   "or a concrete missing evidence requirement.")
            evidence_only = bool(raw_tool_calls) and all(
                call.get("name") in REPOSITORY_EVIDENCE_TOOLS for call in raw_tool_calls
            )
            if evidence_only and not (adaptive_mode or investigation) and evidence_misses >= max_evidence_misses:
                raise RuntimeError("Repeated repository reads yielded no new evidence. "
                                   "The selected model did not continue with a different authorized action.")
            continuation = getattr(response, "continuation", None)
            session.state.native_continuation = continuation.model_dump(mode="json") if continuation else None
            session.state.native_messages = [message.model_dump(mode="json") if hasattr(message, "model_dump") else message for message in messages]
            session.state.native_pending_calls = [
                call.get("id") or call.get("tool_call_id")
                for call in raw_tool_calls
                if call.get("id") or call.get("tool_call_id")
            ]
            for item in protocol_events:
                if item.get("type") == "program":
                    session.handle_program_item(item)
                elif item.get("type") == "program_output":
                    session.handle_program_output(item)
            if (protocol_pending and not raw_tool_calls and not no_progress_result_required
                    and not (write_budget and write_budget.result_only)):
                response_msg = getattr(response, "message", None)
                if response_msg is None:
                    response_msg = AssistantMessage(content=str(getattr(response, "content", "") or ""))
                messages.append(response_msg)
                if usage_estimates_only:
                    observation = ProgressAssessment(ProgressKind.INSUFFICIENT_EVIDENCE,
                                                     "no_settled_program_operations", ineffective=True)
                    if notice := record_progress([observation]):
                        messages.append(UserMessage(notice))
                    checkpoint()
                else:
                    session.state.native_messages = [message.model_dump(mode="json") if hasattr(message, "model_dump") else message for message in messages]
                turn += 1
                continue

            tool_calls = raw_tool_calls
            if any(call.get("name") == WAIT_FOR_SOURCE for call in tool_calls):
                from mana_agent.coding.native_recovery import dispatch_checkpoint
                from mana_agent.multi_agent.tools.operation_policy import validate_arguments

                messages.append(getattr(response, "message", None) or AssistantMessage(content="", tool_calls=tool_calls))
                call = tool_calls[0]
                allowed_wait = (len(tool_calls) == 1 and call.get("name") == WAIT_FOR_SOURCE
                                and WAIT_FOR_SOURCE in offered_names and observation_inbox is not None and not call.get("caller")
                                and not protocol_pending and not protocol_events)
                result = {"ok": False, "error_code": "SELECT_AUTHORIZED_OBSERVATION_WAIT_ALONE", "executed": 0}
                if allowed_wait:
                    arguments = call.get("args") or {}
                    try:
                        validate_arguments(arguments, source_wait_tool()["function"]["parameters"], redact_keys=True)
                    except (TypeError, ValueError):
                        result = {"ok": False, "error_code": "INVALID_OBSERVATION_WAIT", "executed": 0}
                    else:
                        native_dispatch = dispatch_checkpoint(session.dispatcher.runner, tool_calls, None)
                        if not checkpoint():
                            emit_activity("coding.progress", title="Waiting for sibling source", status="running",
                                          operation_id=call["id"], metadata={"phase": "observation_wait"})
                            try:
                                result = await observation_inbox.wait_for_source(**arguments, cancelled=cancel_ev)
                            except asyncio.CancelledError:
                                emit_activity("coding.progress", title="Sibling source wait cancelled", status="cancelled",
                                              operation_id=call["id"])
                                raise
                            emit_activity("coding.progress", title="Sibling source wait settled",
                                          status="success" if result["ok"] else "failed",
                                          operation_id=call["id"], metadata={"reason_code": result.get("error_code")})
                for selected in tool_calls:
                    observed = result
                    if prepared_read is not None and selected["id"] in prepared_read.reads:
                        observed = await settled_thread(prepared_read.project, selected["name"],
                                                        selected.get("args") or {}, selected["id"])
                    observation = observed.get("observation")
                    observation_id = observation.get("event_id") if isinstance(observation, dict) else None
                    messages.append(ToolResultMessage(content=json.dumps(observed, ensure_ascii=False),
                                                      tool_call_id=selected["id"], caller=selected.get("caller"),
                                                      message_id=f"shared-observation:{observation_id}" if observation_id else None))
                session.state.native_pending_calls = []
                checkpoint()
                turn += 1
                continue
            if not tool_calls and continuation is not None:
                # The receipt covers the assistant reply too, including a text-only
                # debugging report that will resume through the research handoff.
                messages.append(
                    getattr(response, "message", None)
                    or AssistantMessage(content=getattr(response, "content", "") or "")
                )
                session.state.native_messages = [message.model_dump(mode="json") for message in messages]
            if adaptive_mode:
                terminal_calls = [call for call in tool_calls if call.get("name") == CODING_RESULT_TOOL]
                if terminal_calls:
                    call = terminal_calls[0]
                    try:
                        if len(tool_calls) != 1 or protocol_pending or (call.get("caller") or {}).get("type") not in {None, "direct"}:
                            raise ValueError("Submit one direct terminal result by itself.")
                        outcome = result_model.model_validate(call.get("args"))
                        if outcome.disposition == "complete" and task.requires_repository_write:
                            if task.context.get("runtime_capability_change") and outcome.wiring is None:
                                raise ValueError("Completion requires source-backed runtime wiring.")
                            if callable(getattr(self, "validate_adaptive_completion", None)):
                                # The gateway owns fresh checkout evidence and the assessed required scope.
                                self.validate_adaptive_completion()
                            else:
                                from mana_agent.coding.verification_evidence import completion_evidence

                                _observed, sufficient, _outcome = completion_evidence(
                                    session.state.verification_results, [],
                                    recommendation=session.state.verification_recommendation)
                                if not sufficient:
                                    raise ValueError("Completion requires passing verification that covers the assessed change impact.")
                        if (outcome.disposition == "complete" and not task.requires_repository_write
                                and not any(row.get("ok") for row in session.state.executed_operations)):
                            raise ValueError("Complete the diagnosis using an observed tool result.")
                        if review_coding and outcome.disposition == "complete":
                            decision = await settled_thread(review_coding, "completion", {
                                "proposal": outcome.model_dump(mode="json"),
                                "changed_files": list(session.state.changed_files),
                                "working_context": working_context_summary(progress, session.state),
                            })
                            if decision.action is not ContinuationAction.FINALIZE:
                                messages.append(getattr(response, "message", None) or AssistantMessage(
                                    content="", tool_calls=tool_calls,
                                ))
                                answer_reviewed_calls(tool_calls, decision)
                                if terminal := decision.terminal_coding_result():
                                    return json.dumps(terminal, ensure_ascii=False)
                                turn += 1
                                continue
                        return outcome.model_dump_json()
                    except ValueError as exc:
                        prerequisite_id = None
                        if usage_estimates_only and isinstance(exc, CompletionVerificationRequired):
                            prerequisite_id = f"verification-required:{exc.evidence_revision}"
                            already_reported = any(entry.role == "tool" and entry.message_id == prerequisite_id
                                                   for entry in messages)
                        else:
                            terminal_rejections += 1
                            already_reported = terminal_rejections > 1
                        detail = (describe_decision_validation(exc, result_model.model_json_schema())
                                  if isinstance(exc, ValidationError) else str(exc))
                        reason = "VERIFICATION_REQUIRED" if prerequisite_id else "CODING_RESULT_REJECTED"
                        emit_activity("coding.progress", title="Coding result rejected", summary=detail,
                                      status="rejected", task_id=task.task_id, backend=self.name,
                                      operation_id=f"coding-result-{task.task_id}-{turn}",
                                      metadata={"reason_code": reason})
                        if already_reported:
                            raise StructuredOutputError(f"Coding result was rejected after correction. {detail}") from None
                        if not usage_estimates_only and turn + 1 >= max_turns:
                            raise StructuredOutputError(f"No model turn remains to correct the coding result. {detail}") from None
                        messages.append(getattr(response, "message", None) or AssistantMessage(content="", tool_calls=tool_calls))
                        for requested in tool_calls:
                            messages.append(ToolResultMessage(content=json.dumps({
                                "ok": False, "error_code": "CODING_RESULT_REJECTED",
                                "reason_code": reason, "error": detail,
                            }), tool_call_id=requested["id"], caller=requested.get("caller"),
                                message_id=prerequisite_id))
                        session.state.native_pending_calls = []
                        if prerequisite_id:
                            checkpoint()
                        turn += 1
                        continue
                if not tool_calls:
                    detail = f"The coding model must select an action or call {CODING_RESULT_TOOL}."
                    if missing_action_corrected:
                        raise StructuredOutputError(f"{detail} The model still returned no tool call after one correction.")
                    if not usage_estimates_only and turn + 1 >= max_turns:
                        raise StructuredOutputError(f"{detail} The model turn budget cannot cover a correction.")
                    missing_action_corrected = True
                    messages.append(UserMessage("The previous reply contained no coding tool call. " + action_instruction))
                    session.state.native_messages = [message.model_dump(mode="json") for message in messages]
                    emit_activity("coding.progress", title="Coding response needs correction", summary=detail,
                                  status="rejected", task_id=task.task_id, backend=self.name,
                                  operation_id=f"coding-action-{task.task_id}-{turn}",
                                  metadata={"reason_code": "missing_coding_tool_call"})
                    turn += 1
                    continue
            if not tool_calls:
                content_val = getattr(response, "content", response)
                if isinstance(content_val, list):
                    from mana_agent.utils.text import extract_model_text
                    final_summary = extract_model_text(content_val)
                else:
                    final_summary = str(content_val or "")
                if not final_summary.strip() and getattr(session.state, "executed_operations", []):
                    ops = [op["tool"] for op in session.state.executed_operations if op.get("ok", True)]
                    if ops:
                        final_summary = f"Successfully completed operations: {', '.join(ops[-5:])}."
                break

            result_start = len(messages)
            tools_started = time.monotonic()

            response_msg = getattr(response, "message", None)
            if response_msg is None:
                response_msg = AssistantMessage(
                    content=str(getattr(response, "content", "") or ""),
                    tool_calls=tool_calls,
                )
            messages.append(response_msg)
            session.state.native_messages = [message.model_dump(mode="json") if hasattr(message, "model_dump") else message for message in messages]

            compound = any(call.get("name") == INVESTIGATE for call in tool_calls)
            inspection_rejections = {}
            if adaptive_write or usage_estimates_only:
                unauthorized = frozenset(
                    call["name"] for call in tool_calls
                    if call["name"] in session.dispatcher.tool_contracts
                    and not session.dispatcher.is_tool_allowed(call["name"])
                )
                scoped_calls, rejection, rejected_call_id = validate_adaptive_group(
                    tool_calls, write_budget, offered_names, unauthorized_names=unauthorized,
                    allow_partial_inspection=realtime_write_progress,
                )
                if rejection:
                    code, detail = rejection
                    for call in tool_calls:
                        if not prepared_read or call["id"] not in prepared_read.reads:
                            session.dispatcher.publish_undispatched(call["name"], call["id"], {"error_code": code})
                        message = detail
                        if rejected_call_id and call["id"] != rejected_call_id:
                            message = "This call was not executed. Correct or omit the rejected call and resubmit the calls still needed."
                        messages.append(ToolResultMessage(content=json.dumps({
                            "ok": False, "executed": 0, "error_code": code, "error": message,
                            **({"rejected_call_id": rejected_call_id} if rejected_call_id else {}),
                            **({"remaining": remaining, "optional_remaining": write_budget.optional_calls}
                               if write_budget else {}),
                        }), tool_call_id=call["id"], caller=call.get("caller")))
                    selections = [(call["name"], call.get("args") or {}) for call in tool_calls
                                  if rejected_call_id is None or call["id"] == rejected_call_id]
                    request_selection_correction(code, detail, selections)
                    turn += 1
                    continue
                tool_calls = scoped_calls
                inspection_rejections = {call["id"]: call["inspection_rejection"] for call in tool_calls
                                         if "inspection_rejection" in call}
            if usage_estimates_only and not first_edit_selected:
                first_edit = next((call for call in tool_calls
                                   if classify_tool_operation(call["name"]) is OperationKind.WRITE), None)
                if first_edit:
                    first_edit_selected = True
                    emit_telemetry("coding.first_edit", task_id=task.task_id, operation_id=first_edit["id"],
                                   engine="internal", tool_name=first_edit["name"],
                                   model_requests_before_first_edit=session.state.native_model_requests,
                                   time_to_first_edit_ms=round((time.monotonic() - assignment_started) * 1000),
                                   model_wait_ms=session.state.native_model_wait_ms)
            session.dispatcher.source_output_bytes = SOURCE_OUTPUT_BYTES
            if isinstance(model_with_tools, NativeLLMEngine) and any(
                call.get("name") in REPOSITORY_EVIDENCE_TOOLS for call in tool_calls
            ):
                model_profile = model_with_tools.profile()
                limits = [limit for limit in (model_profile.context_window, model_profile.value("max_input_tokens")) if limit]
                if limits:
                    from mana_agent.config.settings import Settings
                    default_output = model_profile.max_output_tokens or 0
                    if model_with_tools.adapter is None:
                        default_output = max(1, int(default_output * Settings().mana_context_default_output_ratio))
                    output = next((model_with_tools.parameters[key] for key in
                        ("max_output_tokens", "max_tokens", "max_completion_tokens") if model_with_tools.parameters.get(key)),
                        default_output)
                    history = [message.model_dump(mode="json") for message in messages]
                    if continuation is not None and continuation.mode == "stateless":
                        history = [*continuation.items, *history[continuation.message_count:]]
                    input_limits = [limit for limit in (model_profile.value("max_input_tokens"),) if limit]
                    if model_profile.context_window:
                        input_limits.append(model_profile.context_window - output)
                    room = min(input_limits) - estimate_value_tokens(history) - estimate_value_tokens(model_with_tools.tools)
                    count = 4 if compound else len(tool_calls)
                    session.dispatcher.source_output_bytes = max(0, min(SOURCE_OUTPUT_BYTES, room // count // 2 - 512))
            elif adaptive_mode and compound:
                session.dispatcher.source_output_bytes = SOURCE_OUTPUT_BYTES // 4
            over_budget = not usage_estimates_only and len(tool_calls) > remaining and (adaptive_mode or evidence_only)
            if not (adaptive_write or usage_estimates_only) and ((len(tool_calls) > 1 and compound) or (over_budget and not compound)):
                for call in tool_calls:
                    detail = {"ok": False, "remaining": remaining, "executed": 0,
                              "error_code": "SELECT_INVESTIGATION_ALONE" if compound else "BUDGET_EXCEEDED",
                              "error": "Select investigate_repository on its own." if compound else
                                       "Select a smaller group or continue with the observations already collected."}
                    messages.append(ToolResultMessage(content=json.dumps(detail), tool_call_id=call["id"], caller=call.get("caller")))
                session.state.native_messages = [message.model_dump(mode="json") for message in messages]
                session.state.native_pending_calls = []
                evidence_misses += 1
                if adaptive_mode and evidence_misses > max_evidence_misses:
                    raise RuntimeError("The coding model repeatedly selected tool groups larger than its remaining budget")
                turn += 1
                continue

            may_request_approval = durable_approvals and any(
                session.dispatcher.runner.authority.policies[call["name"]].effect != "read_only"
                for call in tool_calls if call["name"] in session.dispatcher.runner.authority.policies
            )
            approval_group = usage_estimates_only and may_request_approval and len(tool_calls) > 1
            parallel = len(tool_calls) > 1 and (approval_group or
                                                self.parallel_scheduling_enabled and not may_request_approval)
            graph = None
            has_dependencies = any(
                key in source for call in tool_calls
                for source in (call.get("args") or {}, call.get("caller") or {})
                for key in ("after", "depends_on")
            )
            if parallel or inspection_rejections or adaptive_mode and (len(tool_calls) > 1 or has_dependencies):
                try:
                    graph = DependencyGraph.build(
                        tool_calls,
                        policies=session.dispatcher.runner.authority.policies,
                        workspace_root=workspace.worktree_path,
                    )
                    if not parallel and any(graph.nodes[parent].index > node.index
                                            for node in graph.nodes.values() for parent in node.dependencies):
                        raise ValueError("Place each prerequisite before its dependent in an approval-capable group.")
                except (TypeError, ValueError) as exc:
                    for call in tool_calls:
                        if not prepared_read or call["id"] not in prepared_read.reads:
                            session.dispatcher.publish_undispatched(
                                call["name"], call["id"], {"error_code": "INVALID_TOOL_DEPENDENCIES"},
                            )
                        messages.append(ToolResultMessage(
                            content=json.dumps({"ok": False, "executed": 0, "error_code": "INVALID_TOOL_DEPENDENCIES",
                                                "error": safe_text(str(exc))}),
                            tool_call_id=call["id"], caller=call.get("caller")))
                    session.state.native_pending_calls = []
                    if adaptive_mode:
                        observed, _ = assess_result(tool_calls[0]["name"], tool_calls[0].get("args") or {},
                                                    {"ok": False, "error_code": "INVALID_TOOL_DEPENDENCIES"},
                                                    tool_calls[0]["id"])
                        if notice := record_progress([observed]):
                            messages.append(UserMessage(notice))
                        checkpoint()
                    turn += 1
                    continue
            if inspection_rejections:
                for call_id, result in inspection_rejections.items():
                    node = graph.nodes[call_id]
                    node.status = "rejected"
                    node.result = result
                    node.error = result["error"]
                first = next(iter(inspection_rejections.values()))
                emit_activity("coding.progress", title="Coding inspection needs correction", summary=first["error"],
                              status="rejected", task_id=task.task_id, backend=self.name,
                              operation_id=f"coding-inspection-{task.task_id}-{turn}", metadata={
                                  "reason_code": first["error_code"], "count": len(inspection_rejections),
                              })
            if usage_estimates_only and activity is not None and activity.attempt_id and self.taskboard is not None:
                from mana_agent.coding.native_recovery import dispatch_checkpoint

                native_dispatch = dispatch_checkpoint(session.dispatcher.runner, tool_calls, graph)
                if checkpoint():
                    # Keep tool results ahead of steering added after the pending assistant message.
                    calls = set(session.state.native_pending_calls)
                    boundary = next(i for i, entry in reversed(list(enumerate(messages)))
                                    if entry.role == "assistant" and any(call.id in calls for call in entry.tool_calls))
                    rejected = [ToolResultMessage(content=json.dumps({
                        "ok": False, "executed": 0, "error_code": "SELECTION_CONTEXT_CHANGED",
                        "error": "Source or guidance changed before execution. Select the current authorized operation.",
                    }), tool_call_id=call.id, caller=call.caller)
                                for call in messages[boundary].tool_calls if call.id in calls]
                    messages[boundary + 1:boundary + 1] = rejected
                    session.state.native_pending_calls = []
                    checkpoint()
                    turn += 1
                    continue
            review_errors = {}
            review_outcomes = {}

            async def review_call(call_id, observation):
                try:
                    decision = await settled_thread(review_coding, "sensitive_action", {
                        **observation, "working_context": working_context_summary(progress, session.state),
                    })
                except CodingReviewError as error:
                    review_errors[call_id] = error
                    return {"ok": False, "executed": 0, "error_code": "MAIN_REVIEW_UNAVAILABLE",
                            "error": safe_text(str(error), protected=activity.protected_text if activity else ())}
                if decision.action is ContinuationAction.CONTINUE:
                    return None
                if terminal := decision.terminal_coding_result():
                    review_outcomes[call_id] = terminal
                return {"ok": False, "executed": 0, "error_code": "MAIN_REVIEW",
                        "decision": decision.action.value, "summary": decision.summary}

            gates = {call_id: partial(review_call, call_id, observation)
                     for call_id, observation in sensitive_observations(tool_calls).items()} if review_coding else {}
            if parallel:
                if (not usage_estimates_only
                        and len(tool_calls) > session.state.max_tool_calls - session.state.tool_calls_executed):
                    raise RuntimeError("The requested tool group exceeds the remaining coding tool budget")

                publish_coding_event(AgentEvent(
                    event_type="parallel.group.started",
                    task_id=task.task_id,
                    backend=self.name,
                    sequence=session._next_sequence(),
                    title=f"Tool group ({len(tool_calls)} operations)",
                    summary="Running ready operations according to their dependencies",
                    visibility="progress",
                    semantic_kind="tool_execution",
                    payload={"count": len(tool_calls), "concurrency": self.max_concurrency},
                ))

                def _on_parallel_event(event_name: str, data: dict[str, Any]) -> None:
                    if event_name == "tool.started":
                        session.state.tool_calls_executed += 1
                    elif event_name in {"tool.completed", "tool.waiting"}:
                        cid = data["call_id"]
                        tname = data["tool_name"]
                        arguments = graph.nodes[cid].arguments
                        dur = data.get("duration_ms", 0)
                        res = data.get("result", {})
                        if event_name == "tool.completed":
                            touched = []
                            if tname in {"write_file", "create_file", "edit_file", "multi_edit_file", "delete_file"}:
                                touched = [arguments.get("path")]
                            elif tname in {"apply_patch", "apply_patch_batch", "batch_write_files",
                                           "batch_apply_patches", "batch_move_files"}:
                                touched = res.get("touched_files") or res.get("changed_files") or res.get("files_changed") or []
                            elif tname == "batch_delete_files":
                                touched = res.get("deleted_files") or []
                            elif tname in {"run_command", "run_script_once", "shell"}:
                                command = arguments.get("command") or arguments.get("script")
                                if command:
                                    session.state.commands_run.append(str(command))
                            elif tname.startswith(("git_", "git.")):
                                git_cmd = tname.replace("git_", "").replace("git.", "")
                                session.state.commands_run.append(f"git {git_cmd}")
                            for path in touched:
                                if path and str(path) not in session.state.changed_files:
                                    session.state.changed_files.append(str(path))

                        out_prev = ""
                        if isinstance(res, dict):
                            out_prev = str(res.get("stdout") or res.get("output") or res.get("result") or res.get("summary") or "")[:300]
                        elif isinstance(res, str):
                            out_prev = res[:300]
                        session.state.executed_operations.append({
                            "tool": tname,
                            "fingerprint": operation_fingerprint(tname, arguments),
                            "call_id": cid,
                            "arguments": arguments,
                            "ok": bool(res.get("ok", True)) if isinstance(res, dict) else True,
                            "status": "waiting_approval" if event_name == "tool.waiting" else "success",
                            "output_preview": out_prev,
                            "duration_ms": dur,
                        })

                    elif event_name in {"tool.failed", "tool.skipped"}:
                        cid = data["call_id"]
                        tname = data["tool_name"]
                        arguments = graph.nodes[cid].arguments
                        dur = data.get("duration_ms", 0)
                        err = data.get("error", "")
                        session.state.errors.append(f"{tname}: {err}")
                        session.state.executed_operations.append({
                            "tool": tname,
                            "fingerprint": operation_fingerprint(tname, arguments),
                            "call_id": cid,
                            "arguments": arguments,
                            "ok": False,
                            "status": "failed",
                            "output_preview": str(err)[:300],
                            "duration_ms": dur,
                        })
                        if self.global_memory is not None:
                            try:
                                self.global_memory.record_failure(
                                    category="tool",
                                    attempted_action=f"{tname} {cid}",
                                    error=err,
                                    metadata={"tool_name": tname, "task_id": task.task_id},
                                )
                            except Exception:
                                pass

                fingerprints = {
                    call_id: operation_fingerprint(graph.nodes[call_id].tool_name, graph.nodes[call_id].arguments)
                    for call_id in graph.order
                }
                utility_scores = {}
                if utility_mode != "disabled":
                    try:
                        ranked = getattr(utility_store, "scores", None)
                        if isinstance(ranked, dict):
                            utility_scores = {
                                call_id: float(ranked.get(graph.nodes[call_id].tool_name, 0.0) or 0.0)
                                for call_id in graph.order
                            }
                    except Exception:
                        utility_scores = {}
                turn_results = await self.executor.execute_turn(
                    graph,
                    session.dispatcher,
                    on_event=_on_parallel_event,
                    cancel_ev=cancel_ev,
                    timeout_seconds=None if usage_estimates_only else 120.0,
                    ledger=scheduling_ledger,
                    fingerprints=fingerprints,
                    source_revision=lambda node: session.dispatcher.scheduling_revision(node.tool_name, node.arguments),
                    utility=utility_scores or None,
                    ready_policy=DEFAULT_READY_POLICY,
                    awaiting_approval=_awaiting_action_approval if approval_group else None,
                    concurrency_limit=tool_limit if self.parallel_scheduling_enabled else 1,
                    prepared_result=prepared_read.project if prepared_read and prepared_read.reads else None,
                    before_dispatch=gates,
                )
                emit_telemetry(
                    "scheduling.graph",
                    task_id=task.task_id,
                    operation_id=f"{task.task_id}:schedule:{turn}",
                    engine="internal",
                    status="completed",
                    scheduling={
                        "node_count": len(graph.nodes),
                        "dependency_count": len(graph.edges),
                        "ready_policy": DEFAULT_READY_POLICY,
                        "reused_count": sum(1 for node in graph.nodes.values() if node.reused),
                    },
                )
                if cancel_ev.is_set():
                    raise asyncio.CancelledError()

                settled_count = sum(node.status in {"completed", "failed"} for node in graph.nodes.values())
                publish_coding_event(AgentEvent(
                    event_type="parallel.group.completed",
                    task_id=task.task_id,
                    backend=self.name,
                    sequence=session._next_sequence(),
                    title="Tool group settled",
                    summary=f"Settled {settled_count} operations",
                    visibility="progress",
                    semantic_kind="tool_execution",
                    payload={"count": len(tool_calls)},
                ))

                # The provider receives a result in original order even for calls that must wait.
                pending_approval = None
                for tc in tool_calls:
                    call_id = tc.get("id") or str(tc.get("call_id") or "")
                    res_entry = turn_results.get(call_id)
                    node = graph.nodes[call_id]
                    if node.kind == OperationKind.WRITE and node.status == "completed":
                        from mana_agent.coding.verification_intelligence import retain_unaffected_receipts

                        changed = [str(row.get("path") or "") for row in ((node.result or {}).get("mutations") or ())
                                   if isinstance(row, dict)]
                        session.state.verification_results = retain_unaffected_receipts(
                            session.state.verification_results, changed)
                        scheduling_ledger.invalidate_paths(changed)
                    if (node.tool_name in {"verify_project", ISOLATED_CHECK_TOOL, "run_command", "run_script_once", "shell"}
                            and node.result and node.status in {"completed", "failed"}):
                        session.state.verification_results.append({
                            "tool": node.tool_name, "arguments": node.arguments, "result": node.result,
                        })
                        if node.tool_name == ISOLATED_CHECK_TOOL and node.result.get("verification_policy_scope"):
                            session.state.verification_recommendation = node.result["verification_policy_scope"]
                    output_str = res_entry.get("output", "") if res_entry else json.dumps({"ok": False, "error": "Not executed"})
                    messages.append(ToolResultMessage(content=output_str, tool_call_id=call_id, caller=tc.get("caller")))
                    if node.tool_name == "consult_peer" and output_str:
                        record_consultation_replies(json.loads(output_str))
                    session.state.native_pending_calls = [identity for identity in session.state.native_pending_calls if identity != call_id]
                    if node.status == "waiting_approval":
                        pending_approval = node
                    elif not approval_group:
                        _check_action_approval(output_str)

                if pending_approval is not None:
                    try:
                        _check_action_approval(turn_results[pending_approval.call_id]["output"])
                    except ActionApprovalPending as pending:
                        if pending.action_id and pending.inbox_item_id:
                            action_wait = {"action_id": pending.action_id, "inbox_item_id": pending.inbox_item_id,
                                           "call_id": pending_approval.call_id}
                            settled = {tc["id"]: tc for tc in tool_calls
                                       if graph.nodes[tc["id"]].status in {"completed", "failed", "rejected"}}
                            observe_results(((index, settled[message.tool_call_id])
                                            for index, message in enumerate(messages[result_start:], result_start)
                                            if isinstance(message, ToolResultMessage) and message.tool_call_id in settled),
                                            pending=True)
                            checkpoint()
                        raise

                # Checkpoint with supervisor if present
                if self.execution_supervisor is not None and hasattr(self.execution_supervisor, "record_action"):
                    try:
                        self.execution_supervisor.record_action(
                            task_id=task.task_id,
                            action_name="parallel_tools_turn",
                            changed_files=list(session.state.changed_files),
                        )
                    except Exception:
                        pass

                # Update TaskBoard progress if present
                if self.taskboard is not None and hasattr(self.taskboard, "update_task"):
                    try:
                        self.taskboard.update_task(
                            task_id=task.task_id,
                            progress=f"Executed {settled_count} operations",
                        )
                    except Exception:
                        pass

                if not adaptive_mode and session.state.tool_calls_executed >= session.state.max_tool_calls and not evidence_only:
                    renewed, renewal_reason = await self._evaluate_progress_and_renew_budget(
                        task=task,
                        session=session,
                        workspace=workspace,
                        llm=llm,
                        current_turn=turn,
                        max_turns=max_turns,
                    )
                    if renewed:
                        max_turns += self.renew_model_turns
                    else:
                        logger.warning(
                            "Tool calls limit (%d) reached for task %s and renewal rejected: %s",
                            session.state.max_tool_calls,
                            task.task_id,
                            renewal_reason,
                        )
                        break

            else:
                successful = set()
                op_names = []
                for index, tc in enumerate(tool_calls):
                    if cancel_ev.is_set():
                        raise asyncio.CancelledError()

                    fn_name = tc.get("name")
                    call_id = tc["id"]
                    node = graph.nodes[call_id] if graph else None
                    args = node.arguments if node else tc.get("args") or {}
                    if node and node.status == "pending" and (
                        failed := node.failed_prerequisites | (node.success_dependencies - successful)
                    ):
                        node.status = "skipped"
                        node.result = {
                            "ok": False, "executed": 0, "error_code": "DEPENDENCY_FAILED",
                            "error": "A required operation did not succeed.",
                            "dependencies": sorted(failed),
                        }
                    if node and node.status in {"skipped", "rejected"}:
                        session.dispatcher.publish_undispatched(fn_name, call_id, node.result)
                        messages.append(ToolResultMessage(content=json.dumps(node.result), tool_call_id=call_id,
                                                          caller=tc.get("caller")))
                        session.state.native_pending_calls = [
                            identity for identity in session.state.native_pending_calls if identity != call_id]
                        continue
                    if call_id in gates and (rejection := await gates[call_id]()):
                        session.dispatcher.publish_undispatched(fn_name, call_id, rejection)
                        messages.append(ToolResultMessage(content=json.dumps(rejection), tool_call_id=call_id,
                                                          caller=tc.get("caller")))
                        session.state.native_pending_calls.remove(call_id)
                        if node:
                            node.status, node.result = "rejected", rejection
                            graph.repair(failed=call_id, success_only=True)
                        continue

                    if (not usage_estimates_only and session.state.tool_calls_executed >= session.state.max_tool_calls
                            and fn_name != INVESTIGATE):
                        renewed, renewal_reason = await self._evaluate_progress_and_renew_budget(
                            task=task,
                            session=session,
                            workspace=workspace,
                            llm=llm,
                            current_turn=turn,
                            max_turns=max_turns,
                        )
                        if renewed:
                            max_turns += self.renew_model_turns
                        else:
                            logger.warning(
                                "Tool calls limit (%d) reached for task %s and renewal rejected: %s",
                                session.state.max_tool_calls,
                                task.task_id,
                                renewal_reason,
                            )
                            break

                    call_spec = {"call_id": call_id, "name": fn_name, "arguments": args, "caller": tc.get("caller")}
                    if adaptive_mode:
                        fn_output = await settled_thread(
                            session.handle_function_call, call_spec,
                            prepared_result=prepared_read.project if prepared_read and prepared_read.reads else None,
                        )
                    else:
                        fn_output = session.handle_function_call(call_spec)
                    op_names.append(fn_name)
                    if cancel_ev.is_set():
                        raise asyncio.CancelledError()
                    output_str = fn_output.get("output", "")
                    if graph and output_str:
                        observed = json.loads(output_str)
                        if isinstance(observed, dict) and observed.get("ok") is True and observed.get("approved", True):
                            successful.add(call_id)
                            node.status = "completed"
                        elif node.dependents:
                            node.status = "failed"
                            graph.repair(failed=call_id, success_only=True)

                    messages.append(ToolResultMessage(content=output_str, tool_call_id=call_id, caller=tc.get("caller")))
                    if fn_name == "consult_peer" and output_str:
                        record_consultation_replies(json.loads(output_str))
                    if not adaptive_mode:
                        session.state.native_messages = [message.model_dump(mode="json") for message in messages]
                    session.state.native_pending_calls = [identity for identity in session.state.native_pending_calls if identity != call_id]
                    try:
                        _check_action_approval(output_str)
                    except ActionApprovalPending as pending:
                        if durable_approvals and pending.action_id and pending.inbox_item_id:
                            action_wait = {"action_id": pending.action_id, "inbox_item_id": pending.inbox_item_id,
                                           "call_id": call_id}
                            completed = {call["id"]: call for call in tool_calls[:index + 1]}
                            for skipped in tool_calls[index + 1:]:
                                rejected = inspection_rejections.get(skipped["id"])
                                if rejected:
                                    completed[skipped["id"]] = skipped
                                messages.append(ToolResultMessage(
                                    content=json.dumps(rejected or {
                                        "ok": False, "executed": 0, "error_code": "WAITING_FOR_APPROVAL",
                                        "error": "This call was not dispatched while the earlier action waits.",
                                    }),
                                    tool_call_id=skipped["id"], caller=skipped.get("caller"),
                                ))
                            session.state.native_pending_calls = []
                            observe_results(((position, completed[message.tool_call_id])
                                            for position, message in enumerate(messages[result_start:], result_start)
                                            if isinstance(message, ToolResultMessage) and message.tool_call_id in completed),
                                            pending=True)
                            checkpoint()
                        raise

                    if not adaptive_mode and session.state.tool_calls_executed >= session.state.max_tool_calls and not evidence_only:
                        renewed, renewal_reason = await self._evaluate_progress_and_renew_budget(
                            task=task,
                            session=session,
                            workspace=workspace,
                            llm=llm,
                            current_turn=turn,
                            max_turns=max_turns,
                        )
                        if renewed:
                            max_turns += self.renew_model_turns
                        else:
                            logger.warning(
                                "Tool calls limit (%d) reached for task %s and renewal rejected: %s",
                                session.state.max_tool_calls,
                                task.task_id,
                                renewal_reason,
                            )
                            break

                seq_summary = (
                    f"Executed {len(op_names)} operation(s): {', '.join(op_names[:3])}"
                    if op_names else "No tool operations executed"
                )
                if self.execution_supervisor is not None and hasattr(self.execution_supervisor, "record_action"):
                    try:
                        self.execution_supervisor.record_action(
                            task_id=task.task_id,
                            action_name="sequential_tools_turn",
                            changed_files=list(session.state.changed_files),
                        )
                    except Exception:
                        pass

                if self.taskboard is not None and hasattr(self.taskboard, "update_task"):
                    try:
                        self.taskboard.update_task(
                            task_id=task.task_id,
                            progress=seq_summary,
                        )
                    except Exception:
                        pass

            if not patch_proposal and not adaptive_mode and not evidence_only and session.state.tool_calls_executed >= session.state.max_tool_calls:
                break

            if evidence_only:
                session.state.native_evidence_elapsed_ms += round((time.monotonic() - tools_started) * 1000)
            if adaptive_mode or investigation:
                calls = {call["id"]: call for call in tool_calls}
                observe_results((index, calls[message.tool_call_id])
                                for index, message in enumerate(messages[result_start:], result_start)
                                if isinstance(message, ToolResultMessage) and message.tool_call_id in calls)
            elif evidence_only:
                observed = set()
                for message in messages[result_start:]:
                    if isinstance(message, ToolResultMessage):
                        try:
                            result = json.loads(message.content)
                        except (TypeError, ValueError):
                            continue
                        if fingerprint := _evidence_result_fingerprint(result):
                            observed.add(fingerprint)
                novel = observed - seen_evidence
                seen_evidence.update(observed)
                evidence_misses = 0 if novel else evidence_misses + 1
                if not patch_proposal and evidence_misses == max_evidence_misses:
                    messages.append(UserMessage(
                        "Recent repository reads stopped producing new evidence. Use the retained results to select a useful action."
                    ))
            else:
                evidence_misses = 0

            if adaptive_mode or investigation:
                checkpoint()
            independent_result = review_errors and parallel and any(
                node.status == "completed" and cid not in gates and (node.result or {}).get("ok") is True
                for cid, node in graph.nodes.items()
            )
            for call in tool_calls:
                call_id = call["id"]
                if error := review_errors.get(call_id):
                    if not (independent_result and isinstance(error, SensitiveReviewRejected)):
                        raise error
                if call_id in review_outcomes:
                    return json.dumps(review_outcomes[call_id], ensure_ascii=False)
            turn += 1
            if turn >= max_turns and not final_summary and not adaptive_mode:
                renewed, renewal_reason = await self._evaluate_progress_and_renew_budget(
                    task=task,
                    session=session,
                    workspace=workspace,
                    llm=llm,
                    current_turn=turn,
                    max_turns=max_turns,
                )
                if renewed:
                    max_turns += self.renew_model_turns

        if not final_summary:
            emit_telemetry("budget.exhausted", task_id=task.task_id, reason_code="budget_exhausted", engine="internal")
            raise RuntimeError("Internal model loop exhausted its budget without a completion decision")

        return final_summary

    async def _evaluate_progress_and_renew_budget(
        self,
        *,
        task: CodingTask,
        session: ProgrammaticExecutionSession,
        workspace: WorkspaceContext,
        llm: Any,
        current_turn: int,
        max_turns: int,
    ) -> tuple[bool, str]:
        """Check for observable progress and evaluate whether model accepts budget renewal."""
        if self.renewals_count >= self.max_auto_renewals:
            return False, f"Maximum auto-renewals ({self.max_auto_renewals}) reached"

        changed_files = list(session.state.changed_files)
        commands_run = list(session.state.commands_run)
        tool_calls_executed = session.state.tool_calls_executed
        verification_results = list(session.state.verification_results)
        executed_operations = list(getattr(session.state, "executed_operations", []))

        # Require observable progress signals (operations executed, files modified, commands run, or tool results)
        if not changed_files and not commands_run and not verification_results and not executed_operations and tool_calls_executed == 0:
            return False, "No observable repository mutations, command runs, or tool operations executed"

        ops_summary = [
            {
                "tool": str(op["tool"]),
                "status": str(op["status"]),
                "ok": bool(op.get("ok", True)),
                "output_preview": str(op.get("output_preview", ""))[:120],
            }
            for op in executed_operations[-8:]
            if op.get("tool") and op.get("status") and op["status"] != "unknown"
        ]
        progress_prompt = (
            "You are Mana-Agent's progress evaluation judge.\n"
            "Evaluate whether concrete improvement or valid advancing work has been achieved toward the task goal, "
            "and decide whether to ACCEPT a budget extension.\n\n"
            f"Task Goal: {task.goal}\n"
            f"Executed Operations: {json.dumps(ops_summary, ensure_ascii=False)}\n"
            f"Files Touched: {json.dumps(changed_files)}\n"
            f"Commands Executed: {json.dumps(commands_run[-5:])}\n"
            f"Tool Calls Executed: {tool_calls_executed}\n"
            f"Recent Errors: {json.dumps(session.state.errors[-3:])}\n\n"
            "Rules:\n"
            "1. Progress is NOT limited to file creation or editing. Engineering tasks include Git operations "
            "(such as git push, commit, branch, merge), shell commands, inspection, testing, environment setup, and API workflows.\n"
            "2. ACCEPT (improvement_accepted=true) if valid, meaningful progress or correct actions have been performed toward the goal.\n"
            "3. REJECT (improvement_accepted=false) only if the agent is stuck in repetitive no-op calls, identical recurring failures, or taking actions completely unrelated to the goal.\n"
            "Return strictly JSON:\n"
            '{"improvement_accepted": true, "reason": "concise explanation", "confidence": 1.0}'
        )

        from pydantic import BaseModel, Field
        class ProgressDecision(BaseModel):
            improvement_accepted: bool
            reason: str = Field(min_length=1)
            confidence: float = Field(ge=0, le=1)
        from mana_agent.llm.messages import SystemMessage
        from mana_agent.utils.text import extract_model_text

        eval_msgs = [SystemMessage(content=progress_prompt)]
        decision = None
        if hasattr(llm, "decide") and callable(llm.decide):
            decision = await llm.decide(eval_msgs, ProgressDecision)
        elif hasattr(llm, "decide_sync") and callable(llm.decide_sync):
            decision = llm.decide_sync(eval_msgs, ProgressDecision)
        elif hasattr(llm, "ainvoke") and callable(llm.ainvoke):
            resp = await llm.ainvoke(eval_msgs)
            txt = extract_model_text(resp).strip()
            if txt.startswith("```"):
                txt = txt.removeprefix("```json").removeprefix("```").strip().removesuffix("```").strip()
            s, e = txt.find("{"), txt.rfind("}")
            if s >= 0 and e >= s:
                data = json.loads(txt[s : e + 1])
                decision = ProgressDecision.model_validate(data)
        elif hasattr(llm, "invoke") and callable(llm.invoke):
            resp = await asyncio.to_thread(llm.invoke, eval_msgs)
            txt = extract_model_text(resp).strip()
            if txt.startswith("```"):
                txt = txt.removeprefix("```json").removeprefix("```").strip().removesuffix("```").strip()
            s, e = txt.find("{"), txt.rfind("}")
            if s >= 0 and e >= s:
                data = json.loads(txt[s : e + 1])
                decision = ProgressDecision.model_validate(data)
        elif callable(llm):
            resp = await asyncio.to_thread(llm, eval_msgs)
            txt = extract_model_text(resp).strip()
            if txt.startswith("```"):
                txt = txt.removeprefix("```json").removeprefix("```").strip().removesuffix("```").strip()
            s, e = txt.find("{"), txt.rfind("}")
            if s >= 0 and e >= s:
                data = json.loads(txt[s : e + 1])
                decision = ProgressDecision.model_validate(data)

        if decision is not None:
            improvement_accepted, reason = decision.improvement_accepted, decision.reason
        else:
            improvement_accepted, reason = False, "Model progress evaluation unavailable"

        if not improvement_accepted:
            return False, f"Model rejected renewal: {reason or 'no substantial improvement verified'}"

        authorizer = getattr(self, "budget_renewal_authorizer", None)
        if callable(authorizer):
            authorized, allocation_reason = authorizer(task.task_id, self.renew_model_turns, self.renew_tool_calls)
            if not authorized:
                return False, allocation_reason
        self.renewals_count += 1
        session.state.max_tool_calls += self.renew_tool_calls

        publish_coding_event(
            AgentEvent(
                event_type="budget.renewed",
                task_id=task.task_id,
                backend=self.name,
                sequence=session._next_sequence(),
                title="Coding budget renewed",
                summary=f"Renewed budget (renewal #{self.renewals_count}): +{self.renew_tool_calls} tool calls, +{self.renew_model_turns} turns ({reason})",
                visibility="progress",
                payload={
                    "renewals_count": self.renewals_count,
                    "tool_calls_limit": session.state.max_tool_calls,
                    "reason": reason,
                },
            )
        )

        return True, f"Progress improvement accepted: {reason}"

    async def _run_batch_coding_workflow(
        self,
        task: CodingTask,
        workspace: WorkspaceContext,
        session: ProgrammaticExecutionSession,
        cancel_ev: asyncio.Event,
    ) -> str:
        """Advance one durable native tool loop; submission is a waiting result."""
        from mana_agent.execution.batch_loop import BatchTaskLoop
        if self.batch_manager is None:
            raise RuntimeError("OpenAI Batch transport is unavailable")
        loop = BatchTaskLoop(self.batch_manager, supervisor=self.execution_supervisor,
                             config=getattr(self, "batch_autonomous_config", None),
                             **getattr(self, "batch_authority", {}))
        messages = [
            {"role": "system", "content": self._workspace_instruction(workspace) + "\n" + CODING_DEBUGGING_HANDOFF_INSTRUCTION},
            {"role": "user", "content": json.dumps({
                "goal": task.goal, "requirements": task.requirements,
                "acceptance_criteria": task.acceptance_criteria, "allowed_files": task.allowed_files,
                "conversation_context": "Included in the task goal" if task.context.get("conversation_context_in_request") else task.relevant_context,
                "verification_commands": task.verification_commands,
            }, ensure_ascii=False)},
        ]
        def dispatch(name, args, call_id):
            output = session.handle_function_call({"name": name, "arguments": args, "call_id": call_id})
            return output["output"]
        result = loop.advance(
            task_id=task.task_id, goal=task.goal, root=workspace.worktree_path,
            model=self.model, provider=self.provider, messages=messages,
            tools=self._build_tool_definitions(session.dispatcher), dispatch=dispatch,
            authorize=getattr(self, "batch_authorize", None),
            resume={**task.context.get("batch_resume", {}),
                    "coding_continuation_id": task.context.get("coding_continuation_id"),
                    "coding_research_context": task.context.get("coding_research_context")},
        )
        session.state.changed_files = list(dict.fromkeys(result.get("changed_files", []) + session.state.changed_files))
        session.state.commands_run = list(result.get("commands_run", []))
        if result["status"] == "waiting_for_user":
            raise BatchHumanInput(result.get("answer") or "Batch task needs input", result.get("pending_approval_id", ""))
        if result["status"] not in {"completed", "debugging_handoff"}:
            raise RuntimeError(result.get("answer") or "Batch task failed")
        return result["answer"]

    async def _run_programmatic_workflow(
        self,
        task: CodingTask,
        workspace: WorkspaceContext,
        session: ProgrammaticExecutionSession,
        cancel_ev: asyncio.Event,
    ) -> str:
        """Execute task via OpenAI Programmatic Tool Calling lifecycle."""
        tool_defs = [{"type": "programmatic_tool_calling"}, *[
            {"type": "function", **item["function"], "allowed_callers": ["direct", "programmatic"]}
            for item in self._build_tool_definitions(session.dispatcher)
        ]]

        # If an LLM client or callable was provided, invoke it
        if callable(self.llm_client):
            if callable(getattr(self, "charge_model", None)):
                self.charge_model()
            handoff_task = task.model_copy(update={"requirements": [*task.requirements, CODING_DEBUGGING_HANDOFF_INSTRUCTION]})
            response = await asyncio.to_thread(self.llm_client, handoff_task, workspace, tool_defs, session)
            if not response:
                raise RuntimeError("Internal coding model returned no completion evidence")
            return str(response)

        if hasattr(self.llm_client, "execute_responses_stream"):
            if callable(getattr(self, "charge_model", None)):
                self.charge_model()
            handoff_task = task.model_copy(update={"requirements": [*task.requirements, CODING_DEBUGGING_HANDOFF_INSTRUCTION]})
            return await self.llm_client.execute_responses_stream(handoff_task, workspace, tool_defs, session)

        try:
            llm = self._get_or_create_llm()
        except Exception:
            llm = None
        if llm is not None:
            return await self._run_model_tool_loop(task, workspace, session, cancel_ev, llm=llm)

        raise RuntimeError("Selected internal coding model is unavailable; no direct-tool fallback was executed")

    async def _run_direct_tool_workflow(
        self,
        task: CodingTask,
        workspace: WorkspaceContext,
        session: ProgrammaticExecutionSession,
        cancel_ev: asyncio.Event,
    ) -> str:
        """Direct tool calling fallback when Programmatic Tool Calling is unsupported."""
        logger.info("Executing native internal coding task with Direct Tool Calling: %s", task.task_id)
        if callable(self.llm_client):
            if callable(getattr(self, "charge_model", None)):
                self.charge_model()
            handoff_task = task.model_copy(update={"requirements": [*task.requirements, CODING_DEBUGGING_HANDOFF_INSTRUCTION]})
            response = await asyncio.to_thread(self.llm_client, handoff_task, workspace, [], session)
            if not response:
                raise RuntimeError("Internal coding model returned no completion evidence")
            return str(response)

        try:
            llm = self._get_or_create_llm()
        except Exception:
            llm = None
        if llm is not None:
            return await self._run_model_tool_loop(task, workspace, session, cancel_ev, llm=llm)

        raise RuntimeError("Internal coding model is unavailable; no tool action was selected")

    async def stream(self, task: CodingTask, workspace: WorkspaceContext) -> AsyncIterator[AgentEvent]:
        loop = asyncio.get_running_loop()
        events: asyncio.Queue[AgentEvent] = asyncio.Queue(maxsize=1024)
        overflow: dict[str, AgentEvent] = {}
        overflow_lock = threading.RLock()
        scheduled = threading.BoundedSemaphore(1024)
        loop_thread = threading.get_ident()
        dropped = 0

        def enqueue(event: AgentEvent) -> None:
            try:
                events.put_nowait(event)
            except asyncio.QueueFull:
                # The hub journals each public event independently. Coalesce only
                # this stream's presentation backlog, retaining terminal outcomes.
                coalesce(event)

        def coalesce(event: AgentEvent) -> None:
            nonlocal dropped
            key = event.operation_id or event.event_id
            with overflow_lock:
                if key in overflow or len(overflow) < 1024:
                    overflow[key] = event
                else:
                    dropped += 1

        def collect(event: AgentEvent) -> None:
            if threading.get_ident() == loop_thread:
                enqueue(event)
            elif scheduled.acquire(blocking=False):
                def receive():
                    try:
                        enqueue(event)
                    finally:
                        scheduled.release()
                try:
                    loop.call_soon_threadsafe(receive)
                except RuntimeError:
                    scheduled.release()
            else:
                coalesce(event)

        async def produce() -> None:
            with coding_event_scope(collect):
                await self.execute(task, workspace)

        producer = asyncio.create_task(produce())
        try:
            while not producer.done() or not events.empty() or overflow:
                if events.empty() and overflow:
                    with overflow_lock:
                        pending = list(overflow.values())
                        overflow.clear()
                    for event in pending:
                        yield event
                    continue
                getter = asyncio.create_task(events.get())
                done, _ = await asyncio.wait({getter, producer}, return_when=asyncio.FIRST_COMPLETED)
                if getter in done:
                    yield getter.result()
                else:
                    getter.cancel()
                    await asyncio.gather(getter, return_exceptions=True)
            if dropped:
                yield AgentEvent(event_type="activity.degraded", task_id=task.task_id, backend="internal",
                    title="Activity stream exceeded its local buffer", status="waiting", visibility="progress",
                    summary="Some presentation updates require recovery from durable activity history.", payload={"dropped": dropped})
            await producer  # Preserve the original execution failure.
        finally:
            if not producer.done():
                await self.cancel(task.task_id)
                producer.cancel()
            await asyncio.gather(producer, return_exceptions=True)

    async def cancel(self, task_id: str) -> None:
        ev = self._cancellation_events.get(task_id)
        pending = self._pending_model_calls.get(task_id)
        if pending is not None and not pending.done():
            def stop_inference():
                if ev is not None:
                    ev.set()
                pending.cancel()
            try:
                pending.get_loop().call_soon_threadsafe(stop_inference)
            except RuntimeError:
                # The owner loop already shut down.
                pass
        elif ev is not None:
            ev.set()
        if task_id in self._task_statuses:
            prev = self._task_statuses[task_id]
            self._task_statuses[task_id] = CodingStatus(
                task_id=task_id,
                status="cancelled",
                backend=self.name,
                changed_files=prev.changed_files,
                error="Task cancelled by user request",
            )
        else:
            self._task_statuses[task_id] = CodingStatus(
                task_id=task_id,
                status="cancelled",
                backend=self.name,
                error="Task cancelled by user request",
            )

    async def get_status(self, task_id: str) -> CodingStatus:
        if task_id in self._task_statuses:
            return self._task_statuses[task_id]
        return CodingStatus(
            task_id=task_id,
            status="queued",
            backend=self.name,
        )

    def _get_current_git_commit(self, repo_root: str | Path) -> str:
        try:
            import subprocess
            res = subprocess.run(
                ["git", "rev-parse", "HEAD"],
                cwd=str(repo_root),
                capture_output=True,
                text=True,
                timeout=5,
            )
            if res.returncode == 0:
                return res.stdout.strip()
        except Exception:
            pass
        return ""

    def submit_code_analysis_batch(
        self,
        task: CodingTask,
        files: list[str],
        prompt: str,
        *,
        workspace: WorkspaceContext | None = None,
        instructions: str = "",
        model: str = "",
    ) -> Any:
        """Submit a bulk code analysis/review batch via OpenAI Batch API."""
        if self.batch_manager is None:
            raise RuntimeError("BatchLifecycleManager is not available on InternalCodingEngine")

        from mana_agent.batch.models import BatchItemRequest

        target_model = model or self.model
        if not target_model:
            raise ValueError("Batch analysis requires an explicitly selected model")
        raw_root = (
            getattr(workspace, "worktree_path", None)
            or getattr(workspace, "repository_path", None)
            or getattr(workspace, "repo_root", None)
            or getattr(task, "workspace_context", None)
            or "."
        )
        if hasattr(raw_root, "repo_root"):
            raw_root = raw_root.repo_root
        elif hasattr(raw_root, "worktree_path"):
            raw_root = raw_root.worktree_path
        repo_root = Path(raw_root)
        current_commit = self._get_current_git_commit(repo_root)

        items: list[BatchItemRequest] = []
        for idx, file_rel in enumerate(files):
            file_path = (repo_root / file_rel).resolve()
            if not file_path.is_relative_to(repo_root.resolve()):
                raise ValueError("Batch analysis file escapes the assigned workspace")
            content = ""
            file_sha = ""
            if file_path.is_file():
                try:
                    content = file_path.read_text(encoding="utf-8", errors="replace")
                    file_sha = hashlib.sha256(content.encode("utf-8")).hexdigest()
                except Exception as exc:
                    logger.warning("Could not read file %s for batch request: %s", file_path, exc)

            custom_id = f"{task.task_id}-review-{idx}-{Path(file_rel).name}"
            req_prompt = (
                f"{instructions}\n\nFile: {file_rel}\n```\n{content}\n```\n\nTask: {prompt}"
                if content
                else f"{instructions}\n\nFile: {file_rel}\n\nTask: {prompt}"
            )

            # Build request body matching the configured endpoint (/v1/responses preferred)
            if self.batch_manager.config.endpoint == "/v1/chat/completions":
                body = {
                    "model": target_model,
                    "messages": [
                        {"role": "system", "content": self.system_instruction},
                        {"role": "user", "content": req_prompt},
                    ],
                }
                url = "/v1/chat/completions"
            else:
                body = {
                    "model": target_model,
                    "input": req_prompt,
                }
                url = "/v1/responses"

            items.append(
                BatchItemRequest(
                    custom_id=custom_id,
                    body=body,
                    url=url,
                    origin_task_id=task.task_id,
                    file_path=file_rel,
                    expected_sha256=file_sha,
                    target_revision=current_commit,
                )
            )

        job = self.batch_manager.submit_batch(
            items,
            model=target_model,
            endpoint=self.batch_manager.config.endpoint,
            task_id=task.task_id,
            idempotency_key="analysis-" + task.task_id + "-" + hashlib.sha256(json.dumps([it.to_jsonl_row() for it in items], sort_keys=True).encode()).hexdigest(),
            mode="openai",
            git_commit_sha=current_commit,
        )

        if self.taskboard is not None:
            try:
                tb_item = self.taskboard.get_task(task.task_id)
                if tb_item and hasattr(tb_item, "queue_job_ids"):
                    if job.batch_id not in tb_item.queue_job_ids:
                        tb_item.queue_job_ids.append(job.batch_id)
                        self.taskboard.save()
            except Exception:
                pass

        return job

    def retrieve_and_apply_batch_results(
        self,
        batch_id: str,
        workspace: WorkspaceContext | Any,
    ) -> list[dict[str, Any]]:
        """Retrieve results from OpenAI Batch API, enforcing revision fencing against file/repo drift."""
        if self.batch_manager is None:
            raise RuntimeError("BatchLifecycleManager is not available on InternalCodingEngine")

        from mana_agent.batch.manager import BatchLifecycleManager

        job, results = self.batch_manager.finalize_batch(batch_id)
        items_map = {it.custom_id: it for it in self.batch_manager.store.get_items(batch_id)}

        raw_root = (
            getattr(workspace, "worktree_path", None)
            or getattr(workspace, "repository_path", None)
            or getattr(workspace, "repo_root", None)
            or "."
        )
        repo_root = Path(raw_root)
        current_commit = self._get_current_git_commit(repo_root)

        applied: list[dict[str, Any]] = []

        for res in results:
            item = items_map.get(res.custom_id)
            if not item:
                continue

            current_content: str | None = None
            if item.file_path:
                fp = repo_root / item.file_path
                if fp.is_file():
                    try:
                        current_content = fp.read_text(encoding="utf-8", errors="replace")
                    except Exception:
                        pass

            # Enforce revision fencing check
            fencing_ok = BatchLifecycleManager.verify_revision_fencing(
                item,
                current_file_content=current_content,
                current_git_commit=current_commit,
            )

            if not fencing_ok:
                logger.warning(
                    "Revision fencing rejected batch result for %s: concurrent workspace drift detected.",
                    item.file_path,
                )
                applied.append(
                    {
                        "custom_id": res.custom_id,
                        "file_path": item.file_path,
                        "status": "stale_revision_rejected",
                        "error": "Workspace or file revision changed while batch was processing.",
                    }
                )
                continue

            if not res.ok:
                applied.append({"custom_id": res.custom_id, "file_path": item.file_path,
                                "status": "failed", "error": res.error, "ok": False})
                continue
            from mana_agent.batch.transport import response_message
            output_text = response_message(res.response_body).get("content") or ""
            if res.response_body:
                # /v1/responses format
                output_text = output_text or res.response_body.get("output_text") or ""
                # /v1/chat/completions format
                if not output_text and "choices" in res.response_body:
                    choices = res.response_body.get("choices") or []
                    if choices and isinstance(choices[0], dict):
                        msg = choices[0].get("message") or {}
                        output_text = msg.get("content") or ""

            applied.append(
                {
                    "custom_id": res.custom_id,
                    "file_path": item.file_path,
                    "status": "verified_and_ready",
                    "output_text": output_text,
                    "response_body": res.response_body,
                    "ok": res.ok,
                }
            )

        return applied


__all__ = ["InternalCodingEngine"]
