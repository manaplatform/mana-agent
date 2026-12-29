"""Deliver retained native observations at a legal model decision boundary."""

from __future__ import annotations

import asyncio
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

    def drain(self, *, limit: int = 4):
        if not self.runner.observation_authority_is_current():
            return
        page = self.hub.inbox_page(
            self.subscription.agent_id, root_task_id=self.activity.root_task_id,
            after=self.cursor, limit=64, topic="tool.result",
        )
        delivered = 0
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
        if tool and (name != tool or not sharing or path not in sharing["source_versions"]):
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
