"""Retrieve task-linked observations and project the existing native coding state."""
from __future__ import annotations

import json
from hashlib import sha256
from pathlib import Path

from pydantic import BaseModel, ConfigDict, Field

from mana_agent.coding.verification_evidence import verification_evidence
from mana_agent.human_inbox.models import canonical_digest
from mana_agent.repository_evidence.models import EvidenceRef, has_unknown_evidence, relative_source
from mana_agent.repository_evidence.observations import exact_source_rows, source_rows, source_stamps


class CodingContextSelection(BaseModel):
    model_config = ConfigDict(extra="forbid")

    artifact_ref: str = Field(default="", max_length=80, description=(
        "Exact artifact_ref from this coding session and checkout. For source lookup by path or lines, "
        "omit this field. A source sha256 is a file version, not an artifact reference."
    ))
    observation_event_id: str = Field(default="", max_length=160, description=(
        "Exact event ID from a sibling result with page_available. Use only offset and limit with this selector."
    ))
    evidence_id: str = Field(default="", max_length=100)
    revision: int | None = Field(default=None, ge=1)
    path: str = Field(default="", max_length=500)
    symbol: str = Field(default="", max_length=300)
    sha256: str = Field(default="", pattern=r"^(?:[a-f0-9]{64})?$")
    operation: str = Field(default="", max_length=80)
    task_id: str = Field(default="", max_length=100)
    query: str = Field(default="", max_length=500)
    line_start: int | None = Field(default=None, ge=1)
    line_end: int | None = Field(default=None, ge=1)
    offset: int = Field(default=0, ge=0)
    limit: int = Field(default=8000, ge=100, le=16000)
    historical: bool = False


def _fresh_sources(root, payload, check, allowed=()):
    from mana_agent.tools.structural_analysis import checked_source, source_bytes

    versions = {}
    stale = set()
    stamps = (stamp for row in source_rows(payload) for stamp in source_stamps(row))
    for stamp in stamps:
        check()
        path = stamp.get("path")
        if stamp.get("source_kind") == "directory":
            continue
        if not path or not stamp.get("sha256"):
            continue
        relative_source(path)
        if allowed and "." not in allowed and not any(path == scope or path.startswith(scope + "/") for scope in allowed):
            raise PermissionError("Artifact source exceeds the current assignment scope")
        if path not in versions:
            try:
                versions[path] = sha256(source_bytes(checked_source(root, path))).hexdigest()
            except (OSError, ValueError):
                versions[path] = ""
        if stamp["sha256"] != versions[path]:
            stale.add(path)
    return sorted(stale)


def _slice_source(row, selection):
    if "content" not in row or not isinstance(row["content"], str):
        return None
    stamp = row.get("source_evidence") or {}
    start, end = row.get("start_line"), row.get("end_line")
    if not start or end is None:
        return None
    requested_start = selection.line_start or start
    requested_end = selection.line_end or (requested_start if selection.line_start else end)
    if requested_start < start or requested_end > end or requested_end < requested_start:
        return None
    lines = row["content"].splitlines(keepends=True)[requested_start - start:requested_end - start + 1]
    # Respect actual retained lines even if an old tool marked a clipped excerpt as complete.
    if len(lines) != requested_end - requested_start + 1:
        return None
    selected, room = [], selection.limit
    for line in lines:
        length = len(line.encode())
        if length > room:
            break
        room -= length
        selected.append(line)
    if not selected:
        return None
    actual_end = requested_start + len(selected) - 1
    clipped = actual_end < requested_end
    coverage = row.get("coverage") or ("truncated" if row.get("truncated") else "file" if row.get("complete") else "range")
    if clipped:
        coverage = "truncated"
    elif (requested_start, actual_end) != (start, end):
        coverage = "partial_symbol" if "symbol" in coverage else "range"
    return {
        "content": "".join(selected), "path": stamp.get("path") or row.get("path"),
        "sha256": stamp.get("sha256"), "start_line": requested_start, "end_line": actual_end,
        "coverage": coverage, "truncated": clipped or coverage in {"truncated", "partial_symbol"},
        "source_evidence": {**{k: v for k, v in stamp.items() if k != "excerpt"},
                            "start_line": requested_start, "end_line": actual_end},
    }


