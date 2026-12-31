"""Controlled transports only. Running this suite never contacts a paid endpoint."""
from __future__ import annotations
import asyncio
import json
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
import httpx
import pytest
from mana_agent.config.model_catalog import ModelCapability, QWEN_TOKEN_PLAN_BASE_URL, descriptors_from_catalog
from mana_agent.llm.discovery import ModelDiscoveryService
from mana_agent.llm.registry import ModelCapabilityRegistry
from mana_agent.llm.capabilities import CapabilityState
from mana_agent.llm.probes import run_capability_probe
from mana_agent.llm.messages import ToolCall
from mana_agent.llm.types import ModelResponse, Usage


def test_discovery_paginates_and_checks_exact_detail_identity(tmp_path, monkeypatch):
    calls = []
    def handle(request):
        calls.append(request)
        if request.url.path == "/v1/models":
            if request.url.params.get("after") == "a":
                return httpx.Response(200, json={"data": [{"id": "b"}], "has_more": False})
            return httpx.Response(200, json={"data": [{"id": "a"}], "has_more": True, "last_id": "a"})
        model = request.url.path.rsplit("/", 1)[-1]
        return httpx.Response(200, json={"id": model, "context_window": 4096})
    async def execute():
        async with httpx.AsyncClient(transport=httpx.MockTransport(handle)) as client:
            service = ModelDiscoveryService(registry=ModelCapabilityRegistry(tmp_path / "profiles.json"), client=client)
            return await service.fetch_records(provider="openai", base_url="https://provider.example/v1", api_key="test")
    records = asyncio.run(execute())
    assert [record["id"] for record in records] == ["a", "b"]
    assert all(record["context_window"] == 4096 for record in records)
    assert len(calls) == 4
    assert all(request.headers["authorization"] == "Bearer test" for request in calls)


def test_catalog_exact_provider_endpoint_and_model_identity(tmp_path, monkeypatch):
    monkeypatch.setenv("MANA_HOME", str(tmp_path))
    registry = ModelCapabilityRegistry(tmp_path / "profiles.json")
    service = ModelDiscoveryService(registry=registry)
    async def records(**kwargs):
        return [{"id": "org/model"}, {"id": "model"}]
    async def catalog():
        return {"openai": {"models": {"org/model": {"tool_call": True}}}, "custom": {"models": {"model": {"reasoning": True}}}}
    monkeypatch.setattr(service, "fetch_records", records)
    monkeypatch.setattr(service, "catalog", catalog)
    profiles = asyncio.run(service.discover(provider="openai", base_url="https://api.openai.com/v1", api_key="test"))
    assert profiles[0].supports("tool_calling")
    assert not profiles[1].supports("tool_calling")
    assert not profiles[1].supports("reasoning")
    mirror = asyncio.run(service.discover(provider="openai", base_url="https://provider.example/v1", api_key="test"))
    assert mirror[0].is_unknown("tool_calling")


