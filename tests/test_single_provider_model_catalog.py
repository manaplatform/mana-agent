from __future__ import annotations

import asyncio
import json
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from unittest.mock import MagicMock

import pytest

from mana_agent.config.catalog_service import (
    ModelCatalogService,
    ModelListFetchFailedError,
    ProviderAuthenticationFailedError,
    ProviderConnectionFailedError,
    ProviderValidationError,
)
from mana_agent.config.model_catalog import (
    ModelCapability,
    ModelDescriptor,
    ModelPurpose,
    QWEN_TOKEN_PLAN_BASE_URL,
    _is_model_available,
    descriptors_from_catalog,
    filter_models,
    normalize_capabilities,
    search_models,
)
from mana_agent.config.session import ConfigurationDraft
from mana_agent.media.config import MediaConfig, MediaModalityConfig
from mana_agent.media.models import MediaType
from mana_agent.tui.configuration_app import ManaConfigurationApp
from mana_agent.tui.model_picker import (
    choose_models,
    fetch_openai_compatible_models,
    fetch_provider_model_detail,
    fetch_provider_models,
    parse_openai_model_records,
)


def test_single_provider_authority_in_ui() -> None:
    """Verify Provider tab is the sole provider selector and capability tabs have no provider inputs."""
    draft = ConfigurationDraft(
        original={"MANA_AI_PROVIDER": "openai"},
        values={"MANA_AI_PROVIDER": "openai"},
    )
    app = ManaConfigurationApp(draft=draft)

    async def run() -> None:
        async with app.run_test():
            # Provider tab has provider selector and credentials
            assert app.query_one("#provider-select") is not None
            assert app.query_one("#provider-base-url") is not None
            assert app.query_one("#provider-api-key") is not None

            # Capability tabs do NOT contain their own provider/credential/base_url selectors
            for field_id in (
                "#media-image-provider",
                "#media-image-credential",
                "#media-image-base-url",
                "#media-voice-provider",
                "#media-voice-credential",
                "#media-voice-base-url",
                "#media-video-provider",
                "#media-video-credential",
                "#media-video-base-url",
                "#media-realtime-provider",
                "#media-realtime-credential",
                "#media-realtime-base-url",
                "#media-transcription-provider",
                "#media-transcription-credential",
                "#media-transcription-base-url",
            ):
                assert len(app.query(field_id)) == 0

            # Capability tabs display hint indicating active provider is used
            for hint_id in (
                "#media-image-active-provider",
                "#media-voice-active-provider",
                "#media-video-active-provider",
                "#live-active-provider",
                "#media-transcription-active-provider",
            ):
                hint = app.query_one(hint_id)
                assert "Active provider: openai" in str(hint.renderable)

    asyncio.run(run())


def test_media_config_inherits_active_provider() -> None:
    """Verify MediaConfig loads with active provider fallback when per-modality provider is absent."""
    values: dict[str, Any] = {
        "MANA_AI_PROVIDER": "openrouter",
        "media": {
            "image": {"enabled": True, "model": "gpt-image-1"},
            "voice": {"enabled": True, "model": "tts-1"},
            "video": {"enabled": False, "model": "sora-2"},
            "realtime": {"enabled": True, "model": "gpt-4o-realtime"},
            "transcription": {"enabled": True, "model": "whisper-1"},
        },
    }
    config = MediaConfig.load(values)
    assert config.image.provider == "openrouter"
    assert config.voice.provider == "openrouter"
    assert config.video.provider == "openrouter"
    assert config.realtime.provider == "openrouter"
    assert config.transcription.provider == "openrouter"

    assert config.require(MediaType.IMAGE).provider == "openrouter"
    assert config.require(MediaType.VOICE).provider == "openrouter"
    assert config.require(MediaType.REALTIME).provider == "openrouter"
    assert config.require(MediaType.TRANSCRIPTION).provider == "openrouter"


