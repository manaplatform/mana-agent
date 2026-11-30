"""Release Creator safety and recovery regression coverage."""

from __future__ import annotations

import importlib
from pathlib import Path
import re
import subprocess
import sys
import zipfile

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[1]
WORKFLOWS = ROOT / ".github/workflows"
RUNNERS = {"macos-15", "macos-15-intel", "windows-2025", "windows-11-arm", "ubuntu-24.04", "ubuntu-24.04-arm"}


def workflow(name):
    return yaml.load((WORKFLOWS / f"{name}.yml").read_text(encoding="utf-8"), Loader=yaml.BaseLoader)


@pytest.fixture
def modules(monkeypatch):
    monkeypatch.syspath_prepend(str(ROOT / "scripts/release"))
    return tuple(importlib.import_module(name) for name in (
        "release_plan", "release_inventory", "publish_github", "prepare_core_upload",
    ))


def test_release_creator_is_the_only_publisher():
    release = workflow("release-all")
    assert set(release["on"]) == {"workflow_dispatch", "pull_request"}
    assert release["on"]["workflow_dispatch"]["inputs"]["operation"]["default"] == "build-only"
    assert release["on"]["pull_request"] == {"types": ["labeled"], "branches": ["main"]}
    jobs = release["jobs"]
    assert release["permissions"] == {"contents": "read"}
    assert release["concurrency"]["cancel-in-progress"] == "false"
    assert "mana-production-release" in release["concurrency"]["group"]
    assert "release-build" in jobs["resolve"]["if"]
    assert "head.repo.full_name == github.repository" in jobs["resolve"]["if"]
    assert set(jobs["stage"]["needs"]) == {"resolve", "inventory", "attest"}
    assert set(jobs["inventory"]["needs"]) == {"resolve", "core", "desktop", "tui"}
    assert jobs["attest"]["permissions"] == {"contents": "read", "attestations": "write", "id-token": "write"}
    assert set(jobs["pypi"]["needs"]) == {"resolve", "stage"}
    assert jobs["pypi"]["environment"]["name"] == "pypi"
    assert jobs["pypi"]["permissions"] == {"contents": "read", "id-token": "write"}
    assert "needs.pypi.result == 'success'" in jobs["finalize"]["if"]
    for privileged in ("attest", "stage", "pypi", "finalize"):
        for guard in ("github.ref == 'refs/heads/main'", "github.ref_protected", "workflow_dispatch"):
            assert guard in jobs[privileged]["if"]
    assert not (WORKFLOWS / "release.yml").exists()


@pytest.mark.parametrize("product", ["release-desktop", "release-tui", "publish-pypi"])
def test_build_workflows_are_native_and_read_only(product):
    config = workflow(product)
    source = (WORKFLOWS / f"{product}.yml").read_text(encoding="utf-8")
    assert set(config["on"]) == {"workflow_call"}
    assert config["permissions"] == {"contents": "read"}
    assert "retention-days: 3" in source
    assert "contents: write" not in source
    assert "id-token" not in source
    assert "secrets." not in source
    job = config["jobs"]["install" if product == "publish-pypi" else "build"]
    assert {row["runner"] for row in job["strategy"]["matrix"]["include"]} == RUNNERS
    if product == "publish-pypi":
        assert source.count("python -m build") == 1
    else:
        assert "--core-artifact core-artifact" in source
        assert "pip wheel" not in source


def test_release_actions_are_sha_pinned():
    for name in ("publish-pypi", "release-all", "release-desktop", "release-tui"):
        contents = (WORKFLOWS / f"{name}.yml").read_text(encoding="utf-8")
        for target in re.findall(r"^\s*(?:- )?uses: (\S+)", contents, re.M):
            assert target.startswith("./") or re.fullmatch(r"[^@]+@[a-f0-9]{40}", target)
        for job in workflow(name)["jobs"].values():
            for step in job.get("steps", []):
                inputs = step.get("with", {})
                if "artifact-ids" in inputs:
                    assert inputs["merge-multiple"] == "true"


