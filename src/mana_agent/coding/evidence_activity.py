"""Public labels for repository tool receipts."""

import re
from typing import Any


_START_LABELS = {
    "repo_search": "Searching repository text",
    "retrieve_repository_evidence": "Retrieving repository evidence",
    "repo_batch_search": "Running repository searches",
    "batch_search_files": "Running repository searches",
    "ls": "Listing repository entries",
    "list_files": "Finding repository files",
    "batch_list_files": "Finding repository files",
    "find_symbols": "Looking up symbols",
    "call_graph": "Inspecting call sites",
    "navigate_symbol": "Looking up symbol locations",
    "repository_map": "Inspecting repository layout",
    "read_file": "Reading source",
    "read_symbol": "Reading symbol source",
    "repo_batch_read": "Reading selected files",
    "batch_read_files": "Reading selected files",
}
_READS = {"read_file", "read_symbol"}
_EDITS = {"write_file", "create_file", "edit_file", "multi_edit_file", "delete_file", "apply_patch",
          "apply_patch_batch", "batch_apply_patches", "batch_write_files", "batch_move_files", "batch_delete_files"}
_BATCH_READS = {"repo_batch_read", "batch_read_files"}
_BATCH_SEARCHES = {"repo_batch_search", "batch_search_files", "batch_list_files"}
_OUTCOMES = {
    "waiting_approval": "Waiting for approval",
    "cancelled": "Stopped before completion",
    "interrupted": "Interrupted before completion",
    "timed_out": "Timed out",
}


def _rows(result: dict[str, Any], key: str) -> list[Any]:
    value = result.get(key)
    return value if isinstance(value, list) else []


def _count(size: int, singular: str, plural: str | None = None) -> str:
    return f"{size} {singular if size == 1 else plural or singular + 's'}"


def _public_path(value: Any) -> str:
    if isinstance(value, str) and re.fullmatch(r"[\w.][\w. /-]{0,119}", value) and ".." not in value.split("/"):
        return value
    return ""


def evidence_activity_summary(
    tool: str, arguments: dict[str, Any], status: str, result: dict[str, Any],
) -> str:
    """Describe a selected operation using redacted fields and observed facts."""
    action = _START_LABELS.get(tool)
    path = _public_path(arguments.get("path") or arguments.get("file_path"))
    if tool in _EDITS:
        action = f"Editing {path}" if path else "Applying source changes"
    elif tool == "verify_coding_change":
        action = "Running focused checks"
    if not action:
        return ""
    query = arguments.get("query")
    if (tool == "repo_search" and not arguments.get("regex") and isinstance(query, str)
            and re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]{0,63}", query)):
        action = f"Searching for {query}"
    elif tool in _READS and path:
        action = f"{action} in {path}"
    if status == "running":
        return action
    if status == "queued":
        return f"Queued · {action}"
    if status in _OUTCOMES:
        return f"{action} · {_OUTCOMES[status]}"

    search_status = result.get("search_status")
    if search_status == "repeated_search":
        return f"{action} · equivalent search already ran"
    if search_status in {"matches", "no_matches"} and result.get("reused"):
        return f"{action} · reused current results"
    if search_status == "output_limited":
        return f"{action} · output limit reached before a complete result"
    limited = bool(result.get("truncated"))
    cached = result.get("cache_hit") is True
    if tool in _READS and status == "success":
        target = _public_path(result.get("path")) or path or "source"
        start, end = result.get("start_line"), result.get("end_line")
        verb = "Read"
        if cached:
            verb = "Reused revalidated evidence for" if result.get("source_revalidated") else "Reused cached read of"
        label = f"{verb} {target}"
        if type(start) is int and type(end) is int and 0 < start <= end:
            label += f", line {start}" if start == end else f", lines {start}–{end}"
        elif result.get("total_lines") == 0:
            label += " (empty file)"
        if not cached and result.get("reused_source_lines"):
            label += f" ({result['reused_source_lines']} lines reused)"
    elif tool in _BATCH_READS and isinstance(result.get("files"), list):
        rows = _rows(result, "files")
        read = sum(isinstance(row, dict) and row.get("ok") is True for row in rows)
        label = f"{'Reused cached reads for' if cached else 'Read'} {_count(read, 'file selection')}"
        if read < len(rows):
            label += f" out of {len(rows)}"
        limited |= any(isinstance(row, dict) and row.get("truncated") for row in rows)
    elif tool in _BATCH_SEARCHES and isinstance(result.get("results"), list):
        rows = [row for row in _rows(result, "results") if isinstance(row, dict)]
        key, noun = ("files", "file") if tool == "batch_list_files" else ("matches", "matching line")
        hits = _count(sum(len(_rows(row, key)) for row in rows), noun)
        label = f"Returned {hits} across {_count(len(rows), 'search', 'searches')}"
        limited |= any(row.get("truncated") for row in rows)
        failed = len(_rows(result, "errors"))
        if failed:
            label += f" ({failed} unsuccessful)"
    elif tool == "ls" and status == "success":
        directories = _count(len(_rows(result, "directories")), "directory", "directories")
        label = f"Listed {directories} and {_count(len(_rows(result, 'files')), 'file')}"
    elif status == "success":
        counts = {"matches": "matching line", "files": "file", "symbols": "symbol", "references": "reference",
                  "candidates": "evidence candidate",
                  "edges": "call site" if tool == "call_graph" else "relationship"}
        label = next((f"Returned {_count(len(_rows(result, key)), noun)}" for key, noun in counts.items()
                      if isinstance(result.get(key), list)), f"{action} · completed")
        if search_status == "no_matches" and tool == "repo_search":
            label = "No matching lines found"
        if tool == "repo_search" and action != _START_LABELS[tool]:
            label += f" for {query}"
    else:
        return f"{action} · failed"
    return f"{label} (truncated)" if limited else label
