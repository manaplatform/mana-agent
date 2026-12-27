"""Source stamps captured by registered read implementations and host ingestion."""

from collections.abc import Callable
from dataclasses import dataclass
from hashlib import sha256
import json
from pathlib import Path

from mana_agent.repository_evidence.models import (
    EvidenceProvenance, EvidenceSource, InvestigationCitation, has_unknown_evidence, relative_source,
    supported_observation,
)

SOURCE_OUTPUT_BYTES = 48_000


@dataclass(frozen=True)
class SourceSnapshot:
    path: str
    revision: tuple[int, ...]
    data: bytes
    digest: str


def read_directory(root: Path, path: str = ".") -> dict:
    from mana_agent.tools.repository import _is_skipped_dir

    relative_source(path)
    root = Path(root).resolve()
    target = (root / path).resolve()
    if not target.is_relative_to(root) or not target.is_dir():
        raise PermissionError("Directory source escapes its assigned checkout")
    relative_source(target.relative_to(root).as_posix())
    entries = []
    truncated = False
    for entry in target.iterdir():
        if len(entries) >= 500:
            truncated = True
            break
        if entry.name.startswith(".") or _is_skipped_dir(entry.name):
            continue
        try:
            relative_source(entry.relative_to(root).as_posix())
        except ValueError:
            continue
        entries.append((entry.name, "symlink" if entry.is_symlink() else "directory" if entry.is_dir() else "file"))
    entries.sort()
    result = {"ok": True, "path": path, "directories": [name for name, kind in entries if kind == "directory"],
              "files": [name for name, kind in entries if kind == "file"], "truncated": truncated}
    if truncated:
        return result
    encoded = json.dumps(entries, ensure_ascii=False, separators=(",", ":"))
    source = EvidenceSource(path=path, source_kind="directory", sha256=sha256(encoded.encode()).hexdigest(), excerpt=encoded[:12000])
    return {**result, "content": encoded, "source_evidence": source.model_dump(mode="json")}


def validate_selected_source(runner, source: InvestigationCitation, *, decision_id: str) -> dict:
    from mana_agent.agent.plan_service import FileListEvidence, FileReadEvidence
    if source.source_kind == "directory":
        request = FileListEvidence(tool="list_files", paths=(source.path,), level=1,
                                   reason="Validate the selected directory observation")
        implementation = lambda _: read_directory(runner.authority.workspace.worktree_path, source.path)
    else:
        request = FileReadEvidence(tool="read_file", paths=(source.path,), level=1,
            reason="Validate the selected source citation", start_line=source.start_line or 1, end_line=source.end_line)
        implementation = lambda _: read_source(runner.authority.workspace.worktree_path, source.path,
                                               start_line=source.start_line, end_line=source.end_line)
    schema = runner.authority.schemas.get(request.tool)
    if schema is None:
        raise PermissionError(f"Source citation requires {request.tool}, which is unavailable in the assigned scope. "
                              "Cite an authorized observation or request a scoped investigation.")
    properties = schema["properties"]
    arguments = request.model_dump(mode="json", include=set(properties))
    if "path" in properties:
        arguments["path"] = source.path
    arguments = {key: value for key, value in arguments.items() if value is not None}
    invocation = runner.request(request.tool, arguments,
        call_id=f"{decision_id}:source:{source.source_kind}:{source.path}:{source.start_line}:{source.end_line}", decision_id=decision_id)
    return runner.execute(invocation, implementation).result


def _source_target(root: Path, path: str) -> Path:
    relative_source(path)
    root = Path(root).resolve()
    target = (root / path).resolve()
    if not target.is_relative_to(root) or target != root / path:
        raise PermissionError("Source must stay inside the assigned checkout and cannot use symlinks")
    relative_source(target.relative_to(root).as_posix())
    if not target.is_file():
        raise ValueError("Source must be an existing regular file")
    return target


def _source_revision(target: Path) -> tuple[int, ...]:
    stat = target.stat()
    return stat.st_dev, stat.st_ino, stat.st_size, stat.st_mtime_ns, stat.st_ctime_ns


