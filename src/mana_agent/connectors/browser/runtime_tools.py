from __future__ import annotations
import json
from typing import Any
from mana_agent.llm.tools import ToolBinding
from mana_agent.connectors.browser.contracts import (
    BROWSER_ACTIONS, _Act, _CheckLinks, _Inspect, _Open, _Screenshot, _Session, _Switch, _Upload,
)
from mana_agent.connectors.browser.models import BrowserActionDecision, BrowserRisk
from mana_agent.connectors.browser.session import BrowserConnectorError, default_browser_manager

def _result(call):
    try: return json.dumps(call(), ensure_ascii=False, default=str)
    except BrowserConnectorError as exc: return json.dumps({"ok": False, "error_code": exc.code, "message": str(exc)})
    except Exception as exc: return json.dumps({"ok": False, "error_code": "browser_error", "message": str(exc)})


def action_metadata(tool_name: str, arguments: dict[str, Any], metadata: dict[str, Any] | None) -> dict[str, Any] | None:
    """Classify only a validated model-declared read-only browser action."""
    action = str(tool_name).removeprefix("browser_")
    try:
        decision = BrowserActionDecision(
            session_id=str(arguments["session_id"]),
            action=action,
            tab_id=arguments.get("tab_id"),
            target=arguments.get("target"),
            arguments={"value": arguments.get("value")},
            observed_page_version=arguments.get("observed_page_version"),
            expected_origin=arguments.get("expected_origin"),
            risk=arguments["risk"],
            confirmation_required=bool(arguments.get("confirmation_required", False)),
            reason=str(arguments["reason"]),
        )
    except (KeyError, TypeError, ValueError) as exc:
        raise ValueError(
            "Browser action requires a valid explicit BrowserActionDecision."
        ) from exc
    if decision.action == "click" and decision.risk is BrowserRisk.READ_ONLY:
        return {**(metadata or {}), "read_only": True, "side_effecting": False}
    return metadata

def build_browser_tools() -> list[Any]:
    manager = default_browser_manager()
    def open_page(**kw): return _result(lambda: manager.open(**_Open.model_validate(kw).model_dump()))
    def inspect(**kw): return _result(lambda: manager.inspect(**_Inspect.model_validate(kw).model_dump()))
    def action(name, kw):
        payload = _Act.model_validate(kw).model_dump()
        payload.pop("reason")
        return _result(lambda: manager.act(action=name, **payload))
    def screenshot(**kw): return _result(lambda: manager.screenshot(**_Screenshot.model_validate(kw).model_dump()))
    def upload(**kw): return _result(lambda: manager.upload(**_Upload.model_validate(kw).model_dump()))
    def tabs(**kw): return _result(lambda: manager.tabs(**_Session.model_validate(kw).model_dump()))
    def switch(**kw): return _result(lambda: manager.switch_tab(**_Switch.model_validate(kw).model_dump()))
    def check_links(**kw): return _result(lambda: manager.check_links(**_CheckLinks.model_validate(kw).model_dump()))
    def close(**kw): return _result(lambda: manager.close(**_Session.model_validate(kw).model_dump()))
    handlers = {
        "browser_open": open_page,
        "browser_inspect": inspect,
        "browser_screenshot": screenshot,
        "browser_upload": upload,
        "browser_check_links": check_links,
        "browser_tabs": tabs,
        "browser_switch_tab": switch,
        "browser_close": close,
        **{f"browser_{name}": lambda _name=name, **kw: action(_name, kw) for name in BROWSER_ACTIONS},
    }
    from mana_agent.tool_runtime.providers import builtin_tools

    return [
        ToolBinding.registered(name=name, func=handler, definition=item,
                               metadata={"read_only": True, "side_effecting": False} if item.effect == "read_only" else None)
        for name, handler in handlers.items() if (item := builtin_tools().resolve(name)) is not None
    ]
