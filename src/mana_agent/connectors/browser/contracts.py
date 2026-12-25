"""Browser tool contracts shared by chat, routing, and policy."""

from __future__ import annotations

from typing import Any

from pydantic import BaseModel, ConfigDict, Field

from mana_agent.connectors.browser.models import BrowserRisk
from mana_agent.tool_runtime.registry import ToolRegistration
from mana_agent.tools.contracts import ToolContract


class _Session(BaseModel):
    model_config = ConfigDict(extra="forbid")

    session_id: str = Field(min_length=1)
class _Open(_Session): url: str; profile_name: str | None = None
class _Inspect(_Session): tab_id: str | None = None
class _Act(_Inspect): target: str = ""; value: Any = None; observed_page_version: int | None = None; expected_origin: str | None = None; risk: BrowserRisk; reason: str = Field(min_length=1, max_length=600); confirmation_required: bool = False; approval_token: str | None = None; timeout_ms: int | None = None
class _Screenshot(_Inspect): full_page: bool = True
class _Upload(_Session): ref: str; path: str; observed_page_version: int; tab_id: str | None = None
class _Switch(_Session): tab_id: str
class _CheckLinks(_Inspect): max_links: int = Field(default=50, ge=1, le=100)


BROWSER_ACTIONS = ("click", "type", "select", "scroll", "wait", "download", "back")


def browser_tool_registrations() -> tuple[ToolRegistration, ...]:
    safety = ["Execute only after a validated model decision selects this exact tool and arguments.", "Never bypass CAPTCHA, MFA, access restrictions, or security controls.", "Sensitive and irreversible terminal actions require an exact-action approval token.", "Do not expose credentials, cookies, or sensitive form values in results or traces."]
    operations = (
        ("browser_open", "Open an HTTP(S) page in an isolated browser session.", _Open, "read_only"),
        ("browser_inspect", "Inspect current page text, accessibility semantics, forms, controls, links, and refs.", _Inspect, "read_only"),
        *((f"browser_{name}", f"Perform the model-selected {name} action using current page evidence.",
           _Act, "read_only" if name in {"scroll", "wait"} else "external") for name in BROWSER_ACTIONS),
        ("browser_screenshot", "Capture the current page to the private session artifact directory.", _Screenshot, "external"),
        ("browser_upload", "Upload an allowed local file using a current file input ref.", _Upload, "external"),
        ("browser_check_links", "Validate rendered HTTP(S) links without navigating the active page.", _CheckLinks, "read_only"),
        ("browser_tabs", "List tabs and popups in the selected session.", _Session, "read_only"),
        ("browser_switch_tab", "Switch to a selected tab id.", _Switch, "read_only"),
        ("browser_close", "Close and clean the selected browser session.", _Session, "read_only"),
    )
    return tuple(ToolRegistration(
        name, description, "browser", "browser", "browser", effect, schema,
        output={"type": "object", "properties": {"ok": {"type": "boolean"}}},
        error={"type": "object", "required": ["ok", "error_code", "message"]},
        projections=(("research", {"type": "object", "required": ["url"],
                                   "properties": {"url": {"type": "string"}}, "additionalProperties": False}),)
        if name == "browser_inspect" else (),
        lane_capabilities=("browser",), surfaces=frozenset({"chat_catalog", "route"}),
        safety_rules=tuple(safety),
    ) for name, description, schema, effect in operations)


def browser_tool_contracts() -> list[ToolContract]:
    from mana_agent.tool_runtime.providers import builtin_tools

    return [item.contract() for item in builtin_tools().list(provider="browser") if "route" in item.surfaces]