def test_dynamic_capability_detection_openai_models() -> None:
    """Verify dynamic discovery for novel models (gpt-image-2.5-sunburst, gpt-image-2.5-flare, sora-2, realtime, whisper, tts)."""
    # gpt-image-2.5-sunburst & flare
    caps_sunburst = normalize_capabilities("openai", "gpt-image-2.5-sunburst")
    assert ModelCapability.IMAGE_GENERATION in caps_sunburst
    assert ModelCapability.IMAGE_EDITING in caps_sunburst
    assert ModelCapability.TEXT_GENERATION not in caps_sunburst

    caps_flare = normalize_capabilities("openai", "gpt-image-2.5-flare")
    assert ModelCapability.IMAGE_GENERATION in caps_flare
    assert ModelCapability.IMAGE_EDITING in caps_flare

    # sora-2
    caps_sora = normalize_capabilities("openai", "sora-2")
    assert ModelCapability.VIDEO_GENERATION in caps_sora
    assert ModelCapability.IMAGE_GENERATION not in caps_sora

    # realtime
    caps_realtime = normalize_capabilities("openai", "gpt-4o-realtime-preview-2026-03")
    assert ModelCapability.REALTIME in caps_realtime

    # whisper
    caps_whisper = normalize_capabilities("openai", "whisper-large-v3")
    assert ModelCapability.SPEECH_TO_TEXT in caps_whisper
    assert ModelCapability.IMAGE_GENERATION not in caps_whisper

    # tts
    caps_tts = normalize_capabilities("openai", "tts-1-hd")
    assert ModelCapability.TEXT_TO_SPEECH in caps_tts
    assert ModelCapability.AUDIO_GENERATION in caps_tts

    # Unknown model must NOT be marked as capable of everything
    caps_unknown = normalize_capabilities("openai", "unknown-proprietary-experimental-xyz")
    assert caps_unknown == frozenset() or caps_unknown == frozenset({ModelCapability.TEXT_GENERATION})
    assert ModelCapability.IMAGE_GENERATION not in caps_unknown
    assert ModelCapability.VIDEO_GENERATION not in caps_unknown
    assert ModelCapability.EMBEDDING not in caps_unknown
    assert ModelCapability.REALTIME not in caps_unknown


def test_deprecation_and_lifecycle_metadata() -> None:
    """Verify shutdown_date and deprecated flags mark models unavailable and exclude them from capabilities."""
    past_timestamp = time.time() - 3600
    future_timestamp = time.time() + 86400 * 30

    assert _is_model_available({"shutdown_date": past_timestamp}) is False
    assert _is_model_available({"shutdown_date": future_timestamp}) is True
    assert _is_model_available({"deprecated": True}) is False
    assert _is_model_available({"status": "deprecated"}) is False
    assert _is_model_available({"status": "shutdown"}) is False
    assert _is_model_available({"shutdown_date": "2020-01-01T00:00:00Z"}) is False
    assert _is_model_available({"shutdown_date": "2020-01-01T00:00:00z"}) is False
    assert _is_model_available({"deprecation_date": "2020-01-01T00:00:00Z"}) is False
    assert _is_model_available({"shutdown_date": datetime(2020, 1, 1, tzinfo=timezone.utc)}) is False
    assert _is_model_available({"shutdown_date": "2099-01-01T00:00:00Z"}) is True
    assert _is_model_available({"shutdown_date": datetime(2099, 1, 1, tzinfo=timezone.utc)}) is True

    records = [
        {"id": "gpt-4o-active", "status": "active"},
        {"id": "gpt-4o-deprecated", "deprecated": True},
        {"id": "gpt-image-old", "shutdown_date": past_timestamp},
        {"id": "gpt-image-2.5-sunburst", "shutdown_date": future_timestamp},
    ]
    descriptors = descriptors_from_catalog("openai", records)
    desc_by_id = {d.id: d for d in descriptors}

    assert desc_by_id["gpt-4o-active"].available is True
    assert desc_by_id["gpt-4o-active"].supports(ModelPurpose.AGENT) is True

    assert desc_by_id["gpt-4o-deprecated"].available is False
    assert desc_by_id["gpt-4o-deprecated"].supports(ModelPurpose.AGENT) is False

    assert desc_by_id["gpt-image-old"].available is False
    assert desc_by_id["gpt-image-old"].supports(ModelPurpose.IMAGE) is False

    assert desc_by_id["gpt-image-2.5-sunburst"].available is True
    assert desc_by_id["gpt-image-2.5-sunburst"].supports(ModelPurpose.IMAGE) is True
    assert desc_by_id["gpt-image-2.5-sunburst"].supports(ModelPurpose.IMAGE_EDIT) is True


