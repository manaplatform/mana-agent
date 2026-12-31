"""Shared local conversation adapters for Python service consumers."""

from __future__ import annotations

import atexit
import json
import os
from pathlib import Path
from typing import Any
from mana_agent.workspaces.paths import (
    repository_analysis_dir,
    repository_dir,
    repository_id_for_path,
    repository_index_dir,
    workspace_dir,
)
from mana_agent.workspaces.service import WorkspaceService

DEFAULT_ROOT = Path.cwd().resolve()
_LOCAL_GATEWAYS: dict[tuple[str, str], Any] = {}
_LOCAL_EVENT_FORWARDERS: dict[tuple[str, str], "_ConversationEventForwarder"] = {}


class _ConversationEventForwarder:
    """Stable sink object for cached gateways; its per-run target is replaceable."""

    def __init__(self) -> None:
        self.target: Any | None = None

    def __call__(self, *args: Any, **kwargs: Any) -> None:
        if callable(self.target):
            self.target(*args, **kwargs)


def _local_gateway_cache() -> dict[tuple[str, str], Any]:
    return _LOCAL_GATEWAYS


def decide_local_server_approval(
    conversation_id: str,
    approval_request_id: str,
    *,
    approve: bool,
    root: Path | None = None,
) -> dict[str, Any]:
    """Resolve one pending approval on the exact cached API gateway."""
    resolved = find_mana_root(root)
    key = (str(resolved.resolve()), str(conversation_id or "local-api-default"))
    gateway = _LOCAL_GATEWAYS.get(key)
    if gateway is None:
        raise LookupError("The local API server approval session is no longer active.")
    command = (
        gateway.server_approval_command
        if approve
        else gateway.deny_server_approval_command
    )
    return command(
        approval_request_id,
        session_id=conversation_id,
        client_type="local_api",
    )


def decide_local_api_approval(
    conversation_id: str,
    approval_request_id: str,
    *,
    approve: bool,
    root: Path | None = None,
) -> dict[str, Any]:
    """Resolve one pending API approval on the exact cached API gateway."""
    resolved = find_mana_root(root)
    key = (str(resolved.resolve()), str(conversation_id or "local-api-default"))
    gateway = _LOCAL_GATEWAYS.get(key)
    if gateway is None:
        raise LookupError("The local API approval session is no longer active.")
    command = (
        gateway.api_approval_command
        if approve
        else gateway.deny_api_approval_command
    )
    return command(
        approval_request_id,
        session_id=conversation_id,
        client_type="local_api",
    )


def _close_all_local_chat_sessions() -> None:
    for gateway in list(_LOCAL_GATEWAYS.values()):
        if hasattr(gateway, "close_session"):
            gateway.close_session()
    _LOCAL_GATEWAYS.clear()
    _LOCAL_EVENT_FORWARDERS.clear()


def find_mana_root(start: Path | None = None) -> Path:
    """Return the repository root (containing .mana or cwd)."""
    env_root = os.environ.get("MANA_API_ROOT") if start is None else None
    if env_root:
        return Path(env_root).expanduser().resolve()
    root = (start or DEFAULT_ROOT).resolve()
    for _ in range(4):
        if (root / ".mana").exists() or (root / "pyproject.toml").exists():
            return root
        if root.parent == root:
            break
        root = root.parent
    return (start or DEFAULT_ROOT).resolve()


def safe_read_json(path: Path) -> dict[str, Any] | list[Any] | None:
    """Read JSON or return None on any error."""
    try:
        if path.exists():
            return json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        pass
    return None


def load_taskboard_state(root: Path | None = None) -> dict[str, Any]:
    """Load taskboard state from SQLite workspace repository."""
    root = find_mana_root(root)
    service = WorkspaceService()
    repo = service.register_repository(root)
    workspace = service.workspace_for_repository(repo.repository_id)
    try:
        from mana_agent.persistence.workspace_repository import WorkspaceRepository
        from mana_agent.multi_agent.taskboard.store import serialize
        repo_db = WorkspaceRepository(workspace.workspace_id)
        tasks = repo_db.list_tasks()
        if tasks:
            return {
                "schema_version": 2,
                "tasks": {t.task_id: serialize(t) for t in tasks},
                "status": "ready",
                "root": str(root),
            }
    except Exception:
        pass
    path = workspace_dir(workspace.workspace_id) / "taskboard" / "state.json"
    data = safe_read_json(path)
    if isinstance(data, dict):
        return data
    return {"tasks": [], "status": "no-taskboard", "root": str(root)}


