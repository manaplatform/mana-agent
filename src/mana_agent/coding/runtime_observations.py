"""Deliver retained native observations at a legal model decision boundary."""

from __future__ import annotations

import asyncio
from contextlib import contextmanager
from dataclasses import replace
import json
from pathlib import Path
from threading import Event

from mana_agent.multi_agent.communication.broadcast import BroadcastScope, Subscription


WAIT_FOR_SOURCE = "wait_for_sibling_source"
INLINE_SOURCE_BYTES = 64_000
SOURCE_OBSERVATION_TOOLS = frozenset({
    "read_file", "repo_search", "read_symbol", "find_symbols", "navigate_symbol", "call_graph",
})


def source_wait_tool() -> dict:
    """The native continuation can suspend at a tool boundary without a worker."""
    return {"type": "function", "function": {
        "name": WAIT_FOR_SOURCE,
        "description": ("Wait for a running sibling's current, authorized observation of a literal file. "
                        "Select this alone only when useful work depends on that observation. "
                        "It does not start a tool or ask the sibling to do work."),
        "parameters": {
            "type": "object", "required": ["tool", "path"], "additionalProperties": False,
            "properties": {
                "tool": {"type": "string", "enum": sorted(SOURCE_OBSERVATION_TOOLS)},
                "path": {"type": "string", "minLength": 1, "maxLength": 500},
            },
        },
    }}


def observation_grant(root_task_id: str) -> str:
    return f"tool-results:{root_task_id}"


def literal_source_versions(root: Path, name: str, arguments: dict) -> dict[str, str] | None:
    """Identify bounded current-source observations with a recheckable input."""
    from mana_agent.tools.repository import selected_file_versions

    if name not in SOURCE_OBSERVATION_TOOLS:
        return None
    if arguments.get("backend") == "lsp" or arguments.get("repository_reason"):
        return None
    paths = arguments.get("paths") or ([arguments["path"]] if arguments.get("path") else [])
    if not isinstance(paths, list) or not 0 < len(paths) <= 16:
        return None
    return selected_file_versions(root, paths)


def source_receipt_reference(generation: int, operation_id: str, versions: dict[str, str]) -> str:
    from mana_agent.human_inbox.models import canonical_digest

    return f"receipt:{generation}:{canonical_digest(versions)}:{operation_id}"


def receipt_facts(registration, result, public_result: dict, *, arguments: dict, action_id: str = "") -> dict:
    """Project registered fields and host-observed facts without copying raw output."""
    if registration.broadcast_fields and result.status == "success":
        selected = {key: public_result[key] for key in registration.broadcast_fields if key in public_result}
        if len(json.dumps(selected, ensure_ascii=False).encode("utf-8")) <= 8000:
            return selected
    if registration.category == "git" and registration.effect == "read_only" and result.exit_code is not None:
        view = {
            "git.status": "index_and_working_tree",
            "git.diff": "index_diff" if arguments.get("staged") else "working_tree_diff",
            "git.log": "commit_history",
            "git.show": "selected_commit",
        }.get(registration.name, "repository_metadata")
        return {"git_view": view, "exit_code": result.exit_code}
    if registration.repository and registration.effect in {"command", "mutation"}:
        mutations = public_result.get("mutations", ())
        changes = [{key: row.get(key) for key in ("path", "old_path", "operation", "status", "before_sha256", "after_sha256")}
                   for row in mutations[:32] if row.get("status") in {"applied", "rolled_back", "partial"}]
        if changes:
            return {"changes": changes, "complete_changes": len(mutations) == len(changes)}
        if registration.effect == "command" and action_id and result.exit_code is not None:
            facts = {"exit_code": result.exit_code, "supervisor_action_id": action_id}
            diagnostics = public_result.get("diagnostics")
            if isinstance(diagnostics, list):
                facts["diagnostics"] = [
                    {key: value[:350] if isinstance(value, str) else value
                     for key, value in row.items()
                     if key in {"id", "category", "severity", "code", "line", "column", "message"}
                     and isinstance(value, (str, int))}
                    for row in diagnostics[:4] if isinstance(row, dict)
                ]
            if registration.category == "verify" and public_result.get("verification_progress_digest"):
                source = public_result.get("source_versions")
                inputs = public_result.get("input_versions")
                if isinstance(source, dict) and isinstance(inputs, dict):
                    versions = source | inputs
                    if 0 < len(versions) <= 128 and "unavailable" not in versions.values():
                        facts["verification_inputs"] = versions
                        facts["counts_as_verification"] = False
            return facts
    return {}


