"""Read-only provider discovery and models.dev enrichment; never capability probes."""
from __future__ import annotations

import asyncio
from collections.abc import Iterable
from concurrent.futures import Future
from datetime import datetime, timedelta, timezone
import json
import hashlib
from math import isfinite
from pathlib import Path
from threading import Lock, Thread
from time import monotonic
from typing import Any
from urllib.parse import quote
import httpx
from mana_agent.llm.capabilities import ModelProfile, metadata_facts, observation
from mana_agent.llm.registry import GLOBAL_CAPABILITY_REGISTRY, ModelCapabilityRegistry, metadata_binding
from mana_agent.startup_timing import mark_startup, runtime_startup_cancellation
from mana_agent.workspaces.paths import mana_home


# Catalog HTTP reads allow 15s. Keep the shared refresh deadline above that
# so a public models.dev download is not cancelled while it is still in budget.
_REFRESH_DEADLINE_SECONDS = 20
_CATALOG_HTTP_TIMEOUT_SECONDS = 15
# Python 3.10 keeps asyncio.TimeoutError distinct from builtin TimeoutError.
_REFRESH_TIMEOUT_ERRORS = (TimeoutError, asyncio.TimeoutError)
_public_warmups: dict[Path, Future[tuple[dict[str, Any], datetime]]] = {}
_public_warmups_lock = Lock()


def _public_models(catalog: dict[str, Any], provider: str, base_url: str) -> dict[str, Any]:
    from mana_agent.config.model_catalog import QWEN_TOKEN_PLAN_BASE_URL, is_qwen_token_plan

    entry = catalog.get(provider)
    if is_qwen_token_plan(provider, base_url):
        entry = catalog.get("alibaba-token-plan")
        if not isinstance(entry, dict) or entry.get("api") != QWEN_TOKEN_PLAN_BASE_URL:
            return {}
    elif not public_catalog_applies(provider, base_url):
        return {}
    models = entry.get("models") if isinstance(entry, dict) else None
    return models if isinstance(models, dict) else {}


def public_catalog_applies(provider: str, base_url: str) -> bool:
    from mana_agent.config.model_catalog import is_qwen_token_plan
    from mana_agent.config.provider_registry import PROVIDERS

    return (base_url.rstrip("/") == PROVIDERS.get(provider).default_base_url.rstrip("/")
            or is_qwen_token_plan(provider, base_url))


def _unit_prices(raw: Any, fields: dict[str, str], *, scale: int = 1) -> dict[str, float]:
    if not isinstance(raw, dict):
        return {}
    prices = {}
    for name, field in fields.items():
        value = raw.get(field)
        if value is None or isinstance(value, bool):
            continue
        try:
            price = float(value) * scale
        except (ValueError, TypeError, OverflowError):
            continue
        if isfinite(price) and price >= 0:
            prices[name] = price
    return prices


def _read_cached_catalog(path: Path) -> tuple[dict[str, Any] | None, datetime | None]:
    saved = json.loads(path.read_text()) if path.exists() else None
    if not saved:
        return None, None
    if not isinstance(saved, dict) or not isinstance(saved.get("catalog"), dict):
        raise ValueError("Invalid cached models.dev catalog")
    observed = datetime.fromisoformat(saved["fetched_at"])
    if observed + timedelta(days=1) <= datetime.now(timezone.utc):
        return saved, None
    return saved, observed


def cached_token_plan_models(provider: str, base_url: str) -> dict[str, Any]:
    """Read current public metadata for picker labels without initiating a request."""
    try:
        saved, observed = _read_cached_catalog(mana_home() / "cache" / "models-dev.json")
    except (OSError, ValueError, KeyError, TypeError):
        return {}
    if observed is None or not saved or not isinstance(saved.get("catalog"), dict):
        return {}
    return _public_models(saved["catalog"], provider, base_url)


