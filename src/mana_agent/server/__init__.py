"""Production server-management contracts built on Mana's SSH fabric."""

from importlib import import_module
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from .executor import ServerApprovalRequired, ServerDecisionError, ServerExecutor
    from .models import RemoteCommandResult, ServerActionDecision, ServerDefinition
    from .registry import ServerRegistry
    from .service import ServerManagementService


_EXPORT_MODULES = {
    "RemoteCommandResult": "models",
    "ServerActionDecision": "models",
    "ServerApprovalRequired": "executor",
    "ServerDecisionError": "executor",
    "ServerDefinition": "models",
    "ServerExecutor": "executor",
    "ServerManagementService": "service",
    "ServerRegistry": "registry",
}
__all__ = list(_EXPORT_MODULES)


def __getattr__(name: str):
    module = _EXPORT_MODULES.get(name)
    if module is None:
        raise AttributeError(name)
    value = getattr(import_module(f".{module}", __name__), name)
    globals()[name] = value
    return value