def _source_bytes(root: Path, path: str) -> bytes:
    target = _source_target(root, path)
    with target.open("rb") as stream:
        data = stream.read(2_000_001)
    if len(data) > 2_000_000:
        raise ValueError("Source exceeds the bounded evidence read; select a smaller source artifact")
    if b"\0" in data:
        raise ValueError("Source is a binary file")
    return data


def source_digest(root: Path, path: str) -> str:
    return sha256(_source_bytes(root, path)).hexdigest()


def read_source(root: Path, path: str, *, start_line=None, end_line=None, max_chars=None,
                retained: tuple[dict, ...] = (), snapshot: SourceSnapshot | None = None,
                remember_snapshot: Callable[[SourceSnapshot], None] | None = None) -> dict:
    target = _source_target(root, path) if snapshot is not None or remember_snapshot is not None else None
    revision = _source_revision(target) if target is not None else None
    snapshot_hit = snapshot is not None and snapshot.path == path and snapshot.revision == revision
    if snapshot_hit and snapshot is not None:
        data, digest = snapshot.data, snapshot.digest
    else:
        data = _source_bytes(root, path)
        digest = sha256(data).hexdigest()
        if (remember_snapshot is not None and target is not None and revision is not None
                and len(data) <= SOURCE_OUTPUT_BYTES and _source_revision(target) == revision):
            remember_snapshot(SourceSnapshot(path, revision, data, digest))
    text = data.decode("utf-8", errors="replace")
    lines = text.splitlines(keepends=True)
    start = max(1, int(start_line or 1))
    end = min(int(end_line or len(lines)), len(lines))
    if end_line is not None and int(end_line) < start:
        raise ValueError("Source range is reversed")
    if start > max(1, len(lines)):
        return {"ok": False, "path": path, "total_lines": len(lines), "error_code": "SOURCE_RANGE_NOT_FOUND",
                "error": f"Requested start line {start} is beyond the end of this file."}
    requested_end = end
    selected_lines = []
    covered = {}
    retained_refs = []
    for row in retained:
        if row["sha256"] != digest:
            continue
        first, last = max(start, row["start_line"]), min(end, row["end_line"])
        if first > last:
            continue
        retained_lines = row["content"].splitlines(keepends=True)
        matched = False
        for number in range(first, last + 1):
            line = retained_lines[number - row["start_line"]]
            # A persisted result can have been redacted or compacted after the receipt.
            if line == lines[number - 1]:
                covered[number] = line
                matched = True
        if matched:
            for ref in row.get("repository_evidence_refs") or ():
                if ref not in retained_refs:
                    retained_refs.append(ref)
    remaining = max_chars
    for number in range(start, end + 1):
        line = covered.get(number, lines[number - 1])
        size = len(line.encode("utf-8"))
        if remaining is not None:
            if size > remaining:
                break
            remaining -= size
        selected_lines.append(line)
    content = "".join(selected_lines)
    end = start + len(selected_lines) - 1
    content_truncated = end < requested_end
    complete = start == 1 and end == len(lines)
    source = EvidenceSource(path=path, sha256=digest,
                            start_line=start if end >= start else None,
                            end_line=end if end >= start else None, excerpt=content[:12000])
    result = {"ok": True, "path": path, "content": content, "start_line": start,
              "end_line": end, "total_lines": len(lines), "sha256": source.sha256,
              "file_size_bytes": len(data), "bytes_read": len(content.encode("utf-8")),
              "complete": complete, "partial": not complete, "truncated": content_truncated,
              "source_evidence": source.model_dump(mode="json")}
    reused_lines = sum(number <= end for number in covered)
    if reused_lines:
        result["reused_source_lines"] = reused_lines
        result["new_source_lines"] = len(selected_lines) - reused_lines
        if reused_lines == len(selected_lines):
            result.update(reused=True, cache_hit=True)
            if not snapshot_hit:
                result["source_revalidated"] = True
            if retained_refs:
                result["reused_source_refs"] = retained_refs
    if content_truncated:
        result.update(content_truncated=True, next_start_line=end + 1)
        if not selected_lines:
            result.update(ok=False, error_code="SOURCE_LINE_EXCEEDS_BUDGET",
                          error="No full line fits the remaining output budget. Use a focused search or a smaller tool group.")
    return result