@pytest.mark.parametrize("provider", ["custom", "openai", "openrouter"])
def test_qwen_token_plan_capability_metadata(tmp_path, monkeypatch, provider):
    monkeypatch.setenv("MANA_HOME", str(tmp_path))
    service = ModelDiscoveryService(registry=ModelCapabilityRegistry(tmp_path / "profiles.json"))
    records = [{"id": "deepseek-v4.1-flash"}, {"id": "auto"}, {"id": "glm-5.4", "tool_calling": False}]
    metadata = {
        "tool_call": True, "reasoning": True, "structured_output": True,
        "modalities": {"input": ["text", "image"], "output": ["text"]},
        "limit": {"context": 1_000_000, "output": 262_144},
    }
    catalog = {
        "alibaba-token-plan": {
            "api": QWEN_TOKEN_PLAN_BASE_URL,
            "models": {
                "deepseek-v4.1-flash": {
                    **metadata, "structured_output": False, "limit": {"context": 1_000_000, "output": 384_000},
                },
                "glm-5.4": metadata,
                "auto": {"id": "different-id", "tool_call": True},
                "unlisted": metadata,
            },
        },
    }
    cache = tmp_path / "cache" / "models-dev.json"
    cache.parent.mkdir(exist_ok=True)
    saved = {"catalog": catalog, "fetched_at": datetime.now(timezone.utc).isoformat()}
    cache.write_text(json.dumps(saved))

    async def fetch_records(**kwargs):
        return records

    monkeypatch.setattr(service, "fetch_records", fetch_records)
    profiles = asyncio.run(service.discover(
        provider=provider, base_url=QWEN_TOKEN_PLAN_BASE_URL + "/", api_key="fixture-key",
        default_headers={}, query_params={},
    ))
    deepseek, auto, glm = profiles
    assert deepseek.fact("tool_calling").source == "models.dev"
    assert deepseek.is_unsupported("native_structured_output")
    assert deepseek.supports("input_image")
    assert deepseek.is_unknown("tool_choice")
    assert auto.is_unknown("tool_calling")
    assert glm.is_unsupported("tool_calling")

    descriptors = descriptors_from_catalog(provider, records, base_url=QWEN_TOKEN_PLAN_BASE_URL)
    assert [model.id for model in descriptors] == ["auto", "deepseek-v4.1-flash", "glm-5.4"]
    assert descriptors[1].capabilities == {
        ModelCapability.TEXT_GENERATION, ModelCapability.TOOL_CALLING, ModelCapability.REASONING,
        ModelCapability.IMAGE_INPUT,
    }
    assert descriptors[1].context_window == deepseek.context_window == 1_000_000
    assert descriptors[1].max_output_tokens == deepseek.max_output_tokens == 384_000
    assert ModelCapability.TOOL_CALLING not in descriptors[0].capabilities
    assert ModelCapability.TOOL_CALLING not in descriptors[2].capabilities
    assert ModelCapability.STRUCTURED_OUTPUT in descriptors[2].capabilities

    saved["fetched_at"] = (datetime.now(timezone.utc) - timedelta(days=2)).isoformat()
    cache.write_text(json.dumps(saved))
    stale, = descriptors_from_catalog(provider, records[:1], base_url=QWEN_TOKEN_PLAN_BASE_URL)
    assert stale.capabilities == {ModelCapability.TEXT_GENERATION}


def test_qwen_token_plan_rejects_mismatched_catalog_endpoint(tmp_path, monkeypatch):
    monkeypatch.setenv("MANA_HOME", str(tmp_path))
    service = ModelDiscoveryService(registry=ModelCapabilityRegistry(tmp_path / "profiles.json"))

    async def fetch_records(**kwargs):
        return [{"id": "qwen4-max"}]

    async def catalog():
        return {"alibaba-token-plan": {
            "api": "https://other.example/v1", "models": {"qwen4-max": {"tool_call": True}},
        }}

    monkeypatch.setattr(service, "fetch_records", fetch_records)
    monkeypatch.setattr(service, "catalog", catalog)
    profile, = asyncio.run(service.discover(
        provider="custom", base_url=QWEN_TOKEN_PLAN_BASE_URL, api_key="fixture-key",
        default_headers={}, query_params={},
    ))
    assert profile.is_unknown("tool_calling")


def test_repeated_discovery_keeps_endpoint_evidence_separate(tmp_path, monkeypatch):
    registry = ModelCapabilityRegistry(tmp_path / "profiles.json")
    discovery = ModelDiscoveryService(registry=registry)
    monkeypatch.setenv("MANA_HOME", str(tmp_path))

    async def records(*, base_url, **options):
        return [{"id": "same", "tool_calling": base_url.endswith("/first")}]

    async def catalog():
        return {}

    monkeypatch.setattr(discovery, "fetch_records", records)
    monkeypatch.setattr(discovery, "catalog", catalog)
    first, = asyncio.run(discovery.discover(provider="openai", base_url="https://provider.example/first", api_key="test"))
    second, = asyncio.run(discovery.discover(provider="openai", base_url="https://provider.example/second", api_key="test"))

    assert first.configuration_fingerprint != second.configuration_fingerprint
    assert registry.get("openai", "same", first.configuration_fingerprint).supports("tool_calling")
    assert registry.get("openai", "same", second.configuration_fingerprint).fact("tool_calling").state is CapabilityState.UNSUPPORTED


