"""Deliver retained native observations at a legal model decision boundary."""

from __future__ import annotations

import asyncio
from contextlib import contextmanager
from dataclasses import replace
import json
import re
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
    from mana_agent.coding.observation_requirements import ObservationRequirement

    return {"type": "function", "function": {
        "name": WAIT_FOR_SOURCE,
        "description": ("Wait for a sibling's current, authorized result. Select alone. "
                        "Use a typed requirement for a particular result, or tool and path for a literal source read."),
        "parameters": {
            "type": "object", "additionalProperties": False,
            "properties": {
                "tool": {"type": "string", "enum": sorted(SOURCE_OBSERVATION_TOOLS)},
                "path": {"type": "string", "minLength": 1, "maxLength": 500},
                "observation": ObservationRequirement.model_json_schema(),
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


def observation_input_versions(root: Path, registration, arguments: dict, *, repository_root=None) -> dict[str, str] | None:
    """Fingerprint bounded inputs for sharing and exact execution joins."""
    from mana_agent.tools.repository import selected_file_versions

    policy = registration.observation_policy
    name = registration.name
    if registration.observation_input_fields:
        return declared_input_versions(root, registration.observation_input_fields, arguments)
    if policy in {"source", "evidence"}:
        if arguments.get("backend") == "lsp" or arguments.get("repository_reason"):
            return None
        if name in SOURCE_OBSERVATION_TOOLS:
            versions = literal_source_versions(root, name, arguments)
            if versions:
                return versions
        paths = arguments.get("files") or arguments.get("paths")
        if policy == "evidence" and arguments.get("mode") == "exact_path" and not paths:
            paths = [arguments.get("query")]
        versions = selected_file_versions(root, paths) if isinstance(paths, list) and 0 < len(paths) <= 32 else None
        if versions or not paths or name in {"read_file", "read_symbol", "repo_batch_read", "batch_read_files"}:
            return versions
        return scoped_namespace_versions(root, paths, shallow=False, repository_root=repository_root)
    if policy == "git":
        from mana_agent.multi_agent.tools.git_tools import git_read_revision

        if Path(root / (arguments.get("repo_path") or ".")).resolve() != root:
            return None
        revision = git_read_revision(root, repository_root=repository_root)
        if not revision:
            return None
        if name == "git.diff" and arguments.get("path"):
            paths = selected_file_versions(root, [arguments["path"]])
            return {"@git": revision, **paths} if paths else None
        if name == "git.log":
            return {"@git": revision}
        if name == "git.show" and re.fullmatch(r"(?:[a-fA-F0-9]{40}|[a-fA-F0-9]{64})",
                                                arguments.get("revision") or ""):
            return {"@git": revision}
        if name == "git.status":
            namespace = scoped_namespace_versions(root, ["."], shallow=False, repository_root=repository_root)
            return {"@git": revision, **namespace} if namespace else None
        return None
    if policy != "listing":
        return None
    # Listings are namespace observations. Include directory fingerprints so a
    # newly created or removed entry invalidates an otherwise identical query.
    paths = arguments.get("paths") or (["."] if name == "ls" or not arguments.get("glob") else [])
    if not paths or arguments.get("repository_reason"):
        return None
    shallow = name == "ls" or (
        paths == ["."] and arguments.get("glob", "**/*") == "**/*"
        and not arguments.get("globs") and not arguments.get("exclude_dirs")
    )
    return scoped_namespace_versions(root, paths, shallow=shallow, directories_only=name == "ls",
                                     repository_root=repository_root)


def declared_input_versions(root, fields, arguments):
    from mana_agent.tools.repository import selected_file_versions

    paths = []
    for field in fields:
        selected = arguments.get(field)
        if isinstance(selected, str) and selected:
            paths.append(selected)
        elif isinstance(selected, list) and selected and all(isinstance(path, str) for path in selected):
            paths.extend(selected)
        else:
            return None
    return selected_file_versions(root, paths) if 0 < len(paths) <= 16 else None


def equivalent_read_arguments(registration, arguments):
    """Normalize only defaults whose registered implementation has fixed semantics."""
    defaults = {
        "repo_search": {"glob": "**/*", "regex": False, "case_sensitive": True, "context": 0, "limit": 100},
        "list_files": {"glob": "**/*", "limit": 200},
        "git.diff": {"staged": False},
        "git.log": {"limit": 10, "oneline": True},
    }.get(registration.name, {})
    return defaults | arguments


def scoped_namespace_versions(root: Path, paths, *, shallow, directories_only=False, repository_root=None):
    """Bound exact execution sharing to inputs with an enumerable namespace."""
    from mana_agent.human_inbox.models import canonical_digest
    from mana_agent.multi_agent.tools.git_tools import git_read_revision
    from mana_agent.tools.repository import normalize_discovery_path

    pending = list(paths)
    if len(pending) > 32 or not all(isinstance(path, str) for path in pending):
        return None
    versions = {}
    try:
        while pending:
            path = normalize_discovery_path(pending.pop(), allow_root_listing=True)
            target = root / path
            if target.resolve() != target or len(versions) >= 512:
                return None
            stat = target.stat()
            versions[path] = (stat.st_ino, stat.st_mtime_ns, stat.st_ctime_ns, stat.st_size)
            if target.is_dir() and (not shallow or path == "."):
                for entry in target.iterdir():
                    if len(pending) + len(versions) >= 512:
                        return None
                    if entry.name in {".git", ".mana"} or directories_only and not entry.is_dir():
                        continue
                    pending.append(entry.relative_to(root).as_posix())
        ignore_versions = {}
        for path in paths:
            for parent in (root / path, *(root / path).parents):
                if not parent.is_relative_to(root):
                    break
                ignore = parent / ".gitignore"
                if ignore.is_symlink():
                    return None
                if ignore.is_file():
                    stat = ignore.stat()
                    ignore_versions[str(ignore)] = (stat.st_ino, stat.st_mtime_ns, stat.st_ctime_ns)
        revision = git_read_revision(root, repository_root=repository_root)
        if (root / ".git").exists() and not revision and not shallow:
            return None
        return {"@scope": canonical_digest([versions, ignore_versions, revision])}
    except (OSError, ValueError):
        return None


def evidence_versions(root: Path, body: dict) -> dict[str, str] | None:
    """Verify the published candidate anchors without turning rank into coverage."""
    from mana_agent.repository_evidence.observations import source_digest, source_stamps

    if body.get("stale") or body.get("repository_evidence_warning"):
        return None
    versions = {}
    try:
        for row in body.get("candidates", ()):
            for stamp in source_stamps(row):
                path, digest = stamp["path"], stamp["sha256"]
                if path in versions and versions[path] != digest:
                    return None
                versions[path] = digest
        if versions and all(source_digest(root, path) == digest for path, digest in versions.items()):
            return versions
    except (KeyError, OSError, ValueError):
        pass
    return None


def result_selector(registration, result, body, sharing):
    """Generate predicates from the same redacted representation the recipient can read."""
    from mana_agent.repository_evidence.observations import exact_source_rows, source_rows, source_stamps

    arguments = sharing.get("arguments", {})
    visible = sharing.get("facts", body)
    kind = "mutation" if visible.get("changes") else registration.observation_policy
    paths = arguments.get("paths") or arguments.get("files") or ([arguments["path"]] if arguments.get("path") else [])
    if kind == "listing" and not paths and not arguments.get("glob"):
        paths = ["."]
    rows = list(source_rows(body))
    if kind == "evidence":
        paths = list(sharing.get("evidence_versions") or paths)
    if body.get("search_status") == "matches":
        paths = list(dict.fromkeys(row["file"] for row in body.get("matches", ()) if row.get("file")))
    changes = visible.get("changes", ())
    inputs = visible.get("verification_inputs") or visible.get("command_inputs") or {}
    paths = sorted(set(paths) | set(inputs) | {row["path"] for row in changes if row.get("path")})
    fields = set(visible) - {"verification_inputs", "command_inputs"}
    if inputs:
        fields.update(("input_count", "input_digest"))
    ranges = [list((stamp["path"], stamp["start_line"], stamp["end_line"]))
              for row in exact_source_rows(registration.name, body) for stamp in source_stamps(row)
              if type(stamp.get("start_line")) is int and type(stamp.get("end_line")) is int]
    partial = bool(body.get("truncated") or body.get("model_context_truncated")
                   or body.get("retrieval_status") == "partial" or visible.get("complete_changes") is False)
    return {
        "kind": kind, "outcome": "partial" if partial else (
            body.get("search_status") or body.get("retrieval_status") or result.status),
        "fields": sorted(fields), "paths": paths, "ranges": ranges[:128],
        "scope": body.get("scope") or arguments.get("paths") or paths,
        "query": arguments.get("query"), "partial": partial,
        "reused": bool(body.get("reused") or body.get("cache_hit")),
        "symbols": sorted({str(stamp["symbol"]) for row in rows for stamp in source_stamps(row) if stamp.get("symbol")}),
        "source_view": visible.get("git_view", "working_tree" if registration.repository else ""),
        "criteria": [visible[key] for key in ("criterion", "command_identity") if visible.get(key)],
        "effects": [[row["path"], row["operation"]] for row in changes if row["status"] == "applied"],
    }


def versions_are_current(root: Path, registration, sharing: dict, *, repository_root=None) -> bool:
    from mana_agent.repository_evidence.observations import source_digest

    versions = sharing.get("source_versions")
    if versions:
        if registration is None:
            fields = sharing.get("declared_input_fields") or ()
            if not fields or versions != declared_input_versions(root, fields, sharing["arguments"]):
                return False
        elif versions != observation_input_versions(root, registration, sharing["arguments"], repository_root=repository_root):
            return False
    anchors = sharing.get("evidence_versions")
    if checkout := sharing.get("evidence_checkout"):
        from mana_agent.tools.hybrid_retrieval import _marker_digest
        from mana_agent.tools.structural_analysis import checkout_marker

        if checkout != _marker_digest(checkout_marker(root, repository_root)):
            return False
    try:
        if anchors and any(source_digest(root, path) != digest for path, digest in anchors.items()):
            return False
    except (OSError, ValueError):
        return False
    return bool(versions or anchors)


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
        facts = {"git_view": view, "exit_code": result.exit_code}
        stdout = public_result.get("stdout")
        if result.status == "success" and isinstance(stdout, str):
            if view == "index_and_working_tree" and (arguments.get("porcelain") or arguments.get("short")):
                facts["status_line_count"] = len(stdout.splitlines())
            if view == "selected_commit" and arguments.get("revision"):
                facts["selected_revision"] = arguments["revision"]
            if view == "commit_history" and arguments.get("oneline", True):
                facts["commits"] = [line.split()[0] for line in stdout.splitlines()[:32]
                                    if re.match(r"^[a-fA-F0-9]{7,64} ", line)]
        if (view == "working_tree_diff" or view == "index_diff") and arguments.get("path"):
            if result.status == "success" and isinstance(stdout, str) and len(stdout.encode("utf-8")) <= 8000:
                facts["diff"] = stdout
        return facts
    if registration.repository and (registration.effect in {"command", "mutation"} or registration.category == "verify"):
        mutations = public_result.get("mutations", ())
        changes = [{key: row.get(key) for key in ("path", "old_path", "operation", "status", "before_sha256", "after_sha256")}
                   for row in mutations[:32] if row.get("status") in {"applied", "rolled_back", "partial"}]
        if changes:
            return {"changes": changes, "complete_changes": len(mutations) == len(changes),
                    "supervisor_action_id": action_id} if action_id else {}
        if result.exit_code is not None and (action_id or registration.category == "verify"):
            facts = {"exit_code": result.exit_code}
            if action_id:
                facts["supervisor_action_id"] = action_id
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
                        for key in ("criterion", "command_identity", "passed", "verification_kind"):
                            if key in public_result:
                                facts[key] = public_result[key]
            if action_id or facts.get("verification_inputs"):
                return facts
    return {}


def settlement_sharing(root, registration, result, body, arguments, source_before, *, action_id="",
                       repository_root=None, command_inputs=None):
    if registration is None or arguments is None:
        return None
    sharing = {"arguments": arguments}
    policy = registration.observation_policy
    if policy == "evidence" and result.status == "success":
        if anchors := evidence_versions(root, body):
            sharing["evidence_versions"] = anchors
        if body.get("checkout_sha256"):
            sharing["evidence_checkout"] = body["checkout_sha256"]
        if sharing.get("evidence_versions"):
            coverage = body.get("coverage") or {}
            sharing["evidence_projection"] = {
                "scope": body.get("scope", []),
                "coverage": {key: coverage[key] for key in
                             ("complete", "limitations", "eligible_files", "files_examined", "indexed_files")
                             if key in coverage},
                "candidates": [
                    {key: row[key] for key in ("source_evidence", "target_evidence", "kind", "freshness", "resolution")
                     if key in row}
                    for row in body.get("candidates", ())[:12]
                ],
                "candidate_count": len(body.get("candidates", ())),
            }
            for row in sharing["evidence_projection"]["candidates"]:
                for key in ("source_evidence", "target_evidence"):
                    if isinstance(row.get(key), dict):
                        row[key] = {field: value for field, value in row[key].items() if field != "excerpt"}
    if (source_before and not body.get("stale") and not body.get("repository_evidence_warning")
            and source_before == observation_input_versions(root, registration, arguments, repository_root=repository_root)):
        sharing["source_versions"] = source_before
        if registration.observation_input_fields:
            sharing["declared_input_fields"] = registration.observation_input_fields
    facts = receipt_facts(registration, result, body, arguments=arguments, action_id=action_id)
    if facts and policy not in {"source", "evidence"}:
        if policy == "command" and command_inputs and not facts.get("changes"):
            facts["command_inputs"] = command_inputs
        sharing.update(facts=facts, projection=bool(registration.broadcast_fields))
    if policy in {"listing", "git"} and not sharing.get("source_versions"):
        sharing.pop("facts", None)
    if {"source_versions", "evidence_versions", "facts"} & sharing.keys():
        sharing["selector"] = result_selector(registration, result, body, sharing)
        return sharing
    outcome = body.get("retrieval_status") or body.get("search_status")
    if outcome:
        return {"selector": {"outcome": "invalidated" if outcome == "stale" else outcome}}
    return None


def actionable_observation(observation, requirement=None):
    if not observation:
        return False
    if requirement and requirement.kind != "status" and observation.get("historical"):
        return False
    if "result" in observation or observation.get("complete_result_retained") or observation.get("registered_projection"):
        return True
    if requirement is None:
        return False
    return "receipt_facts" in observation or requirement.kind == "status"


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
    versions = facts.get("verification_inputs") or facts.get("command_inputs") or {}
    paths = {
        row["path"]: row.get("after_sha256") or "missing"
        for row in facts.get("changes", ()) if row["status"] == "applied" and row.get("path")
    }
    for row in facts.get("changes", ()):
        if row["status"] == "applied" and row.get("old_path") and row["old_path"] != row["path"]:
            paths[row["old_path"]] = "missing"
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
        return {**{key: value for key, value in facts.items() if key not in {"verification_inputs", "command_inputs"}},
                "input_count": len(versions), "input_digest": canonical_digest(versions)}
    return facts


class AssignmentObservationReadiness:
    """A mission scheduler view of committed results. Only ToolRunner reads their contents."""

    def __init__(self, hub, root_task_id, root, board, supervisor, wake, *,
                 requirements=None, registry=None, mission_id=""):
        self.hub = hub
        self.root = root
        self.board = board
        self.supervisor = supervisor
        self.requirements = requirements if requirements is not None else {}
        self.registry = registry
        self.wake = wake
        identity = f"{root_task_id}:{mission_id or root_task_id}:assignment-readiness"
        self.subscription = Subscription(
            identity, identity, "main", frozenset({"tool.result", "task"}),
            frozenset({"tool.settled", "tool.waiting_approval", "tool.not_dispatched", "task.coding_admitted"}),
            BroadcastScope(hub.workspace_id, root_task_id),
            grants=frozenset({observation_grant(root_task_id), "broadcast.mission.read"}), wake_on_commit=True,
        )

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
                "tool.receipt_committed", "approval.resolved", "task.heartbeat", "lease.expired",
            }):
                self.wake()

        self.hub.register_identity(sub.agent_id, role=sub.role, grants=sub.grants)
        try:
            self.hub.subscribe(sub, lambda _event: self.wake())
            if activity is not None and activity.conversation_id:
                unsubscribe = get_execution_event_hub().subscribe(
                    activity.conversation_id, lifecycle, repository_id=activity.repository_id,
                )
            yield self
        finally:
            if unsubscribe is not None:
                unsubscribe()
            self.hub.unregister_identity(sub.agent_id)

    def ready_event(self, source, recipient, *, excluded=(), event_id=""):
        from mana_agent.repository_evidence.tool_queue import ToolQueueStore

        task = self.board.get_task(recipient)
        producer = self.supervisor.store.get_task_or_none(source)
        producer_task = self.board.get_task(source)
        requirement = self.requirements.get(recipient)
        if (producer is None or producer.cancellation_status and (
                not requirement or requirement.kind != "status")
                or task.root_task_id != producer_task.root_task_id
                or task.root_task_id != self.subscription.scope.root_task_id):
            return ""
        actor = self.registry.agents.get(task.owner_agent_id) if self.registry is not None else None
        if requirement and requirement.kind == "status" and requirement.operation_id and not requirement.job_id:
            undispatched = f"tool-not-dispatched:{source}:{producer.attempt_generation}:{requirement.operation_id}"
            event = self.hub.subscribed_event(self.subscription.subscriber_id, undispatched)
            if (event and undispatched not in excluded and (not event_id or event_id == undispatched) and undispatched_matches(event, requirement)
                    and event["attempt_id"] == producer.attempt_id
                    and event["owner"] == producer_task.owner_agent_id
                    and requirement.tool not in task.forbidden_tools
                    and (not task.allowed_tools or requirement.tool in task.allowed_tools)
                    and (not actor or not actor.allowed_tools or requirement.tool in actor.allowed_tools)):
                return undispatched
        from mana_agent.tool_runtime.providers import builtin_tools

        receipts = ToolQueueStore(self.hub.db)
        binding = builtin_tools().resolve(requirement.tool) if requirement else None
        for event, request, result, sharing in receipts.observation_events(
            root_task_id=task.root_task_id, producer=source, generation=producer.attempt_generation,
            tool=requirement.tool if requirement else "", tool_identity=binding.identity if binding else "",
            job_id=requirement.job_id if requirement else "", operation_id=requirement.operation_id if requirement else "",
            query=requirement.query if requirement else "",
        ):
            name = request["tool_name"]
            if (event["event_id"] in excluded or event_id and event["event_id"] != event_id
                    or not receipt_matches_event(event, request, result)
                    or request["attempt_id"] != producer.attempt_id or request["workspace_root"] != str(self.root)
                    or name in task.forbidden_tools or task.allowed_tools and name not in task.allowed_tools
                    or name in producer_task.forbidden_tools
                    or producer_task.allowed_tools and name not in producer_task.allowed_tools
                    or request["requested_by_agent_id"] not in {
                        producer_task.owner_agent_id, *producer_task.assigned_agent_ids, *producer_task.assigned_subagent_ids,
                    }
                    or actor and actor.allowed_tools and name not in actor.allowed_tools
                    or self.hub.subscribed_event(self.subscription.subscriber_id, event["event_id"]) is None):
                continue
            if requirement and not requirement.matches(event, request, result, sharing):
                continue
            registration = observation_registration(name, request)
            if registration and (registration.identity != request["tool_identity"]
                                 or registration.revision != request["registration_revision"]
                                 or request["invocation_mode"] not in registration.modes):
                continue
            if requirement and requirement.kind == "status":
                return event["event_id"]
            if not requirement and result["status"] != "success":
                continue
            if facts := sharing.get("facts"):
                if sharing.get("projection"):
                    if registration and not set(facts) <= set(registration.broadcast_fields):
                        continue
                    if not sharing.get("source_versions") or versions_are_current(
                        self.root, registration, sharing, repository_root=self.hub.root,
                    ):
                        return event["event_id"]
                elif requirement:
                    if requirement.kind == "git" and not (registration and versions_are_current(
                        self.root, registration, sharing, repository_root=self.hub.root,
                    )):
                        continue
                    if requirement.kind == "command" and not facts.get("command_inputs"):
                        continue
                    projected = current_receipt_facts(self.root, self.supervisor, request, result, facts)
                    if projected is not None and set(requirement.required_fields) <= projected.keys():
                        return event["event_id"]
            elif (registration and result["status"] == "success" and result.get("trace_complete")
                    and result.get("output_references", {}).get("result")
                    and versions_are_current(self.root, registration, sharing, repository_root=self.hub.root)):
                return event["event_id"]
        return ""


def undispatched_matches(event, requirement):
    outcome = {"rejected": "denied", "blocked": "waiting_approval"}.get(event["status"], event["status"])
    return (requirement.kind == "status" and not requirement.job_id
            and requirement.operation_id == event["correlation_id"]
            and requirement.tool == event["payload"].get("tool") and requirement.outcome == outcome)


def observation_registration(name, request):
    from mana_agent.coding.adaptive import verification_registration
    from mana_agent.coding.models import ISOLATED_CHECK_TOOL
    from mana_agent.tool_runtime.providers import builtin_tools

    if name == ISOLATED_CHECK_TOOL and request["registration_revision"] == "1-snapshot":
        return verification_registration(read_only=True)
    return builtin_tools().resolve(name)


def receipt_matches_event(event, request, result):
    return (
        (request["task_id"], request["attempt_id"], request["attempt_generation"], request["tool_call_id"])
        == (event["task_id"], event["attempt_id"], event["attempt_generation"], event["correlation_id"])
        and request["requested_by_agent_id"] == event["owner"]
        and request["decision_id"] == event["causation_id"]
        and result["status"] == event["status"]
    )


def result_artifact_ranges(result):
    """Return the recorded fragments and the contiguous spans they cover."""
    fragments, spans = [], []
    references = result.get("output_references", {}).get("result", ())
    for reference in references:
        start = reference["offset"]
        end = start + reference["length"]
        if (not reference.get("reference") or start < 0 or end <= start
                or fragments and start < fragments[-1][1]):
            continue
        fragments.append((start, end, reference["reference"], reference["bytes"]))
        if spans and spans[-1][1] == start:
            spans[-1][1] = end
        else:
            spans.append([start, end])
    complete = bool(result.get("trace_complete") and len(fragments) == len(references)
                    and len(spans) == 1 and spans[0][0] == 0)
    return fragments, spans, complete


def read_result_fragments(fragments, *, session_id, repository_id, workspace_id, offset, end):
    from mana_agent.context_cost.artifact_store import ArtifactAccessError, ContextArtifactStore

    artifacts = ContextArtifactStore()
    parts = []
    cursor = offset
    try:
        for start, stop, ref, _ in fragments:
            if stop <= cursor or start >= end:
                continue
            if start > cursor:
                return None
            content, kind = artifacts.verified_content(
                ref, session_id=session_id, repository_id=repository_id, workspace_id=workspace_id,
            )
            if kind != "execution/result" or len(content) != stop - start:
                return None
            parts.append(content[cursor - start:min(end, stop) - start])
            cursor = min(end, stop)
        return "".join(parts) if cursor == end else None
    except (ArtifactAccessError, FileNotFoundError, ValueError):
        return None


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

    def take(self, event_id: str, requirement=None, *, producer="") -> dict | None:
        event = self.hub.subscribed_event(self.subscription.subscriber_id, event_id)
        if event is None or not self.runner.observation_authority_is_current():
            return None
        if producer and event["task_id"] != producer:
            return None
        # Admission revalidates even when this receipt was previously delivered.
        if not producer and (event["sequence"] <= self.cursor or event["sequence"] in self.waited):
            return None
        observation = self._read(event, requirement=requirement)
        if actionable_observation(observation, requirement):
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
            "result", "registered_projection", "receipt_facts", "evidence_projection",
            "source_versions", "complete_result_retained",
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

    async def wait_for_source(self, *, cancelled: asyncio.Event, tool: str = "", path: str = "",
                              observation: dict | None = None) -> dict:
        from mana_agent.coding.observation_requirements import ObservationRequirement
        from mana_agent.execution_supervisor.models import ExecutionState
        from mana_agent.tools.repository import normalize_discovery_path, selected_file_versions

        producer_id = ""
        requirement = None
        unavailable = {"ok": False, "error_code": "OBSERVATION_SCOPE_UNAVAILABLE", "executed": 0}
        if observation is not None:
            if tool or path:
                return unavailable
            try:
                requirement = ObservationRequirement.model_validate(observation)
            except ValueError:
                return unavailable
            siblings = self.runner.authority.taskboard.list_tasks(parent_task_id=self.activity.parent_task_id)
            producer_id = next((sibling.task_id for sibling in siblings
                                if sibling.decomposition_local_id == f"adaptive-coding-{requirement.producer}"), "")
            if not producer_id or producer_id == self.activity.task_id:
                return unavailable
        else:
            try:
                path = normalize_discovery_path(path)
            except ValueError:
                return unavailable
            if (tool not in SOURCE_OBSERVATION_TOOLS or not self.dispatcher.is_tool_allowed(tool)
                    or not self._status_allowed(tool) or not selected_file_versions(self.dispatcher.repo_root, [path])):
                return unavailable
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
        cursor = 0 if requirement else self.cursor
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
                        if requirement:
                            if event["task_id"] != producer_id:
                                continue
                        elif (event["sequence"] in self.waited or event["event_type"] != "tool.settled"
                              or event["task_id"] == self.activity.task_id or event["status"] != "success"):
                            continue
                        observation = self._read(event, tool=tool, path=path, requirement=requirement)
                        if actionable_observation(observation, requirement):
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
                    and (not producer_id or sibling.task_id == producer_id)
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

    def _read(self, event: dict, *, tool: str = "", path: str = "", page: tuple[int, int] | None = None,
              requirement=None) -> dict | None:
        from mana_agent.repository_evidence.observations import exact_source_rows
        from mana_agent.repository_evidence.tool_queue import ToolQueueStore

        if event["task_id"] == self.activity.task_id:
            return None
        if event["event_type"] == "tool.not_dispatched":
            if requirement and not undispatched_matches(event, requirement):
                return None
            name = event["payload"].get("tool")
            if not name or not self.dispatcher.is_tool_allowed(name):
                return None
            if not self._status_allowed(name):
                return None
            producer = self.activity.supervisor.store.get_task_or_none(event["task_id"])
            producer_task = self.runner.authority.taskboard.store.repository.get_task_or_none(event["task_id"])
            if (producer is None or producer.attempt_id != event["attempt_id"]
                    or producer.attempt_generation != event["attempt_generation"]
                    or producer.cancellation_status and not (requirement and requirement.kind == "status")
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
        if tool and (name != tool or path not in (
            sharing.get("selector", {}).get("paths") or sharing.get("source_versions", {})
        )):
            return None
        if (not receipt_matches_event(event, request, result)
                or request["root_task_id"] != self.activity.root_task_id
                or not (self.dispatcher.is_tool_allowed(name) or "facts" in sharing)
                or request["workspace_root"] != str(self.dispatcher.repo_root)
                or not self.runner.producer_observation_is_current(
                    request, status_only=bool(requirement and requirement.kind == "status"),
                )):
            return None
        if requirement and not requirement.matches(event, request, result, sharing):
            return None
        if "arguments" not in sharing or requirement and requirement.kind == "status":
            return self._status(event, request, result)
        registration = self.runner.authority.registrations.get(name)
        if "facts" in sharing:
            if page is not None:
                return None
            try:
                registration = self.runner.validate_receipt_recipient(request, sharing)
            except (OSError, ValueError):
                return None
            if self.hub.subscribed_event(self.subscription.subscriber_id, event["event_id"]) is None:
                return None
            base = {"event_id": event["event_id"], "tool": name, "producer_task_id": event["task_id"],
                    "operation_id": result["operation_id"], "status": result["status"]}
            if sharing.get("source_versions") and not versions_are_current(
                self.dispatcher.repo_root, registration, sharing, repository_root=self.runner.authority.workspace.repository_path,
            ):
                return None
            if requirement and (
                requirement.kind == "git" and not sharing.get("source_versions")
                or requirement.kind == "command" and not sharing["facts"].get("command_inputs")
            ):
                return None
            if sharing.get("projection") and set(sharing["facts"]) <= set(registration.broadcast_fields):
                return {**base, "registered_projection": sharing["facts"], "result_available": True, "historical": False}
            if not sharing.get("projection"):
                facts = current_receipt_facts(
                    self.dispatcher.repo_root, self.activity.supervisor, request, result, sharing["facts"],
                )
                if facts is not None and (not requirement or set(requirement.required_fields) <= facts.keys()):
                    historical = (registration.observation_policy == "command"
                                  and not (sharing["facts"].get("command_inputs") or facts.get("changes")))
                    return {**base, "receipt_facts": facts, "result_available": True, "historical": historical}
            return None
        if registration is None or not versions_are_current(
            self.dispatcher.repo_root, registration, sharing, repository_root=self.runner.authority.workspace.repository_path,
        ):
            return None
        try:
            self.runner.validate_observation_recipient(request, sharing["arguments"])
            self.runner.validate_source_projection_scope(request, sharing)
        except (OSError, ValueError):
            return None
        if result["status"] != "success":
            return self._status(event, request, result, validated=True)
        fragments, spans, complete = result_artifact_ranges(result)
        if not spans:
            return self._status(event, request, result, validated=True, reason="missing_result_reference")
        retained = spans[-1][1]
        total_bytes = sum(fragment[3] for fragment in fragments)
        missing = [[start, end] for start, end in zip([0, *(span[1] for span in spans)], [span[0] for span in spans])
                   if start < end]
        if not complete:
            missing.append([retained, None])
        base = {"event_id": event["event_id"], "tool": name, "producer_task_id": event["task_id"],
                "operation_id": result["operation_id"],
                "source_versions": sharing.get("evidence_versions") or sharing.get("source_versions", {})}
        if parent := request.get("parent_operation_id"):
            base["parent_operation_id"] = parent
        if projection := sharing.get("evidence_projection"):
            base["evidence_projection"] = projection
        if page is None and (not complete or total_bytes > INLINE_SOURCE_BYTES):
            return {**base, "status": result["status"], "result_available": False, "page_available": True,
                    "complete_result_retained": complete, "retained_characters": sum(end - start for start, end in spans),
                    "available_character_ranges": spans, "missing_character_ranges": missing,
                    "availability_reason": ("retained_result_outside_inline_limit" if complete
                                            else "incomplete_retained_result"),
                    "retrieval": {"tool": "context_read_artifact", "observation_event_id": event["event_id"],
                                  "offset": spans[0][0]}}
        offset, limit = page if page is not None else (0, retained)
        span = next((span for span in spans if span[0] <= offset < span[1]), None)
        if span is None or limit <= 0:
            return None
        end = min(span[1], offset + limit)
        raw = read_result_fragments(
            fragments, session_id=self.activity.conversation_id, repository_id=self.activity.repository_id,
            workspace_id=self.runner.workspace_id, offset=offset, end=end,
        )
        if raw is None:
            return None
        if self.hub.subscribed_event(self.subscription.subscriber_id, event["event_id"]) is None:
            return None
        if (not self.runner.producer_observation_is_current(request)
                or not versions_are_current(
                self.dispatcher.repo_root, registration, sharing, repository_root=self.runner.authority.workspace.repository_path,
            )):
            return None
        try:
            self.runner.validate_observation_recipient(request, sharing["arguments"])
            self.runner.validate_source_projection_scope(request, sharing)
        except (OSError, ValueError):
            return None
        if page is not None:
            return {**base, "result_page": raw, "offset": offset,
                    "next_offset": end if end < span[1] else next((start for start, _ in spans if start >= end), None),
                    "total_characters": retained if complete else None, "available_character_ranges": spans,
                    "missing_character_ranges": missing,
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
                observation={"artifact_ref": fragments[0][2] if len(fragments) == 1 else "",
                             "operation_id": result["operation_id"]},
            )
        if requirement and not set(requirement.required_fields) <= result_body.keys():
            return None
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
