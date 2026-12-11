"""Allowlisted integration credentials stored by the operating system."""

from __future__ import annotations

from hashlib import sha256
import json
import re

from mana_agent.config.file_lock import config_lock
from mana_agent.config.provider_registry import PROVIDERS
from mana_agent.workspaces.paths import mana_home
from mana_agent.workspaces.store import atomic_write_json

KEY_NAMES = frozenset(provider.api_key_env for provider in PROVIDERS.all())
SERVICE_KEYS = frozenset({"MANA_GITHUB_TOKEN", "MANA_WEB_SEARCH_API_KEY", "MANA_API_TOKEN"})
_NAMED_KEY = re.compile(
    r"(?:external\.[A-Za-z0-9_-]{1,64}|mcp\.[A-Za-z0-9_-]{1,100}\.(?:token|[a-f0-9]{32}))"
)
APPROVED_BACKENDS = frozenset({
    "keyring.backends.macOS",
    "keyring.backends.Windows",
    "keyring.backends.SecretService",
    "keyring.backends.kwallet",
})


class CredentialStoreUnavailable(RuntimeError):
    """There is no available OS credential backend for this user."""


def _marker(name: str):
    if name not in KEY_NAMES | SERVICE_KEYS and not _NAMED_KEY.fullmatch(name):
        raise ValueError("Unknown integration credential")
    return mana_home() / "runtime" / "provider-keyring" / f"{name}.json"


def managed_key_names() -> frozenset[str]:
    return frozenset(name for name in (KEY_NAMES | SERVICE_KEYS) - {"MANA_API_TOKEN"}
                     if _marker(name).is_file())


def external_key_names() -> list[str]:
    return sorted(path.stem for path in _marker("MANA_API_TOKEN").parent.glob("external.*.json")
                  if _NAMED_KEY.fullmatch(path.stem))


def mcp_key_names(server_id: str) -> list[str]:
    parent = _marker(f"mcp.{server_id}.token").parent
    return sorted(path.stem for path in parent.glob(f"mcp.{server_id}.*.json")
                  if _NAMED_KEY.fullmatch(path.stem) and not path.stem.endswith(".token"))


def key_state(name: str) -> str:
    marker = _marker(name)
    try:
        data = json.loads(marker.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return "absent"
    except (OSError, ValueError):
        return "unavailable"
    if not isinstance(data, dict) or data.get("schema") != 1:
        return "unavailable"
    state = data.get("state", "active")
    return state if state in ("active", "revoked") else "unavailable"


def _backend():
    try:
        import keyring

        configured = keyring.get_keyring()
        candidates = getattr(configured, "backends", (configured,))
        for backend in candidates:
            if type(backend).__module__ in APPROVED_BACKENDS and backend.priority > 0:
                return backend
    except Exception as exc:
        raise CredentialStoreUnavailable("The operating system credential store is unavailable.") from exc
    raise CredentialStoreUnavailable("Unlock or configure your operating system credential store.")


def _service() -> str:
    installation = sha256(str(mana_home()).encode("utf-8")).hexdigest()[:20]
    return f"mana-agent.providers.{installation}"


def set_key(name: str, value: str) -> None:
    marker = _marker(name)
    # Named API Manager credentials can intentionally hold multiple header values.
    allowed = "\n" if name.startswith("external.") else ""
    if not value.strip() or len(value) > 4096 or any(
        (ord(char) < 32 or ord(char) == 127) and char not in allowed for char in value
    ):
        raise ValueError("Enter a valid credential.")
    with config_lock(marker):
        backend = _backend()
        try:
            previous = backend.get_password(_service(), name)
            backend.set_password(_service(), name, value)
            try:
                if backend.get_password(_service(), name) != value:
                    raise OSError("Credential could not be verified")
                atomic_write_json(marker, {"schema": 1})
            except Exception:
                if previous is None:
                    backend.delete_password(_service(), name)
                else:
                    backend.set_password(_service(), name, previous)
                raise
        except Exception:
            raise CredentialStoreUnavailable("Could not save the credential in the operating system credential store.") from None


def remove_key(name: str, *, revoke: bool = False) -> None:
    marker = _marker(name)
    with config_lock(marker):
        if revoke:
            atomic_write_json(marker, {"schema": 1, "state": "revoked"})
        elif not marker.is_file():
            return
        backend = _backend()
        try:
            if backend.get_password(_service(), name):
                backend.delete_password(_service(), name)
        except Exception:
            raise CredentialStoreUnavailable("Could not remove the credential from the operating system credential store.") from None
        if not revoke:
            marker.unlink(missing_ok=True)


def read_key(name: str) -> str:
    state = key_state(name)
    if state in ("absent", "revoked"):
        return ""
    if state != "active":
        raise CredentialStoreUnavailable("Credential metadata is unavailable.")
    try:
        value = _backend().get_password(_service(), name)
    except Exception:
        raise CredentialStoreUnavailable("The operating system credential is unavailable.") from None
    if not value:
        raise CredentialStoreUnavailable("The operating system credential is unavailable.")
    return str(value)


def read_keys() -> dict[str, str]:
    keys = {}
    for name in managed_key_names():
        try:
            keys[name] = read_key(name)
        except CredentialStoreUnavailable:
            # An inaccessible managed key must not reactivate a legacy value.
            keys[name] = ""
    return keys
