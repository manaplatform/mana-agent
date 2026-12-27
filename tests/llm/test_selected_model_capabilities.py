from __future__ import annotations

import asyncio
from datetime import datetime, timedelta, timezone

import httpx

from mana_agent.config.selected_model_capabilities import TOOL_REQUIREMENTS, SelectedModel, inspect_selected_models
from mana_agent.llm import registry as capabilities
from mana_agent.llm.capabilities import ModelProfile, metadata_facts, observation
from mana_agent.llm.discovery import ModelDiscoveryService
from mana_agent.llm.engine import create_model
from mana_agent.model_routing.profiles import current_routing_evidence, profiles_for_pinned_models


def test_selected_metadata_is_scoped_cached_and_refreshed_without_inference(tmp_path, monkeypatch):
    monkeypatch.setenv("MANA_HOME", str(tmp_path))
    from mana_agent.config.user_config import save_user_secrets

    save_user_secrets({"OPENROUTER_API_KEY": "fixture-account"})
    registry = capabilities.ModelCapabilityRegistry(tmp_path / "capabilities.json")
    monkeypatch.setattr(capabilities, "GLOBAL_CAPABILITY_REGISTRY", registry)
    calls = []
    base = "https://openrouter.ai/api/v1"
    model = "example/selected"
    role = {"main": SelectedModel(model, TOOL_REQUIREMENTS), "tool": SelectedModel(model, TOOL_REQUIREMENTS)}

    def handle(request):
        assert request.method == "GET"
        if request.url.host == "models.dev":
            assert "authorization" not in request.headers
            return httpx.Response(200, json={"openrouter": {"models": {model: {
                "id": model, "tool_call": True, "reasoning": True, "structured_output": True,
                "limit": {"context": 32768, "output": 4096},
                "modalities": {"input": ["text", "image"], "output": ["text"]},
            }}}})
        assert request.headers["authorization"] == "Bearer fixture-account"
        if request.url.path != "/api/v1/models":
            return httpx.Response(404)
        calls.append(request.url.path)
        if len(calls) == 3:
            return httpx.Response(200, json={"data": [{"id": "example/unselected"}]})
        return httpx.Response(200, json={"data": [
            {"id": model, "streaming": True, "tool_calling": len(calls) > 1,
             "pricing": {"prompt": "0"}, "supported_api_endpoints": ["/v1/responses"]},
            {"id": "example/unselected", "tool_calling": True},
        ]})

    async def run():
        async with httpx.AsyncClient(transport=httpx.MockTransport(handle)) as client:
            request = dict(provider="openrouter", base_url=base, api_key="fixture-account", selections=role)
            discovery = ModelDiscoveryService(registry=registry, client=client)
            result = await inspect_selected_models(discovery, **request)
            assert set(result["diagnostics"]) == {"main", "tool"}
            assert "Unsupported: Tool calling" in result["diagnostics"]["tool"]
            assert result["refresh_at"]

            engine = create_model(provider="openrouter", model=model, api_key="fixture-account", base_url=base)
            profile = engine.profile(observed_only=True)
            assert engine.endpoint == "responses"
            assert all(profile.supports(name) for name in ("reasoning", "streaming", "input_image", "native_structured_output"))
            assert profile.is_unknown("tool_choice")
            assert profile.catalog_pricing == {"input": 0.0}
            assert profile.max_output_tokens == 4096
            candidate, = profiles_for_pinned_models([model], default_provider="openrouter")
            assert not candidate.can_tool_call and not candidate.configuration["pricing_known"]
            assert candidate.configuration["token_prices"] == {"input_cost_per_million": 0.0}
            assert current_routing_evidence(candidate, profile).context_window == 32768

            await inspect_selected_models(discovery, **request)
            assert len(calls) == 1
            generic, = registry.list_profiles("openrouter")
            generic.metadata["provider_catalog_observed_at"] = (datetime.now(timezone.utc) - timedelta(days=2)).isoformat()
            registry.register(generic, persist=True)
            reopened = ModelDiscoveryService(registry=registry, client=client)
            assert (await inspect_selected_models(reopened, **request))["diagnostics"] == {}
            assert len(calls) == 2
            latest = ModelDiscoveryService(registry=registry, client=client)
            withdrawn = await inspect_selected_models(latest, force=True, **request)
            assert "Could not verify" in withdrawn["diagnostics"]["main"]
            assert engine.profile(observed_only=True).is_unknown("tool_calling")

    asyncio.run(run())


def test_pinned_candidate_does_not_create_capability_evidence(tmp_path, monkeypatch):
    monkeypatch.setenv("MANA_HOME", str(tmp_path))
    monkeypatch.setattr(capabilities, "GLOBAL_CAPABILITY_REGISTRY", capabilities.ModelCapabilityRegistry(tmp_path / "cache.json"))
    candidate, = profiles_for_pinned_models(["openai/gpt-4.1-mini"])
    assert candidate.capability_descriptor.is_unknown("tool_calling")
    assert candidate.capability_descriptor.is_unknown("native_structured_output")
    assert not candidate.can_tool_call
    assert not candidate.configuration["pricing_known"]


def test_advertised_parameters_do_not_grant_unlisted_modes():
    facts = metadata_facts({"supported_parameters": ["tool_choice", "reasoning_effort"]}, source="provider")
    profile = ModelProfile(provider="openrouter", model_id="example/model", facts=facts)
    assert profile.supports("tool_choice")
    assert not profile.supports_value("tool_choice", "required")
    assert not profile.supports_value("reasoning_effort", "high")


def test_omitted_model_mode_withdraws_older_provider_observation():
    profile = ModelProfile(provider="openrouter", model_id="example/model", observations={"tool_choice": [
        observation(["required"], source="provider"),
        observation(None, source="provider", method="omitted_in_refreshed_metadata"),
    ]})
    assert not profile.supports_value("tool_choice", "required")
