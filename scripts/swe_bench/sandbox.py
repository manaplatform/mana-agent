"""Trusted side of the agent sandbox. Dataset and credentials stay on the host."""

from __future__ import annotations

import base64
import json
import subprocess
import tempfile
import threading
from pathlib import Path
from urllib.error import HTTPError
from urllib.request import HTTPRedirectHandler, ProxyHandler, Request, build_opener
from uuid import uuid4

from mana_agent.evals import benchmark_guest
from mana_agent.observability.events import TelemetryEvent
from mana_agent.execution.providers.local_docker import DockerBenchmarkLaunch

PROVIDER_ENDPOINTS = {
    "openai": "https://api.openai.com/v1",
    "openrouter": "https://openrouter.ai/api/v1",
    "nvidia": "https://integrate.api.nvidia.com/v1",
}
INFERENCE_PATHS = {"/v1/chat/completions", "/v1/responses"}
FORBIDDEN_FIELDS = {
    "previous_response_id", "conversation", "prompt", "prompt_id", "file_id", "file_url",
    "vector_store_ids", "plugins", "mcp_servers", "server_label", "server_url",
    "image_url", "audio_url", "web_search_options", "background",
}
MAX_FRAME = benchmark_guest.MAX_FRAME


class BenchmarkIsolationError(RuntimeError):
    pass


class _NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def _check_payload(body) -> None:
    # Tool outputs and issue text can contain JSON examples. Inspect the wire
    # structure without interpreting text in message contents as commands.
    pending = [body]
    while pending:
        item = pending.pop()
        if isinstance(item, dict):
            if item.keys() & FORBIDDEN_FIELDS:
                raise BenchmarkIsolationError("Provider-hosted state and retrieval are unavailable")
            kind = item.get("type")
            if isinstance(kind, str) and (kind.startswith(("mcp", "web_search", "file_search", "computer_"))
                                         or kind in {"input_image", "input_file"}):
                raise BenchmarkIsolationError("Provider-hosted retrieval is unavailable")
            pending.extend(item.values())
        elif isinstance(item, list):
            pending.extend(item)


class ProviderBroker:
    def __init__(self, provider: str, model: str, credential: str):
        if provider == "openrouter" and (model in {"openrouter/auto", "openrouter/free"}
                                         or "@" in model or ":online" in model):
            raise BenchmarkIsolationError("Use a concrete model without hosted search or a routing preset")
        self.provider = provider
        self.endpoint = PROVIDER_ENDPOINTS[provider]
        self.model = model
        self.credential = credential
        self.opener = build_opener(ProxyHandler({}), _NoRedirect())

    def request(self, path: str, body: dict):
        if path not in INFERENCE_PATHS or not isinstance(body, dict) or body.get("model") != self.model:
            raise BenchmarkIsolationError("Request must use the pinned inference endpoint and model")
        _check_payload(body)
        tools = body.get("tools", [])
        if not isinstance(tools, list) or any(not isinstance(tool, dict) or tool.get("type") != "function" for tool in tools):
            raise BenchmarkIsolationError("Only local function tools are available")
        if self.provider == "openrouter":
            if body.keys() & {"models", "route", "preset", "transforms"}:
                raise BenchmarkIsolationError("Alternate model routing and hosted presets are unavailable")
            body = {**body, "plugins": [{"id": "web", "enabled": False}]}
        # Avoid provider-hosted continuations or a mutable stored response.
        if path == "/v1/responses":
            body = {**body, "store": False}
        request = Request(self.endpoint + path.removeprefix("/v1"),
                          data=json.dumps(body).encode(),
                          headers={"Content-Type": "application/json", "Authorization": f"Bearer {self.credential}"},
                          method="POST")
        return self.opener.open(request, timeout=600)


def _send(stream, value):
    stream.write(json.dumps(value, separators=(",", ":")).encode() + b"\n")
    stream.flush()


def _relay(stream, broker: ProviderBroker, frame: dict) -> None:
    try:
        response = broker.request(frame["path"], frame["body"])
    except BenchmarkIsolationError:
        response = None
        status, reason = 403, "Benchmark inference policy rejected request"
    except HTTPError as exc:
        exc.close()
        response = None
        status, reason = exc.code, "Provider rejected benchmark inference"
    except OSError:
        response = None
        status, reason = 502, "Benchmark inference transport failed"
    if response is None:
        _send(stream, {"status": status, "content_type": "application/json"})
        data = base64.b64encode(json.dumps({"error": {"message": reason}}).encode()).decode()
        _send(stream, {"data": data})
    else:
        with response:
            kind = response.headers.get_content_type()
            _send(stream, {"status": response.status, "content_type": kind})
            while data := response.read1(65536):
                _send(stream, {"data": base64.b64encode(data).decode()})
    _send(stream, {"type": "end"})


def run_guest(launch: DockerBenchmarkLaunch, workspace: Path, request: dict,
              broker: ProviderBroker | None, *, timeout: int | None, record_event) -> dict:
    name = f"mana-swe-{uuid4().hex}"
    guest_source = Path(benchmark_guest.__file__).read_text(encoding="utf-8")
    result = {}
    errors = []
    with tempfile.TemporaryDirectory(prefix="mana-benchmark-docker-") as config:
        env = {**launch.environment, "DOCKER_CONFIG": config}
        proc = subprocess.Popen(
            launch.argv(workspace, name, guest_source), cwd=config, env=env,
            stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
        )

        def exchange():
            try:
                _send(proc.stdin, request)
                while line := proc.stdout.readline(MAX_FRAME + 1):
                    if not line.endswith(b"\n") or len(line) > MAX_FRAME:
                        raise BenchmarkIsolationError("Invalid guest telemetry or inference frame")
                    frame = json.loads(line)
                    if frame.get("type") == "inference" and broker is not None:
                        _relay(proc.stdin, broker, frame)
                    elif frame.get("type") == "event" and broker is not None:
                        event = TelemetryEvent.model_validate(frame["data"])
                        if event.run_id != request["run_id"]:
                            raise BenchmarkIsolationError("Guest telemetry has the wrong evaluation scope")
                        record_event(event)
                    elif frame.get("type") == ("probe" if request["probe"] else "result"):
                        result.update(frame)
                        break
                    else:
                        raise BenchmarkIsolationError("Unexpected guest frame")
            except Exception as exc:
                errors.append(type(exc).__name__)
            finally:
                proc.stdin.close()
                proc.stdout.close()

        worker = threading.Thread(target=exchange, daemon=True)
        worker.start()
        try:
            returncode = proc.wait(timeout=timeout)
            worker.join(timeout=5)
            if returncode or errors or not result or worker.is_alive():
                raise BenchmarkIsolationError(
                    f"Benchmark container did not return a valid result (exit={returncode}, protocol={','.join(errors) or 'incomplete'})"
                )
        finally:
            if proc.poll() is None:
                try:
                    launch.remove(name, cwd=config, env=env)
                finally:
                    proc.kill()
                    proc.wait()
    return result
