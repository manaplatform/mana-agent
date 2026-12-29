"""Deliver retained native observations at a legal model decision boundary."""

from __future__ import annotations

import json
from pathlib import Path

from mana_agent.multi_agent.communication.broadcast import BroadcastScope, Subscription


def observation_grant(root_task_id: str) -> str:
    return f"tool-results:{root_task_id}"


def literal_source_versions(root: Path, name: str, arguments: dict) -> dict[str, str] | None:
    """Identify bounded current-source observations with a recheckable input."""
    from mana_agent.tools.repository import selected_file_versions

    if name not in {"read_file", "repo_search", "read_symbol", "find_symbols", "navigate_symbol", "call_graph"}:
        return None
    if arguments.get("backend") == "lsp" or arguments.get("repository_reason"):
        return None
    paths = arguments.get("paths") or ([arguments["path"]] if arguments.get("path") else [])
    if not isinstance(paths, list) or not 0 < len(paths) <= 16:
        return None
    return selected_file_versions(root, paths)


class NativeObservationInbox:
    """Scoped consumer of already executed operations. It never selects a tool."""

    def __init__(self, dispatcher, activity, *, cursor: int = 0) -> None:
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
            observation = self._read(event)
            if observation is not None:
                yield observation
                delivered += 1
                if delivered >= limit:
                    return
        self.cursor = page["cursor"]

    def _read(self, event: dict) -> dict | None:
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
        if ((request["task_id"], request["attempt_id"], request["attempt_generation"], request["tool_call_id"]) !=
                (event["task_id"], event["attempt_id"], event["attempt_generation"], event["correlation_id"])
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
        references = result.get("output_references", {}).get("result", [])
        if len(references) != 1 or not result.get("trace_complete"):
            return None
        reference = references[0]
        if not reference.get("reference") or int(reference.get("bytes") or 0) > 64_000:
            return None
        try:
            raw, kind = ContextArtifactStore().verified_content(
                reference["reference"], session_id=self.activity.conversation_id,
                repository_id=self.activity.repository_id, workspace_id=self.runner.workspace_id,
            )
            result_body = json.loads(raw)
        except (ArtifactAccessError, FileNotFoundError, ValueError):
            return None
        if kind != "execution/result" or not isinstance(result_body, dict):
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
        for row in exact_source_rows(name, result_body):
            self.dispatcher._remember_shared_source(
                row, tool_name=name, publish=False,
                observation={"artifact_ref": reference["reference"], "operation_id": result["operation_id"]},
            )
        return {
            "event_id": event["event_id"], "tool": name, "producer_task_id": event["task_id"],
            "source_versions": sharing["source_versions"], "result": result_body,
        }

    def _status(self, event, request, result, *, validated=False):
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
            "result_available": False, "historical": True,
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