def current_receipt_facts(root: Path, supervisor, request: dict, result: dict, facts: dict) -> dict | None:
    from mana_agent.execution_supervisor.models import ActionRequestState
    from mana_agent.human_inbox.models import canonical_digest
    from mana_agent.repository_evidence.models import relative_source
    from mana_agent.repository_evidence.observations import source_digest

    action_id = facts.get("supervisor_action_id")
    if action_id:
        action = supervisor.store.get_action(action_id)
        if (action is None or action.attempt_id != request["attempt_id"]
                or action.attempt_generation != request["attempt_generation"]
                or action.tool_name != request["tool_name"]
                or action.verification_state.get("operation_attempt_id") != result["operation_attempt_id"]
                or action.request_state not in {ActionRequestState.SUCCEEDED, ActionRequestState.FAILED,
                                                ActionRequestState.RECONCILED}):
            return None
    versions = facts.get("verification_inputs", {})
    paths = {
        row["path"]: row.get("after_sha256") or "missing"
        for row in facts.get("changes", ()) if row["status"] == "applied" and row.get("path")
    }
    try:
        for path, expected in (paths | versions).items():
            target = root / relative_source(path)
            if target.resolve() != target:
                return None
            try:
                target.stat()
            except FileNotFoundError:
                actual = "missing"
            else:
                actual = source_digest(root, path)
            if actual != expected:
                return None
    except (OSError, ValueError):
        return None
    if versions:
        return {**{key: value for key, value in facts.items() if key != "verification_inputs"},
                "input_count": len(versions), "input_digest": canonical_digest(versions)}
    return facts


class AssignmentObservationReadiness:
    """A mission scheduler view of committed results. Only ToolRunner reads their contents."""

    def __init__(self, hub, root_task_id, root, board, supervisor, sources, wake):
        self.hub = hub
        self.root = root
        self.board = board
        self.supervisor = supervisor
        self.sources = frozenset(sources)
        self.wake = wake
        identity = f"{root_task_id}:assignment-readiness"
        self.subscription = Subscription(
            identity, identity, "main", frozenset({"tool.result"}), frozenset({"tool.settled"}),
            BroadcastScope(hub.workspace_id, root_task_id),
            grants=frozenset({observation_grant(root_task_id), "broadcast.mission.read"}), wake_on_commit=True,
        )
        self.cursor = 0
        self.candidates = {}

    @contextmanager
    def listening(self):
        from mana_agent.services.activity_context import current_activity_context
        from mana_agent.services.execution_event_hub import get_execution_event_hub

        sub = self.subscription
        activity = current_activity_context()
        unsubscribe = None

        def lifecycle(event):
            if (event.get("root_task_id") == sub.scope.root_task_id and event.get("type") in {
                "task.updated", "task.cancelled", "task.failed", "task.completed", "worker.claimed",
                "tool.receipt_committed", "approval.resolved",
            }):
                self.wake()

        self.hub.register_identity(sub.agent_id, role=sub.role, grants=sub.grants)
        try:
            self.hub.subscribe(sub, lambda event: self.wake() if event.task_id in self.sources else None)
            if activity is not None and activity.conversation_id:
                unsubscribe = get_execution_event_hub().subscribe(
                    activity.conversation_id, lifecycle, repository_id=activity.repository_id,
                )
            yield self
        finally:
            if unsubscribe is not None:
                unsubscribe()
            self.hub.unregister_identity(sub.agent_id)

    def refresh(self):
        sub = self.subscription
        for page in self.hub.inbox_pages(
            sub.agent_id, root_task_id=sub.scope.root_task_id, after=self.cursor, topic="tool.result",
        ):
            for event in page["events"]:
                source = event["task_id"]
                if source in self.sources and event["status"] == "success" and event["job_id"]:
                    self.candidates.setdefault(source, []).append(event)
            self.cursor = page["cursor"]

    def ready_event(self, source, recipient):
        from mana_agent.repository_evidence.tool_queue import ToolQueueStore

        task = self.board.get_task(recipient)
        producer = self.supervisor.store.get_task_or_none(source)
        if producer is None or producer.cancellation_status:
            return ""
        receipts = ToolQueueStore(self.hub.db)
        for event in reversed(self.candidates.get(source, ())):
            if (event["attempt_id"], event["attempt_generation"]) != (producer.attempt_id, producer.attempt_generation):
                continue
            saved = receipts.retained_observation(event["job_id"], root_task_id=self.subscription.scope.root_task_id)
            if saved is None:
                continue
            request, result, sharing = saved
            name = request["tool_name"]
            if (name in task.forbidden_tools
                    or task.allowed_tools and name not in task.allowed_tools
                    or result["status"] != "success"):
                continue
            if sharing.get("projection") and sharing.get("facts"):
                return event["event_id"]
            if (sharing.get("source_versions") and result.get("output_references", {}).get("result")
                    and sharing["source_versions"] == literal_source_versions(self.root, name, sharing["arguments"])):
                return event["event_id"]
        return ""