def load_recent_traces(root: Path | None = None, limit: int = 5) -> list[dict[str, Any]]:
    """Load recent trace entries (supports .json from TraceWriter + .jsonl from sessions/CLI).

    Most recent first. Graceful on parse errors.
    """
    root = find_mana_root(root)
    service = WorkspaceService()
    repo = service.register_repository(root)
    sessions = [item for item in service.store.list_sessions() if item.primary_repository_id == repo.repository_id]
    trace_dirs = [service.store.home / "sessions" / item.session_id / "traces" for item in sessions]
    traces_dir = next((item for item in trace_dirs if item.exists()), service.store.home / "traces")
    if not traces_dir.exists():
        return []
    # Support both formats produced by runtime
    json_files = sorted(traces_dir.glob("*.json"), reverse=True)
    jsonl_files = sorted(traces_dir.glob("*.jsonl"), reverse=True)
    files = (json_files + jsonl_files)[:limit]
    results: list[dict[str, Any]] = []
    for f in files:
        try:
            if f.suffix == ".json":
                obj = json.loads(f.read_text(encoding="utf-8"))
                obj["_file"] = f.name
                results.append(obj)
            else:
                # jsonl: take recent lines
                lines = f.read_text(encoding="utf-8").strip().splitlines()[-3:]
                for ln in lines:
                    if not ln.strip():
                        continue
                    obj = json.loads(ln)
                    obj["_file"] = f.name
                    results.append(obj)
        except Exception:
            continue
    return results[: limit * 3]


def list_analysis_artifacts(root: Path | None = None) -> list[dict[str, Any]]:
    """Discover real analysis/report artifacts under .mana/analyze, docs/analyze, .mana/reports."""
    root = find_mana_root(root)
    candidates = [
        repository_analysis_dir(repository_id_for_path(root)),
        root / "docs" / "analyze",
        repository_dir(repository_id_for_path(root)) / "reports",
    ]
    arts: list[dict[str, Any]] = []
    seen = set()
    for d in candidates:
        if not d.exists():
            continue
        for f in sorted(d.iterdir(), key=lambda p: p.stat().st_mtime if p.exists() else 0, reverse=True):
            if not f.is_file():
                continue
            if f.suffix.lower() not in {".md", ".json", ".html", ".txt"}:
                continue
            key = str(f)
            if key in seen:
                continue
            seen.add(key)
            arts.append({
                "path": str(f),
                "name": f.name,
                "type": f.suffix.lstrip(".").lower(),
                "size": f.stat().st_size if f.exists() else 0,
            })
            if len(arts) >= 30:
                break
    return arts


def submit_local_steering(conversation_id: str, *, root: Path, **fields: Any) -> dict[str, Any]:
    """Use the gateway already executing this session, without creating a worker."""
    gateway = _local_gateway_cache().get((str(root.resolve()), conversation_id))
    if gateway is None:
        raise RuntimeError("No active execution is owned by this local API runtime.")
    return gateway.submit_steering(session_id=conversation_id, **fields)


def run_local_chat(
    prompt: str,
    root: Path | None = None,
    k: int = 6,
    *,
    conversation_id: str = "",
    execution_id: str = "",
    user_message_id: str = "",
    event_sink: Any | None = None,
    attachments: list[dict[str, Any]] | None = None,
    **_: Any,
) -> dict[str, Any]:
    """Run one model-routed gateway turn with the shared live event sink."""
    root = find_mana_root(root)
    prompt = (prompt or "").strip()
    if not prompt and not attachments:
        return {"answer": "", "mode": "empty"}

    def _emit(event_type: str, title: str, **kwargs: Any) -> None:
        if callable(event_sink):
            event_sink(event_type, title, **kwargs)

    from mana_agent.config.inference_provider import ProviderConfigurationError, resolve_inference_connection
    from mana_agent.config.settings import Settings
    from mana_agent.config.user_config import resolve_local_user_id
    from mana_agent.gateway import AgentChatGateway

    settings = Settings()
    try:
        resolve_inference_connection(settings)
    except ProviderConfigurationError as exc:
        message = str(exc)
        _emit("error", "Inference configuration required", message=message, status="failed")
        raise RuntimeError(message) from None

    cache_key = (str(root.resolve()), str(conversation_id or "local-api-default"))
    gw = _local_gateway_cache().get(cache_key)
    forwarder = _LOCAL_EVENT_FORWARDERS.get(cache_key)
    if gw is None:
        forwarder = _ConversationEventForwarder()
        gw = AgentChatGateway(
            root,
            coding_agent=True,
            agent_tools=True,
            session_id=conversation_id,
            memory_user_id=resolve_local_user_id(settings),
            event_sink=forwarder,
        )
        _local_gateway_cache()[cache_key] = gw
        _LOCAL_EVENT_FORWARDERS[cache_key] = forwarder
    if forwarder is None:
        raise RuntimeError("Local API gateway event forwarder is unavailable.")
    forwarder.target = _emit

    idx_dir = repository_index_dir(repository_id_for_path(root))
    gw.set_index_dirs(index_dir=idx_dir)
    sid = gw.create_session(frontend="local_api", session_id=conversation_id)
    turn = gw.process_turn(
        sid,
        prompt,
        index_dir=str(idx_dir),
        event_sink=_emit,
        turn_id=execution_id,
        user_message_id=user_message_id,
        attachments=attachments,
    )
    answer = str(getattr(turn, "answer", "") or "").strip()
    if getattr(turn, "error", None):
        raise RuntimeError(answer or str(turn.error))
    if not answer:
        raise RuntimeError("Model decision completed without an assistant response.")
    return {
        "answer": answer,
        "mode": str(getattr(turn, "mode", "") or "gateway"),
        "sources": list(getattr(turn, "sources", []) or [])[:5],
        "warnings": list(getattr(turn, "warnings", []) or []),
        "root": str(root),
        "conversation_id": conversation_id,
        "execution_id": execution_id,
    }



atexit.register(_close_all_local_chat_sessions)
