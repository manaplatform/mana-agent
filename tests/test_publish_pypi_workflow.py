"""Published-release safety and recovery regression coverage."""

from __future__ import annotations

import importlib
import io
import json
from hashlib import sha256
from pathlib import Path
import plistlib
import re
import shutil
import subprocess
import sys
import tarfile
import zipfile
from types import SimpleNamespace
from unittest.mock import Mock
from urllib.parse import parse_qs, urlsplit

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[1]
WORKFLOWS = ROOT / ".github/workflows"
NON_MAC_RUNNERS = {"windows-2025", "windows-11-arm", "ubuntu-24.04", "ubuntu-24.04-arm"}


def workflow(name):
    return yaml.load((WORKFLOWS / f"{name}.yml").read_text(encoding="utf-8"), Loader=yaml.BaseLoader)


@pytest.fixture
def release_scripts(monkeypatch):
    monkeypatch.syspath_prepend(str(ROOT / "scripts/release"))


@pytest.fixture
def modules(release_scripts):
    return tuple(importlib.import_module(name) for name in (
        "release_plan", "release_inventory", "publish_github", "prepare_core_upload",
    ))


def release_identity(**overrides):
    return {"schema": 2, "repository": "manaplatform/mana-agent", "release_id": 1234,
            "tag": "v2026.12.01.2", "source_commit": "a" * 40, "prerelease": False, **overrides}


def test_published_release_is_the_only_publisher():
    release = workflow("release-all")
    assert release["on"] == {"release": {"types": ["published"]}}
    jobs = release["jobs"]
    assert release["permissions"] == {"contents": "read", "actions": "read"}
    assert release["concurrency"] == {"group": "mana-production-release", "queue": "max",
                                      "cancel-in-progress": "false"}
    assert "manaplatform/mana-agent" in jobs["authorize"]["if"]
    assert set(jobs["inventory"]["needs"]) == {"authorize", "resolve", "core", "desktop", "tui"}
    assert set(jobs["freeze"]["needs"]) == {"authorize", "inventory", "attest"}
    assert set(jobs["pypi"]["needs"]) == {"core", "inventory", "freeze"}
    assert "pypi" in jobs["publish"]["needs"]
    assert jobs["pypi"]["environment"]["name"] == "pypi"
    assert {job for job, config in jobs.items() if config.get("permissions", {}).get("contents") == "write"} == {
        "start", "freeze", "publish", "failed",
    }
    assert {job for job, config in jobs.items() if config.get("permissions", {}).get("id-token") == "write"} == {
        "attest", "pypi",
    }
    assert "needs.authorize.result == 'success'" in jobs["failed"]["if"]
    assert not (WORKFLOWS / "release.yml").exists()
    assert workflow("ci")["on"]["push"] == {"branches": ["**"]}


def test_pypi_upload_failure_reports_original_error_when_verification_also_fails():
    steps = workflow("release-all")["jobs"]["pypi"]["steps"]
    upload, verify, report = steps[-3:]
    assert upload["id"] == "upload"
    assert upload["uses"].startswith("pypa/gh-action-pypi-publish@")
    assert upload["if"] == "steps.missing.outputs.upload == 'true'"
    assert upload["continue-on-error"] == "true"
    assert verify["id"] == "verify"
    assert "if" not in verify
    assert "prepare_core_upload.py confirm" in verify["run"]
    assert report["if"] == "failure() && steps.upload.outcome == 'failure' && steps.verify.outcome == 'failure'"
    assert "$GITHUB_STEP_SUMMARY" in report["run"]
    assert upload["name"] in report["run"]
    assert "`invalid-publisher`" in report["run"]
    assert "workflow `release-all.yml`, and environment `pypi`" in report["run"]


