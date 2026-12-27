"""Background metadata discovery for the models selected in settings."""
from __future__ import annotations

import asyncio
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import TypedDict

import httpx

from mana_agent.llm.capabilities import CapabilityState, ModelProfile
from mana_agent.llm.discovery import ModelDiscoveryService
from mana_agent.llm.engine import NativeLLMEngine, create_model


TEXT_REQUIREMENTS = ("input_text", "output_text", "context_window", "max_output_tokens")
TOOL_REQUIREMENTS = (*TEXT_REQUIREMENTS, "tool_calling")

_LABELS = {
    "input_text": "Text input", "output_text": "Text output", "context_window": "Context window",
    "max_output_tokens": "Maximum output tokens", "tool_calling": "Tool calling",
    "output_image": "Image output", "text_to_speech": "Speech generation", "output_video": "Video output",
    "speech_to_text": "Transcription", "realtime": "Realtime audio",
}


@dataclass(frozen=True)
class SelectedModel:
    model: str
    required: tuple[str, ...]


class SelectedModelCapabilities(TypedDict):
    diagnostics: dict[str, str]
    refresh_at: str | None


def _timestamp(value: object) -> datetime | None:
    try:
        timestamp = datetime.fromisoformat(value) if isinstance(value, str) else None
    except ValueError:
        return None
    return timestamp if timestamp is not None and timestamp.tzinfo is not None else None


def _refresh_due(profile: ModelProfile, now: datetime) -> datetime:
    observed = _timestamp(profile.metadata.get("provider_catalog_observed_at"))
    if observed is None:
        return now
    expirations = [observed + timedelta(days=1)]
    if profile.metadata.get("public_catalog_applicable"):
        public_observed = _timestamp(profile.metadata.get("public_catalog_observed_at"))
        expirations.append(public_observed + timedelta(days=1) if public_observed else now)
    for name in profile.facts:
        fact = profile.fact(name)
        if fact.source in {"provider", "models.dev"} and fact.expires_at is not None:
            expirations.append(fact.expires_at)
    pricing_expiration = _timestamp(profile.metadata.get("catalog_pricing_expires_at"))
    if pricing_expiration is not None:
        expirations.append(pricing_expiration)
    return min(expirations)


async def inspect_selected_models(
    discovery: ModelDiscoveryService, *, provider: str, base_url: str, api_key: str,
    selections: dict[str, SelectedModel], force: bool = False,
) -> SelectedModelCapabilities:
    selections = {role: selection for role, selection in selections.items() if selection.model}
    if not selections:
        return {"diagnostics": {}, "refresh_at": None}
    if not api_key.strip():
        return {"diagnostics": {role: "Save a provider key to check this model’s required capabilities."
            for role, selection in selections.items() if selection.required}, "refresh_at": None}

    def engines_for_selection() -> tuple[dict[str, NativeLLMEngine], dict[str, str]]:
        engines = {}
        diagnostics = {}
        for model in dict.fromkeys(selection.model for selection in selections.values()):
            try:
                engines[model] = create_model(provider=provider, model=model, api_key=api_key, base_url=base_url)
            except (KeyError, OSError, ValueError):
                diagnostics[model] = "Check the provider URL and choose a model available from that provider."
        return engines, diagnostics

    engines, invalid = await asyncio.to_thread(engines_for_selection)
    diagnostics = {role: invalid[selection.model] for role, selection in selections.items()
                   if selection.model in invalid and selection.required}
    if not engines:
        return {"diagnostics": diagnostics, "refresh_at": None}

    def read_profiles() -> dict[str, ModelProfile]:
        return {model: engine.profile(observed_only=True) for model, engine in engines.items()}

    try:
        profiles = await asyncio.to_thread(read_profiles)
    except (OSError, ValueError):
        diagnostics.update({role: "Could not read capability evidence. Check the local capability cache or choose another provider."
                            for role, selection in selections.items() if selection.required})
        return {"diagnostics": diagnostics, "refresh_at": None}
    now = datetime.now(timezone.utc)
    stale = {engine.model for model, engine in engines.items() if force or _refresh_due(profiles[model], now) <= now}
    failed = False
    if stale:
        representative = next(iter(engines.values()))
        first, *remaining = sorted(stale)
        try:
            await discovery.refresh_metadata(provider=representative.provider, base_url=representative.base_url,
                api_key=representative.api_key, default_headers=representative.headers, query_params=representative.query,
                model_id=first, additional_model_ids=remaining)
            profiles = await asyncio.to_thread(read_profiles)
        except (httpx.HTTPError, httpx.InvalidURL, OSError, ValueError, asyncio.TimeoutError):
            failed = True

    for role, selection in selections.items():
        profile = profiles.get(selection.model)
        if profile is None:
            continue
        unsupported = []
        unverified = []
        for name in selection.required:
            state = profile.fact(name).state
            if state is CapabilityState.UNSUPPORTED:
                unsupported.append(_LABELS[name])
            elif state is not CapabilityState.SUPPORTED:
                unverified.append(_LABELS[name])
        if unsupported:
            diagnostics[role] = f"Unsupported: {', '.join(unsupported)}. Choose another model for this role."
        elif unverified:
            action = "Check the provider connection or choose another model." if failed else "Refresh the model catalog or choose another model."
            diagnostics[role] = f"Could not verify: {', '.join(unverified)}. {action}"

    now = datetime.now(timezone.utc)
    # A failed/omitted refresh leaves evidence expired. Back off before retrying.
    next_refresh = max(now + timedelta(minutes=1), min(_refresh_due(profile, now) for profile in profiles.values()))
    return {"diagnostics": diagnostics, "refresh_at": next_refresh.isoformat()}
