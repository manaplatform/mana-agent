from __future__ import annotations

import json
import urllib.error
import urllib.parse
import urllib.request
from decimal import Decimal, InvalidOperation
from typing import Any

from mana_agent.config.user_config import load_model_cache, save_model_cache
from mana_agent.config.catalog_service import (
    ModelFetchError,
    ModelListFetchFailedError,
    ProviderAuthenticationFailedError,
    ProviderConnectionFailedError,
    ProviderValidationError,
)
from mana_agent.config.model_catalog import (
    ModelCapability,
    ModelPurpose,
    descriptors_from_catalog,
    extract_capabilities_from_record,
    filter_models,
    is_qwen_token_plan,
)
from mana_agent.config.provider_registry import PROVIDERS
from mana_agent.tui.forms import text_input
from mana_agent.tui.menu import MenuOption, select_option
from mana_agent.tui.status import error, info


def parse_model_ids(payload: dict[str, Any]) -> list[str]:
    data = payload.get("data")
    if not isinstance(data, list):
        return []
    ids = [str(item.get("id", "")).strip() for item in data if isinstance(item, dict)]
    return sorted(dict.fromkeys(model_id for model_id in ids if model_id))


def parse_openai_model_records(payload: dict[str, Any]) -> list[dict[str, Any]]:
    """Preserve model IDs and lifecycle/deprecation metadata from OpenAI models API."""
    data = payload.get("data")
    if not isinstance(data, list):
        return []
    records: dict[str, dict[str, Any]] = {}
    for raw in data:
        if isinstance(raw, str) and raw.strip():
            model_id = raw.strip()
            records[model_id] = {"id": model_id}
        elif isinstance(raw, dict) and str(raw.get("id") or "").strip():
            item = dict(raw)
            model_id = str(item["id"]).strip()
            item["id"] = model_id
            architecture = item.get("architecture") if isinstance(item.get("architecture"), dict) else {}
            modalities = architecture.get("input_modalities") if isinstance(architecture, dict) else item.get("input_modalities")
            if modalities and not item.get("input_modalities"):
                item["input_modalities"] = modalities
            caps = extract_capabilities_from_record(item)
            if caps:
                item["capabilities"] = sorted(str(c.value) for c in caps)
            records[model_id] = item
    return [records[key] for key in sorted(records)]


def parse_openai_compatible_model_records(
    payload: dict[str, Any],
    *,
    provider: str = "",
) -> list[dict[str, Any]]:
    """Preserve canonical upstream model IDs and any capability metadata present.

    Used for NVIDIA Build / NIM, xAI, and other OpenAI-compatible catalogs where the
    ``id`` field is authoritative (including nested org namespaces such as
    ``deepseek-ai/deepseek-v4-flash`` or ``nvidia/nemotron-...``). IDs are never
    rewritten or stripped.
    """
    data = payload.get("data")
    if not isinstance(data, list):
        return []
    norm_provider = str(provider or "").strip().lower()
    if norm_provider in {"x-ai", "grok"}:
        norm_provider = "xai"
    records: dict[str, dict[str, Any]] = {}
    for raw in data:
        if not isinstance(raw, dict) or not str(raw.get("id") or "").strip():
            continue
        item = dict(raw)
        model_id = str(item["id"]).strip()
        caps = extract_capabilities_from_record(item)
        lowered = model_id.lower()
        if any(marker in lowered for marker in ("embed", "embedding")):
            caps.add(ModelCapability.EMBEDDING)
        if norm_provider == "xai" or "grok" in lowered:
            caps.add(ModelCapability.TEXT_GENERATION)
            caps.add(ModelCapability.TOOL_CALLING)
            caps.add(ModelCapability.CODE)
            caps.add(ModelCapability.REASONING)
            caps.add(ModelCapability.STRUCTURED_OUTPUT)
            if any(marker in lowered for marker in ("vision", "image")):
                caps.add(ModelCapability.IMAGE_INPUT)
        if caps:
            item["capabilities"] = sorted(str(c.value) for c in caps)
        item["id"] = model_id
        records[model_id] = item
    return [records[key] for key in sorted(records)]


