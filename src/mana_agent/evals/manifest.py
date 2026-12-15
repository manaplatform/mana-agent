"""Portable, credential-free provenance for an individual evaluation trial."""

from __future__ import annotations

import hashlib
import re
import subprocess
from pathlib import Path, PurePosixPath
from typing import Annotated, Literal

from pydantic import AfterValidator, BaseModel, ConfigDict, Field, model_validator

from .ids import stable_hash
from .redaction import redact_text


def _relative_path(value: str) -> str:
    parts = PurePosixPath(value)
    if parts.is_absolute() or str(parts) == "." or ".." in parts.parts or "\\" in value or ":" in value:
        raise ValueError("artifact paths must be relative to their run")
    return value


Digest = Annotated[str, Field(pattern=r"^[a-f0-9]{64}$")]
RelativePath = Annotated[str, AfterValidator(_relative_path)]
Scalar = str | int | float | bool | None
# Provider credentials and endpoint URLs are deliberately outside this allowlist.
SAMPLING_KEYS = frozenset({
    "temperature", "top_p", "top_k", "frequency_penalty", "presence_penalty",
    "reasoning_effort", "seed", "max_tokens", "max_output_tokens", "stream",
})
COMMIT = re.compile(r"^(?:[a-f0-9]{40}|[a-f0-9]{64})$")


class ManifestModel(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True, allow_inf_nan=False, hide_input_in_errors=True)


class ModelSettings(ManifestModel):
    provider: str
    model: str
    sampling: dict[str, Scalar] = Field(default_factory=dict)
    seed_status: Literal["unsupported", "unverified", "applied", "unset"] = "unverified"

    @model_validator(mode="after")
    def validate_sampling(self) -> ModelSettings:
        if self.sampling.keys() - SAMPLING_KEYS:
            raise ValueError("manifest sampling contains unsupported fields")
        for name, value in self.sampling.items():
            if isinstance(value, str) and (name != "reasoning_effort" or value not in {
                "none", "minimal", "low", "medium", "high", "xhigh",
            }):
                raise ValueError("manifest sampling contains an invalid text parameter")
        return self


class DatasetIdentity(ManifestModel):
    name: str
    version: str | None = None
    split: str | None = None
    fingerprint: Digest
    task_ids: tuple[str, ...]


class RuntimeIdentity(ManifestModel):
    mana_version: str
    mana_commit: str | None = None
    mana_dirty: bool | None = None
    repository_commit: str
    workspace_dirty: bool
    workspace_fingerprint: Digest
    os: str
    architecture: str
    python: str
    git: str
    packages: tuple[str, ...] = ()
    lockfiles: dict[str, Digest] = Field(default_factory=dict)
    image: str | None = None
    base_image: str | None = None

    @model_validator(mode="after")
    def validate_commits(self) -> RuntimeIdentity:
        if not COMMIT.fullmatch(self.repository_commit) or (
            self.mana_commit is not None and not COMMIT.fullmatch(self.mana_commit)
        ):
            raise ValueError("manifest requires full Git commit identifiers")
        return self


class SweBenchOptions(ManifestModel):
    exclude_test_files: bool
    max_prompt_chars: int = Field(ge=1)


class EvaluationInputs(ManifestModel):
    dataset: DatasetIdentity
    runtime: RuntimeIdentity
    models: dict[str, ModelSettings]
    engine: Literal["internal", "external", "scripted", "unobserved"]
    mode: str
    prompt_fingerprints: dict[str, Digest]
    tools: tuple[str, ...] = ()
    tool_policy_fingerprint: Digest
    budgets: dict[str, int | float]
    configuration_fingerprint: Digest
    acceptance_fingerprint: Digest
    isolation_policy: str
    measurement_profile: Literal["scripted", "live", "format", "legacy"]
    grading_harness: str | None = None
    swe_bench: SweBenchOptions | None = None


class ManifestOutcome(ManifestModel):
    status: str
    task_success: bool | None = None
    verified_success: bool | None = None
    officially_resolved: bool | None = None
    latency_seconds: float | None = Field(default=None, ge=0)