def _refresh_timeout_error(exc: BaseException) -> BaseException:
    detail = str(exc).strip() or (
        f"Model metadata refresh timed out after {_REFRESH_DEADLINE_SECONDS:g} seconds"
    )
    timeout_type = type(exc) if isinstance(exc, _REFRESH_TIMEOUT_ERRORS) else TimeoutError
    return timeout_type(detail)


class ModelMetadataResolver:
    def __init__(self, registry: ModelCapabilityRegistry | None = None):
        self.registry = registry or GLOBAL_CAPABILITY_REGISTRY

    def resolve(self, model_id: str, provider: str, raw_metadata: dict[str, Any] | None = None, *,
                binding: str = "", endpoint: str = "") -> ModelProfile:
        profile = self.registry.get(provider, model_id, binding) or ModelProfile(
            provider=provider, model_id=model_id, endpoint=endpoint, configuration_fingerprint=binding)
        if raw_metadata:
            facts = metadata_facts(raw_metadata, source="provider", scope=binding)
            for name, observations in profile.observations.items():
                if name not in facts and any(fact.source == "provider" for fact in observations):
                    facts[name] = observation(None, source="provider", scope=binding, method="omitted_in_refreshed_metadata")
            profile.metadata = dict(raw_metadata)
            profile = self.registry.merge(profile, facts)
        return profile