def parse_openrouter_models(payload: dict[str, Any]) -> list[dict[str, Any]]:
    """Preserve OpenRouter's canonical IDs and useful catalog metadata."""
    data = payload.get("data")
    if not isinstance(data, list):
        return []
    records: dict[str, dict[str, Any]] = {}
    for raw in data:
        if not isinstance(raw, dict) or not str(raw.get("id") or "").strip():
            continue
        item = dict(raw)
        model_id = str(item["id"]).strip()
        architecture = item.get("architecture") if isinstance(item.get("architecture"), dict) else {}
        supported = item.get("supported_parameters") if isinstance(item.get("supported_parameters"), list) else []
        modalities = architecture.get("input_modalities") if isinstance(architecture, dict) else []
        if not isinstance(modalities, list):
            modalities = item.get("input_modalities") if isinstance(item.get("input_modalities"), list) else []
        capabilities: set[str] = set()
        lowered_id = model_id.lower()
        endpoint = item.get("_mana_endpoint", "")
        out_mods = architecture.get("output_modalities") if isinstance(architecture, dict) else []
        if not isinstance(out_mods, list):
            out_mods = []
        out_mods_lower = [str(m).lower() for m in out_mods]

        if endpoint == "/embeddings/models" or "embeddings" in out_mods_lower or any(marker in lowered_id for marker in ("embed", "embedding", "embedder")):
            capabilities.add(ModelCapability.EMBEDDING.value)
        elif endpoint == "/images/models" or "image" in out_mods_lower or any(marker in lowered_id for marker in ("dall-e", "image-gen", "image_generation", "flux", "stable-diffusion", "midjourney")):
            capabilities.add(ModelCapability.IMAGE_GENERATION.value)
        elif endpoint == "/videos/models" or "video" in out_mods_lower or isinstance(item.get("supported_durations"), list) or any(marker in lowered_id for marker in ("sora", "video-gen", "video_generation", "runway", "luma", "haiper", "minimax/video", "kling")):
            capabilities.add(ModelCapability.VIDEO_GENERATION.value)
        elif "audio" in out_mods_lower or "voice" in out_mods_lower or any(marker in lowered_id for marker in ("tts", "voice", "audio", "speech", "elevenlabs")):
            capabilities.add(ModelCapability.TEXT_TO_SPEECH.value)
        else:
            capabilities.add(ModelCapability.TEXT_GENERATION.value)

        if any(str(value).lower() in {"tools", "tool_choice", "parallel_tool_calls"} for value in supported):
            capabilities.add(ModelCapability.TOOL_CALLING.value)
        if any("structured" in str(value).lower() or "response_format" in str(value).lower() for value in supported):
            capabilities.add(ModelCapability.STRUCTURED_OUTPUT.value)
        mods_lower = [str(value).lower() for value in modalities or []]
        if any(value in {"image", "image_url", "vision"} for value in mods_lower):
            capabilities.add(ModelCapability.IMAGE_INPUT.value)
        if any(value in {"audio", "voice"} for value in mods_lower):
            capabilities.add(ModelCapability.AUDIO_INPUT.value)
            capabilities.add(ModelCapability.SPEECH_TO_TEXT.value)
        if any(value in {"video"} for value in mods_lower):
            capabilities.add(ModelCapability.VIDEO_INPUT.value)
        modality_str = str(architecture.get("modality") or "").lower()
        if "image" in modality_str:
            capabilities.add(ModelCapability.IMAGE_INPUT.value)
        if "audio" in modality_str:
            capabilities.add(ModelCapability.AUDIO_INPUT.value)
            capabilities.add(ModelCapability.SPEECH_TO_TEXT.value)
        if "video" in modality_str:
            capabilities.add(ModelCapability.VIDEO_INPUT.value)
        if any("reasoning" in str(value).lower() for value in supported):
            capabilities.add(ModelCapability.REASONING.value)
        item["capabilities"] = sorted(capabilities)
        item["input_modalities"] = modalities
        top_provider = item.get("top_provider") if isinstance(item.get("top_provider"), dict) else {}
        if item.get("max_output_tokens") is None and top_provider.get("max_completion_tokens") is not None:
            item["max_output_tokens"] = top_provider["max_completion_tokens"]
        pricing = item.get("pricing") if isinstance(item.get("pricing"), dict) else {}
        for source_key, target_key in (
            ("prompt", "input_price_per_million"),
            ("completion", "output_price_per_million"),
            ("input_cache_read", "cached_input_price_per_million"),
        ):
            if pricing.get(source_key) not in (None, ""):
                try:
                    item[target_key] = str(Decimal(str(pricing[source_key])) * Decimal(1_000_000))
                except (InvalidOperation, ValueError):
                    pass
        records[model_id] = item
    return [records[key] for key in sorted(records)]


