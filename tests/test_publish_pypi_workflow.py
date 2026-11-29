"""Safety and structure checks for the production PyPI workflow."""

from __future__ import annotations

import importlib.util
from pathlib import Path

import pytest


_ROOT = Path(__file__).resolve().parents[1]
_WORKFLOWS = _ROOT / ".github" / "workflows"
_WORKFLOW_PATH = _WORKFLOWS / "publish-pypi.yml"
_VALIDATOR_PATH = _ROOT / ".github" / "scripts" / "validate_release_version.py"


def _workflow_text() -> str:
    return _WORKFLOW_PATH.read_text(encoding="utf-8")


def _load_validator():
    spec = importlib.util.spec_from_file_location("validate_release_version", _VALIDATOR_PATH)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_only_explicit_dispatch_from_protected_main_can_publish_core() -> None:
    workflow = _workflow_text()
    assert "tags: ['core-v*']" in workflow
    assert "release:" not in workflow
    assert "pull_request:" not in workflow
    assert "default: false" in workflow
    assert "if: github.event_name == 'workflow_dispatch' && inputs.publish && github.ref == 'refs/heads/main' && github.ref_protected" in workflow
    assert "PYPI_API_TOKEN" not in workflow
    assert "password:" not in workflow
    assert "skip-existing" not in workflow


def test_publish_job_uses_verified_artifact_oidc_and_production_guardrails() -> None:
    workflow = _workflow_text()
    assert "needs: build" in workflow
    assert workflow.count("python -m build") == 1
    assert workflow.count("name: verified-core-distributions") == 2
    assert "environment:\n      name: pypi" in workflow
    assert "id-token: write" in workflow
    assert "contents: read" in workflow
    assert "cancel-in-progress: false" in workflow
    assert "pypa/gh-action-pypi-publish@" in workflow
    assert "sha256sum -c ../core-sha256.txt" in workflow
    assert "packages-dir: upload/" in workflow


def test_release_workflows_use_product_tags_and_a_coordinated_gate() -> None:
    assert not (_WORKFLOWS / "release.yml").exists()
    for product in ("desktop", "tui"):
        workflow = (_WORKFLOWS / f"release-{product}.yml").read_text(encoding="utf-8")
        assert f"tags: ['{product}-v*']" in workflow
        assert "if: github.event_name == 'workflow_dispatch' && inputs.publish" in workflow
        assert "github.ref == 'refs/heads/main' && github.ref_protected" in workflow
        assert f"github-{product}" in workflow
        assert "scripts/release/publish_github.py" in workflow
    coordinated = (_WORKFLOWS / "release-all.yml").read_text(encoding="utf-8")
    assert "workflow_dispatch:" in coordinated
    assert "\n  push:" not in coordinated
    assert coordinated.count("needs: [source, core, desktop, tui]") == 2
    for product in ("core", "desktop", "tui"):
        assert coordinated.count(f"needs.{product}.outputs.commit == needs.source.outputs.commit") == 2


@pytest.mark.parametrize("product", ["desktop", "tui"])
def test_release_binary_matrix_covers_native_runner_architectures(product: str) -> None:
    workflow = (_WORKFLOWS / f"release-{product}.yml").read_text(encoding="utf-8")
    for runner in ("macos-15", "macos-15-intel", "windows-2025", "windows-11-arm", "ubuntu-24.04", "ubuntu-24.04-arm"):
        assert runner in workflow


def test_pypi_release_requires_the_exact_core_version() -> None:
    workflow = _workflow_text()

    assert '--tag "$RELEASE_TAG" --tag-prefix core-v' in workflow
    assert "--allow-tag-version-mismatch" not in workflow


def test_release_version_validator_requires_exact_canonical_version(tmp_path: Path) -> None:
    validator = _load_validator()
    pyproject = tmp_path / "pyproject.toml"
    pyproject.write_text('[project]\nname = "mana-agent"\nversion = "0.0.15"\n', encoding="utf-8")

    name, version = validator.read_project_metadata(pyproject)
    assert (name, version) == ("mana-agent", "0.0.15")
    validator.validate_tag("v0.0.15", version)
    validator.validate_tag("core-v0.0.15", version, prefix="core-v")

    with pytest.raises(ValueError, match="defines '0.0.15'"):
        validator.validate_tag("v0.0.14", version)

    validator.validate_tag_name("v2026.07.26")
    with pytest.raises(ValueError, match="must start with 'v'"):
        validator.validate_tag_name("2026.07.26")


@pytest.mark.parametrize("version", ["", "not-a-version", "0.0.15.dev1", "0.0.15+local"])
def test_release_version_validator_rejects_unsuitable_versions(tmp_path: Path, version: str) -> None:
    validator = _load_validator()
    pyproject = tmp_path / "pyproject.toml"
    pyproject.write_text(
        f'[project]\nname = "mana-agent"\nversion = "{version}"\n',
        encoding="utf-8",
    )

    with pytest.raises(ValueError):
        validator.read_project_metadata(pyproject)