def test_version_authority_handles_independent_beta_and_stable(tmp_path, modules):
    plan, *_ = modules
    for parent in ("apps/tui", "apps/desktop", "scripts/release"):
        (tmp_path / parent).mkdir(parents=True)
    (tmp_path / "pyproject.toml").write_text('[project]\nname = "mana-agent"\nversion = "1.2.3b4"\n')
    plan.write_json(tmp_path / "apps/tui/release.json", {"product": "mana-agent-tui", "version": "1.2.3b4"})
    plan.write_json(tmp_path / "apps/desktop/package.json", {"version": "2.0.1"})
    lock = tmp_path / "apps/desktop/package-lock.json"
    plan.write_json(lock, {"version": "2.0.1", "packages": {"": {"version": "2.0.1"}}})
    plan.write_json(tmp_path / "scripts/release/runtime_sources.json", {
        "version": "3.12.16", "release": "20261110", "sha256": dict.fromkeys(plan.TARGETS.values(), "c" * 64),
    })
    core = plan.resolve("a" * 40, "core", "beta", tmp_path)
    desktop = plan.resolve("a" * 40, "desktop", "stable", tmp_path)
    assert core["releases"]["core"]["tag"] == "core-v1.2.3b4"
    assert desktop["releases"]["desktop"]["tag"] == "desktop-v2.0.1"
    assert core["core_version"] == desktop["core_version"]
    with pytest.raises(ValueError, match="does not match"):
        plan.resolve("a" * 40, "all", "beta", tmp_path)
    plan.write_json(lock, {"version": "2.0.1", "packages": {"": {"version": "0.0.1"}}})
    with pytest.raises(ValueError, match="lockfile"):
        plan.resolve("a" * 40, "core", "beta", tmp_path)


def test_native_runtime_identity_rejects_a_different_wheel(modules):
    plan, *_ = modules
    release = plan.resolve("a" * 40, "all", "auto")
    runtime = {
        "source_commit": release["source_commit"], "core_version": release["core_version"],
        "python_version": release["python_version"], "python_release": release["python_release"],
        "platform": "macos", "architecture": "arm64", "python_target": plan.TARGETS["macos-arm64"],
        "wheel": "core.whl", "wheel_sha256": "b" * 64,
    }
    core = {"wheel": "core.whl", "files": {"core.whl": {"sha256": "b" * 64}}}
    plan.require_runtime(runtime, "macos-arm64", release, core)
    with pytest.raises(ValueError, match="Bundled runtime identity"):
        plan.require_runtime({**runtime, "wheel_sha256": "c" * 64}, "macos-arm64", release, core)
    with pytest.raises(ValueError, match="Bundled runtime identity"):
        plan.require_runtime(runtime, "macos-x64", release, core)


def test_native_cryptography_uses_a_single_target_bound_wheel(tmp_path, modules):
    plan, *_ = modules
    native = importlib.import_module("native_cryptography")
    commit = "a" * 40
    wheel = tmp_path / f"cryptography-{native.CRYPTO_VERSION}-cp312-cp312-win_arm64.whl"
    with zipfile.ZipFile(wheel, "w") as archive:
        archive.writestr("cryptography.dist-info/METADATA",
                         f"Name: cryptography\nVersion: {native.CRYPTO_VERSION}\n")
    license_file = tmp_path / native.LICENSE
    license_file.write_text("OpenSSL notice", encoding="utf-8")
    value = {**native.identity("windows-arm64", commit), "wheel": wheel.name, "wheel_sha256": plan.sha256(wheel),
             "openssl_license_sha256": plan.sha256(license_file)}
    plan.write_json(tmp_path / native.MANIFEST, value)
    path, verified = native.verified(tmp_path, "windows-arm64", commit)
    lock = tmp_path / "generated.txt"
    native.replace_lock(path, verified["wheel_sha256"], lock)
    text = lock.read_text(encoding="utf-8")
    assert f"cryptography @ {path.as_uri()} --hash=sha256:{verified['wheel_sha256']}" in text
    assert f"cryptography=={native.CRYPTO_VERSION}" not in text
    assert "cffi==" in text
    with pytest.raises(ValueError, match="does not match"):
        native.verified(tmp_path, "windows-arm64", "b" * 40)
    with pytest.raises(ValueError, match="wheel tag"):
        native.verified(tmp_path, "macos-x64", commit)


@pytest.mark.skipif(sys.platform == "win32", reason="AppImage uses a POSIX launcher")
def test_appimage_launcher_preserves_arguments_and_sandbox_policy(tmp_path):
    app = tmp_path / "App Image"
    app.mkdir()
    launcher = app / "AppRun"
    launcher.write_bytes((ROOT / "apps/desktop/scripts/appimage-launcher.sh").read_bytes())
    launcher.chmod(0o755)
    binary = app / "mana-agent-desktop"
    binary.write_text('#!/bin/sh\nprintf "%s\\n" "$@"\n', encoding="utf-8")
    binary.chmod(0o755)
    completed = subprocess.run([launcher, "--example", "has spaces"],
                               env={"PATH": str(tmp_path)}, capture_output=True, text=True, check=True)
    assert completed.stdout.splitlines() == ["--example", "has spaces"]


