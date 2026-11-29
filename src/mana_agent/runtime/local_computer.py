"""Desktop Computer Control settings and session-bound policy approvals."""

from __future__ import annotations

import asyncio

from mana_agent.config.user_config import save_user_config
from mana_agent.integrations.computer_control.config import ComputerControlSettings
from mana_agent.integrations.computer_control.discovery import select_provider
from mana_agent.integrations.computer_control.models import PermissionDecision
from mana_agent.integrations.computer_control.service import (
    default_computer_control_service,
    reset_default_computer_control_service,
)
from mana_agent.runtime.protocol import ComputerApproval, ComputerConfiguration
from mana_agent.utils.path_safety import parse_absolute_allowed_paths


def inspect_computer(session: str) -> dict:
    settings = ComputerControlSettings.load()
    service = default_computer_control_service()
    capabilities = asyncio.run(select_provider(settings).discover_capabilities()) if settings.enabled else None
    return {
        "settings": settings.model_dump(mode="json", include=set(ComputerConfiguration.model_fields)),
        "capabilities": capabilities.model_dump(mode="json") if capabilities else None,
        "permissions": service.pending_permissions(session_id=session),
        "confirmations": service.pending_confirmations(session_id=session),
    }


def configure_computer(params: ComputerConfiguration) -> None:
    service = default_computer_control_service()
    if service.pending_permissions() or service.pending_confirmations():
        raise ValueError("Resolve pending computer-control requests before changing policy.")
    values = ComputerControlSettings.load().model_dump()
    values.update(params.model_dump(exclude={"allowed_paths"}))
    values["allowed_paths"] = parse_absolute_allowed_paths(params.allowed_paths)
    updated = ComputerControlSettings.model_validate(values)
    save_user_config({"MANA_COMPUTER_CONTROL_ENABLED": updated.enabled,
                      "computer_control": updated.model_dump(mode="json")})
    reset_default_computer_control_service()


def approve_computer(params: ComputerApproval) -> dict:
    service = default_computer_control_service()
    if params.decision == "confirm":
        pending = service.pending_confirmations(session_id=params.session)
        if not any(row["confirmation_request_id"] == params.request for row in pending):
            raise ValueError("This confirmation does not belong to the selected session.")
        result = asyncio.run(service.approve_and_execute(params.request, client_type="desktop", explicitly_confirmed=True))
    else:
        pending = service.pending_permissions(session_id=params.session)
        if not any(row["permission_request_id"] == params.request for row in pending):
            raise ValueError("This permission request does not belong to the selected session.")
        if params.decision == "deny":
            service.deny_permission_request(params.request, client_type="desktop")
            return {"message": "Permission denied."}
        decisions = {
            "allow_once": PermissionDecision.ALLOW_ONCE,
            "allow_session": PermissionDecision.ALLOW_SESSION,
            "always_allow": PermissionDecision.ALWAYS_ALLOW,
        }
        result = asyncio.run(service.approve_permission_and_execute(
            params.request, decision=decisions[params.decision], client_type="desktop",
        ))
    return {"message": result.message}
