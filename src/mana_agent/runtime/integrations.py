"""Implementation of the private Desktop integration settings methods."""

from __future__ import annotations

import asyncio
import os
import re
import threading
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from hashlib import sha256
from time import monotonic
from uuid import uuid4

from mana_agent.api.auth import API_KEY
from mana_agent.config import provider_credentials as keys
from mana_agent.config.provider_registry import PROVIDERS
from mana_agent.config.user_config import change_integration_secret, load_effective_settings, load_user_secrets, save_user_config
from mana_agent.mcp import management as mcp
from mana_agent.mcp.client import McpClient
from mana_agent.mcp.config import (
    McpConfigError, load_mcp_servers, remove_mcp_server, remove_mcp_token, save_mcp_server, save_mcp_token,
    mcp_token_source,
)
from mana_agent.runtime import protocol as p
from mana_agent.runtime.ownership import WorkspaceBusyError
from mana_agent.search.config import SearchConfig, github_credential
from mana_agent.search.github_provider import GitHubSearchError, GitHubSearchProvider

_GITHUB_ENV_NAMES = {"GH_TOKEN", "GITHUB_TOKEN", "MANA_GITHUB_TOKEN"}


@dataclass
class Check:
    target: str
    version: object
    cancel: threading.Event
    result: dict