def read_retained_source(root, reference, selection, *, session_id, repository_id, workspace_id,
                         allowed=(), store=None, check=lambda: None):
    """Return a covered, current range from an authorized ToolRunner artifact."""
    from mana_agent.coding.evidence_tools import within_scope
    from mana_agent.context_cost.artifact_store import ArtifactAccessError, ContextArtifactStore
    from mana_agent.repository_evidence.observations import matches_retained_source, source_snapshot

    store = store if store is not None else ContextArtifactStore()
    try:
        raw, kind = store.verified_content(
            reference, session_id=session_id, repository_id=repository_id, workspace_id=workspace_id,
        )
        if kind not in {"execution/result", "json"}:
            return None
        payload = json.loads(raw)
    except (OSError, ValueError, ArtifactAccessError):
        return None
    if not isinstance(payload, dict) or has_unknown_evidence(payload):
        return None
    rows = exact_source_rows("investigate_repository", payload) if "observations" in payload else source_rows(payload)
    for row in rows:
        check()
        stamp = row["source_evidence"]
        path = stamp.get("path")
        if (path != selection.path or not within_scope(path, allowed)
                or selection.symbol and selection.symbol != stamp.get("symbol")
                or selection.sha256 and selection.sha256 != stamp.get("sha256")):
            continue
        selected = _slice_source(row, selection)
        if selected is None or selection.line_end and selected["end_line"] != selection.line_end:
            continue
        if selection.query and selection.query.casefold() not in selected["content"].casefold():
            continue
        try:
            snapshot = source_snapshot(root, path)
            if selected["sha256"] != snapshot.digest:
                continue
            current_lines = snapshot.data.decode("utf-8", errors="replace").splitlines(keepends=True)
            current_text = "".join(current_lines[selected["start_line"] - 1:selected["end_line"]])
            if not matches_retained_source(selected["content"], current_text):
                continue
        except (OSError, ValueError):
            continue
        return {"ok": True, **selected, "source_revision": list(snapshot.revision),
                "reused": True, "freshness": "current", "artifact_ref": reference}
    return None