@pytest.mark.parametrize("product", ["release-desktop", "release-tui", "publish-pypi"])
def test_build_workflows_are_native_and_read_only(product):
    config = workflow(product)
    source = (WORKFLOWS / f"{product}.yml").read_text(encoding="utf-8")
    assert set(config["on"]) == {"workflow_call"}
    assert config["permissions"] == {"contents": "read", "actions": "read"}
    assert "retention-days: 30" in source
    assert "contents: write" not in source
    assert "id-token" not in source
    assert "secrets." not in source
    job = config["jobs"]["install" if product == "publish-pypi" else "build"]
    mac_runners = {"macos-26", "macos-26-intel"} if product == "release-desktop" else {"macos-15", "macos-15-intel"}
    assert {row["runner"] for row in job["strategy"]["matrix"]["include"]} == NON_MAC_RUNNERS | mac_runners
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


def test_linux_desktop_package_declares_debian_metadata():
    package = json.loads((ROOT / "apps/desktop/package.json").read_text(encoding="utf-8"))

    assert package["homepage"] == "https://github.com/manaplatform/mana-agent"
    assert package["build"]["linux"]["maintainer"]
    assert set(package["build"]["linux"]["target"]) == {"AppImage", "deb"}


def test_macos_desktop_icon_uses_system_backgrounds():
    desktop = ROOT / "apps/desktop"
    package = json.loads((desktop / "package.json").read_text(encoding="utf-8"))
    icon_path = desktop / package["build"]["mac"]["icon"] / "icon.json"
    icon = json.loads(icon_path.read_text(encoding="utf-8"))

    assert icon["fill-specializations"] == [
        {"value": "system-light"},
        {"appearance": "dark", "value": "system-dark"},
    ]


def test_macos_desktop_release_uses_native_macos_26_runners():
    job = workflow("release-desktop")["jobs"]["build"]
    mac_rows = [row for row in job["strategy"]["matrix"]["include"] if row["id"].startswith("macos-")]
    assert {(row["id"], row["arch"], row["runner"]) for row in mac_rows} == {
        ("macos-arm64", "arm64", "macos-26"),
        ("macos-x64", "x64", "macos-26-intel"),
    }


@pytest.mark.parametrize(("change", "error"), [
    ("valid", None),
    ("short bundle name", "CFBundleName"),
    ("wrong main executable name", "CFBundleExecutable"),
    ("missing renderer", "helper executable .*Renderer"),
    ("missing catalog", "Icon Composer catalog"),
    ("missing fallback icon", "fallback icon"),
])
def test_macos_desktop_bundle_layout(tmp_path, release_scripts, change, error):
    smoke = importlib.import_module("smoke_desktop")
    app = tmp_path / f"{smoke.APP_NAME}.app"
    contents = app / "Contents"
    resources = contents / "Resources"
    resources.mkdir(parents=True)
    for filename in ("Assets.car", "icon.icns"):
        (resources / filename).touch()
    for suffix in ("", " (GPU)", " (Plugin)", " (Renderer)"):
        helper_name = f"{smoke.APP_NAME} Helper{suffix}"
        executable = contents / "Frameworks" / f"{helper_name}.app" / "Contents/MacOS" / helper_name
        executable.parent.mkdir(parents=True)
        if change != "missing renderer" or suffix != " (Renderer)":
            executable.touch()
    bundle = {
        "CFBundleDisplayName": "Mana-Agent",
        "CFBundleName": smoke.APP_NAME,
        "CFBundleExecutable": smoke.APP_NAME,
        "CFBundleIconName": "Icon",
        "CFBundleIconFile": "icon.icns",
    }
    if change == "short bundle name":
        bundle["CFBundleName"] = "Mana-Agent"
    elif change == "wrong main executable name":
        bundle["CFBundleExecutable"] = "Electron"
    elif change == "missing catalog":
        (resources / "Assets.car").unlink()
    elif change == "missing fallback icon":
        (resources / "icon.icns").unlink()
    (contents / "Info.plist").write_bytes(plistlib.dumps(bundle))

    if error is None:
        smoke.verify_macos_bundle_layout(app)
    else:
        with pytest.raises(ValueError, match=error):
            smoke.verify_macos_bundle_layout(app)


def pe_image(machine: int) -> bytes:
    return b"MZ" + bytes(58) + (64).to_bytes(4, "little") + b"PE\0\0" + machine.to_bytes(2, "little")


