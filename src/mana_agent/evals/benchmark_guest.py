"""Offline benchmark guest, executed by Docker over a dedicated stdio channel."""

from __future__ import annotations

import base64
import json
import os
import socket
import subprocess
import sys
import tempfile
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path


MAX_FRAME = 24 * 1024 * 1024


def _receive():
    line = sys.stdin.buffer.readline(MAX_FRAME + 1)
    if not line or not line.endswith(b"\n"):
        raise EOFError("Incomplete benchmark frame")
    return json.loads(line)


def _send(frame):
    sys.stdout.write(json.dumps(frame, separators=(",", ":")) + "\n")
    sys.stdout.flush()


class InferenceHandler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.0"
    relay = threading.Lock()

    def log_message(self, _format, *_args):
        pass

    def do_POST(self):
        size = int(self.headers.get("Content-Length", "0"))
        if not 0 < size <= MAX_FRAME // 2:
            self.send_error(413)
            return
        try:
            payload = json.loads(self.rfile.read(size))
            with self.relay:
                _send({"type": "inference", "path": self.path, "body": payload})
                header = _receive()
                self.send_response(header["status"])
                self.send_header("Content-Type", header["content_type"])
                self.end_headers()
                disconnected = False
                for frame in iter(_receive, {"type": "end"}):
                    if not disconnected:
                        try:
                            self.wfile.write(base64.b64decode(frame["data"], validate=True))
                            self.wfile.flush()
                        except OSError:
                            disconnected = True
        except (OSError, EOFError, ValueError, KeyError):
            self.close_connection = True


def main():
    request = _receive()
    with tempfile.TemporaryDirectory(prefix="mana-bench-") as home:
        workspace = Path("/workspace")
        runtime = Path(home)
        telemetry = runtime / "telemetry.jsonl"
        base = ("PATH", "LANG", "LC_ALL")
        env = {key: os.environ[key] for key in base if key in os.environ}
        env.update(request["settings"])
        env.update({
            "HOME": home, "MANA_HOME": str(runtime / "mana"), "TMPDIR": home,
            "XDG_CACHE_HOME": str(runtime / "cache"), "XDG_CONFIG_HOME": str(runtime / "config"),
            "XDG_DATA_HOME": str(runtime / "data"), "CODEX_HOME": str(runtime / "codex"),
            "GIT_CONFIG_GLOBAL": os.devnull, "GIT_CONFIG_NOSYSTEM": "1", "GIT_TERMINAL_PROMPT": "0",
        })
        if request["probe"]:
            active_interfaces = {
                entry.name for entry in Path("/sys/class/net").iterdir()
                if int((entry / "flags").read_text(encoding="ascii"), 16) & 1
            }
            if (not os.geteuid() or active_interfaces != {"lo"} or
                    Path("/var/run/docker.sock").exists()):
                raise RuntimeError("The benchmark container did not enforce the offline, non-root boundary")
            import importlib.metadata
            import platform
            env["MANA_BENCH_RESTRICT_TOOLS"] = "1"
            tool_catalog = subprocess.check_output([
                sys.executable, "-I", "-c",
                "import json; from mana_agent.tool_runtime.providers import builtin_tools; "
                "print(json.dumps([(t.name, t.revision) for t in builtin_tools().list()]))",
            ], env=env, cwd=workspace, text=True)
            tools = sorted(json.loads(tool_catalog.strip().splitlines()[-1]))
            _send({"type": "probe", "version": importlib.metadata.version("mana-agent"),
                   "python": platform.python_version(), "architecture": platform.machine(),
                   "mana_commit": os.environ.get("MANA_BENCH_BUILD_COMMIT") or None,
                   "base_image": os.environ.get("MANA_BENCH_BASE_IMAGE") or None,
                   "uncommitted": {"0": False, "1": True}.get(os.environ.get("MANA_BENCH_BUILD_UNCOMMITTED")),
                   "git": subprocess.check_output(["git", "--version"], text=True).strip(), "tools": tools,
                   "packages": sorted(f"{dist.metadata['Name']}=={dist.version}"
                                      for dist in importlib.metadata.distributions() if dist.metadata.get("Name"))})
            return
        with ThreadingHTTPServer(("127.0.0.1", 0), InferenceHandler) as server:
            thread = threading.Thread(target=server.serve_forever, daemon=True)
            thread.start()
            base_url = f"http://127.0.0.1:{server.server_port}/v1"
            for key in ("OPENAI_BASE_URL", "OPENROUTER_BASE_URL", "NVIDIA_BASE_URL", "MANA_DECISIONS_BASE_URL"):
                env[key] = base_url
            env[request["credential_name"]] = "benchmark-relay-placeholder"
            env["MANA_BENCH_TELEMETRY"] = str(telemetry)
            env["MANA_BENCH_RUN_ID"] = request["run_id"]
            output_path = runtime / "gateway-result.json"
            if request.get("gateway"):
                env["MANA_BENCH_GATEWAY_REQUEST"] = json.dumps(request["gateway"])
                env["MANA_BENCH_RESULT"] = str(output_path)
            result = subprocess.run(
                [sys.executable, "-I", "-m", "mana_agent.evals.benchmark_worker", *request["argv"]],
                cwd=workspace, env=env, stdin=subprocess.DEVNULL,
                stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, check=False,
            )
            server.shutdown()
            with InferenceHandler.relay:
                if telemetry.is_file() and not telemetry.is_symlink():
                    with telemetry.open("rb") as stream:
                        while (line := stream.readline(16385)) and len(line) <= 16384:
                            _send({"type": "event", "data": json.loads(line)})
                health_path = telemetry.with_suffix(".health.json")
                health = json.loads(health_path.read_text(encoding="utf-8")) if health_path.is_file() else {}
                summary = {}
                if output_path.is_file() and not output_path.is_symlink() and output_path.stat().st_size <= 1024 * 1024:
                    summary = json.loads(output_path.read_text(encoding="utf-8"))
                _send({"type": "result", "returncode": result.returncode, "telemetry_health": health, "gateway": summary})


if __name__ == "__main__":
    main()
