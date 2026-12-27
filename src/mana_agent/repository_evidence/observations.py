"""Source stamps captured by registered read implementations and host ingestion."""

from collections.abc import Callable
from dataclasses import dataclass
from hashlib import sha256
import json
from pathlib import Path

from mana_agent.repository_evidence.models import (
    EvidenceSource, InvestigationCitation, has_unknown_evidence, relative_source,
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
    """Record file evidence after a coding tool. Evidence Board writes are disabled."""
    from mana_agent.coding.file_evidence import (
        assignment_state, ensure_evidence, record_agent_edit, store_for,
    )
    from mana_agent.workspaces.paths import repository_id_for_path

    context = authority.activity
    if context is None or not context.attempt_id or result.tool_name == "context_read_artifact":
        return
    root = Path(result.result.get("execution", {}).get("workspace_root") or authority.workspace.worktree_path)
    repository_id = context.repository_id or repository_id_for_path(root)
    store = store_for(root, repository_id)
    assignment = assignment_state(repository_id, result.task_id)
    result.result["repository_evidence_refs"] = []
    result.result["file_evidence"] = []

    for mutation in result.mutations:
        if result.status != "success" or mutation.status != "applied":
            continue
        if mutation.old_path and mutation.old_path != mutation.path:
            record_agent_edit(store, mutation.old_path, assignment=assignment, deleted=True)
        if mutation.operation == "delete":
            record_agent_edit(store, mutation.path, assignment=assignment, deleted=True)
            continue
        record = record_agent_edit(store, mutation.path, assignment=assignment)
        if record is not None:
            result.result["file_evidence"].append(record)

    if result.mutations or result.tool_name not in SOURCE_OBSERVATION_TOOLS or result.status != "success":
        return

    paths = []
    if result.tool_name in {"read_file", "read_symbol"} and result.result.get("path"):
        paths.append(result.result["path"])
    elif result.tool_name in {"batch_read_files", "repo_batch_read"}:
        paths.extend(row.get("path") for row in result.result.get("files", []) if isinstance(row, dict) and row.get("path"))
    for path in paths:
        try:
            record = ensure_evidence(store, path, assignment=assignment)
        except (OSError, ValueError):
            continue
        if record is not None:
            result.result["file_evidence"].append(record)