class NativeObservationInbox:
    """Scoped consumer of already executed operations. It never selects a tool."""

    def __init__(self, dispatcher, activity, *, cursor: int = 0, waited=()) -> None:
        self.dispatcher = dispatcher
        self.runner = dispatcher.runner
        self.activity = activity
        self.hub = activity.broadcast_hub
        root = activity.root_task_id
        actor = self.runner.authority.actor_id
        identity = f"{actor}:{activity.task_id}:{activity.attempt_generation}:observations"
        grants = frozenset({observation_grant(root), "broadcast.mission.read"})
        self.subscription = Subscription(
            identity, identity, "coding", frozenset({"tool.result"}),
            frozenset({"tool.settled", "tool.waiting_approval", "tool.not_dispatched"}),
            BroadcastScope(self.hub.workspace_id, root), grants=grants,
        )
        self.cursor = cursor
        self.waited = {sequence for sequence in waited if type(sequence) is int and sequence > cursor}
        with activity.publication():
            self.hub.register_identity(identity, role="coding", assignment_id=activity.task_id, grants=grants)
            self.hub.subscribe(self.subscription)

    def close(self) -> None:
        self.hub.unsubscribe(self.subscription.subscriber_id)
        self.hub.unregister_identity(self.subscription.agent_id)

    def take(self, event_id: str) -> dict | None:
        event = self.hub.subscribed_event(self.subscription.subscriber_id, event_id)
        if event is None or not self.runner.observation_authority_is_current():
            return None
        if event["sequence"] <= self.cursor or event["sequence"] in self.waited:
            return None
        observation = self._read(event)
        if observation and ("result" in observation or observation.get("complete_result_retained")
                            or observation.get("registered_projection")):
            self.waited.add(event["sequence"])
            return observation
        return None

    def replay_is_current(self, event_id: str, content: str) -> bool:
        if not self.runner.observation_authority_is_current():
            return False
        event = self.hub.subscribed_event(self.subscription.subscriber_id, event_id)
        if event is None:
            return False
        try:
            # Explicit wait results are tool payloads. Automatic attachments
            # use one header line followed by the same observation object.
            previous = json.loads(content if content.startswith("{") else content.split("\n", 1)[1])
        except (IndexError, TypeError, ValueError):
            return False
        if not isinstance(previous, dict):
            return False
        previous = previous.get("observation", previous)
        current = self._read(event)
        if not isinstance(previous, dict) or current is None:
            return False
        return all(previous[key] == current.get(key) for key in (
            "result", "registered_projection", "receipt_facts", "source_versions", "complete_result_retained",
        ) if key in previous)

    def drain(self, *, limit: int = 4):
        if not self.runner.observation_authority_is_current():
            return
        delivered = 0
        for page in self.hub.inbox_pages(
            self.subscription.agent_id, root_task_id=self.activity.root_task_id,
            after=self.cursor, topic="tool.result",
        ):
            for event in page["events"]:
                self.cursor = event["sequence"]
                if self.cursor in self.waited:
                    self.waited.discard(self.cursor)
                    continue
                observation = self._read(event)
                if observation is not None:
                    yield observation
                    delivered += 1
                    if delivered >= limit:
                        return
            self.cursor = page["cursor"]
            self.waited = {sequence for sequence in self.waited if sequence > self.cursor}

    async def wait_for_source(self, *, tool: str, path: str, cancelled: asyncio.Event) -> dict:
        from mana_agent.execution_supervisor.models import ExecutionState
        from mana_agent.tools.repository import normalize_discovery_path, selected_file_versions

        try:
            path = normalize_discovery_path(path)
        except ValueError:
            return {"ok": False, "error_code": "OBSERVATION_SCOPE_UNAVAILABLE", "executed": 0}
        if (tool not in SOURCE_OBSERVATION_TOOLS or not self.dispatcher.is_tool_allowed(tool)
                or not self._status_allowed(tool) or not selected_file_versions(self.dispatcher.repo_root, [path])):
            return {"ok": False, "error_code": "OBSERVATION_SCOPE_UNAVAILABLE", "executed": 0}
        loop = asyncio.get_running_loop()
        deadline = loop.time() + 30
        signal = asyncio.Event()
        wake_pending = Event()
        wake_subscription = replace(self.subscription, subscriber_id=self.subscription.subscriber_id + ":wake",
                                    cursor=self.cursor, topics=frozenset({"task", "tool.result"}),
                                    event_types=self.subscription.event_types | {"task.updated"})

        def wake_loop():
            wake_pending.clear()
            signal.set()

        def committed(event):
            if event.task_id != self.activity.task_id and not wake_pending.is_set() and not loop.is_closed():
                wake_pending.set()
                loop.call_soon_threadsafe(wake_loop)

        self.hub.subscribe(wake_subscription, committed)
        cancel_wait = asyncio.create_task(cancelled.wait())
        cursor = self.cursor
        try:
            while self.runner.observation_authority_is_current():
                if cancelled.is_set():
                    raise asyncio.CancelledError()
                signal.clear()
                while not cancelled.is_set() and loop.time() < deadline:
                    page = self.hub.inbox_page(
                        self.subscription.agent_id, root_task_id=self.activity.root_task_id,
                        after=cursor, limit=64, topic="tool.result",
                    )
                    for event in page["events"]:
                        if (event["sequence"] in self.waited or event["event_type"] != "tool.settled"
                                or event["task_id"] == self.activity.task_id or event["status"] != "success"):
                            continue
                        observation = self._read(event, tool=tool, path=path)
                        if observation is not None and ("result" in observation
                                                        or observation.get("complete_result_retained")):
                            self.waited.add(event["sequence"])
                            return {"ok": True, "executed": 0, "observation": observation}
                    if page["cursor"] == cursor:
                        break
                    cursor = page["cursor"]
                if cancelled.is_set():
                    raise asyncio.CancelledError()
                siblings = self.runner.authority.taskboard.list_tasks(parent_task_id=self.activity.parent_task_id)
                pending = any(
                    sibling.task_id != self.activity.task_id
                    and sibling.root_task_id == self.activity.root_task_id and sibling.coding_assignment
                    and self.activity.task_id not in sibling.depends_on
                    and (record := self.activity.supervisor.store.get_task_or_none(sibling.task_id)) is not None
                    and record.state in {ExecutionState.LEASED, ExecutionState.RUNNING, ExecutionState.CHECKPOINTING}
                    and not record.cancellation_status for sibling in siblings
                )
                remaining = deadline - loop.time()
                if remaining <= 0:
                    return {"ok": False, "error_code": "OBSERVATION_WAIT_EXPIRED", "executed": 0}
                if not pending:
                    # A producer can settle its result and then retire between
                    # the inbox read and the activity check.
                    tail = self.hub.inbox_page(self.subscription.agent_id, root_task_id=self.activity.root_task_id,
                                               after=cursor, limit=1, topic="tool.result")
                    if tail["cursor"] > cursor:
                        continue
                    return {"ok": False, "error_code": "NO_ACTIVE_OBSERVATION_PRODUCER", "executed": 0}
                wake = asyncio.create_task(signal.wait())
                try:
                    await asyncio.wait({wake, cancel_wait}, timeout=remaining, return_when=asyncio.FIRST_COMPLETED)
                finally:
                    wake.cancel()
                    await asyncio.gather(wake, return_exceptions=True)
            return {"ok": False, "error_code": "OBSERVATION_AUTHORITY_CHANGED", "executed": 0}
        finally:
            self.hub.unsubscribe(wake_subscription.subscriber_id)
            cancel_wait.cancel()
            await asyncio.gather(cancel_wait, return_exceptions=True)

    def read_page(self, event_id: str, *, offset: int, limit: int) -> dict:
        event = self.hub.subscribed_event(self.subscription.subscriber_id, event_id)
        if event is not None and event["event_type"] == "tool.settled" and self.runner.observation_authority_is_current():
            result = self._read(event, page=(offset, limit))
            if result is not None and "result_page" in result:
                return {"ok": True, "reused": True, **result}
        return {"ok": False, "error_code": "OBSERVATION_PAGE_UNAVAILABLE",
                "error": "This assignment has no current authorized result page for that observation."}

    def _read(self, event: dict, *, tool: str = "", path: str = "", page: tuple[int, int] | None = None) -> dict | None:
        from mana_agent.context_cost.artifact_store import ArtifactAccessError, ContextArtifactStore
        from mana_agent.repository_evidence.observations import exact_source_rows
        from mana_agent.repository_evidence.tool_queue import ToolQueueStore

        if event["task_id"] == self.activity.task_id:
            return None
        if event["event_type"] == "tool.not_dispatched":
            name = event["payload"].get("tool")
            if not name or not self.dispatcher.is_tool_allowed(name):
                return None
            if not self._status_allowed(name):
                return None
            producer = self.activity.supervisor.store.get_task_or_none(event["task_id"])
            producer_task = self.runner.authority.taskboard.store.repository.get_task_or_none(event["task_id"])
            if (producer is None or producer.attempt_id != event["attempt_id"]
                    or producer.attempt_generation != event["attempt_generation"] or producer.cancellation_status
                    or producer_task is None or producer_task.root_task_id != self.activity.root_task_id
                    or event["owner"] not in {producer_task.owner_agent_id, *producer_task.assigned_agent_ids,
                                              *producer_task.assigned_subagent_ids}
                    or self.hub.subscribed_event(self.subscription.subscriber_id, event["event_id"]) is None):
                return None
            return {"event_id": event["event_id"], "producer_task_id": event["task_id"], "tool": name,
                    "status": event["status"], "reason": event["payload"]["reason"], "executed": 0}
        job_key = event.get("job_id") or ""
        store = ToolQueueStore(self.hub.db)
        durable = store.retained_observation(job_key, root_task_id=self.activity.root_task_id)
        if durable is None:
            return None
        request, result, sharing = durable
        name = request["tool_name"]
        if tool and (name != tool or path not in sharing.get("source_versions", {})):
            return None
        if ((request["task_id"], request["attempt_id"], request["attempt_generation"], request["tool_call_id"]) !=
                (event["task_id"], event["attempt_id"], event["attempt_generation"], event["correlation_id"])
                or request["requested_by_agent_id"] != event["owner"]
                or request["decision_id"] != event["causation_id"]
                or request["root_task_id"] != self.activity.root_task_id
                or not self.dispatcher.is_tool_allowed(name)
                or request["workspace_root"] != str(self.dispatcher.repo_root)
                or event["status"] != result["status"]
                or not self.runner.producer_observation_is_current(request)):
            return None
        if not sharing:
            return self._status(event, request, result)
        if "facts" in sharing:
            if page is not None or not self._status_allowed(name):
                return None
            try:
                self.runner.validate_observation_recipient(request, sharing["arguments"], source_content=False)
            except (OSError, ValueError):
                return None
            base = self._status(event, request, result, validated=True, reason="scoped_receipt_facts")
            if base is None:
                return None
            registration = self.runner.authority.registrations[name]
            if sharing.get("projection") and set(sharing["facts"]) <= set(registration.broadcast_fields):
                return {**base, "registered_projection": sharing["facts"], "result_available": True}
            if not sharing.get("projection"):
                facts = current_receipt_facts(
                    self.dispatcher.repo_root, self.activity.supervisor, request, result, sharing["facts"],
                )
                if facts is not None:
                    return {**base, "receipt_facts": facts}
            return None
        if sharing["source_versions"] != literal_source_versions(self.dispatcher.repo_root, name, sharing["arguments"]):
            return None
        try:
            self.runner.validate_observation_recipient(request, sharing["arguments"])
        except (OSError, ValueError):
            return None
        if result["status"] != "success":
            return self._status(event, request, result, validated=True)
        references = result.get("output_references", {}).get("result", ())
        ranges = []
        retained = total_bytes = 0
        for reference in references:
            if not reference.get("reference") or reference["offset"] != retained:
                break
            length = reference["length"]
            ranges.append((retained, retained + length, reference["reference"]))
            retained += length
            total_bytes += reference["bytes"]
        if not ranges:
            return self._status(event, request, result, validated=True, reason="missing_result_reference")
        complete = len(ranges) == len(references) and result.get("trace_complete") is True
        base = {"event_id": event["event_id"], "tool": name, "producer_task_id": event["task_id"],
                "operation_id": result["operation_id"], "source_versions": sharing["source_versions"]}
        if parent := request.get("parent_operation_id"):
            base["parent_operation_id"] = parent
        if page is None and (not complete or total_bytes > INLINE_SOURCE_BYTES):
            return {**base, "status": result["status"], "result_available": False, "page_available": True,
                    "complete_result_retained": complete, "retained_characters": retained,
                    "availability_reason": ("retained_result_outside_inline_limit" if complete
                                            else "incomplete_retained_result"),
                    "retrieval": {"tool": "context_read_artifact", "observation_event_id": event["event_id"]}}
        offset, limit = page if page is not None else (0, retained)
        end = min(retained, offset + limit)
        if offset > retained:
            return None
        try:
            store = ContextArtifactStore()
            pieces = []
            for start, stop, reference in ranges:
                if stop <= offset or start >= end:
                    continue
                fragment, kind = store.verified_content(
                    reference, session_id=self.activity.conversation_id,
                    repository_id=self.activity.repository_id, workspace_id=self.runner.workspace_id,
                )
                if kind != "execution/result" or len(fragment) != stop - start:
                    return None
                pieces.append(fragment[max(0, offset - start):end - start])
            raw = "".join(pieces)
        except (ArtifactAccessError, FileNotFoundError, ValueError):
            return None
        if len(raw) != end - offset:
            return None
        if self.hub.subscribed_event(self.subscription.subscriber_id, event["event_id"]) is None:
            return None
        if not self.runner.producer_observation_is_current(request) or sharing["source_versions"] != literal_source_versions(
                self.dispatcher.repo_root, name, sharing["arguments"]):
            return None
        try:
            self.runner.validate_observation_recipient(request, sharing["arguments"])
        except (OSError, ValueError):
            return None
        if page is not None:
            return {**base, "result_page": raw, "offset": offset,
                    "next_offset": end if end < retained else None, "total_characters": retained if complete else None,
                    "complete_result_retained": complete, "result_format": "partial_json"}
        try:
            result_body = json.loads(raw)
        except ValueError:
            return None
        if not isinstance(result_body, dict):
            return None
        for row in exact_source_rows(name, result_body):
            self.dispatcher._remember_shared_source(
                row, tool_name=name, publish=False,
                observation={"artifact_ref": ranges[0][2] if len(ranges) == 1 else "",
                             "operation_id": result["operation_id"]},
            )
        return {**base, "result": result_body}

    def _status(self, event, request, result, *, validated=False, reason="historical_status_only"):
        """Expose a historical status only. A mission grant never exposes another actor's raw output."""
        authority = self.runner.authority
        name = request["tool_name"]
        registration = authority.registrations.get(name)
        if (registration is None or registration.identity != request["tool_identity"]
                or registration.revision != request["registration_revision"]
                or request["invocation_mode"] not in registration.modes):
            return None
        if not validated and not self._status_allowed(name):
            return None
        if self.hub.subscribed_event(self.subscription.subscriber_id, event["event_id"]) is None:
            return None
        return {
            "event_id": event["event_id"], "tool": name, "producer_task_id": event["task_id"],
            "operation_id": result["operation_id"], "status": result["status"],
            "result_available": False, "historical": True, "availability_reason": reason,
        }

    def _status_allowed(self, name):
        authority = self.runner.authority
        task = authority.taskboard.get_task(authority.task_id)
        actor = authority.registry.agents.get(authority.actor_id)
        if (actor is None or name in task.forbidden_tools or task.allowed_tools and name not in task.allowed_tools
                or actor.allowed_tools and name not in actor.allowed_tools):
            return False
        if authority.authorize is not None:
            try:
                authority.authorize(name)
            except (PermissionError, ValueError, RuntimeError):
                return False
        return True
