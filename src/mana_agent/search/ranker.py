"""Rank external evidence while preserving its original attribution."""

from __future__ import annotations

from dataclasses import replace
from datetime import datetime, timezone
import math
import re
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

from mana_agent.search.models import SearchResult

OFFICIAL_DOMAINS = {
    "docs.github.com", "docs.python.org", "developer.mozilla.org",
    "platform.openai.com", "developers.openai.com", "docs.pydantic.dev",
}
_WORD = re.compile(r"[a-z0-9]+(?:[.+-][a-z0-9]+)*", re.I)
_VERSION = re.compile(r"(?<![\w.])v?(\d{1,4}\.\d{1,3}(?:\.\d{1,3})?)(?![\w.])", re.I)
_CURRENT = re.compile(r"\b(?:latest|current|recent|today|up.to.date)\b", re.I)
_STOP = frozenset({"the", "and", "for", "with", "latest", "current", "official", "docs", "documentation"})
_TRACKING = frozenset({"fbclid", "gclid", "mc_cid", "mc_eid"})


def _terms(value: str) -> set[str]:
    return {word.lower() for word in _WORD.findall(value[:8000]) if len(word) > 1} - _STOP


def _version(value: str) -> tuple[int, ...]:
    match = _VERSION.search(value)
    return tuple(map(int, match.group(1).split("."))) if match else ()


def _location(value: str) -> tuple[str, str]:
    try:
        parsed = urlsplit(value)
        if parsed.scheme not in {"http", "https"} or not parsed.hostname or parsed.username or parsed.password:
            return "", ""
        params = sorted((key, val) for key, val in parse_qsl(parsed.query, keep_blank_values=True, max_num_fields=50)
                        if not key.lower().startswith("utm_") and key.lower() not in _TRACKING)
        host = parsed.hostname.lower()
        return urlunsplit(("", parsed.netloc.lower(), parsed.path.rstrip("/"), urlencode(params), "")), host
    except ValueError:
        return "", ""


def _published(result: SearchResult) -> datetime | None:
    for value in (result.updated_at, result.published_at):
        if value:
            try:
                stamp = datetime.fromisoformat(value.replace("Z", "+00:00"))
                return stamp.replace(tzinfo=timezone.utc) if stamp.tzinfo is None else stamp
            except ValueError:
                continue
    return None


def rank_results(
    results: list[SearchResult], *, query: str = "", as_of: datetime | None = None,
    preserve_query_warnings: bool = False,
) -> list[SearchResult]:
    now = as_of or datetime.now(timezone.utc)
    if now.tzinfo is None:
        now = now.replace(tzinfo=timezone.utc)
    terms, requested = _terms(query), _version(query)
    wants_current = _CURRENT.search(query) is not None
    ranked = []
    for position, result in enumerate(results):
        identity, host = _location(result.url)
        if not identity:
            continue
        title = _terms(result.title)
        excerpt = result.summary or result.snippet
        content = _terms(excerpt)
        relevance = (len(terms & title) * 2 + len(terms & content)) / (3 * len(terms)) if terms else 0.0
        official = host in OFFICIAL_DOMAINS or host.endswith(".gov")
        version = _version(f"{result.title} {urlsplit(result.url).path}")
        prior = result.metadata.get("external_ranking", {}) if preserve_query_warnings else {}
        mismatch = bool(prior.get("version_mismatch")
                        or requested and version and requested[:len(version)] != version[:len(requested)])
        stamp = _published(result)
        days_old = max(0, (now - stamp).days) if stamp is not None else None
        freshness = 0.12 * 180 / (180 + days_old) if days_old is not None else 0.0
        stale = bool(prior.get("possibly_outdated") or wants_current and days_old is not None and days_old > 730)
        confidence = min(1.0, max(0.0, result.confidence)) if math.isfinite(result.confidence) else 0.0
        original = result.source_type == "github" and result.metadata.get("fork") is False
        score = (0.55 * relevance + 0.16 * confidence + 0.17 * official + 0.06 * original
                 + freshness + 0.06 * min(1.0, len(content) / 35)
                 - 0.38 * mismatch - 0.13 * stale)
        # Suppress mirrored text only when it has the same normalized title and
        # ordered prose. A single changed word may reverse the claim.
        prose = tuple(_WORD.findall(excerpt[:8000].lower()))
        mirror = (tuple(sorted(title)), prose, version) if title and len(prose) >= 10 else None
        provenance = {"authority": "official_domain" if official else "source",
                      "version_mismatch": mismatch, "possibly_outdated": stale,
                      "observed_date": stamp.isoformat() if stamp else None,
                      "score": round(score, 4)}
        ranked.append((score, position, identity, mirror, replace(result, metadata={
            **result.metadata, "external_ranking": provenance,
        })))

    seen_locations, seen_mirrors = set(), set()
    output = []
    for _, _, identity, mirror, result in sorted(ranked, key=lambda item: (-item[0], item[1])):
        if identity in seen_locations or mirror is not None and mirror in seen_mirrors:
            continue
        seen_locations.add(identity)
        if mirror is not None:
            seen_mirrors.add(mirror)
        output.append(result)
    return output


def dedupe_results(results: list[SearchResult]) -> list[SearchResult]:
    seen = set()
    unique = []
    for result in results:
        identity, _ = _location(result.url)
        if identity and identity not in seen:
            seen.add(identity)
            unique.append(result)
    return unique
