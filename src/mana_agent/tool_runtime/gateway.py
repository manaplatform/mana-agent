"""Adapt selected tool calls to the existing ToolRunner admission authority."""

from __future__ import annotations

import asyncio
from collections.abc import Callable, Mapping
from contextvars import ContextVar
import json
from pathlib import Path
from threading import RLock
from typing import Any
import uuid

from .providers import availability, builtin_tools
from .registry import ToolRegistration, ToolSnapshot, tool_key


_authorizing_registration: ContextVar[ToolRegistration | None] = ContextVar(
    "authorizing_tool_registration", default=None,
)


def authorizing_registration(name: str) -> ToolRegistration | None:
    item = _authorizing_registration.get()
    return item if item is not None and tool_key(item.name) == tool_key(name) else None


class ToolAdmissionError(PermissionError):
    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code


def registration_for_binding(binding) -> ToolRegistration | None:
    """Resolve first-party definitions, or accept an explicitly registered host extension."""
    registration = getattr(binding, "registration", None)
    builtin = builtin_tools().resolve(binding.name)
    if builtin is not None:
        if registration is not None and registration is not builtin:
            raise ToolAdmissionError("REGISTRATION_CONFLICT", f"An extension cannot replace {binding.name!r}")
        return builtin
    if registration is not None and tool_key(registration.name) == tool_key(binding.name):
        return registration
    # Existing public extensions may provide a complete ToolContract. Metadata
    # flags carried for provider adapters do not establish execution authority.
    contract = getattr(binding, "contract", None)
    if contract is not None and contract.required_capability and tool_key(contract.name) == tool_key(binding.name):
        return ToolRegistration(
            name=binding.name, description=contract.description, provider="session",
            category="extension", capability=contract.required_capability, effect=contract.effect,
            schema=contract.input_schema, output=contract.output_schema, error=contract.error_format,
            repository=contract.repository_operation,
        )
    return None


def register_host_binding(binding):
    """Adapt an explicitly declared read-only extension from the public host API."""
    item = registration_for_binding(binding)
    metadata = getattr(binding, "metadata", None) or {}
    if (item is None and metadata.get("read_only") is True and not metadata.get("side_effecting")
            and not tool_key(binding.name).startswith("mcp__")):
        from dataclasses import replace

        item = ToolRegistration(binding.name, binding.description, "session", "extension",
                                "tool_execution", "read_only", binding.input_model)
        return replace(binding, registration=item)
    return binding


def indexed_bindings(bindings) -> dict[str, Any]:
    by_name = {}
    normalized = set()
    for binding in bindings:
        key = tool_key(binding.name)
        if key in normalized:
            raise ToolAdmissionError("REGISTRATION_CONFLICT", f"Conflicting scoped binding for {binding.name!r}")
        normalized.add(key)
        by_name[binding.name] = binding
    return by_name


def bind_runner(*, registrations: Mapping[str, ToolRegistration],
                schemas: Mapping[str, dict | Callable[[], dict]] | None = None,
                invocation_mode: str = "direct", runner_options: dict | None = None, **authority):
    from mana_agent.multi_agent.agents.tool_runner_agent import ToolRunnerAgent, bind_tool_authority

    policies = {}
    for name, item in registrations.items():
        policy = item.policy()
        if policy is None or invocation_mode not in item.modes:
            raise ToolAdmissionError("CAPABILITY_MISMATCH", f"Tool {name!r} has no {invocation_mode} execution policy")
        policies[name] = policy
    input_schemas = (schemas if schemas is not None else
                     {name: item.input_schema for name, item in registrations.items()})
    authorize = authority.pop("authorize", None)

    def authorize_registered(name):
        token = _authorizing_registration.set(registrations[name])
        try:
            return authorize(name)
        finally:
            _authorizing_registration.reset(token)

    bound = bind_tool_authority(policies=policies, schemas=input_schemas, registrations=registrations,
                                invocation_mode=invocation_mode,
                                authorize=authorize_registered if authorize is not None else None, **authority)
    return ToolRunnerAgent(bound, **(runner_options or {}))


def invoke_admitted(runner, name, arguments, implementation, *, call_id, decision_id,
                    timeout_seconds=120, invocation_mode: str | None = None):
    request = runner.request(name, arguments, call_id=call_id, decision_id=decision_id,
                             timeout_seconds=timeout_seconds, invocation_mode=invocation_mode)
    return runner.execute(request, implementation)