class ModelDiscoveryService:
    def __init__(self, resolver: ModelMetadataResolver | None = None, registry: ModelCapabilityRegistry | None = None,
                 client: httpx.AsyncClient | None = None):
        self.registry = registry or GLOBAL_CAPABILITY_REGISTRY
        self.resolver = resolver or ModelMetadataResolver(self.registry)
        self.client = client
        self._refresh_lock = Lock()
        self._refreshes: dict[tuple[str, tuple[str, ...]], tuple[Future[list[ModelProfile]], float]] = {}
        self._detail_models: dict[str, set[str]] = {}
        self.last_catalog_error = ""

    def bind_routing_models(self, models: list[tuple[str, str]]) -> None:
        by_provider: dict[str, set[str]] = {}
        for provider, model in models:
            by_provider.setdefault(provider, set()).add(model)
        with self._refresh_lock:
            self._detail_models = by_provider

    async def refresh_metadata(self, *, provider: str, base_url: str, api_key: str,
                               model_id: str, timeout_seconds: float = _REFRESH_DEADLINE_SECONDS, default_headers: dict | None = None,
                               query_params: dict | None = None, additional_model_ids: Iterable[str] = ()) -> list[ModelProfile]:
        """Share a bounded on-demand refresh across callers and event loops."""
        binding = self._connection_binding(provider, base_url, api_key, default_headers or {}, query_params or {})
        with self._refresh_lock:
            detail_models = frozenset(self._detail_models.get(provider, ())) | {model_id, *additional_model_ids}
            key = binding, tuple(sorted(detail_models))
            now = monotonic()
            self._refreshes = {
                key: entry for key, entry in self._refreshes.items()
                if not entry[0].done() or entry[1] > now
            }
            entry = self._refreshes.get(key)
            owner = entry is None
            if owner:
                future: Future[list[ModelProfile]] = Future()
                self._refreshes[key] = (future, 0)
            else:
                future = entry[0]
        if not owner:
            try:
                return await asyncio.wait_for(
                    asyncio.shield(asyncio.wrap_future(future)), timeout=_REFRESH_DEADLINE_SECONDS,
                )
            except _REFRESH_TIMEOUT_ERRORS as exc:
                raise _refresh_timeout_error(exc) from exc

        mark_startup("catalog_refresh_started")
        try:
            task = asyncio.create_task(self.discover(
                provider=provider, base_url=base_url, api_key=api_key,
                timeout_seconds=min(timeout_seconds, _REFRESH_DEADLINE_SECONDS),
                default_headers=default_headers, query_params=query_params,
                detail_models=detail_models, refresh_deadline=monotonic() + _REFRESH_DEADLINE_SECONDS,
            ))
            profiles = await asyncio.wait_for(
                self._wait_for_refresh(task), timeout=_REFRESH_DEADLINE_SECONDS,
            )
        except asyncio.CancelledError:
            with self._refresh_lock:
                self._refreshes.pop(key, None)
            future.set_exception(TimeoutError("Model metadata refresh was cancelled"))
            mark_startup("catalog_refresh_finished", "cancelled")
            raise
        except Exception as exc:
            if isinstance(exc, _REFRESH_TIMEOUT_ERRORS):
                exc = _refresh_timeout_error(exc)
            with self._refresh_lock:
                self._refreshes[key] = (future, monotonic() + 10)
                future.set_exception(exc)
            mark_startup("catalog_refresh_finished", "failed")
            raise exc
        with self._refresh_lock:
            self._refreshes[key] = (future, monotonic() + 30)
            future.set_result(profiles)
        mark_startup("catalog_refresh_finished")
        return profiles

    @staticmethod
    async def _wait_for_refresh(task: asyncio.Task[list[ModelProfile]]) -> list[ModelProfile]:
        cancelled = runtime_startup_cancellation()
        try:
            while cancelled is not None:
                done, _ = await asyncio.wait((task,), timeout=0.05)
                if done:
                    break
                if cancelled.is_set():
                    raise asyncio.CancelledError
            return await task
        finally:
            if not task.done():
                task.cancel()
                await asyncio.gather(task, return_exceptions=True)

    @staticmethod
    def _connection_binding(provider: str, base_url: str, api_key: str, headers: dict, query: dict) -> str:
        return metadata_binding(
            provider, base_url, hashlib.sha256(api_key.encode()).hexdigest(),
            hashlib.sha256(json.dumps(headers, sort_keys=True).encode()).hexdigest(),
            hashlib.sha256(json.dumps(query, sort_keys=True).encode()).hexdigest(),
        )

    async def fetch_records(self, *, provider: str, base_url: str, api_key: str, timeout_seconds: float = 15,
                            default_headers: dict | None = None, query_params: dict | None = None,
                            detail_models: frozenset[str] | None = None) -> list[dict[str, Any]]:
        from mana_agent.config.provider_registry import PROVIDERS
        from mana_agent.config.inference_provider import resolve_inference_connection
        from mana_agent.config.settings import Settings
        definition = PROVIDERS.get(provider)
        if not api_key and definition.auth_method.value != "none":
            raise ValueError(f"{definition.display_name} credentials are required for model discovery")
        if default_headers is None or query_params is None:
            connection = resolve_inference_connection(Settings(), provider=provider, require_api_key=False)
            default_headers = connection.headers if default_headers is None else default_headers
            query_params = connection.query_params if query_params is None else query_params
        headers = dict(default_headers)
        query = query_params
        if definition.inference_protocol == "anthropic_messages":
            headers.setdefault("anthropic-version", "2023-06-01")
            headers["x-api-key"] = api_key
        elif api_key:
            headers["Authorization"] = f"Bearer {api_key}"
        base = base_url.rstrip("/")
        from urllib.parse import urlsplit
        from mana_agent.config.model_catalog import is_qwen_token_plan
        parsed = urlsplit(base)
        if parsed.scheme not in {"http", "https"} or not parsed.hostname or parsed.username or parsed.password or parsed.query or parsed.fragment:
            raise ValueError("Configure an HTTP(S) provider base URL without credentials, query fields, or a fragment")
        if definition.inference_protocol == "anthropic_messages" and not base.endswith("/v1"):
            base += "/v1"
        client = self.client or httpx.AsyncClient(timeout=timeout_seconds, follow_redirects=False)
        records: dict[str, dict[str, Any]] = {}
        try:
            paths = ("/models",) if is_qwen_token_plan(provider, base) else definition.model_catalog_paths
            for path_index, path in enumerate(paths):
                params = dict(query)
                cursors = set()
                for _ in range(100):
                    response = await client.get(base + path, headers=headers, params=params)
                    if path_index and response.status_code in {404, 405}:
                        break
                    response.raise_for_status()
                    payload = response.json()
                    if not isinstance(payload, dict) or not isinstance(payload.get("data"), list):
                        raise ValueError("Provider catalog has no model records")
                    for record in payload["data"]:
                        if not isinstance(record, dict) or not isinstance(record.get("id"), str) or not record["id"]:
                            raise ValueError("Provider returned an invalid model record")
                        records[record["id"]] = {**records.get(record["id"], {}), **record}
                    cursor = payload.get("next_cursor")
                    if not payload.get("has_more") and not cursor:
                        break
                    cursor = cursor or payload.get("last_id") or (payload["data"][-1]["id"] if payload["data"] else None)
                    if not cursor or cursor in cursors:
                        raise ValueError("Provider model pagination did not advance")
                    cursors.add(cursor)
                    params["cursor" if payload.get("next_cursor") else "after_id" if definition.inference_protocol == "anthropic_messages" else "after"] = cursor
                else:
                    raise ValueError("Provider model catalog exceeds the bounded pagination limit")
            if definition.model_detail_path:
                semaphore = asyncio.Semaphore(2)
                async def detail(record):
                    async with semaphore:
                        response = await client.get(base + definition.model_detail_path.format(model=quote(record["id"], safe="")), headers=headers, params=query)
                        if response.status_code in {404, 405}:
                            return record
                        response.raise_for_status()
                        value = response.json()
                        if isinstance(value, dict):
                            value = value.get("data", value)
                        if not isinstance(value, dict) or value.get("id") != record["id"]:
                            raise ValueError("Provider detail identity does not match the requested model")
                        return {**record, **value}
                detailed = await asyncio.gather(*(detail(record) for model, record in records.items()
                                                  if detail_models is None or model in detail_models))
                records.update((record["id"], record) for record in detailed)
            return list(records.values())
        finally:
            if self.client is None:
                await client.aclose()

    def warm_public_catalog(self) -> None:
        """Start a bounded read that foreground discovery can join."""
        path = mana_home() / "cache" / "models-dev.json"
        with _public_warmups_lock:
            if path in _public_warmups:
                return
            result: Future[tuple[dict[str, Any], datetime]] = Future()
            result.set_running_or_notify_cancel()
            _public_warmups[path] = result

        async def read() -> tuple[dict[str, Any], datetime]:
            return await asyncio.wait_for(
                self._read_public_catalog(path), timeout=_REFRESH_DEADLINE_SECONDS - 0.25,
            )

        def warm() -> None:
            try:
                result.set_result(asyncio.run(read()))
            except Exception as exc:
                # Deliver the error to any foreground waiter. The next refresh
                # can retry, and the persisted evidence keeps its original age.
                result.set_exception(exc)
            finally:
                with _public_warmups_lock:
                    del _public_warmups[path]

        thread = Thread(target=warm, name="mana-public-model-catalog", daemon=True)
        try:
            thread.start()
        except RuntimeError:
            with _public_warmups_lock:
                del _public_warmups[path]
            result.set_exception(OSError("The public catalog warmup could not start"))

    async def catalog(self) -> dict[str, Any]:
        """Public catalog fetch never receives provider credentials or prompt data."""
        path = mana_home() / "cache" / "models-dev.json"
        with _public_warmups_lock:
            warmup = _public_warmups.get(path) if self.client is None else None
        if warmup is None:
            catalog, observed_at = await self._read_public_catalog(path)
        else:
            # A cancelled wrapper cannot cancel the worker's running future.
            catalog, observed_at = await asyncio.wrap_future(warmup)
        self.catalog_observed_at = observed_at
        return catalog

    async def _read_public_catalog(self, path: Path) -> tuple[dict[str, Any], datetime]:
        from mana_agent.workspaces.store import atomic_write_json

        saved, observed_at = await asyncio.to_thread(_read_cached_catalog, path)
        if saved and observed_at is not None:
            return saved["catalog"], observed_at
        # Reuse an injected transport for tests, but construct the public request
        # independently of its defaults, including auth, cookies and headers.
        client = self.client or httpx.AsyncClient(timeout=_CATALOG_HTTP_TIMEOUT_SECONDS, follow_redirects=False)
        try:
            headers = {"If-None-Match": saved["etag"]} if saved and saved.get("etag") else {}
            request = httpx.Request("GET", "https://models.dev/api.json?type=all", headers=headers,
                                    extensions={"timeout": dict.fromkeys(
                                        ("connect", "read", "write", "pool"), _CATALOG_HTTP_TIMEOUT_SECONDS,
                                    )})
            response = await client.send(request, stream=True, auth=None, follow_redirects=False)
            try:
                if response.status_code == 304 and saved:
                    observed_at = datetime.now(timezone.utc)
                    saved["fetched_at"] = observed_at.isoformat()
                    await asyncio.to_thread(atomic_write_json, path, saved, indent=None)
                    return saved["catalog"], observed_at
                response.raise_for_status()
                pieces, size = [], 0
                async for piece in response.aiter_bytes():
                    size += len(piece)
                    if size > 32 * 1024 * 1024:
                        raise ValueError("models.dev catalog exceeds the 32 MiB input bound")
                    pieces.append(piece)
                catalog = await asyncio.to_thread(json.loads, b"".join(pieces))
                if not isinstance(catalog, dict):
                    raise ValueError("Invalid models.dev catalog")
                observed_at = datetime.now(timezone.utc)
                await asyncio.to_thread(atomic_write_json, path,
                    {"fetched_at": observed_at.isoformat(), "etag": response.headers.get("etag"), "catalog": catalog}, indent=None)
                return catalog, observed_at
            finally:
                await response.aclose()
        finally:
            if self.client is None:
                await client.aclose()

    async def _public_catalog_for_refresh(
        self, deadline: float | None,
    ) -> tuple[dict[str, Any] | None, datetime | None]:
        from mana_agent.evals.recorder import record_current

        async def read_catalog():
            result = await self.catalog()
            return result, getattr(self, "catalog_observed_at", None)

        try:
            if deadline is None:
                catalog = await read_catalog()
            else:
                # Leave time for cancellation and merging before the outer deadline.
                remaining = max(0, deadline - monotonic() - 0.25)
                catalog = await asyncio.wait_for(read_catalog(), timeout=remaining)
            self.last_catalog_error = ""
            return catalog
        except (httpx.HTTPError, ValueError, OSError, asyncio.TimeoutError) as exc:
            # A failed refresh cannot renew previously observed evidence.
            self.last_catalog_error = str(exc).strip() or type(exc).__name__
            record_current("model.catalog.failed", {"source": "models.dev", "error_type": type(exc).__name__})
            return None, None

    async def discover(self, *, provider: str, base_url: str, api_key: str, timeout_seconds: float = 15,
                       default_headers: dict | None = None, query_params: dict | None = None,
                       detail_models: frozenset[str] | None = None,
                       refresh_deadline: float | None = None) -> list[ModelProfile]:
        from mana_agent.config.inference_provider import resolve_inference_connection
        from mana_agent.config.settings import Settings
        from mana_agent.config.provider_registry import PROVIDERS
        provider = PROVIDERS.get(provider).id
        if default_headers is None or query_params is None:
            connection = resolve_inference_connection(Settings(), provider=provider, require_api_key=False)
            default_headers = connection.headers if default_headers is None else default_headers
            query_params = connection.query_params if query_params is None else query_params
        headers, query = default_headers, query_params
        binding = self._connection_binding(provider, base_url, api_key, headers, query)
        public_catalog = (asyncio.create_task(self._public_catalog_for_refresh(refresh_deadline))
                          if public_catalog_applies(provider, base_url) else None)
        try:
            records = await self.fetch_records(provider=provider, base_url=base_url, api_key=api_key, timeout_seconds=timeout_seconds,
                default_headers=headers, query_params=query, detail_models=detail_models)
            catalog, catalog_observed_at = await public_catalog if public_catalog is not None else ({}, None)
        finally:
            if public_catalog is not None:
                public_catalog.cancel()
                await asyncio.gather(public_catalog, return_exceptions=True)
        return await asyncio.to_thread(self._cache_discovered_models, provider, base_url,
            binding, records, detail_models, catalog, catalog_observed_at)

    def _cache_discovered_models(
        self, provider: str, base_url: str, binding: str, records: list[dict[str, Any]],
        detail_models: frozenset[str] | None, catalog: dict[str, Any] | None, catalog_observed_at: datetime | None,
    ) -> list[ModelProfile]:
        from mana_agent.config.provider_registry import PROVIDERS
        from mana_agent.config.user_config import save_model_cache
        from mana_agent.utils.redaction import redact_secrets

        public_applicable = public_catalog_applies(provider, base_url)
        records = [{**redact_secrets(record), "id": record["id"]} for record in records]
        selected = [record for record in records if detail_models is None or record["id"] in detail_models]
        for record in records:
            record.pop("_mana_catalog_binding", None)
        for record in selected:
            record["_mana_catalog_binding"] = binding
        save_model_cache(provider, base_url, records)
        provider_models = _public_models(catalog or {}, provider, base_url)
        profiles = []
        for record in selected:
            profile = self.resolver.resolve(record["id"], provider, record, binding=binding, endpoint=base_url)
            external = provider_models.get(record["id"])
            if isinstance(external, dict) and external.get("id", record["id"]) != record["id"]:
                external = None
            if catalog is not None:
                facts = metadata_facts(external, source="models.dev", scope=binding) if isinstance(external, dict) else {}
                for name, previous in profile.observations.items():
                    if name not in facts and any(fact.source == "models.dev" for fact in previous):
                        facts[name] = observation(None, source="models.dev", scope=binding, method="omitted_in_refreshed_metadata")
                if catalog_observed_at is not None:
                    facts = {name: fact.model_copy(update={"observed_at": catalog_observed_at, "expires_at": catalog_observed_at + timedelta(days=1)}) for name, fact in facts.items()}
                profile = self.registry.merge(profile, facts)
            profile.endpoint = base_url
            now = datetime.now(timezone.utc)
            prices = _unit_prices(record.get("pricing"), {"input": "input_per_million", "output": "output_per_million",
                "cache_read": "cached_input_per_million", "reasoning": "reasoning_per_million"})
            if provider == "openrouter" and base_url.rstrip("/") == PROVIDERS.get(provider).default_base_url:
                prices.update(_unit_prices(record.get("pricing"), {"input": "prompt", "output": "completion",
                    "cache_read": "input_cache_read", "reasoning": "internal_reasoning"}, scale=1_000_000))
            public_prices = (_unit_prices(external.get("cost"), {name: name for name in ("input", "output", "cache_read", "reasoning")})
                             if isinstance(external, dict) else {})
            from_public = public_prices.keys() - prices.keys()
            if prices or public_prices:
                observed = catalog_observed_at if from_public and catalog_observed_at is not None else now
                profile.metadata["catalog_pricing"] = {**public_prices, **prices}
                profile.metadata["catalog_pricing_expires_at"] = (observed + timedelta(days=1)).isoformat()
                profile.metadata["catalog_pricing_source"] = "provider" if prices else "models.dev"
            elif catalog is not None or profile.metadata.get("catalog_pricing_source") != "models.dev":
                for key in ("catalog_pricing", "catalog_pricing_expires_at", "catalog_pricing_source"):
                    profile.metadata.pop(key, None)
            profile.metadata["availability_endpoint"] = base_url
            profile.metadata["provider_catalog_observed_at"] = now.isoformat()
            profile.metadata["public_catalog_applicable"] = public_applicable
            if public_applicable and catalog is not None:
                profile.metadata["public_catalog_observed_at"] = (catalog_observed_at or now).isoformat()
            profile.metadata.setdefault("available", True)
            self.registry.register(profile)
            profiles.append(profile)
        for model in (detail_models or frozenset()) - {record["id"] for record in selected}:
            # A successful catalog response can omit a previously selected
            # model. Withdraw catalog facts until it is observed again.
            prior = self.registry.get(provider, model, binding)
            missing = ModelProfile(provider=provider, model_id=model, endpoint=base_url, configuration_fingerprint=binding)
            if prior is not None:
                for name, facts in prior.observations.items():
                    sources = {fact.source for fact in facts} & {"provider", "models.dev"}
                    missing.observations[name] = [fact for fact in facts if fact.source not in sources]
                    missing.observations[name].extend(observation(None, source=source, scope=binding,
                        method="omitted_in_refreshed_metadata") for source in sorted(sources))
            missing.metadata["provider_catalog_observed_at"] = datetime.now(timezone.utc).isoformat()
            self.registry.register(missing)
        self.registry.save()
        return profiles

    async def refresh_model(self, *, provider: str, model_id: str, settings: Any = None, timeout_seconds: float = 15) -> ModelProfile | None:
        from mana_agent.config.inference_provider import resolve_inference_connection
        from mana_agent.config.settings import Settings
        from mana_agent.config.provider_registry import split_qualified_model_id, PROVIDERS
        provider, model_id = split_qualified_model_id(model_id, default_provider=provider)
        try:
            PROVIDERS.get(provider)
        except KeyError:
            return None
        conn = resolve_inference_connection(settings or Settings(), provider=provider, require_api_key=False)
        if not conn.api_key and PROVIDERS.get(provider).auth_method.value != "none":
            return None
        try:
            profiles = await self.refresh_metadata(
                provider=conn.provider,
                base_url=conn.base_url,
                api_key=conn.api_key,
                model_id=model_id,
                timeout_seconds=timeout_seconds,
                default_headers=conn.headers,
                query_params=conn.query_params,
            )
            return next((p for p in profiles if p.model_id == model_id), None)
        except Exception:
            return None

    def refresh_model_sync(self, *, provider: str, model_id: str, settings: Any = None, timeout_seconds: float = 15) -> ModelProfile | None:
        try:
            asyncio.get_running_loop()
        except RuntimeError:
            return asyncio.run(self.refresh_model(provider=provider, model_id=model_id, settings=settings, timeout_seconds=timeout_seconds))
        import contextvars
        from concurrent.futures import ThreadPoolExecutor
        context = contextvars.copy_context()
        with ThreadPoolExecutor(max_workers=1, thread_name_prefix="mana-discovery-sync") as pool:
            return pool.submit(context.run, lambda: asyncio.run(self.refresh_model(provider=provider, model_id=model_id, settings=settings, timeout_seconds=timeout_seconds))).result()

    def discover_models(self, *, provider: str, base_url: str, api_key: str = "", timeout_seconds: float = 15) -> list[ModelProfile]:
        return asyncio.run(self.discover(provider=provider, base_url=base_url, api_key=api_key, timeout_seconds=timeout_seconds))

    async def discover_configured(self, settings: Any) -> dict[str, Any]:
        from mana_agent.config.inference_provider import resolve_inference_connection
        ai_provider = getattr(settings, "mana_ai_provider", "openai") or "openai"
        configured_providers = getattr(settings, "mana_configured_providers", ["openai"]) or ["openai"]
        providers = list(dict.fromkeys([ai_provider, *configured_providers]))
        semaphore = asyncio.Semaphore(2)
        async def fetch(provider):
            async with semaphore:
                connection = resolve_inference_connection(settings, provider=provider)
                return await self.discover(provider=connection.provider, base_url=connection.base_url, api_key=connection.api_key,
                    default_headers=connection.headers, query_params=connection.query_params)
        results = await asyncio.gather(*(fetch(provider) for provider in providers), return_exceptions=True)
        return dict(zip(providers, results))

    def get_model(self, model_id: str, *, provider: str, base_url: str, api_key: str = "", timeout_seconds: float = 10) -> ModelProfile | None:
        # Catalog membership does not require a provider to expose a detail endpoint.
        profiles = self.discover_models(provider=provider, base_url=base_url, api_key=api_key, timeout_seconds=timeout_seconds)
        return next((profile for profile in profiles if profile.model_id == model_id), None)
