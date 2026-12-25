"""Docker sandbox provider using safely constructed argv commands."""

from __future__ import annotations

import asyncio
import shutil
import re
import subprocess
import os
import tempfile
import uuid
from pathlib import Path

from mana_agent.execution.errors import ExecutionFailedError, ProviderConfigurationError
from mana_agent.execution.models import (
    ArtifactRequest,
    ArtifactResult,
    EnforcementStrength,
    ExecutionRequest,
    ExecutionResult,
    NetworkMode,
    ProviderHealth,
    SandboxCapabilities,
    SandboxHandle,
    SandboxSpec,
    SandboxState,
    SnapshotRef,
    SnapshotRequest,
    utc_now,
)
from mana_agent.execution.providers.base import ProviderBase
from mana_agent.execution.secrets import EnvironmentSecretResolver, SecretResolver


class LocalDockerProvider(ProviderBase):
    name = "local-docker"

    def __init__(self, *, default_image: str = "python:3.12", docker_binary: str = "docker", secret_resolver: SecretResolver | None = None) -> None:
        self.default_image = default_image
        self.docker_binary = docker_binary
        self.secret_resolver = secret_resolver or EnvironmentSecretResolver()

    def language_server_launch(self, image: str, argv: tuple[str, ...]) -> "DockerLanguageServerLaunch":
        """Resolve an already-installed image against a host-local Docker daemon."""
        prefix, environment, digest = self._local_image(image)
        return DockerLanguageServerLaunch(prefix, environment, digest, argv)

    def _local_image(self, image: str) -> tuple[list[str], dict[str, str], str]:
        binary = shutil.which(self.docker_binary)
        if not binary:
            raise FileNotFoundError("Docker CLI is unavailable")
        if os.name == "nt":
            endpoint = "npipe:////./pipe/docker_engine"
        else:
            sockets = (Path.home() / ".docker/run/docker.sock", Path("/var/run/docker.sock"))
            local = next((path for path in sockets if path.exists()), None)
            if local is None:
                raise FileNotFoundError("No local Docker socket is available")
            endpoint = f"unix://{local}"
        # Never resolve a repository-hosted Docker config, remote daemon, or inherited credentials.
        environment = {key: os.environ[key] for key in ("PATH", "SYSTEMROOT", "WINDIR") if key in os.environ}
        prefix = [binary, "--host", endpoint]
        with tempfile.TemporaryDirectory(prefix="mana-docker-config-") as config:
            environment["DOCKER_CONFIG"] = config
            result = subprocess.run([*prefix, "image", "inspect", "--format", "{{.Id}}", "--", image],
                                    cwd=config, env=environment, stdin=subprocess.DEVNULL, capture_output=True,
                                    timeout=4, check=False, text=True)
        digest = result.stdout.strip()
        if result.returncode or not re.fullmatch(r"sha256:[a-f0-9]{64}", digest):
            raise RuntimeError("The configured Docker image is not installed locally")
        environment.pop("DOCKER_CONFIG")
        return prefix, environment, digest

    def benchmark_launch(self, image: str) -> "DockerBenchmarkLaunch":
        """Resolve the image once and run with an offline, disposable runtime."""
        prefix, environment, digest = self._local_image(image)
        return DockerBenchmarkLaunch(prefix, environment, digest)

    async def _run(self, *args: str, timeout: int = 120, input_data: bytes | None = None,
                   capture_status: list[bool] | None = None, cleanup: bool = False) -> tuple[int, bytes, bytes]:
        try:
            from mana_agent.multi_agent.agents.tool_runner_agent import current_operation
            if current_operation() is not None and not cleanup:
                from mana_agent.utils.process_stream import run_streaming_process
                completed = await asyncio.to_thread(run_streaming_process, [self.docker_binary, *args],
                    timeout=timeout, input=input_data, stream_output=capture_status is None)
                if capture_status is not None:
                    capture_status.append(completed.capture_truncated)
                return completed.returncode, completed.stdout.encode(), completed.stderr.encode()
            proc = await asyncio.create_subprocess_exec(
                self.docker_binary, *args,
                stdin=asyncio.subprocess.PIPE if input_data is not None else None,
                stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.PIPE,
            )
        except FileNotFoundError as exc:
            raise ProviderConfigurationError("Docker CLI is not installed", provider=self.name) from exc
        try:
            out, err = await asyncio.wait_for(proc.communicate(input_data), timeout=timeout)
        except (asyncio.TimeoutError, asyncio.CancelledError):
            proc.kill()
            await proc.wait()
            raise
        return int(proc.returncode or 0), out, err

    async def capabilities(self) -> SandboxCapabilities:
        return SandboxCapabilities(
            snapshots=True, native_suspend_resume=True,
            resource_isolation=EnforcementStrength.ENFORCED,
            gpu_execution=True, network_isolation=EnforcementStrength.ENFORCED,
            secret_files=True, secret_environment_variables=True,
            persistent_volumes=True, command_streaming=True, artifact_streaming=True, parallel_execution=True,
        )

    async def provision(self, spec: SandboxSpec) -> SandboxHandle:
        if spec.network.mode in {NetworkMode.RESTRICTED_EGRESS, NetworkMode.ALLOWLIST}:
            raise ProviderConfigurationError(
                "Docker restricted-egress/allowlist requires a configured managed network; refusing to weaken policy",
                provider=self.name,
            )
        if spec.resources.disk_bytes:
            raise ProviderConfigurationError(
                "Docker disk limits require a configured storage driver and are not portable",
                provider=self.name,
            )
        name = f"mana-{uuid.uuid4().hex[:20]}"
        image = spec.base_image or self.default_image
        args = ["create", "--name", name, "--label", "mana.managed=true"]
        for key, value in {"task": spec.task_id, "session": spec.session_id, "workspace": spec.workspace_id, **spec.labels}.items():
            if value:
                args += ["--label", f"mana.{key}={value}"]
        args += ["--mount", f"type=bind,src={spec.repository_source},dst={spec.workspace_mount_path}"]
        if spec.read_only_root:
            args.append("--read-only")
        resources = spec.resources
        if resources.cpu_cores:
            args += ["--cpus", str(resources.cpu_cores)]
        if resources.memory_bytes:
            args += ["--memory", str(resources.memory_bytes)]
        if resources.pid_limit:
            args += ["--pids-limit", str(resources.pid_limit)]
        if resources.gpu_count:
            args += ["--gpus", str(resources.gpu_count)]
        network_modes = {
            NetworkMode.DENY_ALL: "none", NetworkMode.UNRESTRICTED: "bridge",
            NetworkMode.RESTRICTED_EGRESS: "none", NetworkMode.ALLOWLIST: "none",
        }
        args += ["--network", network_modes[spec.network.mode]]
        env_file = ""
        secret_environment: dict[str, str] = {}
        for secret in spec.secrets:
            if secret.mode != "environment":
                raise ProviderConfigurationError("Docker currently supports secret environment injection only", provider=self.name)
            secret_environment[secret.target] = self.secret_resolver.resolve(secret.reference)
        if spec.environment or secret_environment:
            fd, env_file = tempfile.mkstemp(prefix="mana-docker-env-")
            fchmod = getattr(os, "fchmod", None)
            if fchmod is not None:
                fchmod(fd, 0o600)
            with os.fdopen(fd, "w", encoding="utf-8") as stream:
                for key, value in {**spec.environment, **secret_environment}.items():
                    stream.write(f"{key}={value}\n")
            args += ["--env-file", env_file]
        args += [image, "sleep", "infinity"]
        try:
            code, out, err = await self._run(*args, timeout=spec.execution_timeout_seconds)
        except (InterruptedError, TimeoutError, subprocess.TimeoutExpired, asyncio.CancelledError):
            # Provision may have created the container before the Docker client
            # stopped. Cleanup is fenced to the provider's generated name.
            await self._run("rm", "--force", "--volumes", name, timeout=30, cleanup=True)
            raise
        finally:
            if env_file:
                Path(env_file).unlink(missing_ok=True)
        if code:
            raise ExecutionFailedError("Docker sandbox provisioning failed", provider=self.name, diagnostics=err.decode(errors="replace")[-2000:])
        return SandboxHandle(
            sandbox_id=f"sbx_{uuid.uuid4().hex}", provider=self.name,
            external_id=out.decode().strip() or name, state=SandboxState.PROVISIONING,
            task_id=spec.task_id, session_id=spec.session_id, workspace_id=spec.workspace_id,
            workspace_path=spec.workspace_mount_path,
            metadata={"container_name": name, "image": image},
        )

    async def start(self, handle: SandboxHandle) -> SandboxHandle:
        code, _, err = await self._run("start", handle.external_id)
        if code:
            raise ExecutionFailedError("Docker sandbox start failed", provider=self.name, diagnostics=err.decode(errors="replace")[-2000:])
        handle.state = SandboxState.READY
        return handle

    async def execute(self, handle: SandboxHandle, request: ExecutionRequest) -> ExecutionResult:
        started = utc_now()
        args = ["exec", "--workdir", str(Path(handle.workspace_path) / request.cwd)]
        for key, value in request.environment.items():
            args += ["--env", f"{key}={value}"]
        args += [handle.external_id, *request.argv]
        capture_status: list[bool] = []
        code, out, err = await self._run(*args, timeout=request.timeout_seconds,
            input_data=request.stdin.encode() if request.stdin is not None else None, capture_status=capture_status)
        return ExecutionResult(
            exit_code=code, stdout=out[:request.capture_limit_bytes].decode(errors="replace"),
            stderr=err[:request.capture_limit_bytes].decode(errors="replace"),
            capture_truncated=any(capture_status) or max(len(out), len(err)) > request.capture_limit_bytes,
            started_at=started, completed_at=utc_now(), provider=self.name, sandbox_id=handle.sandbox_id,
        )

    async def upload(self, handle: SandboxHandle, source: Path, destination: str) -> None:
        code, _, err = await self._run("cp", str(source), f"{handle.external_id}:{destination}")
        if code:
            raise ExecutionFailedError("Docker upload failed", provider=self.name, diagnostics=err.decode(errors="replace")[-2000:])

    async def download_artifacts(self, handle: SandboxHandle, request: ArtifactRequest) -> list[ArtifactResult]:
        from mana_agent.execution.artifacts import collect_local_artifacts
        if request.destination is None:
            raise ValueError("Docker artifact downloads require a destination")
        staging = request.destination / handle.sandbox_id
        staging.mkdir(parents=True, exist_ok=True)
        for relative in request.paths:
            code, _, err = await self._run("cp", f"{handle.external_id}:{Path(handle.workspace_path) / relative}", str(staging / relative))
            if code and not request.missing_ok:
                raise ExecutionFailedError("Docker artifact download failed", provider=self.name, diagnostics=err.decode(errors="replace")[-2000:])
        local_request = request.model_copy(update={"destination": request.destination})
        return collect_local_artifacts(staging, local_request)

    async def snapshot(self, handle: SandboxHandle, request: SnapshotRequest) -> SnapshotRef:
        _ = request
        tag = f"mana-snapshot:{uuid.uuid4().hex}"
        code, out, err = await self._run("commit", handle.external_id, tag, timeout=300)
        if code:
            raise ExecutionFailedError("Docker snapshot failed", provider=self.name, diagnostics=err.decode(errors="replace")[-2000:])
        identity = out.decode().strip()
        checksum = identity.removeprefix("sha256:")
        return SnapshotRef(snapshot_id=f"snap_{uuid.uuid4().hex}", provider=self.name, location=tag, checksum=checksum, image_identity=identity)

    async def restore(self, snapshot: SnapshotRef, spec: SandboxSpec) -> SandboxHandle:
        restored = spec.model_copy(update={"base_image": snapshot.location})
        return await self.start(await self.provision(restored))

    async def suspend(self, handle: SandboxHandle) -> SandboxHandle:
        code, _, err = await self._run("pause", handle.external_id)
        if code:
            raise ExecutionFailedError("Docker pause failed", provider=self.name, diagnostics=err.decode(errors="replace")[-2000:])
        handle.state = SandboxState.SUSPENDED
        return handle

    async def resume(self, handle: SandboxHandle) -> SandboxHandle:
        code, _, err = await self._run("unpause", handle.external_id)
        if code:
            raise ExecutionFailedError("Docker unpause failed", provider=self.name, diagnostics=err.decode(errors="replace")[-2000:])
        handle.state = SandboxState.READY
        return handle

    async def terminate(self, handle: SandboxHandle) -> None:
        await self._run("stop", "--time", "5", handle.external_id, timeout=15)

    async def cleanup(self, handle: SandboxHandle) -> None:
        code, _, error = await self._run("rm", "--force", "--volumes", handle.external_id, timeout=30, cleanup=True)
        if code and b"No such container" not in error:
            raise ExecutionFailedError("Docker sandbox cleanup failed", provider=self.name)

    async def healthcheck(self) -> ProviderHealth:
        if shutil.which(self.docker_binary) is None:
            return ProviderHealth(provider=self.name, available=False, message="Docker CLI not installed")
        code, out, err = await self._run("version", "--format", "{{json .Server}}", timeout=10)
        message = out.decode(errors="replace")[:500] if code == 0 else err.decode(errors="replace")[-500:]
        return ProviderHealth(provider=self.name, available=code == 0, message=message)