def _handle_http_error(provider_label: str, exc: urllib.error.HTTPError) -> None:
    code = int(exc.code)
    if code in {401, 403}:
        raise ProviderAuthenticationFailedError(
            f"{provider_label} authentication failed (HTTP {code}). Check the API key and account access."
        ) from exc
    if code == 404:
        if provider_label.casefold() == "anthropic":
            raise ModelListFetchFailedError(
                "Anthropic model-list fetch failed: API endpoint was not found (HTTP 404). "
                "Check the Anthropic API base URL; model listing uses /v1/models."
            ) from exc
        raise ModelListFetchFailedError(
            f"{provider_label} model-list fetch failed: endpoint was not found (HTTP 404). "
            "Verify the base URL ends with /v1 for OpenAI-compatible hosts."
        ) from exc
    if code == 429:
        raise ModelListFetchFailedError(
            f"{provider_label} model-list fetch failed: rate limit or quota was exceeded (HTTP 429)."
        ) from exc
    if code >= 500:
        raise ModelListFetchFailedError(
            f"{provider_label} model-list fetch failed: service failure (HTTP {code})."
        ) from exc
    raise ModelListFetchFailedError(f"{provider_label} model-list fetch failed with HTTP {code}.") from exc


def _http_error_message(provider_label: str, exc: urllib.error.HTTPError) -> str:
    code = int(exc.code)
    if code in {401, 403}:
        return (
            f"{provider_label} authentication failed (HTTP {code}). "
            "Check the API key and account access."
        )
    if code == 404:
        if provider_label.casefold() == "anthropic":
            return (
                "Anthropic model-list fetch failed: API endpoint was not found (HTTP 404). "
                "Check the Anthropic API base URL; model listing uses /v1/models."
            )
        return (
            f"{provider_label} model-list fetch failed: endpoint was not found (HTTP 404). "
            "Verify the base URL ends with /v1 for OpenAI-compatible hosts."
        )
    if code == 429:
        return f"{provider_label} model-list fetch failed: rate limit or quota was exceeded (HTTP 429)."
    if code >= 500:
        return f"{provider_label} model-list fetch failed: service failure (HTTP {code})."
    return f"{provider_label} model-list fetch failed with HTTP {code}."


def _provider_url(provider: str, base_url: str, endpoint: str) -> str:
    """Build a catalog URL using the provider's API path conventions.

    Anthropic's API is rooted at ``/v1`` while its default base URL is the host
    root. Accept base URLs both with and without that version prefix to avoid
    producing either ``/models`` or ``/v1/v1/models``.
    """
    base = base_url.rstrip("/")
    if provider.casefold() != "anthropic":
        return base + endpoint

    parsed = urllib.parse.urlsplit(base)
    path = parsed.path.rstrip("/")
    if path == "/v1" or path.endswith("/v1"):
        path += endpoint
    else:
        path += "/v1" + endpoint
    return urllib.parse.urlunsplit(
        (parsed.scheme, parsed.netloc, path, parsed.query, parsed.fragment)
    )