def retrieve_coding_context(operation, selection: CodingContextSelection) -> dict:
    from mana_agent.context_cost.artifact_store import ArtifactScopeError, ContextArtifactStore
    from mana_agent.context_cost.compression import engineering_projection

    context = operation.authority.activity
    taskboard = operation.authority.taskboard
    if context is None or not context.conversation_id or not context.repository_id:
        raise PermissionError("Retained output requires a bound coding conversation and repository")
    root = operation.authority.workspace.worktree_path.resolve()
    operation.validate_live()
    artifact_scope = {"session_id": context.conversation_id, "repository_id": context.repository_id,
                      "workspace_id": operation.runner.workspace_id}
    store = ContextArtifactStore(retention_days=operation.runner.retention_days)
    active = taskboard.get_task(operation.request.task_id) if taskboard else None
    allowed = (getattr(active, "coding_assignment", {}) or {}).get("allowed_scope") or ()

    if selection.path:
        relative_source(selection.path)
        if allowed and "." not in allowed and not any(
            selection.path == item or selection.path.startswith(item + "/") for item in allowed
        ):
            raise PermissionError("Retained source request exceeds the current assignment scope")
    if selection.line_end is not None and (selection.line_start is None or selection.line_end < selection.line_start):
        raise ValueError("Select an ordered source range")
    reference = selection.artifact_ref
    evidence = None
    retained = None
    scope_mismatch = False
    if not reference and active:
        selected_task = taskboard.get_task(selection.task_id) if selection.task_id else active
        if (selected_task.session_id != active.session_id
                or selected_task.primary_repository_id != active.primary_repository_id
                or selection.task_id and selection.task_id != operation.request.task_id and not active.session_id):
            raise PermissionError("Retained evidence belongs to another conversation or repository")
        if selection.path and not selection.evidence_id and selection.revision is None and hasattr(taskboard, "store"):
            from mana_agent.repository_evidence.observations import FILE_EVIDENCE_READS
            from mana_agent.repository_evidence.tool_queue import ToolQueueStore

            receipts = ToolQueueStore(taskboard.store.db).operation_receipts(
                selection.task_id or operation.request.task_id, limit=80,
            )
            for receipt in reversed(receipts):
                tool = receipt.get("tool_name")
                if (tool not in FILE_EVIDENCE_READS or receipt.get("status") not in {"success", "failed"}
                        or selection.operation and selection.operation != tool):
                    continue
                for artifact in receipt.get("output_references", {}).get("result", ()):
                    if reference := artifact.get("reference"):
                        match = read_retained_source(root, reference, selection, store=store, check=operation.check_active,
                                                     allowed=allowed, **artifact_scope)
                        if match is not None:
                            operation.validate_live()
                            return match
            reference = None
        links = getattr(selected_task, "evidence_refs", ())
        board = (taskboard.evidence_board(root=root, repository_id=active.primary_repository_id) if links else None)
        # A shared observation keeps its original provenance. The selected task
        # may have read the same bytes under a different session's artifact scope.
        reused = {}
        if board is not None and selection.path and not selection.evidence_id and selection.revision is None:
            reused = board.recent_reuse_artifacts(selection.task_id or operation.request.task_id)
        deep_queries = 0
        for link in reversed(links[-80:]):
            operation.check_active()
            ref = link if isinstance(link, EvidenceRef) else EvidenceRef.model_validate(link)
            if selection.evidence_id and ref.evidence_id != selection.evidence_id:
                continue
            if selection.revision and ref.revision != selection.revision:
                continue
            record = board.get(ref)
            if record.source_view != str(root) or not record.usable:
                continue
            if selection.operation and record.observation.get("tool") != selection.operation:
                continue
            if selection.path or selection.symbol or selection.sha256:
                if not any((not selection.path or source.path == selection.path)
                           and (not selection.symbol or source.symbol == selection.symbol)
                           and (not selection.sha256 or source.sha256 == selection.sha256)
                           and (not selection.line_start or source.start_line is not None and source.end_line is not None
                                and source.start_line <= selection.line_start
                                and source.end_line >= (selection.line_end or selection.line_start))
                           for source in record.sources):
                    continue
            artifact = reused.get(ref, record.provenance.result_reference)
            needs_query = selection.query and selection.query.casefold() not in json.dumps(
                record.observation, ensure_ascii=False).casefold()
            if needs_query:
                if not artifact or deep_queries >= 4:
                    continue
                deep_queries += 1
            if artifact:
                try:
                    candidate = store.verified_content(artifact, **artifact_scope)
                except (FileNotFoundError, ArtifactScopeError) as exc:
                    # A path lookup can encounter older task links. Only an
                    # exact selector pins the request to one specific record.
                    if selection.evidence_id or selection.revision is not None:
                        raise
                    scope_mismatch |= isinstance(exc, ArtifactScopeError)
                    continue
                if needs_query and selection.query.casefold() not in candidate[0].casefold():
                    continue
                retained = candidate
            evidence = record
            reference = artifact
            if reference or selection.evidence_id:
                break
    if not reference:
        if scope_mismatch:
            raise ArtifactScopeError("No matching artifact belongs to the active coding scope")
        if evidence and evidence.observation:
            # A versioned observation can also be retrieved without a full tool artifact.
            return {"ok": True, "reused": True, "evidence_id": evidence.evidence_id,
                    "freshness": "current", "observation": engineering_projection(evidence.observation)}
        return {"ok": False, "error_code": "RETAINED_CONTEXT_NOT_FOUND",
                "error": "No retained observation covers the selection. Read current source or adjust the selectors."}

    raw, content_type = retained if retained is not None else store.verified_content(reference, **artifact_scope)
    try:
        payload = json.loads(raw) if content_type in {"execution/result", "json"} else None
    except ValueError:
        payload = None
    payload = payload if isinstance(payload, dict) else {}
    if has_unknown_evidence(payload):
        return {"ok": False, "error_code": "RETAINED_CONTEXT_NOT_FOUND",
                "error": "The retained output has no supported observation for this selection."}
    stale = _fresh_sources(root, payload, operation.check_active, allowed)
    if evidence:
        if allowed and "." not in allowed and any(
            not any(source.path == item or source.path.startswith(item + "/") for item in allowed)
            for source in evidence.sources
        ):
            raise PermissionError("Retained evidence exceeds the current assignment scope")
        stale = sorted(set(stale) | {source.path for source in evidence.sources
                                    if not board._source_current(source)})
    operation.validate_live()
    if stale and not selection.historical:
        return {"ok": False, "stale": True, "freshness": "historical", "artifact_ref": reference,
                "affected_paths": stale, "error_code": "STALE_EVIDENCE",
                "error": "The retained observation describes earlier source. Read the current path or request history."}
    freshness = "current" if list(source_rows(payload)) and not stale else "historical"
    metadata = {"artifact_ref": reference, "reused": True, "freshness": freshness,
                **({"evidence_id": evidence.evidence_id, "revision": evidence.revision} if evidence else {})}
    if selection.path or selection.symbol or selection.line_start or selection.sha256:
        for row in source_rows(payload):
            stamp = row["source_evidence"]
            if (selection.path and selection.path != stamp.get("path")
                    or selection.symbol and selection.symbol != stamp.get("symbol")
                    or selection.sha256 and selection.sha256 != stamp.get("sha256")):
                continue
            selected = _slice_source(row, selection)
            if selected is not None:
                return {"ok": True, **selected, **metadata}
        if content_type == "execution/verification" or selection.line_start:
            return {"ok": False, **metadata, "error_code": "RETAINED_RANGE_NOT_FOUND",
                    "error": "The retained content does not cover that source range."}
    if selection.query:
        matches = [line[:700] for name in ("output", "stdout", "stderr") for line in
                   str(payload.get(name, "")).splitlines() if selection.query.casefold() in line.casefold()]
        if not matches:
            matches = [line[:700] for line in raw.splitlines() if selection.query.casefold() in line.casefold()]
        raw = "\n".join(matches[:40])
        if not raw:
            return {"ok": False, **metadata, "error_code": "RETAINED_QUERY_NOT_FOUND",
                    "error": "The retained output does not contain the requested text."}
    end = selection.offset + selection.limit
    return {"ok": True, **metadata, "content": raw[selection.offset:end],
            "next_offset": min(end, len(raw)), "has_more": end < len(raw)}