@pytest.mark.parametrize(("target", "redist_kind"), [
    ("windows-arm64", "known-arm64ec"),
    ("windows-arm64", "unknown-x64"),
    ("windows-arm64", "native-arm64"),
    ("windows-arm64", "missing"),
    ("windows-x64", "known-arm64ec"),
])
def test_stage_windows_runtime_only_removes_the_known_arm64ec_redist(
    tmp_path, monkeypatch, release_scripts, target, redist_kind,
):
    bundle = importlib.import_module("bundle")
    native_check = importlib.import_module("native_check")
    triple = bundle.TARGETS[target]
    known_redist = pe_image(0x8664) + b"known"
    native = pe_image(0xAA64 if target == "windows-arm64" else 0x8664)
    redist = {
        "known-arm64ec": known_redist,
        "unknown-x64": pe_image(0x8664) + b"unknown",
        "native-arm64": native,
    }.get(redist_kind)
    entries = {"python.exe": native, "vcruntime140.dll": native}
    if redist is not None:
        entries["vcruntime140_1.dll"] = redist

    archive = io.BytesIO()
    with tarfile.open(fileobj=archive, mode="w:gz") as tar:
        for name, data in entries.items():
            member = tarfile.TarInfo(f"python/{name}")
            member.size = len(data)
            tar.addfile(member, io.BytesIO(data))
    payload = archive.getvalue()
    sources = tmp_path / "sources.json"
    sources.write_text(json.dumps({"release": "1", "version": "3.12.16",
                                   "sha256": {triple: sha256(payload).hexdigest()}}), encoding="utf-8")
    monkeypatch.setattr(bundle, "SOURCES", sources)
    monkeypatch.setattr(bundle, "ARM64EC_VCRUNTIME140_1_SHA256", sha256(known_redist).hexdigest())
    monkeypatch.setattr(bundle, "urlopen", lambda url, timeout: io.BytesIO(payload))

    runtime = tmp_path / "runtime"
    bundle.stage_runtime(runtime, triple)
    staged = runtime / "vcruntime140_1.dll"

    if redist_kind == "missing" or (target == "windows-arm64" and redist_kind == "known-arm64ec"):
        assert not staged.exists()
    else:
        assert staged.read_bytes() == redist
    assert (runtime / "vcruntime140.dll").read_bytes() == native
    if redist_kind == "unknown-x64":
        with pytest.raises(ValueError, match="vcruntime140_1.dll"):
            native_check.check_runtime(runtime, "windows", "arm64", [])
    else:
        assert native_check.check_runtime(runtime, "windows", target.removeprefix("windows-"), []) is None


@pytest.mark.parametrize("result", ["removed", "remains", "nonzero"])
def test_windows_desktop_waits_for_the_uninstaller(tmp_path, monkeypatch, release_scripts, result):
    smoke = importlib.import_module("smoke_desktop")
    scratch = tmp_path / "smoke workspace"
    install = scratch / "desktop installation"
    install.mkdir(parents=True)
    (install / f"{smoke.APP_NAME}.exe").touch()
    (install / f"Uninstall {smoke.APP_NAME}.exe").write_bytes(b"uninstaller fixture")
    uninstaller = scratch / "desktop-uninstaller.exe"

    def run(command, *, executable, cwd):
        assert command == f'"{uninstaller}" /S _?={install}'
        assert executable == uninstaller
        assert cwd == scratch
        assert executable.read_bytes() == b"uninstaller fixture"
        if result == "removed":
            shutil.rmtree(install)
        elif result == "nonzero":
            raise subprocess.CalledProcessError(2, command)

    monkeypatch.setattr(smoke, "run", run)
    if result == "remains":
        with pytest.raises(RuntimeError, match="remains after uninstallation"):
            smoke.uninstall_windows(install, scratch)
    elif result == "nonzero":
        with pytest.raises(subprocess.CalledProcessError) as exc:
            smoke.uninstall_windows(install, scratch)
        assert exc.value.returncode == 2
    else:
        smoke.uninstall_windows(install, scratch)
        assert not install.exists()


