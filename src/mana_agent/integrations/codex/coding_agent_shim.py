"""Compatibility surface that delegates complete coding turns to Codex.

Frontends still call the historical ``CodingAgent`` methods while Codex owns
planning, repository inspection, mutation, and task-specific verification in a
single app-server turn. Mana-Agent retains routing, workspace isolation,
permission enforcement, and result normalization.
"""

from __future__ import annotations

import asyncio
import subprocess
import threading
import uuid
from pathlib import Path
import logging
from collections.abc import Coroutine
from typing import TYPE_CHECKING, Any, Callable, TypeVar

from mana_agent.coding.event_visibility import (
    EventVisibility,
    is_user_publishable,
    progress_event_payload,
)
from mana_agent.coding.models import AgentEvent, CodingTask, CodingTaskResult, WorkspaceContext
from mana_agent.coding.live_events import publish_coding_event
from mana_agent.config.model_capabilities import normalize_reasoning_request_overrides
from mana_agent.integrations.codex.backend import CodexCodingBackend
from mana_agent.integrations.codex.client import CodexCancellationOutcome
from mana_agent.integrations.codex.config import CodexSettings
from mana_agent.integrations.codex.exceptions import CodexCapabilityError
from mana_agent.integrations.codex.runtime_environment import cleanup_codex_session_home
from mana_agent.integrations.codex.session_store import (
    clear_codex_session_thread,
    load_codex_session_thread,
)
from mana_agent.integrations.codex.terminal_summary import (
    build_coding_terminal_answer,
    terminal_reason_from_result,
)
from mana_agent.multi_agent.worktrees import WorkspaceManager, WorkspaceStatus
from mana_agent.evals.recorder import record_current
from mana_agent.observability.events import emit
from mana_agent.model_routing.models import (
    Complexity,
    LatencyClass,
    RiskLevel,
    RoutingRequest,
    provider_request_overrides_from_configuration,
)
from mana_agent.multi_agent.runtime.model_levels import routing_budgets_from_settings
from mana_agent.workspaces.preparation import validate_prepared_repository
from mana_agent.config.provider_registry import CodexTransport

if TYPE_CHECKING:
    from mana_agent.gateway.routing import GatewayRoutingAuthority
    from mana_agent.context_cost import ContextCostGovernor

logger = logging.getLogger(__name__)
T = TypeVar("T")
BackendFactory = Callable[[], CodexCodingBackend]
WorkspaceManagerFactory = Callable[[], WorkspaceManager]


class _CodexRuntimeRunner:
    """Owns a stable background event loop thread for Codex lifecycle and execution."""

    def __init__(self) -> None:
        self._loop: asyncio.AbstractEventLoop | None = None
        self._thread: threading.Thread | None = None
        self._lock = threading.Lock()
        self._closed = False

    def _ensure_running(self) -> asyncio.AbstractEventLoop:
        with self._lock:
            if self._closed:
                raise RuntimeError("CodexRuntimeRunner is closed")
            if self._loop is None or not self._loop.is_running():
                self._loop = asyncio.new_event_loop()
                self._thread = threading.Thread(
                    target=self._loop.run_forever,
                    daemon=True,
                    name="codex-runtime-loop",
                )
                self._thread.start()
            return self._loop

    def run(self, coro: Coroutine[Any, Any, T], *, timeout: float | None = None) -> T:
        loop = self._ensure_running()
        future = asyncio.run_coroutine_threadsafe(coro, loop)
        try:
            return future.result(timeout=timeout)
        except Exception:
            future.cancel()
            raise

    def close(self, *, wait_timeout: float = 1.0) -> None:
        with self._lock:
            self._closed = True
            loop = self._loop
            thread = self._thread
            self._loop = None
            self._thread = None
        if loop is not None and loop.is_running():
            loop.call_soon_threadsafe(loop.stop)
        if thread is not None and thread.is_alive():
            thread.join(timeout=max(0.1, wait_timeout))


