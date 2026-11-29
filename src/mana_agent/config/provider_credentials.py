"""Provider keys stored by the operating system for local frontends."""

from __future__ import annotations

from hashlib import sha256

from mana_agent.config.provider_registry import PROVIDERS
from mana_agent.workspaces.paths import mana_home
from mana_agent.workspaces.store import atomic_write_json

KEY_NAMES = frozenset(provider.api_key_env for provider in PROVIDERS.all())
APPROVED_BACKENDS = frozenset({
    "keyring.backends.macOS",
    "keyring.backends.Windows",
    "keyring.backends.SecretService",
    "keyring.backends.kwallet",
})


class CredentialStoreUnavailable(RuntimeError):
    """There is no available OS credential backend for this user."""


def _marker(name: str):
    if name not in KEY_NAMES:
        raise ValueError("Unknown provider credential")
    return mana_home() / "runtime" / "provider-keyring" / f"{name}.json"


def managed_key_names() -> frozenset[str]:
    return frozenset(name for name in KEY_NAMES if _marker(name).is_file())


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
    if not value or len(value) > 4096 or any(ord(char) < 32 for char in value):
        raise ValueError("Enter a valid provider key")
    backend = _backend()
    try:
        backend.set_password(_service(), name, value)
    except Exception as exc:
        raise CredentialStoreUnavailable("Could not save the key in the operating system credential store.") from exc
    atomic_write_json(marker, {"schema": 1})


def remove_key(name: str) -> None:
    marker = _marker(name)
    backend = _backend()
    try:
        if backend.get_password(_service(), name):
            backend.delete_password(_service(), name)
    except Exception as exc:
        raise CredentialStoreUnavailable("Could not remove the key from the operating system credential store.") from exc
    marker.unlink(missing_ok=True)


def read_keys() -> dict[str, str]:
    selected = managed_key_names()
    if not selected:
        return {}
    try:
        backend = _backend()
    except CredentialStoreUnavailable:
        return {}
    keys = {}
    for name in selected:
        try:
            value = backend.get_password(_service(), name)
        except Exception:
            continue
        if isinstance(value, str) and value:
            keys[name] = value
    return keys