def test_normalized_central_catalog_filtering() -> None:
    """Verify a single normalized catalog correctly categorizes models across all capability families."""
    records = [
        {"id": "gpt-4o"},
        {"id": "o3"},
        {"id": "text-embedding-3-small"},
        {"id": "gpt-image-2.5-sunburst"},
        {"id": "sora-2"},
        {"id": "gpt-4o-realtime-preview"},
        {"id": "gpt-live-1"},
        {"id": "whisper-1"},
        {"id": "tts-1"},
    ]
    descriptors = descriptors_from_catalog("openai", records)

    agent_models = filter_models(descriptors, ModelPurpose.AGENT)
    embedding_models = filter_models(descriptors, ModelPurpose.EMBEDDING)
    image_models = filter_models(descriptors, ModelPurpose.IMAGE)
    image_edit_models = filter_models(descriptors, ModelPurpose.IMAGE_EDIT)
    video_models = filter_models(descriptors, ModelPurpose.VIDEO)
    realtime_models = filter_models(descriptors, ModelPurpose.REALTIME)
    transcription_models = filter_models(descriptors, ModelPurpose.TRANSCRIPTION)
    voice_models = filter_models(descriptors, ModelPurpose.VOICE)

    assert {m.id for m in agent_models} == {"gpt-4o", "o3"}
    assert {m.id for m in embedding_models} == {"text-embedding-3-small"}
    assert {m.id for m in image_models} == {"gpt-image-2.5-sunburst"}
    assert {m.id for m in image_edit_models} == {"gpt-image-2.5-sunburst"}
    assert {m.id for m in video_models} == {"sora-2"}
    assert {m.id for m in realtime_models} == {"gpt-4o-realtime-preview", "gpt-live-1"}
    assert {m.id for m in transcription_models} == {"whisper-1"}
    assert {m.id for m in voice_models} == {"tts-1"}


def test_gpt_live_realtime_classification() -> None:
    """Verify that gpt-live models show in REALTIME and are excluded from AGENT."""
    descriptors = descriptors_from_catalog("openai", [{"id": "gpt-live"}, {"id": "gpt-live-1"}, {"id": "gpt-4o"}])
    by_id = {d.id: d for d in descriptors}

    assert by_id["gpt-live"].supports(ModelPurpose.REALTIME) is True
    assert by_id["gpt-live"].supports(ModelPurpose.AGENT) is False
    assert by_id["gpt-live-1"].supports(ModelPurpose.REALTIME) is True
    assert by_id["gpt-live-1"].supports(ModelPurpose.AGENT) is False
    assert by_id["gpt-4o"].supports(ModelPurpose.REALTIME) is False
    assert by_id["gpt-4o"].supports(ModelPurpose.AGENT) is True