class CodexCodingAgentShim:
    """Preserve the frontend coding-agent API with Codex as sole executor."""

    supports_gateway_task_identity = True
    active_engine_mode = "external"

    @staticmethod
    def _log_worker_event(event: Any) -> None:
        from mana_agent.commands.ui_helpers import log_worker_event

        log_worker_event(event)

    def __init__(
        self,
        *,
        repo_root: str | Path,
        working_directory: str | Path | None = None,
        codex_settings: CodexSettings,
        repository_id: str | None = None,
        session_id: str = "",
        event_sink: Callable[..., Any] | None = None,
        backend_factory: BackendFactory | None = None,
        workspace_manager_factory: WorkspaceManagerFactory | None = None,
        workspace_task_id: str = "",
        resume_thread_id: str = "",
        routing_authority: "GatewayRoutingAuthority | None" = None,
        workspace_id: str | None = None,
        context_cost_governor: "ContextCostGovernor | None" = None,
        **_legacy_kwargs: Any,
    ) -> None:
        self.repo_root = Path(repo_root).expanduser().resolve()
        self.working_directory = Path(
            working_directory if working_directory is not None else self.repo_root
        ).expanduser().resolve()
        self.codex_settings = codex_settings
        self.repository_id = str(repository_id or "").strip() or None
        if not self.repository_id:
            try:
                from mana_agent.workspaces.paths import repository_id_for_path

                self.repository_id = repository_id_for_path(self.repo_root)
            except Exception:
                pass
        self._session_id = str(session_id or "").strip()
        persisted_th = (
            load_codex_session_thread(self.repository_id or "", self._session_id)
            if self._session_id
            else ""
        )
        self.event_sink = event_sink
        self.workspace_task_id = str(workspace_task_id or "").strip()
        self.resume_thread_id = str(resume_thread_id or "").strip() or persisted_th
        self.workspace_id = str(workspace_id or "").strip()
        self.context_cost_governor = context_cost_governor
        if routing_authority is None:
            from mana_agent.gateway.routing import GatewayRoutingAuthority

            routing_authority = GatewayRoutingAuthority(self.repo_root, event_sink=event_sink)
        self.routing_authority = routing_authority
        self._backend_factory = backend_factory or (
            lambda: CodexCodingBackend(
                self.codex_settings,
                session_id=self.session_id,
                repository_id=self.repository_id or "",
                resume_thread_id=self.resume_thread_id,
                context_cost_governor=self.context_cost_governor,
            )
        )
        self._workspace_manager_factory = workspace_manager_factory or (
            lambda: WorkspaceManager(
                self.repo_root,
                repository_id=self.repository_id,
                enabled=self.codex_settings.worktree_isolation,
            )
        )
        self._runner = _CodexRuntimeRunner()
        self._session_backend: CodexCodingBackend | None = None
        self._session_backend_key: tuple[Any, ...] | None = None
        self._flow_results: dict[str, dict[str, Any]] = {}
        self._active_flow_id: str | None = None
        self._active_backend: tuple[str, Any] | None = None
        self._execution_lock = threading.RLock()
        self._active_executions: dict[tuple[str, str], tuple[threading.Event, list[Any]]] = {}
        self._completed_executions: dict[tuple[str, str], dict[str, Any]] = {}

    @property
    def session_id(self) -> str:
        return self._session_id

    @session_id.setter
    def session_id(self, value: str) -> None:
        new_sid = str(value or "").strip()
        if new_sid != self._session_id:
            self.cancel()
            self._session_id = new_sid
            self.resume_thread_id = (
                load_codex_session_thread(self.repository_id or "", self._session_id)
                if self._session_id
                else ""
            )
            if self._session_backend is not None:
                try:
                    self._runner.run(self._session_backend.close(), timeout=2.0)
                except Exception:
                    pass
                self._session_backend = None
                self._session_backend_key = None

    def cancel(self, task_id: str | None = None) -> bool:
        """Propagate bounded cancellation to the active Codex backend/turn if in flight."""
        if self._active_backend is not None:
            active_task_id, backend = self._active_backend
            if task_id is None or str(task_id).strip() == str(active_task_id).strip():
                record_current("provider.cancellation.requested", {"task_id": active_task_id})
                cancel_func = getattr(backend, "cancel", None)
                if callable(cancel_func):
                    try:
                        try:
                            coro = backend.cancel(active_task_id, timeout_seconds=2.0)
                        except TypeError:
                            coro = backend.cancel(active_task_id)
                        outcome = self._runner.run(coro, timeout=3.0)
                        if isinstance(outcome, CodexCancellationOutcome) and not outcome.acknowledged:
                            close_func = getattr(backend, "close", None)
                            if callable(close_func):
                                try:
                                    self._runner.run(backend.close(), timeout=2.0)
                                except Exception:
                                    pass
                        return True
                    except Exception:
                        logger.debug("Failed to cancel active codex turn for %s, forcing close", active_task_id, exc_info=True)
                        close_func = getattr(backend, "close", None)
                        if callable(close_func):
                            try:
                                self._runner.run(backend.close(), timeout=2.0)
                            except Exception:
                                pass
                        return False
        return False

    def reset_session(self, session_id: str = "") -> None:
        """Explicitly reset session state, cancel active backend, and reset thread/flow IDs."""
        self.cancel()
        prev_session_id = self._session_id
        self._session_id = str(session_id or "").strip()
        self.resume_thread_id = (
            load_codex_session_thread(self.repository_id or "", self._session_id)
            if self._session_id
            else ""
        )
        self._active_flow_id = None
        self._flow_results.clear()
        with self._execution_lock:
            if prev_session_id:
                keys_to_remove = [k for k in self._completed_executions if k[0] == prev_session_id]
                for k in keys_to_remove:
                    self._completed_executions.pop(k, None)
        if self._session_backend is not None:
            try:
                self._runner.run(self._session_backend.close(), timeout=2.0)
            except Exception:
                pass
            self._session_backend = None
            self._session_backend_key = None
        logger.info(
            "codex_lifecycle_transition session_id=%s turn_id=%s task_id=%s dispatch_source=%s transition=%s",
            self.session_id or prev_session_id,
            "",
            "",
            "reset_session",
            "session_reset",
        )

    def delete_session(self, session_id: str = "") -> None:
        """Explicitly delete durable session state for a deleted session."""
        target_session_id = str(session_id or self.session_id).strip()
        if target_session_id:
            if target_session_id == self.session_id:
                self.reset_session()
            cleanup_codex_session_home(self.repository_id or "", target_session_id)
            clear_codex_session_thread(self.repository_id or "", target_session_id)

    def close(self) -> None:
        """Close the coding agent shim, active backend, and runtime executor."""
        self.reset_session()
        self._runner.close()

    def preview_execution_checklist(

        self,
        request: str,
        *,
        flow_id: str | None = None,
        flow_context: str | None = None,
    ) -> dict[str, Any]:
        """Do not run a second planner before Codex's authoritative turn."""

        _ = (request, flow_context)
        return {
            "flow_id": flow_id,
            "prechecklist": None,
            "prechecklist_source": "codex_turn",
            "prechecklist_warning": "",
        }

    def generate(self, request: str, **kwargs: Any) -> dict[str, Any]:
        mode = str(kwargs.get("execution_mode") or kwargs.get("auto_chat_mode") or "").strip().lower()
        requires_write = mode not in {"plan", "plan_only", "read_only"}
        proposal_root = None
        if kwargs.get("coding_mode_proposal") and kwargs.get("coding_mode_root"):
            selected = Path(kwargs["coding_mode_root"]).resolve()
            if selected != self.repo_root.resolve():
                manager = WorkspaceManager(self.repo_root, repository_id=kwargs.get("coding_mode_repository_id"))
                bound = manager.get_for_task(str(kwargs.get("coding_mode_workspace_task_id") or ""))
                if (Path(bound.worktree_path).resolve() != selected
                        or Path(bound.source_repo_root).resolve() != self.repo_root.resolve()
                        or bound.session_id != self.session_id):
                    raise PermissionError("The patch proposal is outside the assigned worktree")
                validate_prepared_repository(selected, selected)
                proposal_root = selected
        if kwargs.get("repository_investigation"):
            from mana_agent.repository_evidence.models import CodingAssignment
            assignment = CodingAssignment.model_validate(kwargs["repository_investigation"])
            if requires_write or assignment.task_id != kwargs.get("gateway_task_id"):
                raise PermissionError("Investigation assignment requires its exact read-only task")
            proposal_root = Path(assignment.source_view).resolve()
            if proposal_root != self.working_directory.resolve():
                raise PermissionError("Investigation checkout differs from its assigned execution directory")
        return self._execute_turn(
            request,
            requires_repository_write=requires_write,
            flow_id=kwargs.get("flow_id"),
            gateway_task_id=kwargs.get("gateway_task_id"),
            turn_id=kwargs.get("turn_id"),
            user_message_id=kwargs.get("user_message_id"),
            dispatch_source=kwargs.get("dispatch_source") or "generate",
            coding_continuation_id=kwargs.get("coding_continuation_id", ""),
            repository_investigation=kwargs.get("repository_investigation"),
            mode_proposal=tuple(kwargs.get("coding_mode_files") or ()) if kwargs.get("coding_mode_proposal") else (),
            **({"execution_runtime": kwargs["execution_runtime"]} if kwargs.get("execution_runtime") else {}),
            **({"proposal_root": proposal_root} if proposal_root is not None else {}),
        )

    def generate_dir_mode(self, request: str, **kwargs: Any) -> dict[str, Any]:
        return self.generate(request, **kwargs)

    def generate_auto_execute(self, request: str, **kwargs: Any) -> dict[str, Any]:
        mode = str(kwargs.get("execution_mode") or kwargs.get("auto_chat_mode") or "").strip().lower()
        return self._execute_turn(
            request,
            requires_repository_write=mode not in {"plan", "plan_only", "read_only"},
            flow_id=kwargs.get("flow_id"),
            gateway_task_id=kwargs.get("gateway_task_id"),
            turn_id=kwargs.get("turn_id"),
            user_message_id=kwargs.get("user_message_id"),
            dispatch_source=kwargs.get("dispatch_source") or "generate_auto_execute",
            coding_continuation_id=kwargs.get("coding_continuation_id", ""),
            **({"execution_runtime": kwargs["execution_runtime"]} if kwargs.get("execution_runtime") else {}),
        )

    def flow_summary(self, flow_id: str | None = None) -> dict[str, Any] | None:
        selected = str(flow_id or self._active_flow_id or "").strip()
        return dict(self._flow_results[selected]) if selected in self._flow_results else None

    def get_active_flow_id(self) -> str | None:
        """Return the Codex thread-backed flow identifier used by frontends."""

        return self._active_flow_id

    def checkpoint_flow(self, flow_id: str | None = None) -> str | None:
        """Acknowledge an already persisted Codex result without running a planner."""

        selected = str(flow_id or self._active_flow_id or "").strip()
        return selected if selected in self._flow_results else None

    def reset_flow(self, flow_id: str | None = None) -> str | None:
        selected = str(flow_id or self._active_flow_id or "").strip()
        if selected:
            self._flow_results.pop(selected, None)
        if not flow_id or selected == self._active_flow_id:
            self._active_flow_id = None
            self.resume_thread_id = ""
        return selected or None

    def update_model(self, model_name: str) -> None:
        self.codex_settings = self.codex_settings.model_copy(
            update={"model": str(model_name or "").strip() or None}
        )
        if self._session_backend is not None:
            try:
                self._runner.run(self._session_backend.close(), timeout=2.0)
            except Exception:
                pass
            self._session_backend = None
            self._session_backend_key = None

    def _tool_policy_for_request(self, _request: str, **_kwargs: Any) -> dict[str, Any]:
        """Reject legacy queue planning instead of manufacturing a tool policy."""

        raise RuntimeError(
            "Codex owns coding tool selection; no legacy QueueManager tool policy is available."
        )

    def set_tools_manager_orchestrator(self, _manager: Any) -> None:
        raise RuntimeError(
            "Codex owns coding planning and execution; the legacy tools orchestrator cannot be attached."
        )

    _MUTATION_FAILURE_REASONS = frozenset(
        {
            "mutation_required_but_no_mutation_tool_attempted",
            "mutation_required_but_no_changed_files",
        }
    )
    _MAX_MUTATION_ATTEMPTS = 2  # initial + one recovery

    def _execute_turn(
        self,
        request: str,
        *,
        requires_repository_write: bool,
        flow_id: Any = None,
        gateway_task_id: Any = None,
        turn_id: Any = None,
        user_message_id: Any = None,
        dispatch_source: str = "",
        _mutation_recovery: bool = False,
        coding_continuation_id: str = "",
        mode_proposal: tuple[str, ...] = (),
        repository_investigation: dict | None = None,
        proposal_root: Path | None = None,
        execution_runtime: dict | None = None,
    ) -> dict[str, Any]:
        """Run a coding turn with bounded mutation recovery (explicit attempt loop).

        User-facing output is only the validated terminal summary. Raw assistant
        generation is recorded internally and never published as chat answer.
        """
        goal = str(request or "").strip()
        if not goal:
            raise ValueError("Codex coding request is required")
        validate_prepared_repository(self.repo_root, self.working_directory)

        auth_key = str(gateway_task_id or turn_id or user_message_id or "").strip()
        if mode_proposal:
            if requires_repository_write:
                raise PermissionError("A patch proposal requires the read-only Codex sandbox")
            auth_key = f"{auth_key}:{turn_id}"
        if repository_investigation and turn_id:
            auth_key = f"{auth_key}:{turn_id}"
        if coding_continuation_id:
            auth_key = f"{auth_key}:{coding_continuation_id}"
        effective_source = dispatch_source or ("mutation_recovery" if _mutation_recovery else "execute_turn")
        logger.info(
            "codex_lifecycle_transition session_id=%s turn_id=%s task_id=%s dispatch_source=%s transition=%s",
            self.session_id,
            str(turn_id or ""),
            auth_key or str(gateway_task_id or ""),
            effective_source,
            "dispatch_received",
        )

        exec_key = (self.session_id, auth_key) if (self.session_id and auth_key and not _mutation_recovery) else None
        completion_event: threading.Event | None = None
        result_container: list[Any] | None = None

        if exec_key is not None:
            wait_for_active = False
            wait_event = None
            wait_container = None
            with self._execution_lock:
                if exec_key in self._completed_executions:
                    logger.info(
                        "codex_lifecycle_transition session_id=%s turn_id=%s task_id=%s dispatch_source=%s transition=%s",
                        self.session_id,
                        str(turn_id or ""),
                        auth_key,
                        effective_source,
                        "execution_idempotent_reuse",
                    )
                    return dict(self._completed_executions[exec_key])
                if exec_key in self._active_executions:
                    logger.info(
                        "codex_lifecycle_transition session_id=%s turn_id=%s task_id=%s dispatch_source=%s transition=%s",
                        self.session_id,
                        str(turn_id or ""),
                        auth_key,
                        effective_source,
                        "execution_idempotent_reuse",
                    )
                    wait_for_active = True
                    wait_event, wait_container = self._active_executions[exec_key]
                else:
                    completion_event = threading.Event()
                    result_container = []
                    self._active_executions[exec_key] = (completion_event, result_container)

            if wait_for_active and wait_event is not None:
                wait_event.wait(timeout=600.0)
                with self._execution_lock:
                    if wait_container and isinstance(wait_container[0], Exception):
                        raise wait_container[0]
                    if wait_container:
                        return dict(wait_container[0])
                    if exec_key in self._completed_executions:
                        return dict(self._completed_executions[exec_key])

        try:
            logger.info(
                "codex_lifecycle_transition session_id=%s turn_id=%s task_id=%s dispatch_source=%s transition=%s",
                self.session_id,
                str(turn_id or ""),
                auth_key or str(gateway_task_id or ""),
                effective_source,
                "execution_started",
            )

            original_goal = goal
            # When called as recovery from the attempt loop, goal already includes
            # recovery instructions; track the user-facing original separately only
            # on the public entry path (_mutation_recovery=False).
            prior_terminal = ""
            combined_warnings: list[str] = []
            last_payload: dict[str, Any] | None = None

            max_attempts = (
                1
                if _mutation_recovery or not requires_repository_write
                else self._MAX_MUTATION_ATTEMPTS
            )
            if execution_runtime and "remaining_tool_calls" in execution_runtime:
                from mana_agent.services.activity_context import current_activity_context

                configured_charge = execution_runtime.get("charge_tool")
                remaining = max(0, int(execution_runtime["remaining_tool_calls"]))

                def charge():
                    nonlocal remaining
                    with current_activity_context().publication():
                        if remaining <= 0:
                            raise ValueError("The Coding tool budget is exhausted.")
                        if configured_charge is not None:
                            configured_charge()
                        remaining -= 1

                execution_runtime = {**execution_runtime, "evidence_remaining": lambda: remaining, "evidence_charge": charge}

            for attempt_index in range(max_attempts):
                is_recovery = attempt_index > 0 or _mutation_recovery
                attempt_goal = goal
                if attempt_index > 0:
                    attempt_goal = self._mutation_recovery_goal(
                        original_goal if not _mutation_recovery else goal.split("\n\n[mutation_required recovery]")[0],
                        prior_terminal,
                    )
                    record_current(
                        "codex.mutation_recovery.started",
                        {
                            "attempt": attempt_index + 1,
                            "prior_terminal_reason": prior_terminal,
                        },
                    )

                logger.info(
                    "codex_lifecycle_transition session_id=%s turn_id=%s task_id=%s dispatch_source=%s transition=%s",
                    self.session_id,
                    str(turn_id or ""),
                    auth_key or str(gateway_task_id or ""),
                    effective_source,
                    f"attempt_started:{attempt_index + 1}",
                )

                payload = self._run_single_attempt(
                    attempt_goal,
                    requires_repository_write=requires_repository_write,
                    flow_id=None if is_recovery else flow_id,
                    gateway_task_id=gateway_task_id,
                    turn_id=turn_id,
                    is_recovery=is_recovery,
                    coding_continuation_id=coding_continuation_id,
                    repository_investigation=repository_investigation,
                    **({"publish_terminal": False} if effective_source == "mode_workflow_inspection" else {}),
                    **({"execution_runtime": execution_runtime} if execution_runtime else {}),
                    **({"mode_proposal": mode_proposal} if mode_proposal else {}),
                    **({"proposal_root": proposal_root} if proposal_root is not None else {}),
                )
                last_payload = payload
                combined_warnings.extend(str(w) for w in (payload.get("warnings") or []) if str(w).strip())
                terminal = str(payload.get("auto_execute_terminal_reason") or "").strip()

                logger.info(
                    "codex_lifecycle_transition session_id=%s turn_id=%s task_id=%s dispatch_source=%s transition=%s",
                    self.session_id,
                    str(turn_id or ""),
                    auth_key or str(gateway_task_id or ""),
                    effective_source,
                    f"attempt_completed:{attempt_index + 1}",
                )

                if not requires_repository_write:
                    break
                if terminal not in self._MUTATION_FAILURE_REASONS:
                    break
                if attempt_index + 1 >= max_attempts:
                    break
                prior_terminal = terminal
                if is_recovery or attempt_index > 0:
                    # Already consumed recovery budget.
                    break

            assert last_payload is not None
            if prior_terminal:
                last_payload = dict(last_payload)
                last_payload["mutation_recovery"] = True
                last_payload["prior_terminal_reason"] = prior_terminal
                last_payload["warnings"] = [
                    *combined_warnings,
                    f"mutation_recovery_after:{prior_terminal}",
                ]
            else:
                last_payload = dict(last_payload)
                if combined_warnings:
                    last_payload["warnings"] = list(dict.fromkeys(combined_warnings))

            logger.info(
                "codex_lifecycle_transition session_id=%s turn_id=%s task_id=%s dispatch_source=%s transition=%s",
                self.session_id,
                str(turn_id or ""),
                auth_key or str(gateway_task_id or ""),
                effective_source,
                "execution_completed",
            )
            if exec_key is not None and result_container is not None:
                with self._execution_lock:
                    result_container.append(dict(last_payload))
                    self._completed_executions[exec_key] = dict(last_payload)
            return last_payload
        except Exception as exc:
            logger.info(
                "codex_lifecycle_transition session_id=%s turn_id=%s task_id=%s dispatch_source=%s transition=%s",
                self.session_id,
                str(turn_id or ""),
                auth_key or str(gateway_task_id or ""),
                effective_source,
                f"execution_failed:{type(exc).__name__}",
            )
            if exec_key is not None and result_container is not None:
                with self._execution_lock:
                    result_container.append(exc)
            raise
        finally:
            if exec_key is not None and completion_event is not None:
                with self._execution_lock:
                    self._active_executions.pop(exec_key, None)
                    completion_event.set()

    def _mutation_recovery_goal(self, goal: str, terminal: str) -> str:
        return (
            f"{goal}\n\n"
            "[mutation_required recovery]\n"
            f"Prior turn terminal reason: {terminal}.\n"
            "You inspected or discussed the issue but left the worktree unchanged.\n"
            "You MUST apply the production-source fix now with a repository mutation "
            "tool registered for this turn. Do not finish with analysis, "
            "questions, chat text, or free-form DSML/think markup only. Success "
            "requires uncommitted edits under the repository root.\n"
            "Do not re-import or run the uninstalled package to reproduce the bug; "
            "source checkouts may be non-importable. Do not spend the recovery turn "
            "re-searching tests or CHANGELOG unless required to locate the production "
            "file. Read the relevant production file(s) if needed, then mutate them "
            "immediately. Prefer the fewest structured tool calls that complete the "
            "edit."
        )

    def _run_single_attempt(
        self,
        goal: str,
        *,
        requires_repository_write: bool,
        flow_id: Any = None,
        gateway_task_id: Any = None,
        turn_id: Any = None,
        is_recovery: bool = False,
        coding_continuation_id: str = "",
        mode_proposal: tuple[str, ...] = (),
        repository_investigation: dict | None = None,
        proposal_root: Path | None = None,
        execution_runtime: dict | None = None,
        publish_terminal: bool = True,
    ) -> dict[str, Any]:
        # A gateway lane is the durable execution and accounting owner. The
        # connector must not manufacture a second task identity after routing:
        # context-cost admission, transactional ownership, live events, and
        # lane completion must all refer to the registered gateway task.
        task_id = (
            str(gateway_task_id or turn_id or "").strip()
            or f"codex_task_{uuid.uuid4().hex[:16]}"
        )
        routing_budgets = routing_budgets_from_settings(self.routing_authority.settings)
        if self.context_cost_governor is not None:
            routing_budgets = self.context_cost_governor.remaining_routing_budgets(routing_budgets)
        routing_decision = self.routing_authority.route(RoutingRequest(
            role="coding",
            task_description=goal,
            task_type="coding" if requires_repository_write else "planning",
            complexity=Complexity.MEDIUM,
            risk=RiskLevel.MEDIUM if requires_repository_write else RiskLevel.LOW,
            required_capabilities=frozenset({"patch", "tool_calls", "repository_write"} if requires_repository_write else {"structured_output", "repository_read"}),
            required_tools=frozenset({"repository_read", "repository_write", "test_execution"} if requires_repository_write else {"repository_read"}),
            latency_requirement=LatencyClass.STANDARD,
            budgets=routing_budgets,
            task_id=task_id,
            parent_task_id=self.workspace_task_id or None,
            session_id=self.session_id,
            workspace_id=self.workspace_id,
            repository_id=str(self.repository_id or ""),
            execution_lane="coding",
            expected_output_type="repository_patch" if requires_repository_write else "implementation_plan",
            isolation_available=bool(self.codex_settings.worktree_isolation),
            independent_verifier_available=any(
                profile.can_verify and ("verifier" in profile.supported_roles or "*" in profile.supported_roles)
                for profile in self.routing_authority.router.profiles
            ),
        ))
        routed_settings = CodexSettings.from_mana_settings(
            self.routing_authority.settings,
            provider=routing_decision.provider,
        )
        # model_configuration mixes routing metadata (source_levels, …) with
        # optional request fields. Only provider-safe request fields may become
        # bridge overrides — NVIDIA rejects unknown body parameters with HTTP 400.
        request_overrides = provider_request_overrides_from_configuration(
            getattr(routing_decision, "model_configuration", None),
            for_http_body=True,
        )
        request_overrides = normalize_reasoning_request_overrides(
            routing_decision.provider,
            routing_decision.selected_model,
            routed_settings.codex_transport,
            request_overrides,
        )
        self.codex_settings = self.codex_settings.model_copy(
            update={
                "model": routing_decision.selected_model,
                "provider": routed_settings.provider,
                "provider_display_name": routed_settings.provider_display_name,
                "api_key": routed_settings.api_key,
                "base_url": routed_settings.base_url,
                "http_headers": routed_settings.http_headers,
                "env_http_headers": routed_settings.env_http_headers,
                "query_params": routed_settings.query_params,
                "supports_responses_api": routed_settings.supports_responses_api,
                "codex_transport": routed_settings.codex_transport,
                "model_request_overrides": request_overrides,
            }
        )
        effective_transport = self._validate_write_transport_capability(
            requires_repository_write=requires_repository_write,
            model=str(self.codex_settings.model or ""),
            provider=str(self.codex_settings.provider or ""),
            transport=self.codex_settings.codex_transport,
        )
        if effective_transport != self.codex_settings.codex_transport:
            self.codex_settings = self.codex_settings.model_copy(
                update={"codex_transport": effective_transport}
            )
        record_current(
            "codex.turn.started",
            {
                "task_id": task_id,
                "model": self.codex_settings.model,
                "sandbox": "workspaceWrite" if requires_repository_write else "readOnly",
                "approval_policy": self.codex_settings.approval_policy,
                "repository_identity": str(self.repo_root),
                "routing_decision_id": routing_decision.decision_id,
                "routing_mode": routing_decision.routing_mode.value,
                "is_recovery": is_recovery,
            },
        )
        if requires_repository_write and is_recovery:
            requirements = [
                "Apply the required production-source mutation now with a tool "
                "registered for this turn.",
                "Do not finish with analysis, questions, or shell-only inspection.",
                "Minimal reads are allowed only when a concrete production file path "
                "is still unknown; then mutate immediately.",
                "Never invent free-form tool markup, DSML, HTML, or fake patch text; "
                "use only structured tools registered for this turn.",
            ]
        elif requires_repository_write:
            requirements = [
                "Own the complete coding decision: inspect, plan, implement, and verify.",
                "When the requested change is concrete (named files, version, or "
                "behavior), mutate it with a registered structured tool; do not stop "
                "after inspection.",
                "Ask for clarification only when repository evidence cannot identify "
                "the target file or the requested change.",
                "Never invent free-form tool markup, DSML, HTML, or fake patch text; "
                "use only structured tools registered for this turn.",
            ]
        else:
            requirements = [
                "Inspect the repository and satisfy the delegated technical request with observed evidence.",
                "Do not modify repository files.",
            ]
        from mana_agent.coding_research_contracts import CODING_DEBUGGING_HANDOFF_INSTRUCTION
        requirements.append(CODING_DEBUGGING_HANDOFF_INSTRUCTION)
        from mana_agent.repository_evidence.handoff import MISSING_EVIDENCE_INSTRUCTION
        requirements.append(MISSING_EVIDENCE_INSTRUCTION)
        task = CodingTask(
            task_id=task_id,
            goal=goal,
            allowed_files=list(mode_proposal),
            requirements=requirements,
            acceptance_criteria=[
                "The response directly satisfies the user's stated goal.",
                "All claims and changes are grounded in current repository evidence.",
                *(
                    [
                        "Write-required turns must leave uncommitted production-source "
                        "edits under the repository/worktree root.",
                    ]
                    if requires_repository_write
                    else []
                ),
            ],
            relevant_context=(
                "This is the authoritative Codex turn. There is no separate Mana coding planner "
                "or native coding executor before or after this turn."
            ),
            requires_repository_write=requires_repository_write,
            context={"coding_research_resume": bool(coding_continuation_id), "coding_continuation_id": coding_continuation_id,
                     "mode_patch_proposal": bool(mode_proposal), "repository_investigation": repository_investigation},
        )

        manager: WorkspaceManager | None = None
        managed_workspace: Any = None
        has_head = self._repository_has_head()
        if requires_repository_write and self.codex_settings.worktree_isolation and has_head:
            manager = self._workspace_manager_factory()
            workspace_task_id = self.workspace_task_id or task_id
            managed_workspace = manager.create_for_task(
                workspace_task_id,
                title=goal,
                assigned_agent_id="codex",
                session_id=self.session_id,
                reuse_existing=bool(self.workspace_task_id or coding_continuation_id),
            )
            manager.transition(
                workspace_task_id,
                WorkspaceStatus.RUNNING,
                agent_id="codex",
                force=bool(self.workspace_task_id or coding_continuation_id),
            )
            selected_relative = self.working_directory.relative_to(self.repo_root)
            selected_worktree = Path(managed_workspace.worktree_path) / selected_relative
            workspace = WorkspaceContext(
                repository_path=self.repo_root,
                worktree_path=Path(managed_workspace.worktree_path),
                working_directory=(selected_worktree if selected_worktree.is_dir() else None),
                branch_name=managed_workspace.branch_name,
                sandbox="workspaceWrite",
                approval_policy=self.codex_settings.approval_policy,
            )
        elif requires_repository_write:
            workspace = WorkspaceContext(
                repository_path=self.repo_root,
                worktree_path=self.repo_root,
                working_directory=self.working_directory,
                sandbox="workspaceWrite",
                approval_policy=self.codex_settings.approval_policy,
                allow_in_place_write=True,
            )
        else:
            workspace = WorkspaceContext(
                repository_path=self.repo_root,
                worktree_path=proposal_root or self.repo_root,
                working_directory=proposal_root or self.working_directory,
                sandbox="readOnly",
                approval_policy=self.codex_settings.approval_policy,
            )

        events: list[AgentEvent] = []
        backend_key = (
            str(self.session_id or ""),
            str(self.codex_settings.model or ""),
            str(self.codex_settings.provider or ""),
            str(self.codex_settings.approval_policy or ""),
        )
        backend_client = getattr(self._session_backend, "_client", None)
        client_running = getattr(backend_client, "running", True) if backend_client is not None else True
        if (
            self._session_backend is not None
            and self._session_backend_key == backend_key
            and client_running
        ):
            backend = self._session_backend
            if hasattr(backend, "resume_thread_id"):
                backend.resume_thread_id = self.resume_thread_id
            if hasattr(backend, "session_id"):
                backend.session_id = self.session_id
            if hasattr(backend, "repository_id"):
                backend.repository_id = self.repository_id or ""
        else:
            if self._session_backend is not None:
                try:
                    self._runner.run(self._session_backend.close(), timeout=2.0)
                except Exception:
                    pass
            backend = self._backend_factory()
            backend.resume_thread_id = self.resume_thread_id
            if hasattr(backend, "session_id"):
                backend.session_id = self.session_id
            if hasattr(backend, "repository_id"):
                backend.repository_id = self.repository_id or ""
            self._session_backend = backend
            self._session_backend_key = backend_key

        backend.evidence_tools = None
        runtime = execution_runtime or {}
        if runtime.get("taskboard") is not None and runtime.get("evidence_remaining") is not None and not repository_investigation:
            from mana_agent.coding.evidence_tools import CodingEvidenceTools
            from mana_agent.coding.programmatic import ToolExecutionDispatcher

            reader = ToolExecutionDispatcher.for_coding_task(
                workspace.model_copy(update={"sandbox": "readOnly"}), task_id=task_id,
            )
            backend.evidence_tools = CodingEvidenceTools(runtime["taskboard"], task_id, workspace.worktree_path,
                dispatch=reader.dispatch, remaining=runtime["evidence_remaining"], charge=runtime["evidence_charge"],
                authorize=runtime.get("tool_authorize"), workspace_id=lambda: reader.runner.workspace_id,
                sandbox="readOnly")
        self._active_backend = (task_id, backend)

        async def run() -> CodingTaskResult:
            async for event in backend.stream(task, workspace):
                events.append(event)
                self._emit_event(
                    event,
                    requires_repository_write=requires_repository_write,
                )
            return backend.result_for(task_id)

        try:
            result = self._runner.run(run())
            if result.thread_id:
                self.resume_thread_id = result.thread_id
                backend.resume_thread_id = result.thread_id
        except (KeyboardInterrupt, asyncio.CancelledError):
            record_current("codex.turn.cancelled", {"task_id": task_id, "reason": "user_interrupt"})
            if self._session_backend is not None:
                try:
                    self._runner.run(self._session_backend.close(), timeout=2.0)
                except Exception:
                    pass
                self._session_backend = None
                self._session_backend_key = None
            if manager is not None:
                manager.transition(
                    self.workspace_task_id or task_id,
                    WorkspaceStatus.INTERRUPTED,
                    agent_id="codex",
                    error="cancelled by user interrupt",
                )
            result = CodingTaskResult(
                task_id=task_id,
                status="cancelled",
                summary="Execution was cancelled by user interrupt.",
                errors=["user_interrupt"],
            )
        except Exception as exc:
            record_current("codex.turn.failed", {"task_id": task_id, "error_type": type(exc).__name__, "error": str(exc)})
            if self._session_backend is not None:
                try:
                    self._runner.run(self._session_backend.close(), timeout=2.0)
                except Exception:
                    pass
                self._session_backend = None
                self._session_backend_key = None
            if manager is not None:
                manager.transition(
                    self.workspace_task_id or task_id,
                    WorkspaceStatus.FAILED,
                    agent_id="codex",
                    error=str(exc),
                )
            raise
        finally:
            if self._active_backend and self._active_backend[0] == task_id:
                self._active_backend = None

        if manager is not None:
            if result.status == "waiting" and result.debugging_report is not None:
                # Retain the active worktree for the same task's next turn.
                pass
            elif result.status == "completed":
                manager.transition(
                    self.workspace_task_id or task_id,
                    WorkspaceStatus.MERGE_CANDIDATE,
                    agent_id="codex",
                    notes=["Codex completed planning, implementation, and verification."],
                )
            elif result.status == "cancelled":
                manager.transition(self.workspace_task_id or task_id, WorkspaceStatus.INTERRUPTED, agent_id="codex")
            else:
                manager.transition(
                    self.workspace_task_id or task_id,
                    WorkspaceStatus.FAILED,
                    agent_id="codex",
                    error="; ".join(result.errors),
                )


        payload = self._result_payload(
            result,
            events=events,
            workspace_path=(str(workspace.worktree_path) if requires_repository_write else ""),
            requires_repository_write=requires_repository_write,
        )
        if mode_proposal:
            payload["output"] = result.patch_proposal
            return payload
        selected_flow_id = str(result.thread_id or flow_id or task_id).strip()
        payload["flow_id"] = selected_flow_id
        self._active_flow_id = selected_flow_id
        self._flow_results[selected_flow_id] = dict(payload)
        record_current(
            "codex.turn.finished",
            {
                "task_id": task_id,
                "result": result.model_dump(mode="json"),
                "workspace_path": str(workspace.worktree_path),
                "user_answer": payload.get("answer"),
            },
        )
        # Emit a single terminal user-facing event (never mid-turn drafts).
        if publish_terminal and result.debugging_report is None:
            self._emit_terminal_result(payload, task_id=task_id, model=str(self.codex_settings.model or ""))
        return payload

    def _validate_write_transport_capability(
        self,
        *,
        requires_repository_write: bool,
        model: str,
        provider: str,
        transport: CodexTransport | Any,
    ) -> CodexTransport | Any:
        """Fail write jobs when the selected stack cannot represent tool/mutation work."""
        if not requires_repository_write:
            return transport
        transport_value = getattr(transport, "value", str(transport or ""))
        if transport is CodexTransport.UNSUPPORTED or transport_value in {"", "unsupported"}:
            raise CodexCapabilityError(
                "Write-required Codex turn rejected: selected provider has no supported "
                f"Codex transport (provider={provider!r}, model={model!r}). "
                "No fallback coding backend was executed.",
                provider=provider,
                model=model,
                transport=transport_value,
            )
        try:
            from mana_agent.config.model_capabilities import resolve_model_capability

            desc = resolve_model_capability(provider, model, transport=transport_value)
        except Exception as exc:
            raise CodexCapabilityError(
                "Write-required Codex turn rejected: model capability metadata is unavailable. "
                f"provider={provider!r} model={model!r}. No fallback was executed.",
                provider=provider,
                model=model,
                transport=transport_value,
            ) from exc
        if not desc.is_known:
            raise CodexCapabilityError(
                "Write-required Codex turn rejected: model capabilities are unknown "
                f"(provider={provider!r}, model={model!r}, transport={transport_value!r}). "
                "Refusing to claim write/tool support without explicit capability metadata.",
                provider=provider,
                model=model,
                transport=transport_value,
            )
        if transport_value == "direct_responses" and not desc.supports_server_tools:
            # direct_responses requires Responses API server-tool compatibility.
            # Check if responses_bridge supports the model.
            bridge_desc = resolve_model_capability(provider, model, transport="responses_bridge")
            if bridge_desc.is_known and bridge_desc.supports_tool_calls and bridge_desc.supports_repository_write:
                return CodexTransport.RESPONSES_BRIDGE
            raise CodexCapabilityError(
                f"Write-required Codex turn rejected: model {model!r} does not support server tools on direct_responses transport "
                f"(provider={provider!r}, transport={transport_value!r}) and has no compatible bridge transport. "
                "No silent degraded write path was started.",
                provider=provider,
                model=model,
                transport=transport_value,
            )
        if not desc.supports_tool_calls:
            raise CodexCapabilityError(
                "Write-required Codex turn rejected: model does not declare tool_calling "
                f"capability (provider={provider!r}, model={model!r}, transport={transport_value!r}). "
                "No silent degraded write path was started.",
                provider=provider,
                model=model,
                transport=transport_value,
            )
        if not desc.supports_repository_write:
            raise CodexCapabilityError(
                "Write-required Codex turn rejected: model does not declare repository write "
                f"capability (provider={provider!r}, model={model!r}, transport={transport_value!r}). "
                "No silent degraded write path was started.",
                provider=provider,
                model=model,
                transport=transport_value,
            )
        return transport

    def _repository_has_head(self) -> bool:
        completed = subprocess.run(
            ["git", "rev-parse", "--verify", "HEAD"],
            cwd=self.repo_root,
            capture_output=True,
            text=True,
            check=False,
        )
        return completed.returncode == 0

    def _emit_event(
        self,
        event: AgentEvent,
        *,
        requires_repository_write: bool = True,
    ) -> None:
        """Record every event internally; publish only safe progress to user surfaces.

        There is no path from assistant.delta / model drafts to chat. Visibility
        is determined by event_type / semantic_kind, not text content.
        """
        _ = requires_repository_write  # reserved for phase-aware policies
        event_type = {"turn.started": "model.requested", "turn.completed": "model.completed",
                      "turn.cancelled": "model.failed", "error": "model.failed"}.get(
                          event.event_type, event.event_type,
                      )
        emit(event_type, event_id=event.event_id, task_id=event.task_id,
             engine="external", operation_id=(event.operation_id or event.operation_attempt_id
                           or event.payload.get("operation_attempt_id") or event.turn_id),
             session_id=event.thread_id, model=event.model, status=event.status,
             tool_name=event.tool_name, duration_ms=event.duration_ms, usage=event.token_usage)
        if is_user_publishable(str(event.visibility or EventVisibility.INTERNAL.value)):
            record_current(event.event_type, progress_event_payload(event))

        visibility = str(event.visibility or EventVisibility.INTERNAL.value)
        if not is_user_publishable(visibility):
            # Do not publish assistant generation / reasoning / raw dumps to chat UI.
            return

        safe = progress_event_payload(event)
        if safe.get("visibility") == "internal":
            return
        output_preview = str(safe.get("output_preview") or "")
        # Rebuild a slim AgentEvent for coding subscribers (no raw payload prose).
        progress = AgentEvent(
            event_id=str(safe.get("event_id") or event.event_id),
            event_type=str(safe.get("event_type") or event.event_type),
            task_id=event.task_id,
            backend=event.backend,
            sequence=event.sequence,
            status=event.status,
            title=str(safe.get("title") or ""),
            summary=str(safe.get("summary") or ""),
            thread_id=event.thread_id,
            turn_id=event.turn_id,
            tool_name=str(safe.get("tool_name") or ""),
            command=str(safe.get("command") or ""),
            path=str(safe.get("path") or ""),
            duration_ms=event.duration_ms,
            token_usage=event.token_usage,
            model=event.model,
            error=str(safe.get("error") or ""),
            output_preview=output_preview,
            visibility="progress",
            semantic_kind=str(safe.get("semantic_kind") or event.semantic_kind or ""),
            payload=dict(safe.get("metadata") or {}),
            operation_id=str(safe.get("operation_id") or event.operation_id),
            producer_sequence=event.producer_sequence or event.sequence,
            agent_id=str(safe.get("agent_id") or event.agent_id),
            subagent_id=str(safe.get("subagent_id") or event.subagent_id),
            parent_agent_id=str(safe.get("parent_agent_id") or event.parent_agent_id),
            root_task_id=str(safe.get("root_task_id") or event.root_task_id),
            parent_task_id=str(safe.get("parent_task_id") or event.parent_task_id),
            attempt_id=str(safe.get("attempt_id") or event.attempt_id),
            attempt_generation=int(safe.get("attempt_generation") or event.attempt_generation),
            execution_mode=str(safe.get("execution_mode") or event.execution_mode),
        )
        try:
            publish_coding_event(progress)
        except Exception:
            logger.debug(
                "codex_shim.publish_coding_event_failed event_id=%s task_id=%s turn_id=%s",
                progress.event_id,
                event.task_id,
                event.turn_id,
                exc_info=True,
            )
        if self.session_id and self.repository_id:
            try:
                from mana_agent.services.execution_event_hub import get_execution_event_hub

                get_execution_event_hub().publish(
                    {
                        **progress.model_dump(mode="json"),
                        "type": progress.event_type,
                        "event_id": progress.event_id,
                        "metadata": {
                            "visibility": progress.visibility,
                            "semantic_kind": progress.semantic_kind,
                            "output_preview": progress.output_preview,
                        },
                    },
                    conversation_id=self.session_id,
                    execution_id=event.task_id,
                    repository_id=self.repository_id,
                )
            except Exception:
                logger.debug(
                    "codex_shim.execution_event_hub_publish_failed event_id=%s task_id=%s",
                    progress.event_id,
                    event.task_id,
                    exc_info=True,
                )
        if self.event_sink is not None:
            payload = progress.model_dump(mode="json")
            try:
                try:
                    self.event_sink(progress.event_type, payload)
                except TypeError:
                    self.event_sink(payload)
            except Exception:
                logger.debug(
                    "codex_shim.event_sink_publish_failed event_id=%s task_id=%s",
                    progress.event_id,
                    event.task_id,
                    exc_info=True,
                )

    def _emit_terminal_result(
        self,
        payload: dict[str, Any],
        *,
        task_id: str,
        model: str,
    ) -> None:
        """Publish one validated terminal coding result to user-facing surfaces."""
        answer = str(payload.get("answer") or "").strip()
        status = str(payload.get("status") or "failed")
        event = AgentEvent(
            event_type="coding.terminal",
            task_id=task_id,
            backend="codex",
            sequence=10_000,
            status="success" if status == "completed" else "failed" if status == "failed" else "cancelled",
            title="Coding result",
            summary=answer[:1000],
            model=model,
            visibility="terminal",
            semantic_kind="lifecycle",
            payload={
                "auto_execute_terminal_reason": payload.get("auto_execute_terminal_reason"),
                "changed_files": list(payload.get("changed_files") or []),
                "status": status,
                "error_code": payload.get("error_code"),
                "interruption_reason": payload.get("interruption_reason"),
                "http_status": payload.get("http_status"),
                "original_error": payload.get("original_error"),
                "provider": payload.get("provider"),
                "transport": payload.get("transport"),
            },
        )
        record_current("coding.terminal", event.model_dump(mode="json"))
        publish_coding_event(event)
        if self.session_id and self.repository_id:
            from mana_agent.services.execution_event_hub import get_execution_event_hub

            get_execution_event_hub().publish(
                {
                    **event.model_dump(mode="json"),
                    "type": event.event_type,
                    "event_id": event.event_id,
                    "metadata": {
                        "visibility": event.visibility,
                        "semantic_kind": event.semantic_kind,
                    },
                },
                conversation_id=self.session_id,
                execution_id=task_id,
                repository_id=self.repository_id,
            )
        if self.event_sink is not None:
            data = event.model_dump(mode="json")
            try:
                self.event_sink(event.event_type, data)
            except TypeError:
                self.event_sink(data)

    @staticmethod
    def _result_payload(
        result: CodingTaskResult,
        *,
        events: list[AgentEvent],
        workspace_path: str,
        requires_repository_write: bool = True,
    ) -> dict[str, Any]:
        terminal_reason = terminal_reason_from_result(result)
        answer = build_coding_terminal_answer(
            result,
            requires_repository_write=requires_repository_write,
            terminal_reason=terminal_reason,
        )
        meta = (
            result.codex_metadata
            if isinstance(result.codex_metadata, dict)
            else (result.codex_metadata.as_dict() if hasattr(result.codex_metadata, "as_dict") else {})
        )
        interruption_reason = str(meta.get("interruption_reason") or "")
        error_code = interruption_reason or str(meta.get("error_code") or "")
        if not error_code:
            for e in result.errors:
                for candidate in (
                    "CODING_PROVIDER_TOOL_PROTOCOL_ERROR",
                    "CODING_PROVIDER_BAD_REQUEST",
                    "CODING_PROVIDER_AUTH_ERROR",
                    "CODING_PROVIDER_PERMISSION_ERROR",
                    "CODING_PROVIDER_MODEL_NOT_FOUND",
                    "CODING_PROVIDER_MODEL_RETIRED",
                    "CODING_PROVIDER_RATE_LIMIT",
                    "CODING_PROVIDER_PROTOCOL_ERROR",
                    "CODING_CAPABILITY_ERROR",
                    "CODING_PROVIDER_TIMEOUT",
                    "CODING_TIMEOUT",
                    "MODEL_INTERRUPTED",
                    "USER_INTERRUPTED",
                    "DEADLINE_EXPIRED",
                    "PROVIDER_TIMEOUT",
                    "LEASE_LOST_DURING_EXECUTION",
                    "CODING_AGENT_FAILED",
                ):
                    if candidate in e:
                        error_code = candidate
                        break
                if error_code:
                    break

        return {
            "answer": answer,
            "backend": result.backend,
            "producing_agent_id": result.worker_id,
            "status": result.status,
            "run_status": result.status,
            "debugging_report": result.debugging_report.model_dump(mode="json") if result.debugging_report else None,
            "continuation_context": result.continuation_context,
            "investigation_result": result.investigation_result,
            "missing_evidence": result.missing_evidence,
            "pending_required_work": result.debugging_report is not None,
            "run_id": result.task_id,
            "task_id": result.task_id,
            "execution_id": result.task_id,
            "error_code": error_code or None,
            "interruption_reason": interruption_reason or None,
            "http_status": meta.get("http_status"),
            "original_error": meta.get("original_error"),
            "provider": meta.get("provider"),
            "model": meta.get("model"),
            "transport": meta.get("transport"),
            "retry_possible": result.status != "completed",
            "resume_available": bool(result.changed_files),
            "checkpoint_available": bool(result.changed_files),
            "auto_execute_terminal_reason": terminal_reason,
            "changed_files": list(result.changed_files),
            "warnings": [*result.warnings, *result.errors],
            "tests_run": list(result.tests_run),
            "tests_passed": result.tests_passed,
            "commands_run": list(result.commands_run),
            "thread_id": result.thread_id,
            "turn_id": result.turn_id,
            "branch_name": result.branch_name,
            "workspace_path": workspace_path,
            # Full internal trace (includes assistant.delta for debugging).
            "trace": [event.model_dump(mode="json") for event in events],
            "actions_taken": [event.model_dump(mode="json") for event in events],
            "token_usage": result.token_usage,
            "codex_metadata": (
                result.codex_metadata.as_dict()
                if hasattr(result.codex_metadata, "as_dict")
                else result.codex_metadata
            ),
        }


__all__ = ["CodexCodingAgentShim"]