def test_discovery_failure_has_no_offline_model_default(tmp_path):
    def handle(request):
        return httpx.Response(401, json={"error": "unauthorized"})
    async def execute():
        async with httpx.AsyncClient(transport=httpx.MockTransport(handle)) as client:
            service = ModelDiscoveryService(registry=ModelCapabilityRegistry(tmp_path / "profiles.json"), client=client)
            await service.fetch_records(provider="openai", base_url="https://provider.example/v1", api_key="test")
    with pytest.raises(httpx.HTTPStatusError):
        asyncio.run(execute())


class ProbeAdapter:
    def __init__(self, result=None, error=None):
        self.result, self.error, self.calls = result, error, []
    async def generate(self, request, **_native_options):
        self.calls.append(request)
        if self.error:
            raise self.error
        return self.result


def probe_engine(profile, adapter, governor):
    return SimpleNamespace(provider="openai", model="test-model", parameters={}, timeout=1, adapter=adapter,
        context_cost_governor=governor, _adapter=lambda: adapter, _reserve=lambda request: "reservation",
        profile=lambda *_args: profile)


class Governor:
    enabled = True
    def __init__(self):
        self.completed, self.released = [], []
    def record_model_call(self, identity, **kwargs):
        self.completed.append(identity)
    def release_reservation(self, identity, **kwargs):
        self.released.append(identity)


def test_tool_probe_one_request_never_executes_a_tool(native_profile):
    adapter = ProbeAdapter(ModelResponse(tool_calls=[ToolCall(id="synthetic", name="mana_capability_echo", args={"value": "mana-capability-ok"})], usage=Usage(total_tokens=4)))
    governor = Governor()
    result = asyncio.run(run_capability_probe(probe_engine(native_profile, adapter, governor), "tool_calling", user_initiated=True, consent=True))
    assert result.state is CapabilityState.SUPPORTED
    assert len(adapter.calls) == 1
    assert adapter.calls[0].tools[0]["name"] == "mana_capability_echo"
    assert governor.completed == ["reservation"]


@pytest.mark.parametrize("status,code,parameter,expected", [
    (400, "unsupported_parameter", "tools", CapabilityState.UNSUPPORTED),
    (401, "invalid_api_key", "tools", CapabilityState.UNKNOWN),
    (429, "rate_limit", "tools", CapabilityState.UNKNOWN),
    (503, "overloaded", "tools", CapabilityState.UNKNOWN),
    (400, "unsupported_parameter", "temperature", CapabilityState.UNKNOWN),
])
def test_probe_failures_do_not_guess_unsupported(native_profile, status, code, parameter, expected):
    error = RuntimeError("controlled provider error")
    error.status_code, error.body = status, {"error": {"code": code, "param": parameter}}
    adapter, governor = ProbeAdapter(error=error), Governor()
    result = asyncio.run(run_capability_probe(probe_engine(native_profile, adapter, governor), "tool_calling", user_initiated=True, consent=True))
    assert result.state is expected
    assert len(adapter.calls) == 1
    assert governor.released == ["reservation"]


def test_probe_cancellation_interrupts_without_replay(native_profile):
    class Slow(ProbeAdapter):
        cancelled = False
        async def generate(self, request, **_native_options):
            self.calls.append(request)
            try:
                await asyncio.sleep(60)
            except asyncio.CancelledError:
                self.cancelled = True
                raise
    adapter, governor = Slow(), Governor()
    async def execute():
        cancel = asyncio.Event()
        task = asyncio.create_task(run_capability_probe(probe_engine(native_profile, adapter, governor), "tool_calling", user_initiated=True, consent=True, cancel=cancel))
        await asyncio.sleep(0)
        cancel.set()
        with pytest.raises(asyncio.CancelledError):
            await task
    asyncio.run(execute())
    assert len(adapter.calls) <= 1
    assert adapter.cancelled
    assert governor.released == ["reservation"]