class DesktopIntegrations:
    def __init__(self, runtime):
        self.runtime = runtime
        self._lock = threading.Lock()
        self._pool = ThreadPoolExecutor(max_workers=2, thread_name_prefix="desktop-integration")
        self._jobs: dict[str, Check] = {}
        self._import: tuple[str, float, list] | None = None
        self._closed = False

    def dispatch(self, method: str, params: p.Parameters):
        try:
            return getattr(self, method.replace(".", "_"))(params)
        except keys.CredentialStoreUnavailable as exc:
            raise ValueError(str(exc)) from None

    def _change(self, action):
        with self.runtime._lock:
            if self.runtime._active:
                raise WorkspaceBusyError("Finish the current run before saving integration changes.")
            action()
            self.runtime._drop_idle_gateways()
        return {"saved": True}

    def _start(self, target: str, version: object, operation):
        with self._lock:
            running = [job for job in self._jobs.values() if job.result["status"] == "connecting"]
            if self._closed or len(running) >= 2 or any(job.target == target for job in running):
                raise ValueError("A connection test is already running or all test slots are busy.")
            if len(self._jobs) >= 64:
                old = next(key for key, job in self._jobs.items() if job.result["status"] != "connecting")
                self._jobs.pop(old)
            job = Check(target, version, threading.Event(), {"status": "connecting"})
            identifier = uuid4().hex
            self._jobs[identifier] = job
            self._pool.submit(self._perform, job, operation)
        return {"job": identifier}

    def _perform(self, job: Check, operation):
        try:
            result = operation(job.cancel)
        except Exception:
            result = {"status": "failed", "message": "The connection could not be verified. Check its settings."}
        with self._lock:
            job.result = {"status": "cancelled"} if job.cancel.is_set() else result

    def _receipt(self, target: str, version: object):
        with self._lock:
            for identifier, job in reversed(self._jobs.items()):
                if job.target == target and job.version == version:
                    if job.result["status"] == "connecting":
                        return {**job.result, "job": identifier}
                    return job.result
        return None

    def close(self):
        with self._lock:
            self._closed = True
            self._import = None
            for job in self._jobs.values():
                job.cancel.set()
        self._pool.shutdown(wait=False, cancel_futures=True)

    def integrations_job(self, params: p.IntegrationJob):
        with self._lock:
            job = self._jobs.get(params.job)
            if job is None:
                raise LookupError("The connection test has expired.")
            return job.result

    def integrations_cancel(self, params: p.IntegrationJob):
        with self._lock:
            if self._import and self._import[0] == params.job:
                self._import = None
                return {"saved": True}
            job = self._jobs.get(params.job)
            if job is None:
                raise LookupError("The connection test has expired.")
            job.cancel.set()
        return {"saved": True}

    def tools_catalog(self, _):
        from mana_agent.tool_runtime.providers import public_tool_rows

        return public_tool_rows()

    def mcp_read(self, _):
        result = []
        for server in load_mcp_servers():
            row = mcp.describe_server(server)
            receipt = self._receipt(f"mcp:{server.id}", server.fingerprint)
            result.append({**row, "connection": receipt or {
                "status": "disconnected" if server.enabled else "disabled",
            }})
        return result

    def mcp_save(self, params: p.McpSave):
        return self._change(lambda: mcp.save_definition(params.definition, params.version))

    def _mcp_target(self, params: p.McpTarget):
        server = mcp.server_for_id(params.server)
        if server.fingerprint != params.version:
            raise ValueError("The server has changed. Reload its settings and try again.")
        return server

    def mcp_state(self, params: p.McpState):
        def mutate():
            server = self._mcp_target(params)
            if params.action == "remove":
                remove_mcp_server(server.id, expected=params.version)
                return
            enabled = params.action == "enable"
            if enabled:
                hidden = mcp.describe_server(server)["hidden"]
                if hidden["arguments"] or hidden["destination"] or hidden["references"]:
                    raise ValueError("Edit and save the launch settings before enabling this server.")
                if server.url:
                    mcp._transport_security(server.url, mcp.describe_server(server)["has_credential"])
            save_mcp_server(server.model_copy(update={"enabled": enabled}), replace=True, expected=params.version)

        return self._change(mutate)

    def mcp_probe(self, params: p.McpTarget):
        server = self._mcp_target(params)

        def run(cancel):
            async def probe():
                task = asyncio.create_task(McpClient([server]).probe(server))
                try:
                    while not task.done():
                        if cancel.is_set():
                            task.cancel()
                            await asyncio.gather(task, return_exceptions=True)
                            return {"status": "cancelled"}
                        await asyncio.wait([task], timeout=0.15)
                    return mcp.connection_receipt(task.result())
                finally:
                    if not task.done():
                        task.cancel()

            return asyncio.run(probe())

        return self._start(f"mcp:{server.id}", server.fingerprint, run)

    def mcp_import(self, params: p.McpImport):
        prepared = mcp.parse_import(params.text, params.source)
        identifier = uuid4().hex
        with self._lock:
            self._import = (identifier, monotonic() + 180, prepared)
        return {"job": identifier, "servers": [mcp.describe_server(server) for server, _ in prepared]}

    def mcp_importcommit(self, params: p.IntegrationJob):
        def mutate():
            with self._lock:
                draft = self._import
                if draft is None or draft[0] != params.job or draft[1] < monotonic():
                    if draft and draft[1] < monotonic():
                        self._import = None
                    raise ValueError("The import preview expired. Open the configuration again.")
            mcp.import_servers(draft[2])
            with self._lock:
                if self._import is draft:
                    self._import = None

        return self._change(mutate)

    def mcp_export(self, _):
        return {"text": mcp.export_servers()}

    @staticmethod
    def _credential_name(params: p.CredentialTarget) -> str:
        if params.kind == "provider":
            provider = PROVIDERS.get(params.id)
            if provider.id != params.id:
                raise ValueError("Unknown provider credential.")
            return provider.api_key_env
        if params.kind == "web" and params.id == "search":
            return "MANA_WEB_SEARCH_API_KEY"
        if params.kind == "external" and re.fullmatch(r"[A-Za-z0-9_-]{1,64}", params.id):
            return f"external.{params.id}"
        if params.kind == "mcp":
            mcp.server_for_id(params.id)
            return f"mcp.{params.id}.token"
        raise ValueError("Unknown integration credential.")

    @staticmethod
    def _key_metadata(name: str, legacy: dict):
        state = keys.key_state(name)
        if state == "active":
            try:
                keys.read_key(name)
            except keys.CredentialStoreUnavailable:
                return "unavailable", "OS credential store"
            return "configured", "OS credential store"
        if state == "unavailable":
            return "unavailable", "OS credential store"
        if state == "absent" and legacy.get(name):
            return "configured", "Legacy Mana secrets"
        return "unconfigured", ""

    def credentials_read(self, _):
        legacy = load_user_secrets()
        rows = [
            {"kind": "provider", "id": provider.id, "label": provider.display_name, "testable": True,
             "metadata": self._key_metadata(provider.api_key_env, legacy)}
            for provider in PROVIDERS.all()
        ]
        search = SearchConfig.from_env()
        rows.append({"kind": "web", "id": "search", "label": f"Web search ({search.web_provider})" if search.web_provider else "Web search",
                     "testable": bool(search.web_provider), "metadata": self._key_metadata("MANA_WEB_SEARCH_API_KEY", legacy)})
        for name in keys.external_key_names():
            rows.append({"kind": "external", "id": name.removeprefix("external."), "label": f"mana-secret://{name}",
                         "testable": False, "metadata": self._key_metadata(name, {})})
        try:
            servers = load_mcp_servers()
        except McpConfigError:
            servers = []
        for server in servers:
            if server.transport == "stdio" and server.id.casefold() != "context7":
                continue
            source = "Environment" if server.token_env else mcp_token_source(server.id)
            metadata = (("configured" if os.getenv(server.token_env) else "unconfigured", source)
                        if server.token_env else self._key_metadata(f"mcp.{server.id}.token", {}))
            if source == "Legacy Mana secrets":
                metadata = "configured", source
            rows.append({"kind": "mcp", "id": server.id, "label": server.id, "testable": server.enabled,
                         "metadata": metadata, "editable": not bool(server.token_env)})
        for row in rows:
            row["status"], row["source"] = row.pop("metadata")
        return {"rows": rows, "api": {
            "state": keys.key_state(API_KEY), "environment": bool(os.getenv(API_KEY, "").strip()),
        }}

    def credentials_change(self, params: p.CredentialChange):
        def mutate():
            name = self._credential_name(params)
            value = params.value
            if params.kind == "mcp":
                server = mcp.server_for_id(params.id)
                if server.token_env or (server.transport == "stdio" and server.id.casefold() != "context7"):
                    raise ValueError("Update this server’s configured credential references on MCP Servers.")
                if value is not None:
                    if server.url:
                        mcp._transport_security(server.url, True)
                    save_mcp_token(params.id, value.strip())
                else:
                    remove_mcp_token(params.id)
            elif params.kind in {"provider", "web"}:
                change_integration_secret(name, value.strip() if value is not None else None)
            elif value is None:
                keys.remove_key(name)
            else:
                keys.set_key(name, value)

        return self._change(mutate)

    def credentials_probe(self, params: p.CredentialTarget):
        self._credential_name(params)
        if params.kind == "mcp":
            server = mcp.server_for_id(params.id)
            return self.mcp_probe(p.McpTarget(server=server.id, version=server.fingerprint))
        if params.kind == "external":
            raise ValueError("Test this credential through its configured API Manager operation.")

        def check(cancel):
            if params.kind == "provider":
                self.runtime.settings_models(p.ModelCatalogRequest(provider=params.id))
            else:
                from mana_agent.tui.configuration_app import validate_search_connection
                validate_search_connection(load_effective_settings())
            return {"status": "connected", "message": "Credential verified."}

        return self._start(f"credential:{params.kind}:{params.id}", None, check)

    def credentials_api(self, params: p.ApiCredential):
        def mutate():
            state = keys.key_state(API_KEY)
            if os.getenv(API_KEY, "").strip():
                raise ValueError("The process environment supplies the API token. Manage it outside Mana-Agent.")
            if params.action == "revoke":
                if state == "absent" or params.value:
                    raise ValueError("No managed API token can be revoked.")
                keys.remove_key(API_KEY, revoke=True)
            elif not params.value:
                raise ValueError("The generated API token is missing.")
            elif (state == "active") != (params.action == "rotate"):
                raise ValueError("The managed API token state changed. Reload its settings.")
            else:
                keys.set_key(API_KEY, params.value)

        return self._change(mutate)

    def _github_options(self):
        settings = load_effective_settings()
        return (
            str(settings.get("MANA_GITHUB_CREDENTIAL_SOURCE") or "disabled"),
            str(settings.get("MANA_GITHUB_SECRET_REF") or ""),
            str(settings.get("MANA_GITHUB_TOKEN") or ""),
        )

    def github_read(self, _):
        options = self._github_options()
        source, reference, _ = options
        valid_reference = (
            source == "environment" and re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", reference)
            or source == "reference" and re.fullmatch(r"mana-secret://external\.[A-Za-z0-9_-]{1,64}", reference)
        )
        return {"source": source, "reference": reference if valid_reference else "",
                "connection": self._receipt("github", self._github_version(options)) or {
                    "status": "disabled" if source == "disabled" else "disconnected",
                }}

    @staticmethod
    def _github_verify(source: str, reference: str, value: str):
        client = GitHubSearchProvider(
            token=github_credential(source, reference, value), credential_source=source,
        )
        try:
            return {"status": "connected", "account": client.verify_account()}
        except GitHubSearchError as exc:
            status = {401: "authentication_required", 403: "authentication_required", 429: "rate_limited"}
            return {"status": status.get(exc.status, "failed"), "message": str(exc),
                    "remaining": exc.rate_limit.remaining, "retry_after": exc.rate_limit.retry_after,
                    "reset_at": exc.rate_limit.reset_at}

    def github_probe(self, _):
        options = self._github_options()
        return self._start("github", self._github_version(options), lambda cancel: self._github_verify(*options))

    @staticmethod
    def _github_version(options):
        source, reference, value = options
        token = github_credential(source, reference, value)
        return source, reference, sha256(token.encode()).digest()

    def github_connect(self, params: p.GitHubConnect):
        source, reference, value = params.source, params.reference.strip(), params.value.strip()
        if source == "environment":
            configured_ref = self._github_options()[1]
            if not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", reference) or (
                reference not in _GITHUB_ENV_NAMES and reference != configured_ref
            ):
                raise ValueError("Choose a supported GitHub environment variable.")
        elif source == "reference":
            if not re.fullmatch(r"mana-secret://external\.[A-Za-z0-9_-]{1,64}", reference):
                raise ValueError("Choose a named credential reference from API Tokens.")
        elif reference:
            raise ValueError("This GitHub authentication method does not use a reference.")
        if value and source != "token":
            raise ValueError("A token is accepted only with personal access token authentication.")
        baseline = self._github_options()
        report = self._github_verify(source, reference, (value or baseline[2]) if source == "token" else "")
        if report["status"] != "connected":
            return {"saved": False, "connection": report}

        def mutate():
            if self._github_options() != baseline:
                raise ValueError("GitHub settings changed. Reload them and try again.")
            if source == "token" and value:
                change_integration_secret("MANA_GITHUB_TOKEN", value)
            save_user_config({"MANA_GITHUB_CREDENTIAL_SOURCE": source, "MANA_GITHUB_SECRET_REF": reference})

        self._change(mutate)
        with self._lock:
            self._jobs[uuid4().hex] = Check("github", self._github_version(self._github_options()), threading.Event(), report)
            if len(self._jobs) > 64:
                self._jobs.pop(next(key for key, job in self._jobs.items() if job.result["status"] != "connecting"))
        return {"saved": True, "connection": report}

    def github_disconnect(self, _):
        def mutate():
            change_integration_secret("MANA_GITHUB_TOKEN", None)
            save_user_config({"MANA_GITHUB_CREDENTIAL_SOURCE": "disabled", "MANA_GITHUB_SECRET_REF": ""})

        return self._change(mutate)