@pytest.fixture
def transaction(tmp_path, modules):
    plan, inventory, *_ = modules
    manifest = plan.resolve("a" * 40, "all", "auto")
    folder = tmp_path / "verified"
    folder.mkdir()
    manifest["workflow_run_id"] = "123"
    core_files = {"core.whl": b"verified wheel", "core.tar.gz": b"verified sdist"}
    for product, release in manifest["releases"].items():
        product_dir = folder / product
        product_dir.mkdir()
        files = core_files if product == "core" else {"desktop.exe": b"verified desktop bytes"}
        for name, data in {**files, "SHA256SUMS": b"verified checksums"}.items():
            (product_dir / name).write_bytes(data)
        release["files"] = {file.name: inventory.file_record(file) for file in product_dir.iterdir()}
    manifest["core_distributions"] = {
        "wheel": "core.whl", "sdist": "core.tar.gz", "core_version": manifest["core_version"],
        "source_commit": manifest["source_commit"],
        "files": {name: manifest["releases"]["core"]["files"][name] for name in core_files},
    }
    inventory.validate_manifest(manifest)
    plan.write_json(folder / inventory.MANIFEST, manifest)
    return manifest, folder


def test_stage_rejects_tampering_and_conflicting_tags_before_creating_drafts(transaction, modules, monkeypatch):
    _, inventory, publisher, _ = modules
    manifest, folder = transaction
    manifest_file = folder / inventory.MANIFEST
    calls = []
    monkeypatch.setattr(publisher, "create_draft", lambda *args: calls.append(args))
    monkeypatch.setattr(publisher, "tag_commit", lambda tag: "b" * 40 if tag.startswith("desktop-") else None)
    with pytest.raises(ValueError, match="different source"):
        publisher.stage(folder, manifest_file, manifest, [])
    assert not calls
    monkeypatch.setattr(publisher, "tag_commit", lambda tag: None)
    (folder / "core/core.whl").write_bytes(b"tampered")
    with pytest.raises(ValueError, match="differs from the verified inventory"):
        publisher.stage(folder, manifest_file, manifest, [])
    assert not calls


def test_stage_resumes_a_matching_partial_draft(transaction, modules, monkeypatch):
    _, inventory, publisher, _ = modules
    manifest, folder = transaction
    path = folder / inventory.MANIFEST
    rows = [{"id": i, "name": release["title"], "tag_name": release["tag"], "draft": True,
             "prerelease": release["prerelease"], "target_commitish": manifest["source_commit"]}
            for i, release in enumerate(manifest["releases"].values(), 1)]
    existing = inventory.file_record(path)
    monkeypatch.setattr(publisher, "asset_rows", lambda row: {
        inventory.MANIFEST: {"size": existing["size"], "digest": "sha256:" + existing["sha256"]},
    })
    monkeypatch.setattr(publisher, "tag_commit", lambda tag: None)
    uploads = []
    monkeypatch.setattr(publisher, "github", lambda *args, **_: uploads.append(args))
    publisher.stage(folder, path, manifest, rows)
    assert len(uploads) == 2
    assert all(command[0:2] == ("release", "upload") for command in uploads)
    assert all(inventory.MANIFEST not in str(command) and "--clobber" not in command for command in uploads)


def test_recovery_reads_the_original_distributions_from_the_draft(transaction, modules, monkeypatch, tmp_path):
    manifest, folder = transaction
    _, inventory, publisher, _ = modules
    releases = manifest["releases"]
    rows = [{"id": product, "tag_name": release["tag"], "name": release["title"], "draft": True,
             "prerelease": release["prerelease"]} for product, release in releases.items()]

    def assets(row):
        paths = [folder / inventory.MANIFEST, *(folder / row["id"]).iterdir()]
        return {path.name: {"size": path.stat().st_size, "digest": "sha256:" + inventory.file_record(path)["sha256"],
                            "path": path} for path in paths}

    monkeypatch.setattr(publisher, "releases", lambda: rows)
    monkeypatch.setattr(publisher, "asset_rows", assets)
    monkeypatch.setattr(publisher, "tag_commit", lambda tag: manifest["source_commit"])
    monkeypatch.setattr(publisher, "verify_attestation", lambda *_: None)
    monkeypatch.setattr(publisher, "preflight", lambda *_: None)
    monkeypatch.setattr(publisher, "snapshot", lambda *_: {})
    monkeypatch.setattr(publisher, "download_asset", lambda asset, output: output.write_bytes(asset["path"].read_bytes()))
    monkeypatch.setattr(publisher, "github", lambda *args: pytest.fail(f"Unexpected recovery write: {args}"))
    recovered = tmp_path / "recovery"
    publisher.prepare(None, releases["desktop"]["tag"], recovered)
    assert (recovered / inventory.MANIFEST).read_bytes() == (folder / inventory.MANIFEST).read_bytes()
    assert {file.name: file.read_bytes() for file in (recovered / "dist").iterdir()} == {
        name: (folder / "core" / name).read_bytes() for name in manifest["core_distributions"]["files"]
    }


