"""Scoped local projections of project data owned by existing Python services."""

from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path
from typing import Any


def _row(identity: str, title: str, summary: str, **details: Any) -> dict:
    return {"id": identity, "title": title, "summary": summary, "details": details}


def execution_view(repository_id: str, session_id: str) -> list[dict]:
    from mana_agent.chat.activity import safe_text
    from mana_agent.config.settings import mana_home
    from mana_agent.execution_supervisor.models import TERMINAL_STATES
    from mana_agent.execution_supervisor.store import LocalExecutionStore

    store = LocalExecutionStore(mana_home() / "execution")
    tasks = [task for task in store.list_tasks()
             if task.repository_id == repository_id and task.session_id == session_id]
    tasks.sort(key=lambda task: (task.state not in TERMINAL_STATES, task.updated_at), reverse=True)
    now = datetime.now(timezone.utc)
    rows = []
    for task in tasks[:30]:
        attempts = []
        for attempt_id in task.attempt_ids[-5:]:
            attempt = store.get_attempt(attempt_id)
            if attempt and attempt.task_id == task.task_id:
                attempts.append({"id": attempt.attempt_id, "number": attempt.number, "state": attempt.state})
        result = store.get_result(task.result_id) if task.result_id else None
        files = result.payload.get("changed_files") if result and result.task_id == task.task_id else None
        end = task.finished_at or task.task_completed_at or (now if task.state not in TERMINAL_STATES else task.updated_at)
        rows.append({
            "id": task.task_id,
            "agent": safe_text(task.assigned_agent.removeprefix("lane:"), 100),
            "state": task.state.value,
            "verification": task.verification_status.value,
            "waiting": task.waiting_reason,
            "blocker": safe_text(task.failure_reason or task.recovery_reason, 300),
            "duration_ms": max(0, int((end - task.started_at).total_seconds() * 1000)) if task.started_at else None,
            "tokens": task.token_usage,
            "estimated_cost": task.estimated_cost if task.estimated_cost_known else None,
            "actual_cost": task.actual_cost if task.actual_cost_known else None,
            "files": [safe_text(path, 350) for path in files[:40] if isinstance(path, str)] if isinstance(files, list) else [],
            "attempts": attempts,
        })
    return rows


def evidence(root: Path, repository_id: str, query: str) -> list[dict]:
    from mana_agent.multi_agent.taskboard.store import JsonStateStore
    from mana_agent.repository_evidence.models import EvidenceQuery
    from mana_agent.repository_evidence.service import RepositoryEvidenceBoard

    store = JsonStateStore(root)
    board = RepositoryEvidenceBoard(db=store.db, repository_id=repository_id, root=root)
    result = board.query(EvidenceQuery(query=query))
    return [
        _row(row["evidence_id"], row.get("claim", row["evidence_id"]), row.get("validation", ""),
             freshness=row.get("freshness"), sources=row.get("sources", []), revision=row["revision"])
        for row in result["records"]
    ]


def memory(root: Path, repository_id: str, query: str) -> list[dict]:
    from mana_agent.config.user_config import load_effective_settings, resolve_local_user_id
    from mana_agent.memory import CapsuleReadRequest, CapsuleScope, CapsuleService, CapsuleTaskContext, MemoryPrincipal
    from mana_agent.memory.config import CapsuleConfig

    settings = load_effective_settings()
    config = CapsuleConfig.load(settings)
    if not config.enabled:
        return []
    actor = resolve_local_user_id()
    task = f"desktop-{repository_id}"
    principal = MemoryPrincipal(user_id=actor, project_id=repository_id, task_id=task, agent_id="desktop:local",
                                capabilities=frozenset({"memory.capsule.read.project", "memory.capsule.read.user"}))
    context = CapsuleTaskContext(user_id=actor, organisation_id=None, project_id=repository_id,
                                 team_ids=frozenset(), task_id=task, agent_id="desktop:local")
    service = CapsuleService(root, config=config, provider=str(settings.get("MANA_MEMORY_PROVIDER") or "mana"))
    rows = service.query_capsules(CapsuleReadRequest(
        principal=principal, task_context=context, query=query,
        allowed_scopes=frozenset({CapsuleScope.PROJECT, CapsuleScope.USER}),
    ))
    return [
        _row(entry.capsule_id, entry.title, entry.summary, scope=entry.scope.value, trust=entry.trust_state.value,
             revision=entry.revision, content=entry.content)
        for entry in rows
    ]