@pytest.mark.parametrize("winerror", [5, 32])
def test_desktop_smoke_workspace_retries_windows_file_locks(tmp_path, monkeypatch, release_scripts, winerror):
    smoke = importlib.import_module("smoke_desktop")
    locked = PermissionError("The copied uninstaller is locked")
    locked.winerror = winerror
    cleanup = Mock(side_effect=[locked, None])
    sleep = Mock()
    monkeypatch.setattr(smoke.tempfile, "TemporaryDirectory", lambda **_: SimpleNamespace(name=tmp_path, cleanup=cleanup))
    monkeypatch.setattr(smoke.time, "sleep", sleep)

    with smoke.smoke_workspace() as root:
        assert root == tmp_path.resolve()
        cleanup.assert_not_called()

    assert cleanup.call_count == 2
    sleep.assert_called_once_with(0.25)


@pytest.mark.parametrize("smoke_failed", [False, True])
@pytest.mark.parametrize(("winerror", "attempts"), [(5, 20), (None, 1)])
def test_desktop_smoke_workspace_preserves_failures(
    tmp_path, monkeypatch, release_scripts, capsys, smoke_failed, winerror, attempts,
):
    smoke = importlib.import_module("smoke_desktop")

    def fail_cleanup():
        locked = PermissionError("The copied uninstaller is locked")
        if winerror is not None:
            locked.winerror = winerror
        raise locked

    cleanup = Mock(side_effect=fail_cleanup)
    sleep = Mock()
    monkeypatch.setattr(smoke.tempfile, "TemporaryDirectory", lambda **_: SimpleNamespace(name=tmp_path, cleanup=cleanup))
    monkeypatch.setattr(smoke.time, "sleep", sleep)

    if smoke_failed:
        original = subprocess.CalledProcessError(1, ["npm", "run", "test:e2e"])
        with pytest.raises(subprocess.CalledProcessError) as caught, smoke.smoke_workspace():
            raise original
        assert caught.value is original
        assert "Desktop smoke workspace cleanup failed: The copied uninstaller is locked" in capsys.readouterr().err
    else:
        with pytest.raises(PermissionError, match="copied uninstaller is locked"), smoke.smoke_workspace():
            pass
    assert cleanup.call_count == attempts
    assert sleep.call_count == attempts - 1


def test_version_authority_uses_manifests_and_enforces_the_release_channel(tmp_path, modules):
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
    identity = release_identity(prerelease=True)
    with pytest.raises(ValueError, match="Core/TUI 1.2.3b4 and Desktop 2.0.1 use different release channels"):
        plan.resolve(identity, tmp_path)
    version = "2.0.1-beta.3"
    plan.write_json(tmp_path / "apps/desktop/package.json", {"version": version})
    plan.write_json(lock, {"version": version, "packages": {"": {"version": version}}})
    result = plan.resolve(identity, tmp_path)
    assert result["tag"] == identity["tag"]
    assert result["core_version"] == result["tui_version"] == "1.2.3b4"
    assert result["desktop_version"] == version
    with pytest.raises(ValueError, match=r"prerelease=false.*Select 'This is a pre-release'"):
        plan.resolve(release_identity(), tmp_path)
    plan.write_json(lock, {"version": version, "packages": {"": {"version": "0.0.1"}}})
    with pytest.raises(ValueError, match="lockfile"):
        plan.resolve(identity, tmp_path)


@pytest.mark.parametrize("tag", ["v2026.02.29", "v2026.12.01.0", "v2026.12.01.02", "v2026.1.01", "core-v1.2.3"])
def test_release_tag_validation_rejects_invalid_calendar_or_collisions(modules, tag):
    plan, *_ = modules
    with pytest.raises(ValueError):
        plan.validate_identity(release_identity(tag=tag))


@pytest.fixture
def checkout_release_identity(modules):
    plan, *_ = modules
    core_version = plan.project(ROOT)["version"]
    channel = plan.CORE_VERSION.fullmatch(core_version)
    assert channel, core_version
    return release_identity(prerelease=channel[4] is not None)