_SOURCE_GROUPS = ("files", "symbols", "edges", "references", "relationships", "locations",
                  "source_locations", "candidates")
SOURCE_OBSERVATION_TOOLS = frozenset({
    "read_file", "read_symbol", "ls", "list_files", "find_symbols", "call_graph", "navigate_symbol",
    "repository_map", "retrieve_repository_evidence", "batch_read_files", "repo_batch_read",
})


def source_rows(result: dict):
    """Individual observations with source stamps, including projected tool results."""
    if "source_evidence" in result:
        yield result
    for key in _SOURCE_GROUPS:
        rows = result.get(key)
        if isinstance(rows, list):
            yield from (row for row in rows if isinstance(row, dict) and "source_evidence" in row)


def project_source_observations(result: dict) -> dict:
    """Keep independent supported rows and the tool receipt when discovery is incomplete."""
    projected = dict(result)
    for key in _SOURCE_GROUPS:
        rows = result.get(key)
        if isinstance(rows, list):
            projected[key] = [row for row in rows if not isinstance(row, dict)
                              or (supported_observation(row) if "source_evidence" in row
                                  else not has_unknown_evidence(row))]
    metadata = {k: v for k, v in projected.items() if k not in ("execution", "mutations")}
    if has_unknown_evidence(metadata) or ("source_evidence" in projected and not supported_observation(metadata)):
        return {key: projected[key] for key in ("ok", "execution", "mutations", "error", "error_code")
                if key in projected}
    return projected


def source_stamps(row: dict):
    """Return the source locations a single observation depends on."""
    for key in ("source_evidence", "target_evidence"):
        if isinstance(stamp := row.get(key), dict):
            yield stamp