def restore_retained_source(messages, *, retained_rows, focus_paths=(), budget_chars=12_000, protected_prefix=0):
    """Restore omitted authorized source into the selected model context.

    Runtime storage can still hold exact ranges after compression. Restore the
    minimum decision-critical text instead of asking the model to recover it.
    """
    if not retained_rows:
        return messages, 0
    restored = 0
    remaining = max(0, int(budget_chars))
    updated = []
    priority = [path for path in focus_paths if path]
    for index, message in enumerate(messages):
        if index < protected_prefix:
            updated.append(message)
            continue
        content = getattr(message, "content", None)
        if not isinstance(content, str) or remaining <= 0:
            updated.append(message)
            continue
        try:
            payload = json.loads(content)
        except (TypeError, ValueError):
            updated.append(message)
            continue
        if not isinstance(payload, dict):
            updated.append(message)
            continue
        changed = False
        rows = []
        if isinstance(payload.get("source_evidence"), dict) or payload.get("path"):
            rows.append(payload)
        if isinstance(payload.get("files"), list):
            rows.extend(row for row in payload["files"] if isinstance(row, dict))
        if isinstance(payload.get("observations"), list):
            rows.extend(entry["result"] for entry in payload["observations"]
                        if isinstance(entry, dict) and entry.get("tool") == "read_file"
                        and isinstance(entry.get("result"), dict))
        for row in rows:
            path = (row.get("source_evidence") or {}).get("path") or row.get("path")
            omitted = row.get("omitted_ranges") or []
            missing_content = not isinstance(row.get("content"), str) or row.get("context_truncated")
            if (not path or row.get("ok") is False or row.get("stale") or row.get("freshness") == "historical"
                    or not (missing_content or omitted or payload.get("reused") and "content" not in row)):
                continue
            if priority and path not in priority and not any(path.startswith(item + "/") for item in priority):
                if restored:
                    continue
            candidates = [item for item in retained_rows if item.get("path") == path and isinstance(item.get("content"), str)]
            if not candidates:
                continue
            start = row.get("start_line") or min(item.get("start_line") or 1 for item in candidates)
            end = row.get("end_line") or max(item.get("end_line") or 0 for item in candidates)
            lines = {}
            digest = row.get("sha256") or (row.get("source_evidence") or {}).get("sha256")
            for item in candidates:
                if not digest or item.get("sha256") != digest:
                    continue
                first, last = item.get("start_line"), item.get("end_line")
                if type(first) is not int or type(last) is not int:
                    continue
                retained = item["content"].splitlines(keepends=True)
                for number in range(first, last + 1):
                    offset = number - first
                    if 0 <= offset < len(retained):
                        lines[number] = retained[offset]
            if (type(start) is not int or type(end) is not int or start < 1 or end < start
                    or end - start + 1 > len(lines) or any(number not in lines for number in range(start, end + 1))):
                continue
            text = "".join(lines[number] for number in range(start, end + 1)) if end >= start else ""
            if len(text) > remaining:
                text = text[:remaining]
                row["truncated"] = True
                row["coverage"] = "incomplete"
            else:
                row.pop("omitted_ranges", None)
                row.pop("source_preview", None)
                row.pop("context_truncated", None)
                row.pop("summary", None)
                row["complete"] = bool(row.get("complete") or (start == 1 and end == row.get("total_lines")))
                row["coverage"] = "file" if row.get("complete") else "range"
            row["content"] = text
            row["restored_from_retained"] = True
            remaining -= len(text)
            restored += 1
            changed = True
        if changed:
            updated.append(message.model_copy(update={"content": json.dumps(payload, ensure_ascii=False)}))
        else:
            updated.append(message)
    return updated, restored