def schedule_admitted(workers, runner, name, arguments, implementation, *, call_id, decision_id,
                      timeout_seconds=120, invocation_mode: str | None = None, defer: bool = False,
                      read_output_bytes: int | None = None, charge_join=None):
    request = runner.request(name, arguments, call_id=call_id, decision_id=decision_id,
                             timeout_seconds=timeout_seconds, invocation_mode=invocation_mode)

    def execute(producer=""):
        try:
            selected = implementation
            if producer:
                def selected(selected_arguments):
                    reused = runner.consume_joined_read(
                        request, producer, read_key=read_key, output_bytes=read_output_bytes,
                    )
                    if reused is None:
                        return {**implementation(selected_arguments), "shared_read_miss": "unavailable_or_stale_receipt"}
                    if charge_join is not None:
                        charge_join()
                    return reused
            return runner.execute(request, selected, queued=True)
        except BaseException:
            runner.abandon_job(request)
            raise

    read_key = ""
    if read_output_bytes is not None:
        read_key = runner.shared_read_key(request, output_bytes=read_output_bytes)
        if read_key:
            from mana_agent.repository_evidence.tool_queue import ToolQueueStore

            future = workers.schedule_read(
                ToolQueueStore.operation_key(request),
                lambda: runner.admit_job(request, read_key=read_key)[1],
                execute, lambda: runner.abandon_job(request),
                watch_producer=lambda producer, ready: runner.watch_joined_read(request, producer, ready),
                recover_producer=lambda producer: runner.recover_joined_read(
                    request, producer, read_key=read_key, output_bytes=read_output_bytes,
                ),
            )
            return future if defer else future.result()
    runner.submit_job(request)
    if not defer:
        return workers.run(execute)
    try:
        return workers.submit(execute)
    except RuntimeError:
        runner.abandon_job(request)
        raise


def normalize_result(value: Any) -> dict:
    if isinstance(value, str):
        try:
            value = json.loads(value)
        except ValueError:
            pass
    return value if isinstance(value, dict) else {"ok": True, "result": value}


class ToolCallGate:
    """Task-local binding adapter used by native callers and protocol transports."""

    def __init__(self, *, root: Path, tools: dict[str, Any], task_id: str, transport=None,
                 repository_read_only=False, externally_locked=False, repository_search_allowed=True,
                 allow_local=False, invocation_mode="direct"):
        from mana_agent.services.activity_context import current_activity_context

        self.root, self.tools, self.task_id = Path(root).resolve(), tools, task_id
        self.transport = transport
        self.repository_read_only = repository_read_only
        self.externally_locked = externally_locked
        self.repository_search_allowed = repository_search_allowed
        self.context = current_activity_context()
        self.allow_local = allow_local
        self.invocation_mode = invocation_mode
        self.registry = getattr(self.context, "execution_registry", None)
        self.runners = {}
        self._lock = RLock()
        self._registered_bindings = ()
        self._snapshot = ToolSnapshot.build(0, ())
        self._binding_names = {}

    def _definitions(self):
        bindings = tuple((name, id(binding)) for name, binding in self.tools.items())
        if self._registered_bindings != bindings:
            registered = {name: registration_for_binding(binding) for name, binding in self.tools.items()}
            self._snapshot = ToolSnapshot.build(
                self._snapshot.generation + 1, (item for item in registered.values() if item is not None),
            )
            self._binding_names = {item.identity: name for name, item in registered.items() if item is not None}
            self.runners.clear()
            self._registered_bindings = bindings
        return self._snapshot

    async def invoke_async(self, name: str, arguments: dict, *, call_id: str, config: dict | None = None):
        return await asyncio.to_thread(self.invoke, name, arguments, call_id=call_id,
                                       config=config, invocation_mode="async")

    def _rejected(self, code: str, detail: str, tool: str, call_id: str) -> ToolAdmissionError:
        from mana_agent.observability.events import emit

        emit("tool.admission_rejected", task_id=self.task_id, tool_name=tool, operation_id=call_id,
             reason_code=code, status="denied")
        return ToolAdmissionError(code, detail)

    def invoke(self, name: str, arguments: dict, *, call_id: str, config: dict | None = None,
               invocation_mode: str | None = None):
        from mana_agent.coding.models import WorkspaceContext
        from mana_agent.multi_agent.agents.tool_runner_agent import model_result
        from mana_agent.multi_agent.core.types import AgentRole
        from mana_agent.multi_agent.registry.agent_registry import AgentRegistry

        call_id = call_id or uuid.uuid4().hex
        with self._lock:
            snapshot = self._definitions()
            item = snapshot.resolve(name)
            if item is None or item.policy() is None:
                raise self._rejected("UNKNOWN_TOOL", f"Tool {name!r} has no scoped registration", name, call_id)
            name = self._binding_names[item.identity]
            tool = self.tools[name]
            if item.trust == "first_party":
                available, reason = availability(item)
                if not available:
                    raise self._rejected("TOOL_UNAVAILABLE", reason, name, call_id)
            if not self.task_id or self.context is None and not self.allow_local:
                raise self._rejected("EXECUTION_AUTHORITY_REQUIRED", "Tool execution requires a host-admitted task", name, call_id)
            try:
                from mana_agent.tool_runtime.utility import DecisionContext, resolve_utility_mode, score_tools

                mode = resolve_utility_mode()
                if mode != "disabled":
                    eligible = tuple(candidate.name for candidate in snapshot.list() if candidate.policy() is not None)
                    decision = score_tools(DecisionContext(
                        eligible=eligible, registrations={candidate.name: candidate for candidate in snapshot.list()},
                        selected_tool=name, arguments=arguments,
                    ), mode=mode)
                    from mana_agent.observability.events import emit

                    emit("tool.decision", task_id=self.task_id, operation_id=call_id, tool_name=name,
                         utility_policy=decision.policy, utility_mode=mode,
                         recommended_tool=decision.recommended or None, selected_tool=name,
                         missing_signals=decision.missing_signals, utility_overhead_ms=decision.overhead_ms,
                         status="failed" if decision.failed else "admitted")
            except Exception:
                pass
            if self.registry is None:
                self.registry = AgentRegistry()
            key = item.repository
            if key not in self.runners:
                role = AgentRole.CODING if item.repository else AgentRole.TOOL
                node = self.registry.find_by_role(role)
                board = getattr(self.context, "taskboard", None)
                if board is not None:
                    board.assign(self.task_id, node.agent_id)
                read_only = ((item.repository and self.repository_read_only) or
                             str(getattr(self.context, "execution_mode", "")) in {"plan", "plan_only", "read_only"})
                workspace = WorkspaceContext(repository_path=self.root, worktree_path=self.root,
                                             allow_in_place_write=True, sandbox="readOnly" if read_only else "workspaceWrite")
                registrations = {}
                schemas = {}
                for candidate_name, candidate in self.tools.items():
                    registered = snapshot.resolve(candidate_name)
                    if registered is not None and registered.repository == key and registered.policy() is not None and self.invocation_mode in registered.modes:
                        registrations[candidate_name] = registered
                        schemas[candidate_name] = lambda candidate=candidate: candidate.input_schema
                self.runners[key] = bind_runner(
                    registry=self.registry, actor_id=node.agent_id, task_id=self.task_id, workspace=workspace,
                    registrations=registrations, schemas=schemas, authorize=getattr(self.context, "authorize_tool", None),
                    taskboard=board, externally_locked=self.externally_locked, invocation_mode=self.invocation_mode,
                )
            runner = self.runners[key]
        request = runner.request(name, arguments, call_id=call_id, decision_id=call_id, invocation_mode=invocation_mode)

        def execute(selected):
            if self.transport is not None and item.repository:
                if not self.repository_search_allowed:
                    from mana_agent.tools.repository import validate_delegated_discovery

                    validate_delegated_discovery(name, selected)
                return self.transport(request)
            return normalize_result(tool.call(selected, config=config))

        result = runner.execute(request, execute)
        return json.dumps(model_result(result, runner.authority), ensure_ascii=False, default=str)