def ingest_operation(authority, result) -> None:
    """Use host-bound identities, never identity fields from the tool payload."""
    context = authority.activity
    taskboard = authority.taskboard
    if taskboard is None or context is None or not context.attempt_id or result.tool_name == "context_read_artifact":
        return
    board = taskboard.evidence_board(root=Path(result.result.get("execution", {}).get("workspace_root")
                                                or authority.workspace.worktree_path),
                                    **({"repository_id": context.repository_id} if result.tool_name ==
                                       "retrieve_repository_evidence" and context.repository_id else {}))
    paths = [path for mutation in result.mutations for path in (mutation.path, mutation.old_path) if path]
    if paths:
        board.invalidate_sources(paths, reason="Observed repository mutation", task_id=result.task_id)
    result.result["repository_evidence_refs"] = []
    if not result.mutations and result.tool_name not in SOURCE_OBSERVATION_TOOLS:
        return
    payload = project_source_observations(result.result)
    if (result.tool_name == "read_file" and result.status == "success" and result.result.get("reused")
            and payload.get("source_evidence") and payload.get("content")
            and isinstance(refs := result.result.get("reused_source_refs"), list)
            and isinstance(stamp := result.result.get("source_evidence"), dict)):
        covered = board.covering_read_refs(result.task_id, EvidenceSource.model_validate(stamp), refs)
        if covered:
            result.result["repository_evidence_refs"] = covered
            return
    digest = sha256(json.dumps(result.result, sort_keys=True, default=str).encode()).hexdigest()
    provenance = EvidenceProvenance(
        task_id=result.task_id, attempt_id=result.attempt_id, attempt_generation=result.attempt_generation,
        decision_id=result.decision_id, invocation_id=result.operation_id, agent_id=result.agent_id,
        backend="native_tool_runner", result_digest=digest,
        result_reference=next((item.get("reference", "") for item in result.output_references.get("result", [])
                               if item.get("reference")), ""),
    )
    sources = ()
    if (result.tool_name in {"read_file", "read_symbol", "ls", "list_files"} and result.status == "success"
            and payload.get("source_evidence") and payload.get("content")):
        sources = (EvidenceSource.model_validate(payload["source_evidence"]),)
    observation = {"tool": result.tool_name, "status": result.status, "exit_code": result.exit_code,
                   "operation_id": result.operation_id}
    if result.tool_name in {"find_symbols", "call_graph", "navigate_symbol", "repository_map"} and result.status == "success":
        locations = list(source_rows(payload))[:32]
        sources = tuple(dict.fromkeys(EvidenceSource.model_validate(row["source_evidence"]) for row in locations))
        observation.update(resolution=result.result.get("resolution"), locations=[
            {key: value for key, value in row.items() if key != "source_evidence"} for row in locations],
            truncated=bool(result.result.get("truncated")),
            content_digest=sha256(json.dumps(locations, sort_keys=True).encode()).hexdigest())
    if result.tool_name == "retrieve_repository_evidence" and result.status == "success":
        candidates = [row for row in source_rows(payload)
                      if row.get("freshness") == "current" and supported_observation(row)]
        sources = tuple(dict.fromkeys(EvidenceSource.model_validate(stamp)
                                     for row in candidates for stamp in source_stamps(row)))
        observation.update(retrieval_status=result.result.get("retrieval_status"), coverage=result.result.get("coverage"),
                           locations=[{key: value for key, value in row.items()
                                       if key not in {"rrf_score", "preview", "line_identity"}} for row in candidates])
    if sources and result.tool_name in {"read_file", "read_symbol"}:
        observation["coverage"] = result.result.get("coverage") or (
            "truncated" if result.result.get("truncated") else "file" if result.result.get("complete") else "range")
    produced = []
    if sources:
        category = "code_behavior" if sources[0].source_kind == "file" else "repository_structure"
        record = board.record_observation(
            provenance=provenance, category=category,
            statement=f"{result.tool_name} returned {result.status}", sources=sources, observation=observation,
        )
        if record is not None:
            produced.append(record.ref.model_dump(mode="json"))

    from mana_agent.repository_evidence.service import StaleEvidenceSource

    for mutation in result.mutations:
        if (result.status != "success" or mutation.status != "applied" or not mutation.after_sha256
                or mutation.operation == "delete"):
            continue
        # The settled digest proves the new version. A write conveys no read coverage.
        try:
            source = EvidenceSource(path=mutation.path, sha256=mutation.after_sha256)
            edited = board.record_observation(
                provenance=provenance, category="code_behavior",
                statement=f"{result.tool_name} applied a source change", sources=(source,),
                observation={**observation, "operation": mutation.operation},
            )
        except StaleEvidenceSource:
            continue
        if edited is not None:
            produced.append(edited.ref.model_dump(mode="json"))

    if result.tool_name in {"batch_read_files", "repo_batch_read"} and result.status in {"success", "failed"}:
        # Each stamped row identifies the bytes and full lines actually read.
        # Older truncated batch rows lack this reliable line boundary.
        files = result.result.get("files", []) if "files" in payload else []
        for index, row in enumerate(files[:20]):
            if (not row.get("ok") or not supported_observation(row) or not row.get("content")
                    or row.get("file_size_bytes", 0) > 2_000_000):
                continue
            stamp = row.get("source_evidence")
            if not stamp and (row.get("truncated") or not row.get("sha256") or "total_lines" not in row):
                continue
            start = row.get("start_line", 1)
            end = row.get("end_line", row.get("total_lines", 0))
            if end < start:
                continue
            source = EvidenceSource.model_validate(stamp) if stamp else EvidenceSource(
                path=row["path"], sha256=row["sha256"], start_line=start, end_line=end, excerpt=row["content"][:12000])
            try:
                file_record = board.record_observation(provenance=provenance, category="code_behavior",
                    statement="batch_read_files returned a file", sources=(source,),
                    observation={**observation, "status": "success"})
            except StaleEvidenceSource:
                continue
            if file_record is None:
                continue
            ref = file_record.ref.model_dump(mode="json")
            files[index] = {**row, "repository_evidence_refs": [ref]}
            produced.append(ref)
    if produced:
        refs = list(taskboard.get_task(result.task_id).evidence_refs)
        taskboard.update_task(result.task_id, evidence_refs=[*refs, *(ref for ref in produced if ref not in refs)])
    result.result["repository_evidence_refs"] = produced