def coverage_observation(progress, execution_state, coverage=None) -> dict:
    """Compact supervision facts about source coverage and cross-tool repetition."""
    files = list(dict.fromkeys([*progress.edit_sources, *progress.relevant_paths]))
    ranges = {path: progress.edit_ranges.get(path) or progress.ranges.get(path) or [] for path in files[-12:]}
    reused = 0
    missing = 0
    snapshot = coverage.snapshot() if coverage is not None and hasattr(coverage, "snapshot") else {}
    reused = int(snapshot.get("reused_lines") or 0)
    for row in snapshot.get("files") or ():
        covered = {(start, end) for start, end in row.get("ranges") or ()}
        observed = {(span[0], span[1]) for span in ranges.get(row.get("path"), ()) if len(span) >= 2}
        missing += max(0, len(observed - covered))
    return {
        "unique_files_observed": len(files),
        "current_exact_source_ranges": ranges,
        "duplicate_source_requests": int(getattr(progress, "duplicate_observations", 0) or 0),
        "cross_tool_equivalent_requests": int(getattr(progress, "cross_tool_equivalent_requests", 0) or 0),
        "source_coverage_gained": sum(len(spans) for spans in ranges.values()),
        "reused_source_lines": reused,
        "missing_source_lines": missing,
        "time_since_actionable_source": progress.first_actionable_source_at,
        "model_requests_since_last_mutation": int(getattr(progress, "decisions_without_outcome", 0) or 0),
        "previous_edit_readiness_directives": list(getattr(progress, "previous_directives", ()) or ())[-4:],
        "unresolved_implementation_questions": [
            row.get("assessment", {}).get("reason") for row in getattr(progress, "recent", ())[-6:]
            if not row.get("positive")
        ],
        "changed_files": list(getattr(execution_state, "changed_files", ()) or ()),
    }


