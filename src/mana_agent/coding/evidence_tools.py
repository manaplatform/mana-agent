"""Repository evidence operations owned by an admitted Coding task."""

from __future__ import annotations

import json
import threading
from hashlib import sha256
from pathlib import Path
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, StringConstraints

from mana_agent.repository_evidence.models import EvidenceQuery, EvidenceRef, relative_source
from mana_agent.tool_runtime.registry import ToolRegistration
from mana_agent.utils.redaction import redact_secrets


INVESTIGATE = "investigate_repository"
INTEGRATE = "integrate_repository_evidence"
EVIDENCE_READ = "evidence_read"
EVIDENCE_CREATE = "evidence_create"
EVIDENCE_UPDATE = "evidence_update"
EVIDENCE_DELETE = "evidence_delete"
EVIDENCE_LIST = "evidence_list"
EVIDENCE_QUERY = "evidence_query"
FILE_EVIDENCE_TOOLS = frozenset({
    EVIDENCE_READ, EVIDENCE_CREATE, EVIDENCE_UPDATE, EVIDENCE_DELETE, EVIDENCE_LIST, EVIDENCE_QUERY,
})
Text = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=2000)]
MAX_INVESTIGATION_REQUESTS = 8


class ReadFile(BaseModel):
    model_config = ConfigDict(extra="forbid")
    tool: Literal["read_file"]
    path: Text
    start_line: int = Field(default=1, ge=1)
    end_line: int | None = Field(default=None, ge=1)


class SearchRepository(BaseModel):
    model_config = ConfigDict(extra="forbid")
    tool: Literal["repo_search"]
    query: Text
    paths: list[Text] = Field(min_length=1, max_length=16)


class InvestigationRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    objective: Text
    paths: list[Text] = Field(min_length=1, max_length=16)
    requests: list[Annotated[ReadFile | SearchRepository, Field(discriminator="tool")]] = Field(
        min_length=1, max_length=MAX_INVESTIGATION_REQUESTS,
    )


class EvidencePathRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    path: Text


class EvidenceWriteRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    path: Text
    data: dict = Field(default_factory=dict)
    expected_sha256: str | None = Field(default=None, pattern=r"^[a-f0-9]{64}$")


class EvidenceQueryRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    paths: list[Text] = Field(default_factory=list, max_length=32)
    symbols: list[Text] = Field(default_factory=list, max_length=32)


class EvidenceListRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")


def within_scope(path: str, authority) -> bool:
    allowed = tuple(scope for scope in authority if scope != ".")
    return not allowed or any(Path(path).is_relative_to(scope) for scope in allowed)


def scoped_paths(root: Path, paths, *, authority=()) -> tuple[str, ...]:
    """Validate the full batch scope before any repository operation."""
    selected = tuple(sorted({relative_source(path) for path in paths}))
    if not selected or "." in selected:
        raise ValueError("Select specific repository files or directories for this investigation")
    for path in selected:
        absolute = root / path
        if absolute.resolve() != absolute:
            raise PermissionError("Investigation targets must stay in the assigned checkout and cannot use symlinks")
        if not within_scope(path, authority):
            raise PermissionError("Investigation target is outside its authorized paths")
    return selected