def test_partial_pypi_upload_only_stages_missing_verified_bytes(transaction, modules, monkeypatch, tmp_path):
    manifest, folder = transaction
    _, _, _, pypi = modules
    expected = manifest["core_distributions"]["files"]
    published = {"core.whl": {"digests": {"sha256": expected["core.whl"]["sha256"]},
                              "size": expected["core.whl"]["size"]}}
    (folder / "core/SHA256SUMS").unlink()
    monkeypatch.setattr(pypi, "snapshot", lambda _: published)
    assert pypi.prepare(manifest, folder / "core", tmp_path / "upload") == ["core.tar.gz"]
    assert (tmp_path / "upload/core.tar.gz").read_bytes() == (folder / "core/core.tar.gz").read_bytes()
    published["core.whl"]["size"] += 1
    with pytest.raises(ValueError, match="Published distribution conflicts"):
        pypi.prepare(manifest, folder / "core", tmp_path / "upload-conflict")


def test_finalizer_reconciles_one_published_release_after_partial_failure(transaction, modules, monkeypatch):
    manifest, folder = transaction
    _, _, publisher, _ = modules
    rows = {product: {**release, "draft": True, "tag_name": release["tag"]}
            for product, release in manifest["releases"].items()}
    monkeypatch.setattr(publisher, "verify_attestation", lambda *args: None)
    monkeypatch.setattr(publisher, "releases", lambda: [])
    monkeypatch.setattr(publisher, "tag_commit", lambda tag: manifest["source_commit"])
    monkeypatch.setattr(publisher, "verify_all_drafts", lambda *_: {
        product: (row, {}) for product, row in rows.items()
    })
    attempts = []
    monkeypatch.setattr(publisher, "confirm", lambda _: attempts.append("verified-pypi"))

    def publish(*args):
        tag = args[2]
        attempts.append(tag)
        row, = (row for row in rows.values() if row["tag_name"] == tag)
        if tag.startswith("desktop-") and attempts.count(tag) == 1:
            raise subprocess.CalledProcessError(1, args)
        row["draft"] = False

    monkeypatch.setattr(publisher, "github", publish)
    with pytest.raises(subprocess.CalledProcessError):
        publisher.finalize(folder)
    assert rows["core"]["draft"] is False and rows["desktop"]["draft"] is True
    publisher.finalize(folder)
    assert attempts == ["verified-pypi", rows["core"]["tag_name"], rows["desktop"]["tag_name"],
                        "verified-pypi", rows["desktop"]["tag_name"]]
    assert all(not row["draft"] for row in rows.values())


def test_attested_inventory_rejects_missing_or_forged_assets(transaction, modules, monkeypatch):
    manifest, folder = transaction
    _, inventory, publisher, _ = modules
    release = manifest["releases"]["desktop"]
    expected = publisher.expected_assets(folder / inventory.MANIFEST, release)
    monkeypatch.setattr(publisher, "asset_rows", lambda row: {})
    with pytest.raises(ValueError, match="missing verified assets"):
        publisher.verified_assets({"tag_name": release["tag"]}, expected, complete=True)
    monkeypatch.setattr(publisher, "asset_rows", lambda row: {
        "desktop.exe": {"digest": "sha256:" + "0" * 64, "size": len(b"verified desktop bytes")},
    })
    with pytest.raises(ValueError, match="differs from the attested inventory"):
        publisher.verified_assets({"tag_name": release["tag"]}, expected, complete=False)


@pytest.fixture
def historical_validator(monkeypatch):
    monkeypatch.syspath_prepend(str(ROOT / ".github/scripts"))
    return importlib.import_module("validate_release_version")


def test_historical_validator_requires_exact_canonical_version(tmp_path, historical_validator):
    manifest = tmp_path / "pyproject.toml"
    manifest.write_text('[project]\nname = "mana-agent"\nversion = "0.0.15"\n', encoding="utf-8")
    name, version = historical_validator.read_project_metadata(manifest)
    assert (name, version) == ("mana-agent", "0.0.15")
    historical_validator.validate_tag("v0.0.15", version)
    historical_validator.validate_tag("core-v0.0.15", version, prefix="core-v")
    with pytest.raises(ValueError, match="defines '0.0.15'"):
        historical_validator.validate_tag("core-v0.0.14", version, prefix="core-v")


@pytest.mark.parametrize("version", ["", "not-a-version", "0.0.15.dev1", "0.0.15+local"])
def test_historical_validator_rejects_unsuitable_versions(tmp_path, historical_validator, version):
    manifest = tmp_path / "pyproject.toml"
    manifest.write_text(f'[project]\nname = "mana-agent"\nversion = "{version}"\n', encoding="utf-8")
    with pytest.raises(ValueError):
        historical_validator.read_project_metadata(manifest)