def fetch_openai_compatible_models(
    *,
    base_url: str,
    api_key: str,
    timeout_seconds: int = 15,
) -> list[str | dict[str, Any]]:
    if not api_key.strip():
        raise ProviderAuthenticationFailedError("API key is required to fetch models.")
    url = base_url.rstrip("/") + "/models"
    request = urllib.request.Request(url, headers={"Authorization": f"Bearer {api_key}"})
    try:
        with urllib.request.urlopen(request, timeout=max(1, int(timeout_seconds))) as response:
            payload = json.loads(response.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        _handle_http_error("Provider", exc)
    except urllib.error.URLError as exc:
        reason = getattr(exc, "reason", exc)
        if "timed out" in str(reason).lower() or "timeout" in str(reason).lower():
            raise ProviderConnectionFailedError(
                f"Provider provider connection failed: timed out: {reason}."
            ) from exc
        raise ProviderConnectionFailedError(
            f"Provider provider connection failed: Model fetch failed: {reason}."
        ) from exc
    except (OSError, json.JSONDecodeError) as exc:
        raise ModelListFetchFailedError(
            f"Provider model-list fetch failed: Model fetch failed: {exc}."
        ) from exc
    models = parse_openai_model_records(payload)
    if not models:
        raise ModelListFetchFailedError("Provider model-list fetch failed: no model IDs were returned.")
    return models


def fetch_provider_models(*, provider: str, base_url: str, api_key: str, timeout_seconds: int = 15) -> list[str | dict[str, Any]]:
    """Fetch one provider catalog without converting multi-tenant hosts into aliases."""
    if not api_key.strip():
        raise ProviderAuthenticationFailedError("API key is required to fetch models.")
    try:
        definition = PROVIDERS.get(provider)
    except KeyError as exc:
        raise ModelListFetchFailedError(str(exc)) from exc

    if provider == "anthropic":
        headers = {"x-api-key": api_key, "anthropic-version": "2023-06-01", **dict(definition.default_headers)}
    else:
        headers = {"Authorization": f"Bearer {api_key}", **dict(definition.default_headers)}
    base = (base_url or definition.default_base_url).rstrip("/")

    def _fetch(endpoint: str) -> dict[str, Any]:
        request = urllib.request.Request(
            _provider_url(provider, base, endpoint), headers=headers
        )
        try:
            with urllib.request.urlopen(request, timeout=max(1, int(timeout_seconds))) as response:
                return json.loads(response.read().decode("utf-8"))
        except urllib.error.HTTPError as exc:
            _handle_http_error(definition.display_name, exc)
        except urllib.error.URLError as exc:
            reason = getattr(exc, "reason", exc)
            if "timed out" in str(reason).lower() or "timeout" in str(reason).lower():
                raise ProviderConnectionFailedError(
                    f"{definition.display_name} provider connection failed: timed out: {reason}."
                ) from exc
            raise ProviderConnectionFailedError(
                f"{definition.display_name} provider connection failed: Model fetch failed: {reason}."
            ) from exc
        except (OSError, json.JSONDecodeError) as exc:
            raise ModelListFetchFailedError(
                f"{definition.display_name} model-list fetch failed: Model fetch failed: {exc}."
            ) from exc

    if provider == "openrouter" and not is_qwen_token_plan(provider, base):
        all_data: list[Any] = []
        seen: set[str] = set()
        for endpoint in ("/models", "/embeddings/models", "/images/models", "/videos/models"):
            try:
                payload = _fetch(endpoint)
                if isinstance(payload.get("data"), list):
                    for item in payload["data"]:
                        if isinstance(item, dict):
                            item_id = str(item.get("id", ""))
                            if item_id and item_id not in seen:
                                seen.add(item_id)
                                item["_mana_endpoint"] = endpoint
                                all_data.append(item)
            except ModelFetchError:
                if endpoint == "/models":
                    raise
        models: list[str | dict[str, Any]] = parse_openrouter_models({"data": all_data})
    elif provider in {"nvidia", "xai", "x-ai"}:
        payload = _fetch("/models")
        models = parse_openai_compatible_model_records(payload, provider=provider)
    else:
        payload = _fetch("/models")
        models = parse_openai_model_records(payload)

    if not models:
        raise ModelListFetchFailedError(
            f"{definition.display_name} model-list fetch failed: no model IDs were returned."
        )
    return models


def fetch_provider_model_detail(
    *,
    provider: str,
    base_url: str,
    api_key: str,
    model_id: str,
    timeout_seconds: int = 10,
) -> dict[str, Any] | None:
    """Fetch metadata for a single model from the provider's /models/{model_id} endpoint."""
    if not api_key.strip() or not model_id.strip():
        return None
    try:
        definition = PROVIDERS.get(provider)
    except KeyError:
        return None

    if provider == "anthropic":
        headers = {"x-api-key": api_key, "anthropic-version": "2023-06-01", **dict(definition.default_headers)}
    else:
        headers = {"Authorization": f"Bearer {api_key}", **dict(definition.default_headers)}
    base = (base_url or definition.default_base_url).rstrip("/")
    endpoint = f"/models/{urllib.parse.quote(model_id, safe='')}"
    request = urllib.request.Request(_provider_url(provider, base, endpoint), headers=headers)
    try:
        with urllib.request.urlopen(request, timeout=max(1, int(timeout_seconds))) as response:
            payload = json.loads(response.read().decode("utf-8"))
            if isinstance(payload, dict):
                if isinstance(payload.get("data"), dict):
                    return payload["data"]
                return payload
    except Exception:
        pass
    return None


def load_or_fetch_models(
    *,
    provider: str,
    base_url: str,
    api_key: str,
    timeout_seconds: int,
    force_refresh: bool = False,
) -> list[str]:
    if not force_refresh:
        cached = load_model_cache(provider, base_url)
        if cached and cached.models:
            return cached.models
    models = fetch_provider_models(
        provider=provider,
        base_url=base_url,
        api_key=api_key,
        timeout_seconds=timeout_seconds,
    )
    save_model_cache(provider, base_url, models)
    return models


def select_model(
    *,
    title: str,
    role_label: str,
    models: list[str],
    current: str = "",
    allow_same_as_main: bool = False,
    allow_manual: bool = True,
) -> str:
    options: list[MenuOption] = []
    if allow_same_as_main:
        options.append(MenuOption("same_as_main", "Same as main model"))
    for model in models:
        label = model
        try:
            from mana_agent.config.model_discovery import GLOBAL_CAPABILITY_REGISTRY

            prof = GLOBAL_CAPABILITY_REGISTRY.get("openai", model)
            if prof:
                b_badge = "Batch: Yes" if prof.supports_batch else ("Batch: No" if prof.supports_batch is False else "Batch: ?")
                ctx_str = f"{prof.context_window // 1000}k ctx" if prof.context_window else ""
                parts = [p for p in (b_badge, ctx_str) if p]
                if parts:
                    label = f"{model} ({' · '.join(parts)})"
        except Exception:
            pass
        options.append(MenuOption(model, label))
    if allow_manual:
        options.append(MenuOption("manual", "Manual model ID"))
    selected = select_option(
        title=title,
        text=f"Select {role_label}.",
        options=options,
        default=current if current in {option.value for option in options} else (options[0].value if options else None),
    )
    if selected == "manual":
        return text_input("Manual model", f"Enter model ID for {role_label}:", default=current)
    return selected


def choose_models(
    *,
    provider: str,
    base_url: str,
    api_key: str,
    timeout_seconds: int,
    current: dict[str, object],
    force_refresh: bool = False,
) -> dict[str, str]:
    models: list[str | dict[str, Any]] = []
    try:
        models = load_or_fetch_models(
            provider=provider,
            base_url=base_url,
            api_key=api_key,
            timeout_seconds=timeout_seconds,
            force_refresh=force_refresh,
        )
        info(f"Loaded {len(models)} model(s) from {base_url}.")
    except ModelFetchError as exc:
        error(f"{exc}\nManual model entry is available.")
    descriptors = descriptors_from_catalog(provider, models, base_url=base_url)
    text_models = [item.id for item in filter_models(descriptors, ModelPurpose.AGENT)]
    embedding_models = [item.id for item in filter_models(descriptors, ModelPurpose.EMBEDDING)]
    main = select_model(
        title="Main model",
        role_label="the main chat model",
        models=text_models,
        current=str(current.get("OPENAI_CHAT_MODEL") or ""),
        allow_manual=True,
    )
    tool = select_model(
        title="Tool worker model",
        role_label="the tool worker model",
        models=text_models,
        current=str(current.get("OPENAI_TOOL_WORKER_MODEL") or ""),
        allow_same_as_main=True,
        allow_manual=True,
    )
    planner = select_model(
        title="Coding planner model",
        role_label="the coding planner model",
        models=text_models,
        current=str(current.get("OPENAI_CODING_PLANNER_MODEL") or ""),
        allow_same_as_main=True,
        allow_manual=True,
    )
    embed = select_model(
        title="Embedding model",
        role_label="the embedding model",
        models=embedding_models,
        current=str(current.get("OPENAI_EMBED_MODEL") or ""),
        allow_manual=True,
    )
    resolved_tool = main if tool == "same_as_main" else tool
    resolved_planner = main if planner == "same_as_main" else planner
    return {
        "OPENAI_CHAT_MODEL": main,
        "LLM_MODEL": main,
        "OPENAI_TOOL_WORKER_MODEL": resolved_tool,
        "OPENAI_CODING_PLANNER_MODEL": resolved_planner,
        "OPENAI_EMBED_MODEL": embed,
        "MODEL_LEVEL_3_HIGH_REASONING": main,
        "MODEL_LEVEL_2_CODING": resolved_planner,
        "MODEL_LEVEL_1_FAST_TOOL": resolved_tool,
    }
