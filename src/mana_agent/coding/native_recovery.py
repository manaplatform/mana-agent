"""Reconcile interrupted native tool turns against supervisor-owned receipts."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from mana_agent.coding.programmatic import operation_fingerprint
from mana_agent.coding.runtime_observations import (
    _compacted_source, observation_registration, read_result_fragments, result_artifact_ranges, source_gap_recovery,
    source_receipt_reference, versions_are_current,
)
from mana_agent.execution_supervisor.models import ActionRequestState
from mana_agent.llm.messages import ToolResultMessage
from mana_agent.repository_evidence.tool_queue import ToolQueueStore
from mana_agent.tools.repository import normalize_discovery_tool_arguments
from mana_agent.tool_runtime.registry import tool_key


_SETTLED_ACTIONS = frozenset({
    ActionRequestState.SUCCEEDED, ActionRequestState.FAILED, ActionRequestState.ACTION_RECONCILED,
})
_UNSTARTED = frozenset({"ready", "claimed", "expired"})
_TERMINAL_RESULTS = frozenset({"success", "failed", "cancelled", "timed_out", "interrupted"})
_RESTARTABLE_TOOLS = frozenset({"read_file", "repo_search", "list_files", "read_symbol", "find_symbols",
                                "navigate_symbol", "call_graph"})


def reconcile_late_mission_review(saved: dict, decisions: list[dict]) -> dict:
    """Repair the legacy insertion only when the original accepted prefix is provable."""
    from mana_agent.llm.engine import _conversation_fingerprint
    from mana_agent.llm.messages import UserMessage, messages_from_records, validate_conversation
    from mana_agent.llm.types import ContinuationState

    raw = saved.get("native_continuation")
    if not raw or saved.get("native_pending_calls") or saved.get("native_action_wait"):
        return saved
    receipt = ContinuationState.model_validate(raw)
    count = receipt.message_count
    records = saved.get("native_messages") or []
    if not 1 < count < len(records) or records[count].get("role") != "assistant":
        return saved
    review = records[count - 1]
    if review.get("role") != "user":
        return saved
    summaries = [
        entry["decision"]["summary"] for entry in decisions
        if entry.get("point") == "mission" and (entry.get("decision") or {}).get("action") == "CONTINUE"
        and isinstance(entry["decision"].get("summary"), str)
    ]
    if not any(review == UserMessage(f"Main coding review (CONTINUE): {summary}").model_dump(mode="json")
               for summary in summaries):
        return saved
    accepted = messages_from_records([*records[:count - 1], records[count]])
    if not accepted[-1].tool_calls or _conversation_fingerprint(accepted) != receipt.message_fingerprint:
        return saved
    end = count + 1 + len(accepted[-1].tool_calls)
    if [row.get("tool_call_id") for row in records[count + 1:end]] != [call.id for call in accepted[-1].tool_calls]:
        return saved
    repaired = [*records[:count - 1], *records[count:end], review, *records[end:]]
    validate_conversation(messages_from_records(repaired))
    return {**saved, "native_messages": repaired}


def dispatch_checkpoint(runner, calls, graph) -> dict:
    """Describe validated calls before any leaf is admitted to a worker."""
    activity = runner.authority.activity
    selected = {}
    for call in calls:
        call_id = call["id"]
        node = graph.nodes.get(call_id) if graph is not None else None
        name = tool_key(call["name"])
        arguments = normalize_discovery_tool_arguments(name, node.arguments if node else call.get("args") or {})
        caller = call.get("caller") or {}
        mode = "programmatic" if caller.get("caller_id") or caller.get("call_id") else "direct"
        registration = runner.authority.registrations.get(name)
        selected[call_id] = {
            "name": name, "arguments": arguments, "mode": mode,
            "tool_identity": registration.identity if registration else "",
            "registration_revision": registration.revision if registration else "",
            "can_resume_read": not node or node.status != "rejected" and not node.dependencies,
        }
    return {
        "version": 1,
        "task_id": activity.task_id,
        "attempt_id": activity.attempt_id,
        "attempt_generation": activity.attempt_generation,
        "worktree": str(runner.authority.workspace.worktree_path.resolve()),
        "calls": selected,
    }


def _matching_operation(store, manifest, call_id, generation):
    call = manifest["calls"].get(call_id)
    if not call:
        return None
    row = store.recovery_operation(
        manifest["task_id"], call_id, first_generation=manifest["attempt_generation"], current_generation=generation,
    )
    if row is None:
        return None
    request = row["request"]
    if (request["tool_name"] != call["name"] or request["invocation_mode"] != call["mode"]
            or request["workspace_root"] != manifest["worktree"]
            or request.get("tool_identity", "") != call.get("tool_identity", "")
            or request.get("registration_revision", "") != call.get("registration_revision", "")
            or (request["attempt_generation"] == manifest["attempt_generation"]
                and request["attempt_id"] != manifest["attempt_id"])
            or row.get("operation_fingerprint") != operation_fingerprint(call["name"], call["arguments"])):
        raise PermissionError("A retired tool operation differs from the checkpointed selection")
    return row


def action_has_recoverable_result(store, context, action, *, task_id, attempt_generation):
    """A missing native response may be repaired only from its matching settled action and receipt."""
    manifest = context.get("native_dispatch") or {}
    call_id = action.verification_state.get("operation_attempt_id")
    if (manifest.get("version") != 1 or manifest.get("task_id") != task_id
            or call_id not in (context.get("native_pending_calls") or ()) or action.request_state not in _SETTLED_ACTIONS):
        return False
    row = _matching_operation(store, manifest, call_id, attempt_generation + 1)
    return bool(row and row["status"] in _TERMINAL_RESULTS
                and row["request"]["tool_name"] == tool_key(action.tool_name)
                and row["request"]["attempt_id"] == action.attempt_id
                and row["request"]["attempt_generation"] == action.attempt_generation
                and row["operation_fingerprint"] == action.action_fingerprint
                and row["result"]["operation_attempt_id"] == action.verification_state.get("operation_attempt_id"))


def restore_pending_tools(dispatcher, saved: dict, history: list) -> tuple[list, list[dict]]:
    """Complete the provider's existing tool turn in order before another model request."""
    from mana_agent.coding.runtime_observations import WAIT_FOR_SOURCE

    runner = dispatcher.runner
    authority = runner.authority
    activity = authority.activity
    manifest = saved.get("native_dispatch") or {}
    pending = set(saved["native_pending_calls"])
    if (activity is None or activity.supervisor is None or authority.taskboard is None or manifest.get("version") != 1
            or manifest.get("task_id") != activity.task_id
            or not 0 < manifest.get("attempt_generation", 0) < activity.attempt_generation
            or manifest.get("worktree") != str(dispatcher.repo_root)):
        raise PermissionError("Interrupted native tool results require a matching supervised recovery checkpoint")
    position, assistant = next(((index, entry) for index, entry in reversed(list(enumerate(history)))
                                if entry.role == "assistant" and any(call.id in pending for call in entry.tool_calls)),
                               (-1, None))
    if (assistant is None or not pending <= {call.id for call in assistant.tool_calls}
            or not pending <= set(manifest.get("calls", {}))):
        raise PermissionError("The checkpoint cannot correlate the interrupted calls with their provider turn")
    if any(message.role in {"assistant", "tool"} for message in history[position + 1:]):
        raise PermissionError("The interrupted provider turn has ambiguous tool history")
    store = ToolQueueStore(authority.taskboard.store.db)
    actions = {action.verification_state.get("operation_attempt_id"): action
               for action in activity.supervisor.store.actions_for_task(activity.task_id)}
    prepared = []
    unavailable = {}
    with activity.publication():
        for provider_call in assistant.tool_calls:
            call_id = provider_call.id
            if call_id not in pending:
                continue
            call = manifest["calls"][call_id]
            name, args = call["name"], call["arguments"]
            if (name == provider_call.name == WAIT_FOR_SOURCE and call["mode"] == "direct"
                    and args == provider_call.args and not provider_call.caller and len(pending) == 1):
                prepared.append((provider_call, call, None, None))
                continue
            if name != tool_key(provider_call.name):
                raise PermissionError("The checkpoint tool differs from the provider selection")
            row = _matching_operation(store, manifest, call_id, activity.attempt_generation)
            try:
                if not dispatcher.is_tool_allowed(name):
                    raise PermissionError("The current assignment cannot recover the selected tool")
                bound = runner.request(name, args, call_id=call_id, decision_id=call_id, invocation_mode=call["mode"])
                policy = runner._validate_request(bound)
                if (bound.tool_identity != call.get("tool_identity", "")
                        or bound.registration_revision != call.get("registration_revision", "")):
                    raise PermissionError("The tool registration changed since the interrupted selection")
            except (PermissionError, ValueError):
                # A settled read whose grant changed still needs a correlated
                # provider reply, without exposing the retired result.
                if name not in {"read_file", "read_symbol"} or row is None or row["status"] not in _TERMINAL_RESULTS:
                    raise
                binding = observation_registration(name, row["request"])
                if (binding is None or binding.effect != "read_only" or binding.identity != call["tool_identity"]
                        or call_id in actions):
                    raise
                unavailable[call_id] = {
                    "code": "OBSERVATION_RESTORE_NOT_AUTHORIZED", "path": args.get("path"),
                }
                prepared.append((provider_call, call, None, row))
                continue
            action = actions.get(call_id)
            if action is not None and not action_has_recoverable_result(
                store, saved, action, task_id=activity.task_id, attempt_generation=activity.attempt_generation - 1,
            ):
                raise PermissionError("Reconcile the supervisor action before restoring the interrupted tool turn")
            if row and row["status"] in _TERMINAL_RESULTS and policy.effect != "read_only" and action is None:
                raise PermissionError("An interrupted effect requires its matching supervisor action")
            if row and row["status"] not in _TERMINAL_RESULTS | _UNSTARTED and policy.effect != "read_only":
                raise PermissionError("An interrupted effect has no settled receipt")
            if row and row["status"] in _UNSTARTED - {"expired"}:
                store.expire_unstarted_operation(row, current_generation=activity.attempt_generation,
                                                 broadcast_hub=activity.broadcast_hub)
            if row and row["status"] == "running" and row.get("read_key"):
                request = row["request"]
                task = activity.supervisor.get_task(activity.task_id)
                origin = activity.supervisor.store.get_attempt(request["attempt_id"])
                if (origin is None or origin.task_id != task.task_id or origin.attempt_id not in task.attempt_ids
                        or origin.generation != request["attempt_generation"]
                        or policy.effect != "read_only" or not policy.repository):
                    raise PermissionError("Cannot establish the retired shared read's owner")
                store.expire_abandoned_read(row, current_generation=activity.attempt_generation,
                                            broadcast_hub=activity.broadcast_hub)
            prepared.append((provider_call, call, policy, row))

    replies, operations = [], []
    for provider_call, call, policy, row in prepared:
        call_id, name, args = provider_call.id, call["name"], call["arguments"]
        if call_id in unavailable:
            result = {"ok": False, "executed": 0, "result_available": False,
                      "error_code": unavailable[call_id]["code"], "unavailable": unavailable[call_id]}
        elif name == WAIT_FOR_SOURCE:
            inbox = dispatcher.native_observation_inbox
            result = inbox.recover_wait(**args) if inbox is not None else None
            if result is None:
                result = {"ok": False, "executed": 0, "error_code": "INTERRUPTED_OBSERVATION_WAIT",
                          "error": "The interrupted wait has no available current result."}
        elif row and row["status"] in _TERMINAL_RESULTS:
            result = _restore_result(row, activity, runner.workspace_id, dispatcher.repo_root, policy.effect,
                                     registration=authority.registrations.get(name), repository_root=authority.workspace.repository_path,
                                     selected_arguments=args, dispatcher=dispatcher)
        elif row and (row["status"] == "running" or row["status"] == "expired" and row.get("started_at")):
            result = {"ok": False, "error_code": "INTERRUPTED_READ",
                      "error": "The retired attempt started this read but left no settled result."}
        elif ((row is None or row["status"] in _UNSTARTED) and call["can_resume_read"]
              and call["mode"] == "direct" and policy.repository and policy.effect == "read_only"
              and name in _RESTARTABLE_TOOLS and not saved.get("native_dispatch_checkout_changed")):
            result = dispatcher.dispatch(name, args, call_id=call_id)
        else:
            result = {"ok": False, "executed": 0, "error_code": "TOOL_NOT_DISPATCHED",
                      "error": "The tool did not run. Select any still required action based on current evidence."}
        operations.append({
            "tool": name, "call_id": call_id, "fingerprint": operation_fingerprint(name, args),
            "arguments": args, "ok": result.get("ok") is True, "status": result.get("status", "recovered"),
        })
        observation_id = (result.get("observation") or {}).get("event_id") if name == WAIT_FOR_SOURCE else ""
        replies.append(ToolResultMessage(content=json.dumps(result, ensure_ascii=False),
                                        tool_call_id=call_id, caller=provider_call.caller,
                                        message_id=f"shared-observation:{observation_id}" if observation_id else None))
    return [*history[:position + 1], *replies, *history[position + 1:]], operations