class DockerLanguageServerLaunch:
    """Fixed read-only stdio profile. Only the approved snapshot is visible in the container."""
    def __init__(self, prefix, environment, image_id, argv):
        self.prefix, self.environment, self.image_id, self.argv = prefix, environment, image_id, argv

    def _argv(self, snapshot: str, name: str) -> list[str]:
        return [*self.prefix, "run", "--rm", "--interactive", "--pull=never", "--name", name,
                "--network=none", "--read-only", "--cap-drop=ALL", "--security-opt=no-new-privileges",
                "--user=65534:65534", "--cpus=1", "--memory=512m", "--pids-limit=64",
                "--tmpfs", "/tmp:rw,nosuid,nodev,noexec,size=64m", "--workdir", "/workspace",
                "--env", "HOME=/tmp", "--env", "TMPDIR=/tmp",
                "--mount", f"type=bind,src={snapshot},dst=/workspace,readonly",
                "--entrypoint", self.argv[0], self.image_id, *self.argv[1:]]

    def approval_argv(self) -> list[str]:
        return self._argv("<approved source snapshot>", "<managed language server>")

    def open(self, documents):
        return DockerLanguageServerTransport(self, documents)


class DockerLanguageServerTransport:
    def __init__(self, launch, documents):
        self.launch = launch
        self.name = f"mana-lsp-{uuid.uuid4().hex}"
        self.temporary = tempfile.TemporaryDirectory(prefix="mana-lsp-")
        self.process = None
        self.closed = False
        base = Path(self.temporary.name).resolve()
        self.snapshot = base / "source"
        config = base / "docker"
        self.environment = {**launch.environment, "DOCKER_CONFIG": str(config)}
        try:
            self.snapshot.mkdir(mode=0o755)
            config.mkdir(mode=0o700)
            for path, content in documents.items():
                self.update(path, content)
            if "," in str(self.snapshot):
                raise ValueError("Docker source snapshot path contains an unsupported separator")
            self.process = subprocess.Popen(launch._argv(str(self.snapshot), self.name), cwd=config,
                env=self.environment, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
            self.stdin, self.stdout = self.process.stdin, self.process.stdout
        except BaseException:
            self.close()
            raise

    def update(self, path, content):
        from mana_agent.repository_evidence.models import relative_source

        destination = self.snapshot / relative_source(path)
        destination.parent.mkdir(parents=True, mode=0o755, exist_ok=True)
        temporary = destination.with_name(".mana-lsp-" + uuid.uuid4().hex)
        try:
            temporary.write_bytes(content)
            temporary.chmod(0o644)
            os.replace(temporary, destination)
        finally:
            temporary.unlink(missing_ok=True)

    def finish(self):
        if self.process:
            try:
                self.process.wait(timeout=0.5)
            except subprocess.TimeoutExpired:
                pass

    def close(self):
        if self.closed:
            return
        self.closed = True
        try:
            if self.process:
                if self.process.poll() is None:
                    self.process.kill()
                    self.process.wait(timeout=2)
                subprocess.run([*self.launch.prefix, "rm", "--force", self.name],
                               cwd=self.environment["DOCKER_CONFIG"], env=self.environment, timeout=3,
                               stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        except (OSError, subprocess.TimeoutExpired):
            # The daemon still owns any container if the control connection went away.
            import logging
            logging.getLogger(__name__).warning("Local Docker did not confirm language-server cleanup")
        finally:
            self.temporary.cleanup()


class DockerBenchmarkLaunch:
    def __init__(self, prefix: list[str], environment: dict[str, str], image_id: str):
        self.prefix = prefix
        self.environment = environment
        self.image_id = image_id

    def argv(self, workspace: Path, name: str, guest_source: str) -> list[str]:
        uid = os.getuid() if hasattr(os, "getuid") else 1000
        gid = os.getgid() if hasattr(os, "getgid") else 1000
        if not uid or not gid:
            raise ValueError("benchmark snapshots must be owned by a non-root user")
        workspace = workspace.resolve(strict=True)
        if "," in str(workspace):
            raise ValueError("Docker benchmark workspace path cannot contain commas")
        return [
            *self.prefix, "run", "--rm", "--interactive", "--pull=never", "--name", name,
            "--network=none", "--read-only", "--cap-drop=ALL", "--security-opt=no-new-privileges",
            "--user", f"{uid}:{gid}", "--init", "--tmpfs", "/tmp:rw,nosuid,nodev,exec,mode=1777",
            "--mount", f"type=bind,src={workspace},dst=/workspace",
            "--workdir", "/workspace", "--entrypoint", "python3", self.image_id,
            "-I", "-u", "-c", guest_source,
        ]

    def remove(self, name: str, *, cwd: str, env: dict[str, str]) -> None:
        subprocess.run([*self.prefix, "rm", "--force", name], cwd=cwd, env=env,
                       stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                       check=False, timeout=20)