def implementation_readiness(progress, execution_state) -> str:
    """Describe current scoped observations without certifying an edit or granting access."""
    fields = []
    targets = list(progress.edit_sources)[-4:] or list(progress.relevant_paths)[-4:]
    if targets:
        fields.append("Known target: " + ", ".join(path[:160] for path in targets) + ".")
    source_fields = []
    for path in list(progress.edit_sources)[-4:]:
        spans = progress.edit_ranges.get(path, ())[-3:]
        if spans:
            covered = ", ".join("empty file" if start == 0 else f"lines {start}–{end}" for start, end in spans)
            source_fields.append(f"{path[:160]}: {covered} at the current revision")
    if source_fields:
        fields.append("Current exact source: " + "; ".join(source_fields) + ".")
    elif progress.relevant_paths:
        fields.append("Located targets: " + ", ".join(path[:160] for path in progress.relevant_paths[-4:]) +
                      ". No current exact range is retained for these targets.")
    latest = {}
    if execution_state.verification_results:
        latest = execution_state.verification_results[-1].get("result") or {}
    if latest.get("passed") is False and latest.get("exit_code") not in {None, 0}:
        diagnostic = next((item for item in latest.get("diagnostics", ()) if item.get("message")), {})
        detail = str(diagnostic.get("message", ""))[:160]
        if detail:
            fields.append(f"Latest failed check observed: {detail}")
        else:
            fields.append("The latest settled check failed. Its receipt contains the observed output.")
        fields.append("Remaining decision-critical uncertainty: the failed check still needs a focused repair.")
    elif progress.edit_sources and not execution_state.changed_files:
        fields.append("Current source is retained. Edit if it establishes the requested behavior; otherwise resolve only the missing fact that would change the patch.")
    if execution_state.changed_files:
        files = ", ".join(path[:160] for path in execution_state.changed_files[-4:])
        fields.append(f"Recorded changes: {files}.")
        if not verification_evidence(execution_state.verification_results, [])[1]:
            fields.append("Current acceptance verification is outstanding.")
            fields.append("Missing verification: a current check of the changed behavior.")
    elif fields:
        fields.append("No source mutation has been applied.")
    return " ".join(fields)


def working_context_summary(progress, execution_state) -> str:
    """Project source and check identities from existing state into the next tool schema."""
    fields = []
    if execution_state.executed_operations:
        recent = [str(operation.get("tool", "")) for operation in execution_state.executed_operations[-3:]
                  if operation.get("ok") and not has_unknown_evidence(operation)]
        if recent:
            fields.append(f"Recent completed operations: {', '.join(recent)}.")
    paths = [path for path in progress.relevant_paths if progress.versions.get(path)
             and progress.versions[path][-1] not in {"unknown", "missing", "unavailable", ""}][-4:]
    if paths:
        files = ", ".join(path[:100] for path in paths)
        fields.append(f"Observed relevant paths: {files}.")
        coverage = []
        for path in paths:
            versions = progress.versions.get(path)
            if versions and (spans := progress.ranges.get(canonical_digest([path, versions[-1]]))):
                ranges = ", ".join(f"{start}–{end}" for start, end in spans[-3:])
                coverage.append(f"{path[:100]} lines {ranges}")
        if coverage:
            fields.append(f"Already inspected: {' · '.join(coverage)}. Read only missing or changed source.")
    if execution_state.changed_files:
        files = ", ".join(path[:100] for path in execution_state.changed_files[-4:])
        fields.append(f"Changed paths: {files}.")
    if execution_state.verification_results:
        latest = execution_state.verification_results[-1].get("result", {})
        if latest.get("purpose") == "baseline" and latest.get("passed") is True:
            criterion = str(latest.get("criterion") or "").strip()
            fields.append("Latest baseline check passed.")
            if criterion:
                fields.append(f"The stated criterion was {criterion[:160]}")
        elif latest.get("passed") is not None:
            fields.append("Latest recorded check passed." if latest["passed"] else "Latest recorded check failed.")
        if progress.recovering and latest.get("passed") is False and latest.get("diagnostics"):
            diagnostic = latest["diagnostics"][0]
            fields.append(f"Observed diagnostic: {diagnostic.get('message', '')[:160]}.")
            if latest.get("output_artifact_ref"):
                fields.append(f"Retained output: {latest['output_artifact_ref']}.")
        recommendation = latest.get("verification_recommendation") or latest.get("recommendation")
        if isinstance(recommendation, str) and recommendation:
            fields.append(recommendation[:240])
        elif isinstance(recommendation, dict) and recommendation.get("recommendation"):
            fields.append(str(recommendation["recommendation"])[:240])
    elif execution_state.changed_files:
        pending = getattr(execution_state, "verification_recommendation", None)
        if isinstance(pending, dict) and pending.get("recommendation"):
            fields.append(str(pending["recommendation"])[:240])
    if progress.recovering:
        fields.append("Use the current observations to choose the authorized action most likely to advance the task.")
    return " ".join(fields)