class EvaluationManifest(ManifestModel):
    schema_version: Literal[1] = 1
    kind: Literal["eval-lab", "swe-bench"]
    run_id: str
    experiment_id: str
    task_id: str
    variant_id: str
    trial: int = Field(ge=1)
    replayed_from: str | None = None
    inputs: EvaluationInputs
    validity: Literal["valid", "unverified", "invalid", "unscored"] = "unverified"
    outcome: ManifestOutcome | None = None
    artifacts: dict[RelativePath, Digest] = Field(default_factory=dict)
    observed_models: tuple[ModelSettings, ...] = ()
    observed_prompt_fingerprints: tuple[Digest, ...] = ()
    observed_tool_fingerprints: tuple[Digest, ...] = ()

    @model_validator(mode="after")
    def validate_manifest(self) -> EvaluationManifest:
        if self.task_id not in self.inputs.dataset.task_ids:
            raise ValueError("task must belong to the selected dataset")
        if self.validity == "valid":
            runtime = self.inputs.runtime
            if not self.outcome or not runtime.mana_commit or runtime.mana_dirty is not False or runtime.workspace_dirty:
                raise ValueError("valid manifests require an outcome and clean, pinned sources")
            if self.kind == "swe-bench" and self.outcome.officially_resolved is None:
                raise ValueError("valid SWE-bench manifests require an official grade")
        if self.model_dump(mode="json") != _redacted_manifest(self.model_dump(mode="json")):
            raise ValueError("manifest contains credential-like text")
        return self

    @property
    def fingerprint(self) -> str:
        return stable_hash(self.inputs.model_dump(mode="json"))


def _redacted_manifest(value):
    if isinstance(value, dict):
        return {_redacted_manifest(key): _redacted_manifest(item) for key, item in value.items()}
    if isinstance(value, list):
        return [_redacted_manifest(item) for item in value]
    return redact_text(value) if isinstance(value, str) else value


def read_manifest(path: Path) -> EvaluationManifest:
    return EvaluationManifest.model_validate_json(path.read_text(encoding="utf-8"))


def artifact_digests(run_dir: Path, names: list[str]) -> dict[str, str]:
    root = run_dir.resolve()
    result = {}
    for name in sorted(names):
        path = root / _relative_path(name)
        if path.is_symlink() or not path.resolve().is_relative_to(root) or not path.is_file():
            raise ValueError("manifest artifact is missing or outside its run")
        with path.open("rb") as stream:
            digest = hashlib.sha256()
            for chunk in iter(lambda: stream.read(65536), b""):
                digest.update(chunk)
            result[name] = digest.hexdigest()
    return result


def verify_artifacts(manifest: EvaluationManifest, run_dir: Path) -> None:
    if artifact_digests(run_dir, list(manifest.artifacts)) != manifest.artifacts:
        raise ValueError("evaluation artifact digest mismatch")


def source_identity() -> tuple[str | None, bool | None]:
    # The installed version alone cannot establish provenance for an edited checkout.
    root = Path(__file__).resolve().parents[3]
    if not (root / ".git").exists() or not (root / "pyproject.toml").is_file():
        return None, None
    try:
        head = subprocess.check_output(["git", "-C", str(root), "rev-parse", "HEAD"], text=True).strip()
        status = subprocess.check_output(["git", "-C", str(root), "status", "--porcelain"], text=True)
    except (OSError, subprocess.CalledProcessError):
        return None, None
    return head, bool(status)


def input_differences(
    old: EvaluationInputs, new: EvaluationInputs, *, compare_builds: bool = False,
) -> list[str]:
    def fields(left, right, prefix=""):
        if isinstance(left, dict) and isinstance(right, dict):
            return [
                item for key in sorted(left.keys() | right.keys())
                for item in fields(left.get(key), right.get(key), f"{prefix}{key}.")
            ]
        return [] if left == right else [prefix.rstrip(".")]

    before, after = old.model_dump(mode="json"), new.model_dump(mode="json")
    if compare_builds:
        for item in (before, after):
            runtime = item["runtime"]
            runtime.pop("mana_commit")
            runtime.pop("mana_version")
            if old.runtime.base_image and new.runtime.base_image:
                # Each agent build gets its own immutable image. The parent
                # image and installed dependencies identify the shared runtime.
                runtime.pop("image")
            runtime["packages"] = [
                package for package in runtime["packages"]
                if package.split("==", 1)[0].lower().replace("_", "-") != "mana-agent"
            ]
    return fields(before, after)