class CodingEvidenceTools:
    """Bound tools shared by native dispatch and Codex app-server dispatch."""

    definitions = {
        INVESTIGATE: (InvestigationRequest,
                      f"Submit up to {MAX_INVESTIGATION_REQUESTS} selected repository reads or searches within literal paths. "
                      "State what the combined observations should resolve. Call this tool on its own."),
        INTEGRATE: (EvidenceQuery, "Filter and rank current repository evidence within the selected paths or existing task. Returns observations and conflicts."),
        EVIDENCE_READ: (EvidencePathRequest, "Return the current file evidence record for a repository path, or null."),
        EVIDENCE_CREATE: (EvidenceWriteRequest, "Create a file evidence record if none exists. Requires a verified source hash."),
        EVIDENCE_UPDATE: (EvidenceWriteRequest, "Update an existing file evidence record. expected_sha256 must match the stored hash."),
        EVIDENCE_DELETE: (EvidencePathRequest, "Remove the evidence file and its index entry for a repository path."),
        EVIDENCE_LIST: (EvidenceListRequest, "Return the lightweight evidence index of known paths, hashes, and status."),
        EVIDENCE_QUERY: (EvidenceQueryRequest, "Query the evidence index by paths or symbols without loading every evidence file."),
    }

    def __init__(self, taskboard, task_id, root, *, dispatch, remaining, charge, authorize=None, workspace_id=None,
                 realtime=False, sandbox="workspaceWrite", settle_children=None):
        self.taskboard = taskboard
        self.task_id = task_id
        self.root = Path(root).resolve()
        self.dispatch = dispatch
        self.remaining = remaining
        self.charge = charge
        self.authorize = authorize
        self.workspace_id = workspace_id
        self.realtime = realtime
        self.sandbox = sandbox
        self.settle_children = settle_children
        if realtime:
            self.definitions = {name: definition for name, definition in self.definitions.items() if name != INTEGRATE}
        self.lock = threading.RLock()

    @classmethod
    def registration(cls, name):
        model, description = cls.definitions[name]
        effect = "mutation" if name in {EVIDENCE_CREATE, EVIDENCE_UPDATE, EVIDENCE_DELETE} else "read_only"
        capability = "repository_write" if effect == "mutation" else "repository_read"
        if name == INVESTIGATE:
            return ToolRegistration(name, description, "coding", "repository", capability, effect, model,
                                    repository=True, lane_capabilities=(capability,), modes=frozenset({"direct"}))
        return ToolRegistration(name, description, "coding", "repository", capability,
                                effect, model, repository=True, lane_capabilities=(capability,))

    @classmethod
    def contract(cls, name):
        return cls.registration(name).contract()

    @classmethod
    def codex_specs(cls):
        return [{"name": item.name, "description": item.description, "inputSchema": item.input_schema(),
                 "deferLoading": False} for item in (cls.registration(name) for name in cls.definitions)]

    def invoke(self, name, arguments, *, call_id):
        from mana_agent.chat.activity import safe_text
        from mana_agent.services.activity_context import current_activity_context, emit_activity

        activity = current_activity_context()
        if activity is None or activity.task_id != self.task_id:
            raise PermissionError("Repository evidence requires its active Coding task")
        with self.lock:
            with activity.publication():
                if self.authorize is not None:
                    self.authorize(name)
                task = self.taskboard.get_task(self.task_id)
                if name in task.forbidden_tools or task.allowed_tools and name not in task.allowed_tools:
                    raise PermissionError("Evidence tool is outside the TaskBoard capability scope")
                assigned = task.coding_assignment.get("allowed_scope") or ()
            if name in FILE_EVIDENCE_TOOLS:
                payload = arguments if isinstance(arguments, dict) else {}
                if name in {EVIDENCE_READ, EVIDENCE_CREATE, EVIDENCE_UPDATE, EVIDENCE_DELETE} and payload.get("path"):
                    scoped_paths(self.root, (payload["path"],), authority=assigned)
                elif name == EVIDENCE_QUERY and payload.get("paths"):
                    scoped_paths(self.root, payload.get("paths"), authority=assigned)
                return self._invoke_file_evidence(name, arguments, repository_id=task.primary_repository_id,
                                                  scope=assigned)
            if name == INTEGRATE:
                if name not in self.definitions:
                    raise PermissionError("Historical evidence integration is outside this coding assignment")
                knowledge = self.taskboard.evidence_board(root=self.root, repository_id=task.primary_repository_id)
                query = EvidenceQuery.model_validate(arguments)
                paths = scoped_paths(self.root, query.paths, authority=assigned) if query.paths else ()
                if query.task_id and query.task_id != self.task_id:
                    raise PermissionError("Evidence query belongs to a different Coding task")
                return knowledge.query(query.model_copy(update={"include_stale": False, "paths": paths,
                    "task_id": self.task_id if not paths else query.task_id}))
            if name != INVESTIGATE:
                raise ValueError("Unknown Coding evidence tool")
            request = InvestigationRequest.model_validate(arguments)
            paths = scoped_paths(self.root, request.paths, authority=assigned)
            selected = []
            for operation in request.requests:
                if self.authorize is not None:
                    self.authorize(operation.tool)
                if operation.tool in task.forbidden_tools or task.allowed_tools and operation.tool not in task.allowed_tools:
                    raise PermissionError("Repository operation is outside the TaskBoard capability scope")
                args = operation.model_dump(exclude={"tool"}, exclude_none=True)
                if isinstance(operation, ReadFile):
                    args["path"] = scoped_paths(self.root, (operation.path,), authority=paths)[0]
                    if operation.end_line is not None and operation.end_line < operation.start_line:
                        raise ValueError("end_line cannot precede start_line")
                else:
                    args["paths"] = list(scoped_paths(self.root, operation.paths, authority=paths))
                    args["limit"] = 30
                key = sha256(json.dumps([operation.tool, args], sort_keys=True).encode()).hexdigest()
                if any(previous[0] == key for previous in selected):
                    raise ValueError("Select each read or search once per investigation request")
                selected.append((key, operation.tool, args))

            with activity.publication():
                state = dict(self.taskboard.get_task(self.task_id).mode_workflow)
                saved = state.get("coding_investigation") or {}
                receipts = dict(saved.get("receipts") or {})
                question = {"objective": safe_text(redact_secrets(request.objective), protected=activity.protected_text), "paths": list(paths),
                            "receipts": receipts}
                self.taskboard.update_task(self.task_id, mode_workflow={**state, "coding_investigation": question})

            rows, pending = [], []
            for index, (key, tool, args) in enumerate(selected):
                saved = receipts.get(key) or {}
                if tool == "read_file":
                    from mana_agent.coding.read_share import (
                        authorization_identity, coverage_for, path_authorized,
                    )
                    from mana_agent.repository_evidence.observations import source_revision
                    from mana_agent.services.activity_context import current_activity_context as _activity

                    current = _activity()
                    conversation = str(getattr(current, "conversation_id", "") or "")
                    assigned_scope = tuple((task.coding_assignment or {}).get("allowed_scope") or ())
                    authorization = authorization_identity(
                        worktree=str(self.root), sandbox=str(self.sandbox or ""),
                        scope=assigned_scope, conversation_id=conversation,
                        root_task_id=getattr(current, "root_task_id", "") or self.task_id,
                    )
                    if path_authorized(args["path"], paths):
                        try:
                            revision = source_revision(self.root, args["path"])
                            index_store = coverage_for(str(self.root), conversation)
                            identity = index_store.identity_for_path(
                                args["path"], worktree=str(self.root), authorization=authorization,
                            )
                            if identity is not None:
                                end = args.get("end_line")
                                start = args.get("start_line") or 1
                                if end is None:
                                    retained = index_store.retained_rows(identity, revision=tuple(revision))
                                    end = next((row.get("total_lines") for row in retained
                                                if type(row.get("total_lines")) is int), None)
                                if type(end) is int:
                                    hit = index_store.lookup(identity, int(start), int(end), revision=tuple(revision))
                                    if hit is not None:
                                        rows.append({"tool": tool, "index": index, "reused": True, "result": hit})
                                        continue
                        except (OSError, ValueError):
                            pass
                if (tool == "read_file" and saved.get("artifact_ref") and saved.get("sha256")
                        and type(saved.get("end_line")) is int and self.workspace_id is not None):
                    from mana_agent.coding.working_context import CodingContextSelection, read_retained_source

                    retained = read_retained_source(
                        self.root, saved["artifact_ref"], CodingContextSelection(
                            path=args["path"], sha256=saved["sha256"], line_start=args["start_line"],
                            line_end=saved["end_line"], limit=16000,
                        ), session_id=activity.conversation_id, repository_id=task.primary_repository_id,
                        workspace_id=self.workspace_id(), allowed=paths,
                    )
                    if retained is not None:
                        rows.append({"tool": tool, "index": index, "reused": True, "result": retained})
                        continue
                saved_ref, metadata = saved.get("ref"), saved.get("read")
                if saved_ref and metadata:
                    knowledge = self.taskboard.evidence_board(root=self.root, repository_id=task.primary_repository_id)
                    try:
                        record = knowledge.get(EvidenceRef.model_validate(saved_ref))
                    except KeyError:
                        receipts.pop(key)
                        pending.append((index, key, tool, args))
                        continue
                    if record.usable and record.sources:
                        source = record.sources[0]
                        rows.append({"tool": tool, "index": index, "reused": True, "evidence": [saved_ref],
                                     "result": {**metadata, "content": source.excerpt, "coverage": "excerpt"}})
                        continue
                pending.append((index, key, tool, args))

            if (pending and not self.realtime and all(tool == "read_file" for _, _, tool, _ in pending)
                    and all((self.root / args["path"]).is_file() for _, _, _, args in pending)):
                return {"ok": False, "error_code": "EVIDENCE_ALREADY_CURRENT",
                        "error": "The selected paths are known. Use read_file for the required range."}
            available = max(0, self.remaining()) if self.remaining is not None else None
            reused = len(rows)
            if available is not None and len(pending) > available:
                return {"ok": False, "error_code": "BUDGET_EXCEEDED", "remaining": available,
                        "required": len(pending), "observations": rows, "gap": question["objective"]}
            if self.settle_children is not None:
                with activity.publication():
                    for _ in pending:
                        self.charge()
                results = self.settle_children(
                    (tool, args, f"{call_id}:read:{index}")
                    for index, _, tool, args in pending
                )
            else:
                def dispatch_in_order():
                    for position, (index, _, tool, args) in enumerate(pending):
                        with activity.publication():
                            self.charge()
                        yield position, self.dispatch(tool, args, call_id=f"{call_id}:read:{index}")

                results = dispatch_in_order()
            for position, result in results:
                index, key, tool, args = pending[position]
                refs = result.get("repository_evidence_refs") or []
                rows.append({"tool": tool, "index": index, "evidence": refs, "result": result})
                receipt = None
                if (tool == "read_file" and result.get("ok") and not result.get("truncated")
                        and not result.get("model_context_truncated")):
                    if (self.workspace_id and result.get("artifact_ref") and result.get("sha256")
                            and (result.get("end_line") or 0) >= args["start_line"]):
                        receipt = {"artifact_ref": result["artifact_ref"], "sha256": result["sha256"],
                                   "end_line": result["end_line"]}
                    elif refs and len(result.get("content", "")) <= 12_000:
                        receipt = {"ref": refs[0], "read": {
                            k: v for k, v in result.items() if k in {
                                "ok", "path", "start_line", "end_line", "total_lines", "sha256",
                                "complete", "partial", "truncated",
                            }
                        }}
                if receipt:
                    receipts[key] = receipt
                    with activity.publication():
                        state = dict(self.taskboard.get_task(self.task_id).mode_workflow)
                        self.taskboard.update_task(self.task_id, mode_workflow={**state, "coding_investigation": {
                            **question, "receipts": dict(list(receipts.items())[-100:]),
                        }})
            remaining = max(0, self.remaining()) if self.remaining is not None else None
            failures = sum(not row["result"].get("ok") for row in rows)
            emit_activity("coding.progress", title="Scoped inspection settled",
                summary=f"{len(rows) - failures} completed, {failures} failed, {reused} reused",
                status="warning" if failures else "success", operation_id=f"{call_id}:evidence",
                metadata={"reused_evidence": reused, "tool_budget_remaining": remaining})
            return {"ok": True, "remaining": remaining,
                    "observations": sorted(rows, key=lambda row: row["index"]),
                    "gap": question["objective"] if any(not row["result"].get("ok") for row in rows) else ""}

    def _invoke_file_evidence(self, name, arguments, *, repository_id, scope=()):
        from mana_agent.coding.file_evidence import EvidenceConflict, source_digest, store_for

        store = store_for(self.root, repository_id)
        try:
            if name == EVIDENCE_READ:
                request = EvidencePathRequest.model_validate(arguments)
                record = store.read(request.path)
                if (record is not None and record["status"] == "current"
                        and source_digest(store.root, request.path) != record["sha256"]):
                    record = {**record, "status": "stale"}
                return {"ok": True, "evidence": record}
            if name == EVIDENCE_CREATE:
                request = EvidenceWriteRequest.model_validate(arguments)
                return {"ok": True, "evidence": store.create(request.path, request.data)}
            if name == EVIDENCE_UPDATE:
                request = EvidenceWriteRequest.model_validate(arguments)
                if not request.expected_sha256:
                    return {"ok": False, "error_code": "EVIDENCE_CONFLICT",
                            "error": "Evidence update requires the stored sha256"}
                return {"ok": True, "evidence": store.update(
                    request.path, request.data, expected_sha256=request.expected_sha256)}
            if name == EVIDENCE_DELETE:
                request = EvidencePathRequest.model_validate(arguments)
                return {"ok": True, "deleted": store.delete(request.path)}
            if name == EVIDENCE_LIST:
                EvidenceListRequest.model_validate(arguments or {})
                records = store.list()
            else:
                request = EvidenceQueryRequest.model_validate(arguments)
                records = store.query(paths=request.paths, symbols=request.symbols)
            return {"ok": True, "index": [record for record in records if within_scope(record["path"], scope)]}
        except EvidenceConflict as exc:
            return {"ok": False, "error_code": "EVIDENCE_CONFLICT", "error": str(exc)}
        except FileExistsError as exc:
            return {"ok": False, "error_code": "EVIDENCE_EXISTS", "error": str(exc)}
        except FileNotFoundError as exc:
            return {"ok": False, "error_code": "EVIDENCE_MISSING", "error": str(exc)}
        except (ValueError, PermissionError) as exc:
            return {"ok": False, "error_code": "EVIDENCE_REJECTED", "error": str(exc)}