def test_model_fetch_error_differentiation(monkeypatch: pytest.MonkeyPatch) -> None:
    """Verify distinct error classification: connection failed, authentication failed, model-list fetch failed."""
    import urllib.error

    # 1. Authentication Failed (HTTP 401)
    def auth_fail(*_args, **_kwargs):
        raise urllib.error.HTTPError(
            url="https://api.openai.com/v1/models",
            code=401,
            msg="Unauthorized",
            hdrs={},
            fp=MagicMock(read=lambda: b'{"error": {"message": "Invalid API key"}}'),
        )

    monkeypatch.setattr("urllib.request.urlopen", auth_fail)
    with pytest.raises(ProviderAuthenticationFailedError) as exc_info:
        fetch_openai_compatible_models(base_url="https://api.openai.com/v1", api_key="bad-key")
    assert issubclass(ProviderAuthenticationFailedError, ProviderValidationError)
    assert "401" in str(exc_info.value) or "authentication failed" in str(exc_info.value).lower()

    # 2. Connection Failed (URLError)
    def conn_fail(*_args, **_kwargs):
        raise urllib.error.URLError("Connection refused")

    monkeypatch.setattr("urllib.request.urlopen", conn_fail)
    with pytest.raises(ProviderConnectionFailedError):
        fetch_openai_compatible_models(base_url="https://api.openai.com/v1", api_key="key")

    # 3. Model-List Fetch Failed (HTTP 404 or empty)
    def not_found_fail(*_args, **_kwargs):
        raise urllib.error.HTTPError(
            url="https://api.openai.com/v1/models",
            code=404,
            msg="Not Found",
            hdrs={},
            fp=MagicMock(read=lambda: b'{"error": {"message": "Not found"}}'),
        )

    monkeypatch.setattr("urllib.request.urlopen", not_found_fail)
    with pytest.raises(ModelListFetchFailedError):
        fetch_openai_compatible_models(
            base_url="https://api.openai.com/v1", api_key="test-api-key"
        )


@pytest.mark.parametrize("provider", ["custom", "openai", "openrouter"])
def test_qwen_token_plan_picker_uses_returned_text_models(tmp_path, monkeypatch, provider):
    monkeypatch.setenv("MANA_HOME", str(tmp_path))
    records = [
        {"id": model_id, "object": "model", "owned_by": "system", "created": 0}
        for model_id in (
            "qwen4-max", "deepseek-v4.1-flash", "glm-5.4", "auto", "decision-model",
            "happywan", "qwen-image-3.0-pro", "wan2.7-image", "wan3.0-video",
            "qwen-audio-3.0-asr-flash", "unknown-model",
        )
    ]
    records.extend([
        {"id": "qwen3.7-max", "deprecated": True},
        {"id": "qwen3.8-max", "output_modalities": ["image"]},
    ])
    response = MagicMock()
    response.__enter__.return_value.read.return_value = json.dumps({"data": records}).encode()

    def fetch(request, **_kwargs):
        assert request.full_url == QWEN_TOKEN_PLAN_BASE_URL + "/models"
        assert request.get_header("Authorization") == "Bearer fixture-key"
        return response

    request = MagicMock(side_effect=fetch)
    monkeypatch.setattr("urllib.request.urlopen", request)
    service = ModelCatalogService()
    current = service.refresh(provider=provider, base_url=QWEN_TOKEN_PLAN_BASE_URL + "/", api_key="fixture-key")
    cached = service.cached(provider=provider, base_url=QWEN_TOKEN_PLAN_BASE_URL)
    expected = ["auto", "decision-model", "deepseek-v4.1-flash", "glm-5.4", "qwen4-max"]
    for catalog in (current, cached):
        agents = filter_models(catalog, ModelPurpose.AGENT)
        assert [model.id for model in agents] == expected
        assert all(model.capabilities == {ModelCapability.TEXT_GENERATION} for model in agents)
        assert all("capabilities" not in model.metadata for model in agents)

    def select(**kwargs):
        if kwargs["title"] == "Embedding model":
            return ""
        assert kwargs["models"] == expected
        return "qwen4-max"

    monkeypatch.setattr("mana_agent.tui.model_picker.select_model", select)
    selected = choose_models(
        provider=provider, base_url=QWEN_TOKEN_PLAN_BASE_URL, api_key="fixture-key",
        timeout_seconds=10, current={},
    )
    assert selected["OPENAI_CHAT_MODEL"] == "qwen4-max"
    request.assert_called_once()