def _restore_result(row: dict, activity, workspace_id: str, root: Path, effect: str, *,
                    registration=None, repository_root=None, selected_arguments=None, dispatcher=None) -> dict[str, Any]:
    receipt = row["result"]
    fragments, spans, complete = result_artifact_ranges(receipt)
    result = None
    if complete and sum(fragment[3] for fragment in fragments) <= 64_000:
        body = read_result_fragments(
            fragments, session_id=activity.conversation_id, repository_id=activity.repository_id,
            workspace_id=workspace_id, offset=0, end=spans[0][1],
        )
        if body is not None:
            try:
                result = json.loads(body)
            except ValueError:
                pass
    unavailable = None
    if effect == "read_only":
        observation = row.get("observation") or {}
        request = row["request"]

        def current():
            if registration is None:
                return False
            if dispatcher is not None:
                runner = dispatcher.runner
                attempt = activity.supervisor.store.get_attempt(request["attempt_id"])
                task = activity.supervisor.get_task(activity.task_id)
                if (attempt is None or attempt.task_id != task.task_id or attempt.attempt_id not in task.attempt_ids
                        or attempt.generation != request["attempt_generation"] or task.cancellation_status
                        or request["requested_by_agent_id"] != runner.authority.actor_id
                        or request["root_task_id"] != activity.root_task_id):
                    return False
                try:
                    runner.validate_observation_recipient(request, selected_arguments or {}, source_content=False)
                    runner.validate_source_projection_scope(request, observation)
                except (OSError, ValueError):
                    return False
            return versions_are_current(root, registration, observation, repository_root=repository_root)

        if not current():
            unavailable = {"code": "OBSERVATION_RECEIPT_NOT_CURRENT"}
            result = None
        elif receipt["status"] == "success" and registration.observation_policy == "source":
            if dispatcher is not None:
                from mana_agent.multi_agent.agents.tool_runner_agent import _protected_text, _public_value

                protected = _protected_text(dispatcher.runner.authority)
                if isinstance(result, dict):
                    result = _public_value(result, protected)
            if not isinstance(result, dict) and registration.name in {"read_file", "read_symbol"}:
                from time import monotonic

                selected = selected_arguments or {}
                scope = {"session_id": activity.conversation_id, "repository_id": activity.repository_id,
                         "workspace_id": workspace_id}
                recover = (source_gap_recovery(dispatcher, request, receipt, scope,
                                               deadline=monotonic() + 5, current=current)
                           if dispatcher is not None and request["invocation_mode"] == "direct" else None)
                unavailable = {"code": "OBSERVATION_SOURCE_PROOF_UNAVAILABLE", "path": selected.get("path")}
                for source in observation.get("selector", {}).get("rows", ()):
                    if source.get("path") != selected.get("path") or not source.get("line_offsets"):
                        continue
                    first, last = source["range"]
                    requested = (selected.get("start_line") or first, min(selected.get("end_line") or last, last))
                    if not first <= requested[0] <= requested[1] <= last:
                        continue
                    result, reason = _compacted_source(source, requested, receipt, scope, recover)
                    if result is None:
                        unavailable = {**reason, "path": source["path"], "sha256": source["revision"]}
                        continue
                    if not current():
                        result = None
                        unavailable = {"code": "OBSERVATION_RECEIPT_NOT_CURRENT", "path": source["path"]}
                        break
                    if dispatcher is not None:
                        result = _public_value(result, protected)
                        if len(result["content"].splitlines()) != requested[1] - requested[0] + 1:
                            result = None
                            unavailable = {"code": "OBSERVATION_SOURCE_PROOF_UNAVAILABLE", "path": source["path"],
                                           "missing_line_ranges": [requested]}
                            break
                        dispatcher._remember_shared_source(
                            result, tool_name=registration.name, publish=False,
                            observation={"operation_id": receipt["operation_id"]}, producer_request=request,
                        )
                    break
            if isinstance(result, dict) and (versions := observation.get("source_versions")):
                result["consultation_evidence_ref"] = source_receipt_reference(
                    row["request"]["attempt_generation"], receipt["operation_id"], versions,
                )
    if not isinstance(result, dict):
        result = {"ok": effect != "read_only" and receipt["status"] == "success",
                  "result_available": False, "status": receipt["status"],
                  "summary": "The prior execution settled. Its result body cannot serve as current evidence."}
        if unavailable:
            result["unavailable"] = unavailable
    return {**result, "execution": receipt, "recovered_receipt": True}
