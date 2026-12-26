"""Shared normalization at the external search egress boundary."""
from __future__ import annotations

from dataclasses import replace
import re

from mana_agent.search.models import SearchQuery
from mana_agent.utils.redaction import redact_secrets


class UnsafePublicQuery(ValueError):
    """The selected query cannot be sent to a public provider."""


SECRET_ASSIGNMENT = re.compile(
    r"(?i)\b(?:[\w-]*(?:token|secret|password|credential|api[_-]?key)|authorization|cookie)"
    r"[\"']?\s*[:=]\s*(?:\"[^\"]*\"|'[^']*'|[^\s,;]+)"
)
PRIVATE_HOST = re.compile(r"(?i)\b[\w.-]+\.(?:internal|local|localhost|corp|lan|test)\b")
_LOCAL_PATH = re.compile(r"(?<![\w:])(?:[A-Za-z]:[\\/]|~/|/(?:[^/\s\"']+/)+)[^\s\"']*")
_SENSITIVE_REMAINDER = re.compile(r"(?i)-----BEGIN|\b(?:gh[pousr]_|github_pat_|AKIA)[A-Za-z0-9_]+|\beyJ[A-Za-z0-9_-]+\.[A-Za-z0-9_-]+\.")


def sanitize_public_query(value: str, *, protected: tuple[str, ...] = ()) -> str:
    """Sanitize public technical text before any provider, telemetry or cache use."""
    text = str(value)
    if _SENSITIVE_REMAINDER.search(text):
        raise UnsafePublicQuery("Search contains sensitive key/token material")
    for secret in protected:
        if secret:
            text = text.replace(secret, " ")
    text = re.sub(r"```.*?(?:```|$)", " ", text, flags=re.S)
    text = SECRET_ASSIGNMENT.sub(" ", text)
    text = str(redact_secrets(text)).replace("***REDACTED***", " ")
    # URLs may contain credentials, customer IDs or private hosts. The model
    # chooses public repo/domain qualifiers separately; never transmit raw URLs.
    text = re.sub(r"https?://\S+", " ", text, flags=re.I)
    text = _LOCAL_PATH.sub(" ", text)
    text = PRIVATE_HOST.sub(" ", text)
    text = re.sub(r"\blocalhost(?::\d+)?\b", " ", text, flags=re.I)
    text = re.sub(r"\[[0-9a-f:]+\](?::\d+)?", " ", text, flags=re.I)
    text = re.sub(r"\b(?:\d{1,3}\.){3}\d{1,3}(?::\d+)?\b", " ", text)
    text = re.sub(r"\b(?:[A-Z][A-Z0-9_]{2,})\s*=\s*[^\s]+", " ", text)
    text = re.sub(r"[\x00-\x1f\x7f]", " ", text)
    text = " ".join(text.split())
    if not text or len(text) > 400 or _SENSITIVE_REMAINDER.search(text):
        raise UnsafePublicQuery("Search is empty, sensitive or exceeds 400 characters after sanitization")
    return text


def public_query(query: SearchQuery, *, protected: tuple[str, ...] = ()) -> SearchQuery:
    def qualifier(value: str) -> str:
        clean = sanitize_public_query(value, protected=protected)
        if clean != value.strip():
            raise UnsafePublicQuery("A GitHub search qualifier contains protected material")
        return clean

    qualifiers = {name: qualifier(value) for name in ("repo", "org", "user", "language", "path")
                  if (value := getattr(query, name)) is not None}
    if query.github_kind not in {"code", "issues", "repositories"}:
        raise UnsafePublicQuery("Unsupported GitHub search kind")
    return replace(query, query=sanitize_public_query(query.query, protected=protected), **qualifiers,
                   exact_phrases=[qualifier(item) for item in query.exact_phrases],
                   exclude_paths=[qualifier(item) for item in query.exclude_paths])