def test_native_runtime_identity_rejects_a_different_wheel(modules, checkout_release_identity):
    plan, *_ = modules
    release = plan.resolve(checkout_release_identity)
    runtime = {
        "source_commit": release["source_commit"], "core_version": release["core_version"],
        "release_id": release["release_id"], "tag": release["tag"],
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


def test_tui_archive_requires_the_exact_original_wheel(tmp_path, modules):
    plan, *_ = modules
    tui = importlib.import_module("tui_release")
    archive = tmp_path / "tui.zip"
    wheel = tmp_path / "core.whl"
    wheel.write_bytes(b"verified wheel")
    metadata = tmp_path / "runtime.json"
    plan.write_json(metadata, {"wheel": wheel.name, "wheel_sha256": plan.sha256(wheel)})
    with zipfile.ZipFile(archive, "w") as package:
        package.write(metadata, tui.RUNTIME_METADATA)
        package.writestr("mana-agent/runtime/core-dist/core.whl", b"tampered wheel")
    with pytest.raises(ValueError, match="different Core wheel"):
        tui.runtime_metadata(archive)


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
def transaction(tmp_path, modules, checkout_release_identity):
    plan, inventory, *_ = modules
    manifest = plan.resolve(checkout_release_identity)
    folder = tmp_path / "verified"
    dist = folder / "dist"
    dist.mkdir(parents=True)
    manifest["workflow_run_id"] = "123"
    core_files = {"core.whl": b"verified wheel", "core.tar.gz": b"verified sdist"}
    for name, contents in core_files.items():
        (dist / name).write_bytes(contents)
    files = {path.name: inventory.file_record(path) for path in dist.iterdir()}
    manifest["core_distributions"] = {
        "schema": 2, "wheel": "core.whl", "sdist": "core.tar.gz", "files": files,
        **{key: manifest[key] for key in ("core_version", "source_commit", "release_id", "tag")},
    }
    native = inventory.expected_native_names(manifest)
    record = {"sha256": "b" * 64, "size": 10}
    manifest["files"] = {**dict.fromkeys(native | {inventory.CHECKSUMS, inventory.CORE_MANIFEST,
                                                   *inventory.CORE_METADATA}, record), **files}
    inventory.validate_manifest(manifest)
    plan.write_json(folder / inventory.MANIFEST, manifest)
    (folder / inventory.BUNDLE).write_bytes(b"verified bundle")
    return manifest, folder


@pytest.fixture
def authorization_request(modules):
    _, _, publisher, _ = modules
    identity = release_identity()
    release = {"tag_name": identity["tag"], "id": identity["release_id"], "draft": False,
               "published_at": "2026-12-01T12:00:00Z", "prerelease": False}
    event = {"action": "published", "sender": {"id": 17}, "release": release,
             "repository": {"id": publisher.REPO_ID, "full_name": publisher.REPO}}
    env = {"RELEASE_PUBLISHER_IDS": "17, 18", "GITHUB_EVENT_NAME": "release", "GITHUB_REPOSITORY": publisher.REPO,
           "GITHUB_ACTOR_ID": "17", "GITHUB_SHA": identity["source_commit"], "GITHUB_REF": "refs/tags/" + identity["tag"]}
    return identity, event, env


def test_authorization_rejects_wrong_actor_and_moved_tag(modules, monkeypatch, authorization_request):
    _, _, publisher, _ = modules
    _, event, env = authorization_request
    monkeypatch.setattr(publisher, "api", lambda *args: pytest.fail("Unapproved event reached GitHub"))
    with pytest.raises(ValueError, match="authorized"):
        publisher.authorize(event, {**env, "RELEASE_PUBLISHER_IDS": "18"})
    monkeypatch.setattr(publisher, "api", lambda *args: event["release"])
    monkeypatch.setattr(publisher, "tag_commit", lambda _: "b" * 40)
    with pytest.raises(ValueError, match="changed"):
        publisher.authorize(event, env)


@pytest.mark.parametrize(("approvals", "checks", "error"), [
    pytest.param(0, ["CI"], None, id="zero-approvals"),
    pytest.param(1, ["CI"], None, id="one-approval"),
    pytest.param(None, ["CI"], "active pull request rule", id="missing-pr-rule"),
    pytest.param(0, None, "required CI checks", id="missing-ci-rule"),
    pytest.param(0, [], "required CI checks", id="empty-ci-rule"),
])
def test_authorization_branch_rules(modules, monkeypatch, authorization_request, approvals, checks, error):
    _, _, publisher, _ = modules
    identity, event, env = authorization_request
    branch_rules = []
    if approvals is not None:
        branch_rules.append({"type": "pull_request", "parameters": {"required_approving_review_count": approvals}})
    if checks is not None:
        branch_rules.append({"type": "required_status_checks",
                             "parameters": {"required_status_checks": [{"context": check} for check in checks]}})
    responses = {
        f"releases/{identity['release_id']}": event["release"],
        "rules/branches/main": branch_rules,
        "rulesets?includes_parents=true&per_page=100": [[{"id": 1, "target": "tag", "enforcement": "active"}]],
        "rulesets/1": {
            "conditions": {"ref_name": {"include": [f"refs/tags/{publisher.TAG_POLICY}"], "exclude": []}},
            "rules": [{"type": kind} for kind in ("creation", "update", "deletion")],
        },
    }
    monkeypatch.setattr(publisher, "api", lambda endpoint, *args: responses[endpoint])
    monkeypatch.setattr(publisher, "tag_commit", lambda _: identity["source_commit"])
    monkeypatch.setattr(publisher.subprocess, "check_output", lambda *args, **kwargs: identity["source_commit"])
    monkeypatch.setattr(publisher.subprocess, "run", lambda args, **kwargs: subprocess.CompletedProcess(args, 0))

    if error is None:
        assert publisher.authorize(event, env) == (identity, event["release"])
    else:
        with pytest.raises(ValueError, match=error):
            publisher.authorize(event, env)


def test_notes_update_preserves_maintainer_text_and_frozen_digest(modules):
    _, _, publisher, _ = modules
    original = "### Maintainer notes\n\nKeep these notes verbatim."
    digest = "b" * 64
    current = publisher.notes(original, "in-progress", digest, "Verifying")
    current += "\n\nA later maintainer note."
    failed = publisher.notes(current, "failed", None, "See Actions")
    assert failed.startswith(original) and failed.endswith("A later maintainer note.")
    assert failed.count(publisher.BEGIN) == failed.count(publisher.END) == 1
    assert publisher.managed(failed)[1:] == ("failed", digest)
    with pytest.raises(ValueError, match="different verified inventory"):
        publisher.notes(failed, "complete", "c" * 64, "Ready")
    with pytest.raises(ValueError, match="duplicate"):
        publisher.notes(failed + publisher.END, "failed", None, "See Actions")


def test_inventory_rejects_missing_target_and_wrong_release(transaction, modules, monkeypatch, checkout_release_identity):
    manifest, folder = transaction
    _, inventory, publisher, _ = modules
    monkeypatch.setattr(publisher, "attest", lambda *args: pytest.fail("Wrong identity reached proof verification"))
    with pytest.raises(ValueError, match="different release"):
        publisher.verified_inventory({**checkout_release_identity, "release_id": 99}, "123", folder, folder / inventory.BUNDLE)
    manifest["files"].pop("desktop-update-linux-arm64.json")
    with pytest.raises(ValueError, match="expected release inventory"):
        inventory.validate_manifest(manifest)


def test_publish_resumes_uploads_and_display_labels(transaction, modules, monkeypatch):
    manifest, folder = transaction
    _, _, publisher, _ = modules
    paths = {name: folder / "dist" / name for name in ("core.whl", "core.tar.gz")}
    expected = manifest["core_distributions"]["files"]
    rows = {}
    monkeypatch.setattr(publisher, "pages", lambda _: [row.copy() for row in rows.values()])
    monkeypatch.setattr(publisher, "time", SimpleNamespace(sleep=lambda _: None))
    uploads = []
    labels = []

    def github(*args, **kwargs):
        endpoint = args[1]
        assert f"/releases/{manifest['release_id']}/assets?" in endpoint
        name = Path(args[-1]).name
        query = parse_qs(urlsplit(endpoint).query)
        assert query == {"name": [name], "label": [publisher.reservation_label("123")]}
        uploads.append(name)
        if name == "core.tar.gz" and uploads.count(name) == 1:
            raise subprocess.CalledProcessError(1, args)
        rows[name] = {"id": len(rows) + 1, "name": name, "state": "uploaded",
                      "digest": "sha256:" + expected[name]["sha256"], "size": expected[name]["size"],
                      "label": query["label"][0], "uploader": {"login": "github-actions[bot]"}}

    def api(endpoint, *args):
        name = args[-1].removeprefix("label=")
        assert args == ("--method", "PATCH", "-f", f"label={name}")
        row = rows[name]
        assert endpoint == f"releases/assets/{row['id']}"
        labels.append(name)
        if name == "core.tar.gz" and labels.count(name) == 1:
            raise subprocess.CalledProcessError(1, args)
        row["label"] = name
        return row.copy()

    monkeypatch.setattr(publisher, "github", github)
    monkeypatch.setattr(publisher, "api", api)
    with pytest.raises(subprocess.CalledProcessError):
        publisher.publish_assets(manifest, expected, paths, "123")
    assert not labels
    with pytest.raises(subprocess.CalledProcessError):
        publisher.publish_assets(manifest, expected, paths, "123")
    publisher.publish_assets(manifest, expected, paths, "123")
    assert uploads == ["core.whl", "core.tar.gz", "core.tar.gz"]
    assert labels == ["core.whl", "core.tar.gz", "core.tar.gz"]
    assert {name: row["label"] for name, row in rows.items()} == {name: name for name in expected}


def test_conflicting_uploads_and_foreign_reservations_are_preserved(transaction, modules, monkeypatch):
    manifest, folder = transaction
    _, _, publisher, _ = modules
    expected = manifest["core_distributions"]["files"]
    paths = {path.name: path for path in (folder / "dist").iterdir()}
    row = {"id": 1, "name": "core.whl", "state": "starter", "size": 0, "digest": None,
           "label": publisher.reservation_label("124"), "uploader": {"login": "github-actions[bot]"}}
    monkeypatch.setattr(publisher, "pages", lambda _: [row])
    monkeypatch.setattr(publisher, "github", lambda *args, **kwargs: pytest.fail("Conflicting assets were changed"))
    with pytest.raises(ValueError, match="conflicts"):
        publisher.publish_assets(manifest, expected, paths, "123")
    row["label"] = publisher.reservation_label("123")
    assert publisher.assets(manifest, expected, "123") == ({}, {"core.whl": 1})
    row.update(state="uploaded", digest="sha256:" + "a" * 64, size=expected["core.whl"]["size"])
    with pytest.raises(ValueError, match="conflicts"):
        publisher.publish_assets(manifest, expected, paths, "123")


def test_partial_pypi_upload_only_stages_missing_verified_bytes(transaction, modules, monkeypatch, tmp_path):
    manifest, folder = transaction
    _, _, _, pypi = modules
    expected = manifest["core_distributions"]["files"]
    published = {name: {"digests": {"sha256": entry["sha256"]}, "size": entry["size"]}
                 for name, entry in expected.items() if name == "core.whl"}
    checked = []
    monkeypatch.setattr(pypi, "snapshot", lambda _: published)
    monkeypatch.setattr(pypi, "check_public_files", lambda public, _: checked.append(set(public)))
    assert pypi.prepare(manifest, folder / "dist", tmp_path / "upload") == ["core.tar.gz"]
    assert (tmp_path / "upload/core.tar.gz").read_bytes() == (folder / "dist/core.tar.gz").read_bytes()
    assert checked == [{"core.whl"}]
    published["core.whl"]["size"] += 1
    with pytest.raises(ValueError, match="Published distribution conflicts"):
        pypi.prepare(manifest, folder / "dist", tmp_path / "upload-conflict")


def test_existing_exact_pypi_version_skips_both_uploads(transaction, modules, monkeypatch, tmp_path):
    manifest, folder = transaction
    _, _, _, pypi = modules
    expected = manifest["core_distributions"]["files"]
    published = {name: {"digests": {"sha256": entry["sha256"]}, "size": entry["size"]}
                 for name, entry in expected.items()}
    checked = []
    monkeypatch.setattr(pypi, "snapshot", lambda _: published)
    monkeypatch.setattr(pypi, "check_public_files", lambda public, _: checked.append(set(public)))
    assert pypi.prepare(manifest, folder / "dist", tmp_path / "upload") == []
    pypi.confirm(manifest)
    assert checked == [set(expected)] * 2


@pytest.mark.parametrize("scenario", ["unchanged", "changed_sdist", "corrupt_download"])
def test_reuse_published_core_before_packaging(transaction, modules, monkeypatch, tmp_path, scenario):
    manifest, folder = transaction
    _, inventory, _, pypi = modules
    core_dist = importlib.import_module("core_dist")
    core = manifest["core_distributions"]
    dist = folder / "dist"
    public = tmp_path / "public"
    public.mkdir()
    for destination, year in ((dist, 2026), (public, 2025)):
        wheel_member = zipfile.ZipInfo("mana_agent/__init__.py", (year, 1, 1, 0, 0, 0))
        with zipfile.ZipFile(destination / core["wheel"], "w") as wheel:
            wheel.writestr(wheel_member, "published Core source")
        source = b"Core source"
        if scenario == "changed_sdist" and destination == dist:
            source = b"modified Core source"
        tar_member = tarfile.TarInfo("mana_agent/src/mana_agent/__init__.py")
        tar_member.size = len(source)
        tar_member.mtime = year
        with tarfile.open(destination / core["sdist"], "w:gz") as sdist:
            sdist.addfile(tar_member, io.BytesIO(source))

    original_files = {path.name: inventory.file_record(path) for path in dist.iterdir()}
    public_files = {path.name: inventory.file_record(path) for path in public.iterdir()}
    assert all(original_files[name] != entry for name, entry in public_files.items())
    core["files"] = original_files
    snapshot = {
        name: {"digests": {"sha256": entry["sha256"]}, "size": entry["size"],
               "url": f"https://files.pythonhosted.org/packages/{name}"}
        for name, entry in public_files.items()
    }
    monkeypatch.setattr(core_dist, "snapshot", lambda version: snapshot)
    monkeypatch.setattr(pypi, "snapshot", lambda version: snapshot)

    def download(url, *, timeout):
        name = urlsplit(url).path.rsplit("/", 1)[-1]
        assert timeout == 60
        data = (public / name).read_bytes()
        if scenario == "corrupt_download" and name == core["sdist"]:
            data = bytes([data[0] ^ 1]) + data[1:]
        response = io.BytesIO(data)
        response.geturl = lambda: url
        return response

    monkeypatch.setattr(pypi, "urlopen", download)
    if scenario == "unchanged":
        manifest["core_distributions"] = core_dist.reuse_published(dist, core)
        assert manifest["core_distributions"]["files"] == public_files
        assert {path.name: inventory.file_record(path) for path in dist.iterdir()} == public_files
        assert pypi.prepare(manifest, dist, tmp_path / "upload") == []
        pypi.confirm(manifest)
    else:
        errors = {"changed_sdist": "Bump the Core and TUI versions", "corrupt_download": "differs from the verified bytes"}
        with pytest.raises(ValueError, match=errors[scenario]):
            core_dist.reuse_published(dist, core)
        assert {path.name: inventory.file_record(path) for path in dist.iterdir()} == original_files


def test_reuse_published_core_keeps_new_and_partial_publication_strict(transaction, modules, monkeypatch):
    manifest, folder = transaction
    core_dist = importlib.import_module("core_dist")
    core = manifest["core_distributions"]
    dist = folder / "dist"
    published = {}
    monkeypatch.setattr(core_dist, "snapshot", lambda version: published)
    monkeypatch.setattr(core_dist, "check_public_files", Mock(side_effect=AssertionError("Unexpected download")))
    assert core_dist.reuse_published(dist, core) == core

    wheel = core["wheel"]
    entry = core["files"][wheel]
    published[wheel] = {"digests": {"sha256": entry["sha256"]}, "size": entry["size"]}
    assert core_dist.reuse_published(dist, core) == core

    published[wheel]["digests"]["sha256"] = "a" * 64
    with pytest.raises(ValueError, match="Published distribution conflicts"):
        core_dist.reuse_published(dist, core)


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
