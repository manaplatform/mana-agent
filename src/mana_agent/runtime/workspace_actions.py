"""User-selected desktop operations through the existing workspace services."""

from __future__ import annotations

import getpass
from hashlib import sha256
from pathlib import Path

from mana_agent.runtime.protocol import ProjectAction, Session


def _automation(root: Path, params: ProjectAction) -> dict:
    from mana_agent.automations.service import AutomationService

    service = AutomationService(root)
    item = service.get(params.target)
    if item.repository_id != params.project:
        raise ValueError("The automation does not belong to this project.")
    if params.operation == "automation.delete":
        service.delete(item.id)
        return {"message": f"Deleted {item.name}."}
    result = service.execute(item.id)
    return {"message": str(result.get("summary") or result.get("status") or "Automation execution recorded.")}


def _process(params: ProjectAction) -> dict:
    from mana_agent.background import BackgroundProcessManager

    manager = BackgroundProcessManager()
    item = next((record for record in manager.list() if record.process_id == params.target), None)
    if not item or item.repository_id != params.project:
        raise ValueError("The process does not belong to this project.")
    if params.operation == "process.stop":
        manager.stop(item.process_id)
    else:
        manager.restart(item.process_id)
    return {"message": "Process operation completed."}


def _skill(params: ProjectAction) -> dict:
    from mana_agent.builtin_skills.skill_creator import ProposalStorage, SkillCreator

    storage = ProposalStorage()
    _, _, _, _, markdown = storage.load(params.target)
    if sha256(markdown.encode()).hexdigest() != params.digest:
        raise ValueError("The proposal changed. Review its latest content.")
    if params.text and params.text != markdown:
        SkillCreator(storage=storage).edit(params.target, markdown=params.text)
    installed = storage.install(params.target, approved=True)
    return {"message": f"Installed skill {installed.name}."}


def _report(root: Path, params: ProjectAction) -> dict:
    from mana_agent.services.project_analyze_service import ProjectAnalyzeOptions, ProjectAnalyzeService
    from mana_agent.workspaces.paths import repository_analysis_dir

    depth = params.target or "normal"
    if depth not in {"quick", "normal", "full"}:
        raise ValueError("Select an analysis depth.")
    result = ProjectAnalyzeService().run(
        root, repository_analysis_dir(params.project), options=ProjectAnalyzeOptions(depth=depth, output_format="both"),
    )
    return {"message": f"Analysis written with {len(result.artifacts)} artifacts."}


def apply_project_action(root: Path, params: ProjectAction) -> dict:
    topic = params.operation.split(".", 1)[0]
    if topic == "automation":
        return _automation(root, params)
    if topic == "process":
        return _process(params)
    if topic == "skill":
        return _skill(params)
    return _report(root, params)


def assigned_inbox(root: Path, params: Session, *, service=None):
    from mana_agent.config.user_config import resolve_local_user_id
    from mana_agent.human_inbox import InboxQuery, default_human_inbox_service
    from mana_agent.multi_agent.taskboard.store import JsonStateStore

    service = service or default_human_inbox_service()
    tasks = JsonStateStore(root).repository
    selected = {}
    for actor in {getpass.getuser(), resolve_local_user_id()}:
        for row in service.list(InboxQuery(), actor_id=actor):
            task = tasks.get_task_or_none(row.task_id)
            if task and task.session_id == params.session:
                selected.setdefault(row.inbox_item_id, (row, actor))
    return list(selected.values())[:100]