def test_qwen_token_plan_classification_is_scoped_to_the_exact_endpoint():
    for base_url in ("https://example.test/v1", QWEN_TOKEN_PLAN_BASE_URL + "/other"):
        models = descriptors_from_catalog("custom", ["qwen4-max"], base_url=base_url)
        assert not filter_models(models, ModelPurpose.AGENT)


def test_qwen_token_plan_reclassifies_old_openrouter_cache(tmp_path, monkeypatch):
    monkeypatch.setenv("MANA_HOME", str(tmp_path))
    records = [
        {"id": model, "_mana_endpoint": "/models", "capabilities": ["text_generation"]}
        for model in ("deepseek-v4.1-flash", "happywan", "qwen-image-3.0-pro")
    ]
    models = descriptors_from_catalog("openrouter", records, base_url=QWEN_TOKEN_PLAN_BASE_URL)
    assert [item.id for item in filter_models(models, ModelPurpose.AGENT)] == ["deepseek-v4.1-flash"]


@pytest.mark.parametrize(
    ("base_url", "expected_url"),
    [
        ("https://api.anthropic.com", "https://api.anthropic.com/v1/models"),
        ("https://api.anthropic.com/", "https://api.anthropic.com/v1/models"),
        ("https://api.anthropic.com/v1", "https://api.anthropic.com/v1/models"),
        ("https://proxy.example/api/v1", "https://proxy.example/api/v1/models"),
    ],
)
def test_anthropic_model_refresh_uses_versioned_catalog_endpoint(
    monkeypatch: pytest.MonkeyPatch,
    base_url: str,
    expected_url: str,
) -> None:
    """Anthropic catalog refresh must use /v1/models with or without /v1 in base URL."""
    requests: list[str] = []
    response = MagicMock()
    response.__enter__.return_value.read.return_value = json.dumps(
        {"data": [{"id": "claude-sonnet-4-5", "type": "model"}]}
    ).encode()

    def fetch(request: Any, **_kwargs: Any) -> MagicMock:
        requests.append(request.full_url)
        return response

    monkeypatch.setattr("urllib.request.urlopen", fetch)

    models = fetch_provider_models(
        provider="anthropic",
        base_url=base_url,
        api_key="x",
    )

    assert requests == [expected_url]
    assert models == [{"id": "claude-sonnet-4-5", "type": "model"}]


def test_anthropic_catalog_models_are_available_as_agent_models() -> None:
    """Fetched Claude models must not be dropped by capability filtering."""
    descriptors = descriptors_from_catalog(
        "anthropic",
        [
            {"id": "claude-sonnet-4-5", "type": "model"},
            {"id": "claude-future-model", "type": "model"},
        ],
    )

    assert [item.id for item in filter_models(descriptors, ModelPurpose.AGENT)] == [
        "claude-future-model",
        "claude-sonnet-4-5",
    ]
    assert normalize_capabilities("anthropic", "unknown-model") == frozenset()
    assert normalize_capabilities("anthropic", "claude-embed-v1") == frozenset(
        {ModelCapability.EMBEDDING}
    )
    assert normalize_capabilities(
        "anthropic", "claude-sonnet-4-5", [ModelCapability.EMBEDDING]
    ) == frozenset({ModelCapability.EMBEDDING})


