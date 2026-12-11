"""Shared authorization for Mana-Agent API routes with a bearer-token gate."""

from __future__ import annotations

import hmac
import os

from mana_agent.api.exceptions import ManaApiError
from mana_agent.config.provider_credentials import CredentialStoreUnavailable, key_state, read_key

API_KEY = "MANA_API_TOKEN"


def api_token_authorized(authorization: str | None, *, legacy_query: str | None = None) -> bool:
    external = os.environ.get(API_KEY, "").strip()
    scheme, _, bearer = (authorization or "").partition(" ")
    supplied = bearer.strip() if scheme.lower() == "bearer" else ""
    if external:
        return hmac.compare_digest((legacy_query or supplied).encode(), external.encode())
    state = key_state(API_KEY)
    if state == "absent":
        # Existing local installations without a configured API token.
        return True
    if state != "active":
        return False
    try:
        expected = read_key(API_KEY)
    except CredentialStoreUnavailable:
        return False
    return bool(expected and hmac.compare_digest(supplied.encode(), expected.encode()))


def require_mutation_token(authorization: str | None) -> None:
    if not api_token_authorized(authorization):
        raise ManaApiError(401, "A valid API bearer token is required.")