def automations(root: Path, repository_id: str, _query: str) -> list[dict]:
    from mana_agent.automations.service import AutomationService

    return [
        _row(item.id, item.name, item.description, enabled=item.enabled, trigger=item.trigger.type,
             next_run=item.next_run_at, last_run=item.last_run_at, runtime=item.target_runtime)
        for item in AutomationService(root).list() if item.repository_id == repository_id
    ][:100]


def observability(root: Path, _repository_id: str, _query: str) -> list[dict]:
    from mana_agent.observability.service import ObservabilityStore

    store = ObservabilityStore(root)
    return [
        _row("overview", "Execution traces", "", **store.overview()),
        _row("health", "Trace store health", "", **store.health()),
    ]


def connectors(_root: Path, _repository_id: str, _query: str) -> list[dict]:
    from mana_agent.connectors.service import ConnectorService

    return [
        _row(str(row.get("account_id") or row["name"]), row["name"], row.get("health_state", "unknown"),
             state=row.get("state"), configured=row.get("configured"), transport=row.get("transport"))
        for row in ConnectorService().list()
    ][:100]


def fleet(_root: Path, _repository_id: str, _query: str) -> list[dict]:
    from mana_agent.config.settings import Settings
    from mana_agent.fleet import FleetConfig, FleetRegistry, FleetStore
    from mana_agent.fleet.health import effective_status

    config = FleetConfig.from_settings(Settings())
    registry = FleetRegistry(FleetStore(config.root), config)
    return [
        _row(row.worker_id, row.display_name or row.worker_id,
             effective_status(row, heartbeat_timeout_seconds=config.heartbeat_timeout_seconds,
                              capability_ttl_seconds=config.capability_ttl_seconds).value,
             updated=row.updated_at, platform=row.capabilities.platform, architecture=row.capabilities.architecture)
        for row in registry.list()
    ][:100]


def processes(_root: Path, repository_id: str, _query: str) -> list[dict]:
    from mana_agent.background import BackgroundProcessManager

    return [
        _row(item.process_id, item.process_type, item.state, command=item.command_identifier,
             started=item.started_at, restarts=item.restart_count, error=item.last_error_summary)
        for item in BackgroundProcessManager().list() if item.repository_id == repository_id
    ][:100]


def reports(_root: Path, repository_id: str, _query: str) -> list[dict]:
    from mana_agent.chat.activity import safe_text
    from mana_agent.workspaces.paths import repository_analysis_dir

    directory = repository_analysis_dir(repository_id)
    if not directory.is_dir():
        return []
    rows = []
    for item in sorted(directory.iterdir()):
        if len(rows) >= 30:
            break
        if item.suffix.lower() not in {".md", ".json"} or not item.is_file() or item.is_symlink():
            continue
        with item.open(encoding="utf-8", errors="replace") as handle:
            text = handle.read(10_000)
        rows.append(_row(item.name, item.name, "", content=safe_text(text, 10_000)))
    return rows


def skills(_root: Path, _repository_id: str, _query: str) -> list[dict]:
    from hashlib import sha256
    from mana_agent.builtin_skills.skill_creator import ProposalStorage

    storage = ProposalStorage()
    rows = []
    for item in storage.list()[:100]:
        _, _, _, report, markdown = storage.load(item.proposal_id)
        rows.append(_row(item.proposal_id, item.display_name, item.description,
                         status=item.status, scope="Installation affects all workspaces",
                         confidence=item.confidence, risk=item.risk.get("level"),
                         digest=sha256(markdown.encode()).hexdigest(), markdown=markdown,
                         validation=report.model_dump(mode="json"),
                         required_tools=item.required_tools, required_permissions=item.required_permissions))
    return rows



VIEWS = {view.__name__: view for view in (
    evidence, memory, automations, observability, connectors, fleet, processes, reports, skills,
)}