def test_anthropic_model_detail_uses_versioned_catalog_endpoint(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    requests: list[str] = []
    response = MagicMock()
    response.__enter__.return_value.read.return_value = json.dumps(
        {"id": "claude-sonnet-4-5", "type": "model"}
    ).encode()

    def fetch(request: Any, **_kwargs: Any) -> MagicMock:
        requests.append(request.full_url)
        return response

    monkeypatch.setattr("urllib.request.urlopen", fetch)

    detail = fetch_provider_model_detail(
        provider="anthropic",
        base_url="https://api.anthropic.com/v1",
        api_key="x",
        model_id="claude-sonnet-4-5",
    )

    assert requests == ["https://api.anthropic.com/v1/models/claude-sonnet-4-5"]
    assert detail == {"id": "claude-sonnet-4-5", "type": "model"}


def test_anthropic_404_message_does_not_give_openai_base_url_advice(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import urllib.error

    def not_found(*_args: Any, **_kwargs: Any) -> None:
        raise urllib.error.HTTPError(
            url="https://api.anthropic.com/v1/models",
            code=404,
            msg="Not Found",
            hdrs={},
            fp=MagicMock(read=lambda: b"{}"),
        )

    monkeypatch.setattr("urllib.request.urlopen", not_found)
    with pytest.raises(ModelListFetchFailedError) as exc_info:
        fetch_provider_models(
            provider="anthropic",
            base_url="https://api.anthropic.com",
            api_key="x",
        )

    message = str(exc_info.value)
    assert "Anthropic" in message
    assert "/v1/models" in message
    assert "OpenAI-compatible" not in message


def test_configuration_tui_shows_anthropic_specific_catalog_404(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import urllib.error

    def not_found(*_args: Any, **_kwargs: Any) -> None:
        raise urllib.error.HTTPError(
            url="https://api.anthropic.com/v1/models",
            code=404,
            msg="Not Found",
            hdrs={},
            fp=MagicMock(read=lambda: b"{}"),
        )

    monkeypatch.setattr("urllib.request.urlopen", not_found)
    draft = ConfigurationDraft(
        original={"MANA_AI_PROVIDER": "anthropic"},
        values={
            "MANA_AI_PROVIDER": "anthropic",
            "ANTHROPIC_API_KEY": "test-anthropic-key",
            "ANTHROPIC_BASE_URL": "https://api.anthropic.com",
        },
    )
    app = ManaConfigurationApp(draft=draft)

    async def run() -> None:
        async with app.run_test():
            from textual.widgets import Button, TabbedContent

            app.query_one(TabbedContent).active = "providers"
            await app.on_button_pressed(
                Button.Pressed(app.query_one("#test-provider", Button))
            )
            status = str(app.query_one("#provider-status").renderable)
            assert "/v1/models" in status
            assert "Anthropic API base URL" in status
            assert "OpenAI-compatible" not in status

    asyncio.run(run())


def test_tui_successful_test_populates_all_capability_dropdowns(monkeypatch: pytest.MonkeyPatch) -> None:
    """Verify testing the provider queries live models and updates every capability dropdown in the TUI."""
    sample_records = [
        {"id": "gpt-4o"},
        {"id": "text-embedding-3-small"},
        {"id": "gpt-image-2.5-sunburst"},
        {"id": "sora-2"},
        {"id": "gpt-4o-realtime-preview"},
        {"id": "whisper-1"},
        {"id": "tts-1"},
    ]
    mock_descriptors = descriptors_from_catalog("openai", sample_records)

    draft = ConfigurationDraft(
        original={"MANA_AI_PROVIDER": "openai"},
        values={"MANA_AI_PROVIDER": "openai", "OPENAI_API_KEY": "test-key"},
    )
    app = ManaConfigurationApp(draft=draft)

    async def run() -> None:
        async with app.run_test() as pilot:
            from textual.widgets import TabbedContent

            tabs = app.query_one(TabbedContent)
            tabs.active = "providers"
            await pilot.pause()

            # Mock the catalog service refresh to return our normalized descriptors
            app.catalog_service.refresh = MagicMock(return_value=mock_descriptors)

            from textual.widgets import Button

            button = app.query_one("#test-provider", Button)
            await app.on_button_pressed(Button.Pressed(button))
            await pilot.pause()

            status = str(app.query_one("#provider-status").renderable)
            assert "Connected" in status
            assert "agent" in status
            assert "image" in status
            assert "video" in status
            assert "realtime" in status
            assert "transcription" in status

            # Check high model dropdown has gpt-4o
            high_select = app.query_one("#high-model")
            assert any(val == "gpt-4o" for _, val in high_select._options)

            # Check image model dropdown has gpt-image-2.5-sunburst
            image_select = app.query_one("#media-image-model")
            assert any(val == "gpt-image-2.5-sunburst" for _, val in image_select._options)

            # Check video model dropdown has sora-2
            video_select = app.query_one("#media-video-model")
            assert any(val == "sora-2" for _, val in video_select._options)

            # Check realtime model dropdown has gpt-4o-realtime-preview in Live tab
            realtime_select = app.query_one("#live-model")
            assert any(val == "gpt-4o-realtime-preview" for _, val in realtime_select._options)

            # Check transcription model dropdown has whisper-1
            transcription_select = app.query_one("#media-transcription-model")
            assert any(val == "whisper-1" for _, val in transcription_select._options)

            # Check voice model dropdown has tts-1
            voice_select = app.query_one("#media-voice-model")
            assert any(val == "tts-1" for _, val in voice_select._options)

    asyncio.run(run())


def test_tui_anthropic_provider_test_populates_agent_models(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Exercise the key test from the HTTP response through to the selectors."""
    requests: list[Any] = []
    response = MagicMock()
    response.__enter__.return_value.read.return_value = json.dumps({
        "data": [
            {"id": "claude-sonnet-4-5", "type": "model", "capabilities": {"image_input": {"supported": True}}},
            {"id": "claude-future-model", "type": "model", "capabilities": {"image_input": {"supported": False}}},
        ],
        "has_more": False,
    }).encode()

    def fetch(request: Any, **_kwargs: Any) -> MagicMock:
        requests.append(request)
        return response

    monkeypatch.setattr("urllib.request.urlopen", fetch)
    monkeypatch.setattr("mana_agent.config.catalog_service.save_model_cache", lambda *_args: None)
    draft = ConfigurationDraft(
        original={"MANA_AI_PROVIDER": "anthropic"},
        values={"MANA_AI_PROVIDER": "anthropic", "ANTHROPIC_API_KEY": "test-key"},
    )
    app = ManaConfigurationApp(draft=draft)

    async def run() -> None:
        async with app.run_test() as pilot:
            from textual.widgets import Button

            button = app.query_one("#test-provider", Button)
            await app.on_button_pressed(Button.Pressed(button))
            await pilot.pause()

            assert "Connected · 2 agent" in str(app.query_one("#provider-status").renderable)
            by_id = {model.id: model for model in app._models}
            assert ModelCapability.IMAGE_INPUT in by_id["claude-sonnet-4-5"].capabilities
            assert ModelCapability.IMAGE_INPUT not in by_id["claude-future-model"].capabilities
            for selector in ("#high-model", "#coding-model", "#fast-model"):
                options = app.query_one(selector)._options
                assert {value for _, value in options} >= {
                    "claude-sonnet-4-5",
                    "claude-future-model",
                }

    asyncio.run(run())
    assert len(requests) == 1
    assert requests[0].full_url == "https://api.anthropic.com/v1/models"
    assert requests[0].get_header("X-api-key") == "test-key"
    assert requests[0].get_header("Anthropic-version") == "2023-06-01"


def test_tui_gracefully_handles_zero_models_for_capability(monkeypatch: pytest.MonkeyPatch) -> None:
    """Verify that if a provider has no models for a given capability, the dropdown gracefully shows an empty state."""
    sample_records = [
        {"id": "gpt-4o"},
    ]
    mock_descriptors = descriptors_from_catalog("openai", sample_records)

    draft = ConfigurationDraft(
        original={"MANA_AI_PROVIDER": "openai"},
        values={"MANA_AI_PROVIDER": "openai", "OPENAI_API_KEY": "test-key"},
    )
    app = ManaConfigurationApp(draft=draft)

    async def run() -> None:
        async with app.run_test() as pilot:
            from textual.widgets import TabbedContent

            tabs = app.query_one(TabbedContent)
            tabs.active = "providers"
            await pilot.pause()

            app.catalog_service.refresh = MagicMock(return_value=mock_descriptors)

            from textual.widgets import Button

            button = app.query_one("#test-provider", Button)
            await app.on_button_pressed(Button.Pressed(button))
            await pilot.pause()

            # Video has no compatible models
            video_select = app.query_one("#media-video-model")
            assert any("No compatible models discovered" in label for label, _ in video_select._options)

            # Image has no compatible models
            image_select = app.query_one("#media-image-model")
            assert any("No compatible models discovered" in label for label, _ in image_select._options)

    asyncio.run(run())


def test_provider_switch_clears_models_and_invalidates_stale_selections() -> None:
    """Verify switching providers immediately clears cached models and invalidates previous selections."""
    draft = ConfigurationDraft(
        original={
            "MANA_AI_PROVIDER": "openai",
            "OPENAI_CHAT_MODEL": "gpt-4o",
            "MANA_PRIMARY_MODEL": "gpt-4o",
            "media": {
                "image": {"model": "gpt-image-2.5-sunburst", "enabled": True},
                "video": {"model": "sora-2", "enabled": True},
            },
        },
        values={
            "MANA_AI_PROVIDER": "openai",
            "OPENAI_CHAT_MODEL": "gpt-4o",
            "MANA_PRIMARY_MODEL": "gpt-4o",
            "media": {
                "image": {"model": "gpt-image-2.5-sunburst", "enabled": True},
                "video": {"model": "sora-2", "enabled": True},
            },
        },
    )
    app = ManaConfigurationApp(draft=draft)

    async def run() -> None:
        async with app.run_test() as pilot:
            from textual.widgets import Select

            # Switch provider from openai to openrouter
            provider_select = app.query_one("#provider-select", Select)
            provider_select.value = "openrouter"
            await pilot.pause()

            # In-memory models cleared
            assert app._models == []
            assert app._provider_validated is False

            # Model dropdowns reset to empty/prompt
            high_select = app.query_one("#high-model", Select)
            assert any("Test provider to discover models" in label for label, _ in high_select._options)

            image_select = app.query_one("#media-image-model", Select)
            assert any("Test provider to discover models" in label for label, _ in image_select._options)

            # Stale models in draft values purged
            assert "OPENAI_CHAT_MODEL" not in app.draft.values
            assert "MANA_PRIMARY_MODEL" not in app.draft.values
            assert app.draft.values["media"]["image"]["model"] == ""
            assert app.draft.values["media"]["video"]["model"] == ""
            assert app.draft.values["media"]["image"]["provider"] == "openrouter"

            # Hint updated across capability tabs
            hint = app.query_one("#media-image-active-provider")
            assert "Active provider: openrouter" in str(hint.renderable)

    asyncio.run(run())


def test_tab_switching_does_not_make_duplicate_api_calls() -> None:
    """Verify switching tabs does not trigger redundant API calls."""
    sample_records = [{"id": "gpt-4o"}]
    mock_descriptors = descriptors_from_catalog("openai", sample_records)

    draft = ConfigurationDraft(
        original={"MANA_AI_PROVIDER": "openai"},
        values={"MANA_AI_PROVIDER": "openai"},
    )
    app = ManaConfigurationApp(draft=draft)

    async def run() -> None:
        async with app.run_test() as pilot:
            from textual.widgets import TabbedContent

            tabs = app.query_one(TabbedContent)
            tabs.active = "providers"
            await pilot.pause()

            mock_refresh = MagicMock(return_value=mock_descriptors)
            app.catalog_service.refresh = mock_refresh

            from textual.widgets import Button

            button = app.query_one("#test-provider", Button)
            await app.on_button_pressed(Button.Pressed(button))
            await pilot.pause()
            assert mock_refresh.call_count == 1

            # Switch tabs
            from textual.widgets import TabbedContent

            tabs = app.query_one(TabbedContent)
            tabs.active = "media-image"
            await pilot.pause()
            tabs.active = "media-voice"
            await pilot.pause()
            tabs.active = "media-video"
            await pilot.pause()
            tabs.active = "live"
            await pilot.pause()
            tabs.active = "media-transcription"
            await pilot.pause()

            # No extra calls were made
            assert mock_refresh.call_count == 1

    asyncio.run(run())