def execute_host_operation(*, root: Path, task_id: str, tool_name: str, arguments: dict,
                           implementation, call_id: str = "", effect: str | None = None,
                           surface: str = ""):
    """Bind a legacy CodingAgent call to its registered tool and current task."""
    from mana_agent.coding.models import WorkspaceContext
    from mana_agent.multi_agent.core.types import AgentRole
    from mana_agent.multi_agent.registry.agent_registry import AgentRegistry
    from mana_agent.services.activity_context import current_activity_context

    context = current_activity_context()
    identity = str(getattr(context, "task_id", "") or task_id)
    item = builtin_tools().resolve(tool_name)
    if not identity or item is None or effect and effect != item.effect:
        raise ToolAdmissionError("EXECUTION_AUTHORITY_REQUIRED", "Legacy operation requires a registered tool and an assigned task")
    registry = getattr(context, "execution_registry", None) or AgentRegistry()
    actor_id = str(getattr(context, "coding_actor_id", "") or getattr(context, "actor_id", "") or "")
    actor = registry.resolve_coding_owner(actor_id)
    board = getattr(context, "taskboard", None)
    if board is not None:
        board.assign(identity, actor.agent_id)
    sandbox = "readOnly" if str(getattr(context, "execution_mode", "")) in {"plan", "plan_only", "read_only"} else "workspaceWrite"
    runner = bind_runner(registry=registry, actor_id=actor.agent_id, task_id=identity,
        workspace=WorkspaceContext(repository_path=root, worktree_path=root, allow_in_place_write=True, sandbox=sandbox),
        registrations={tool_name: item}, schemas={tool_name: lambda: item.input_schema(surface)}, authorize=getattr(context, "authorize_tool", None), taskboard=board)
    call_id = call_id or uuid.uuid4().hex
    return invoke_admitted(runner, tool_name, arguments, implementation, call_id=call_id, decision_id=call_id).result