def test_public_catalog_never_inherits_provider_auth_or_headers(monkeypatch, tmp_path):
    monkeypatch.setenv("MANA_HOME", str(tmp_path))
    async def execute():
        def handler(request):
            assert request.url.host == "models.dev"
            assert "authorization" not in request.headers
            assert "x-api-key" not in request.headers
            return httpx.Response(200, json={})
        async with httpx.AsyncClient(transport=httpx.MockTransport(handler),
                headers={"Authorization": "Bearer provider-key", "X-API-Key": "provider-key"}) as client:
            assert await ModelDiscoveryService(client=client).catalog() == {}
    asyncio.run(execute())


@pytest.mark.parametrize("warmup_fails", [False, True])
def test_public_catalog_warmup_is_shared_with_foreground_and_survives_waiter_cancellation(
    tmp_path, monkeypatch, warmup_fails,
):
    from datetime import datetime, timezone
    from threading import Event

    monkeypatch.setenv("MANA_HOME", str(tmp_path))
    started = Event()
    release = Event()
    reads = []
    observed_at = datetime.now(timezone.utc)

    async def read(_service, path):
        reads.append(path)
        started.set()
        while not release.is_set():
            await asyncio.sleep(0.01)
        if warmup_fails:
            raise httpx.ReadTimeout("fixture catalog timeout")
        return {"openai": {}}, observed_at

    monkeypatch.setattr(ModelDiscoveryService, "_read_public_catalog", read)
    ModelDiscoveryService().warm_public_catalog()

    async def execute():
        foreground = ModelDiscoveryService()
        abandoned = asyncio.create_task(foreground.catalog())
        await asyncio.sleep(0)
        abandoned.cancel()
        with pytest.raises(asyncio.CancelledError):
            await abandoned

        waiting = asyncio.create_task(foreground.catalog())
        await asyncio.sleep(0)
        release.set()
        if warmup_fails:
            with pytest.raises(httpx.ReadTimeout):
                await waiting
            assert not hasattr(foreground, "catalog_observed_at")
        else:
            assert await waiting == {"openai": {}}
            assert foreground.catalog_observed_at == observed_at

    try:
        assert started.wait(2)
        ModelDiscoveryService().warm_public_catalog()
        asyncio.run(execute())
        assert reads == [tmp_path / "cache" / "models-dev.json"]
    finally:
        release.set()


def test_expired_public_catalog_warmup_refreshes_and_foreground_joins(tmp_path, monkeypatch):
    import json
    from datetime import datetime, timedelta, timezone

    monkeypatch.setenv("MANA_HOME", str(tmp_path))
    cache_dir = tmp_path / "cache"
    cache_dir.mkdir()
    cache_path = cache_dir / "models-dev.json"
    cache_path.write_text(json.dumps({
        "fetched_at": (datetime.now(timezone.utc) - timedelta(days=2)).isoformat(),
        "etag": "\"expired\"",
        "catalog": {"openai": {"models": {"stale-model": {"id": "stale-model"}}}},
    }))
    fresh = {"openai": {"models": {"gpt-6-luna": {"id": "gpt-6-luna", "limit": {"context": 1050000}}}}}
    requests = []

    def handler(request):
        requests.append(request)
        assert request.url.host == "models.dev"
        assert "authorization" not in request.headers
        return httpx.Response(200, json=fresh, headers={"etag": "\"fresh\""})

    real_client = httpx.AsyncClient

    def client_factory(*args, **kwargs):
        kwargs["transport"] = httpx.MockTransport(handler)
        return real_client(*args, **kwargs)

    monkeypatch.setattr("mana_agent.llm.discovery.httpx.AsyncClient", client_factory)
    ModelDiscoveryService().warm_public_catalog()

    async def execute():
        catalog = await ModelDiscoveryService().catalog()
        assert catalog == fresh
        saved = json.loads(cache_path.read_text())
        assert saved["catalog"] == fresh
        assert saved["etag"] == "\"fresh\""
        assert datetime.fromisoformat(saved["fetched_at"]) + timedelta(days=1) > datetime.now(timezone.utc)

    asyncio.run(execute())
    assert len(requests) == 1
    assert "\n" not in cache_path.read_text().strip()
