"""Explicit composition of trusted providers and their public tool metadata."""

from __future__ import annotations

from dataclasses import replace
from functools import lru_cache

from .registry import ToolRegistration, ToolRegistry, ToolSnapshot


def _from_contract(contract, *, provider: str, surfaces: tuple[str, ...],
                   effect: str = "external", approval: str = "existing_policy") -> ToolRegistration:
    return ToolRegistration(
        name=contract.name, lane_capabilities=(provider,), description=contract.description, provider=provider, category=provider,
        capability=provider, effect=effect, schema=contract.input_schema, output=contract.output_schema,
        error=contract.error_format, approval=approval, surfaces=frozenset(surfaces),
        safety_rules=tuple(contract.safety_rules), examples=tuple(contract.examples),
    )


def _coding_projections(item: ToolRegistration, chat_inputs) -> ToolRegistration:
    from .registry import tool_key

    name = tool_key(item.name)
    projections = [("chat", chat_inputs[name])] if name in chat_inputs else []
    legacy_fields = {
        "apply_patch": {"path": {"type": ["string", "null"]}, "content_hashes": {"type": "object"}},
        "git_generic": {"argv": {"type": "array", "items": {"type": "string"}}, "cwd": {"type": "string"}},
    }.get(name)
    if legacy_fields is not None:
        def work_queue_schema():
            schema = item.input_schema()
            schema["properties"].update(legacy_fields)
            return schema
        projections.append(("work_queue", work_queue_schema))
    return replace(item, projections=tuple(projections)) if projections else item


@lru_cache(maxsize=1)
def builtin_tools() -> ToolSnapshot:
    """Shared first-party metadata. Dynamic bindings are composed by the host per scope."""
    from mana_agent.api_manager.runtime_tools import TOOL_REGISTRATIONS as api
    from mana_agent.automations.runtime_tools import TOOL_REGISTRATIONS as automation
    from mana_agent.canvas.runtime_tools import TOOL_REGISTRATIONS as canvas
    from mana_agent.connectors.browser.contracts import browser_tool_registrations
    from mana_agent.connectors.email.tools.contracts import email_tool_contracts
    from mana_agent.integrations.computer_control.tool_contracts import computer_tool_contracts
    from mana_agent.media.models import MediaOperationDecision
    from mana_agent.media.runtime_tools import TOOL_REGISTRATIONS as media
    from mana_agent.server.models import ServerActionDecision
    from mana_agent.teach.tool_contracts import teach_tool_contracts
    from mana_agent.tools.chat_contracts import CHAT_INPUTS, CHAT_ONLY_TOOLS
    from mana_agent.tools.contracts import coding_tool_registrations, server_tool_contracts
    from mana_agent.tools.taskboard_tools import taskboard_tool_registrations
    from mana_agent.context_cost.capabilities import capability_tool_registrations
    from mana_agent.coding.adaptive import verification_registration
    from mana_agent.coding.supervision import coding_followup_registration
    from mana_agent.coding.evidence_tools import CodingEvidenceTools
    from mana_agent.repository_evidence.context_tools import evidence_context_registrations
    from .routing_tools import protocol_tool_registrations, routing_tool_registrations

    email_read = {"email_accounts_list", "email_search", "email_read", "email_thread_read"}
    return ToolRegistry((
        *(_coding_projections(item, CHAT_INPUTS) for item in coding_tool_registrations()),
        *CHAT_ONLY_TOOLS,
        *api, *automation, *canvas,
        *(replace(item, projections=(("domain", MediaOperationDecision),)) for item in media),
        *taskboard_tool_registrations(),
        *capability_tool_registrations(), verification_registration(), coding_followup_registration(),
        *(CodingEvidenceTools.registration(name) for name in CodingEvidenceTools.definitions),
        *evidence_context_registrations(),
        *routing_tool_registrations(), *protocol_tool_registrations(),
        *browser_tool_registrations(),
        *(_from_contract(item, provider="computer", surfaces=("chat_catalog",))
          for item in computer_tool_contracts()),
        *(_from_contract(item, provider="teach", surfaces=("chat_catalog",))
          for item in teach_tool_contracts()),
        *(_from_contract(item, provider="email",
                         surfaces=("coding", "chat_catalog", "route") if item.name in email_read else ("coding",),
                         effect="read_only" if item.name in email_read else "external")
          for item in email_tool_contracts()),
        *(replace(_from_contract(item, provider="server", surfaces=("chat_catalog",), effect=item.effect),
                  projections=(("domain", ServerActionDecision),)) for item in server_tool_contracts()),
    )).snapshot()


def availability(definition: ToolRegistration, *, settings=None) -> tuple[bool, str]:
    if settings is None:
        from mana_agent.config.user_config import get_setting

        settings = get_setting

    setting = {
        "browser": "MANA_BROWSER_ENABLED",
        "canvas": "MANA_CANVAS_ENABLED",
    }.get(definition.provider)
    setting = {"web_search": "MANA_SEARCH_ENABLE_WEB",
               "github_search": "MANA_SEARCH_ENABLE_GITHUB"}.get(definition.name, setting)
    if setting and not bool(settings(setting, True)):
        return False, "Disabled in settings"
    if definition.provider == "computer":
        computer = settings("computer_control", {})
        enabled = isinstance(computer, dict) and computer.get("enabled", False)
        if not enabled and not settings("MANA_COMPUTER_CONTROL_ENABLED", False):
            return False, "Computer control is disabled"
    if definition.provider == "teach":
        teach = settings("teach", {})
        if isinstance(teach, dict) and not teach.get("enabled", True):
            return False, "Teach Mode is disabled"
    return True, ""


def described_tools(*, surface: str):
    from mana_agent.config.user_config import load_effective_settings

    settings = load_effective_settings(include_env=False)
    for definition in builtin_tools().list(surface=surface):
        available, reason = availability(definition, settings=settings.get)
        yield definition, available, reason


def public_tool_rows() -> list[dict]:
    return [{**item.describe(), "available": available, "unavailability_reason": reason}
            for item, available, reason in described_tools(surface="chat_catalog")]
