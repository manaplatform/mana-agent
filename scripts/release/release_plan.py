"""Resolve version and source identity for one Mana-Agent release run."""

from __future__ import annotations

import argparse
import hashlib
import json
import re
from pathlib import Path

try:
    import tomllib
except ModuleNotFoundError:  # Python 3.10
    import tomli as tomllib

ROOT = Path(__file__).resolve().parents[2]
REPO = "manaplatform/mana-agent"
CORE_VERSION = re.compile(r"(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)(?:b(0|[1-9][0-9]*))?")
DESKTOP_VERSION = re.compile(r"(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)(?:-beta\.(0|[1-9][0-9]*))?")
COMMIT = re.compile(r"[a-f0-9]{40}")
PRODUCTS = {"all": ("core", "desktop"), "core": ("core",), "desktop": ("desktop",)}
TARGETS = {
    f"{system}-{arch}": f"{'aarch64' if arch == 'arm64' else 'x86_64'}-{triple}"
    for system, triple in (
        ("macos", "apple-darwin"), ("windows", "pc-windows-msvc"), ("linux", "unknown-linux-gnu"),
    )
    for arch in ("arm64", "x64")
}
NATIVE_CRYPTO_TARGETS = {target: TARGETS[target] for target in ("macos-x64", "windows-arm64")}


def read_json(path: Path):
    return json.loads(path.read_text(encoding="utf-8"))


def write_json(path: Path, value: object) -> None:
    path.write_text(json.dumps(value, sort_keys=True, indent=2) + "\n", encoding="utf-8")


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def project(root: Path = ROOT) -> dict:
    return tomllib.loads((root / "pyproject.toml").read_text(encoding="utf-8"))["project"]


def resolve(commit: str, selection: str, channel: str, root: Path = ROOT) -> dict:
    if not COMMIT.fullmatch(commit):
        raise ValueError("Release source must be a full Git commit SHA")
    core = project(root)
    tui = read_json(root / "apps/tui/release.json")
    desktop = read_json(root / "apps/desktop/package.json")
    lock = read_json(root / "apps/desktop/package-lock.json")
    core_version, desktop_version = core["version"], desktop["version"]
    core_match = CORE_VERSION.fullmatch(core_version)
    desktop_match = DESKTOP_VERSION.fullmatch(desktop_version)
    if core["name"] != "mana-agent" or not core_match or not desktop_match:
        raise ValueError("Use canonical X.Y.Z or X.Y.ZbN for Core and X.Y.Z or X.Y.Z-beta.N for Desktop")
    if tui != {"product": "mana-agent-tui", "version": core_version}:
        raise ValueError(f"Set the TUI release manifest version to the Core version {core_version}")
    if desktop_version != lock.get("version") or desktop_version != lock["packages"][""].get("version"):
        raise ValueError("Desktop package and lockfile versions disagree")
    versions = {"core": core_version, "desktop": desktop_version}
    selected = PRODUCTS[selection]
    releases = {}
    for product in selected:
        version = versions[product]
        prerelease = (core_match if product == "core" else desktop_match)[4] is not None
        if channel != "auto" and prerelease != (channel == "beta"):
            raise ValueError(f"{product} version {version} does not match the {channel} channel")
        title = "Core and TUI" if product == "core" else "Desktop"
        releases[product] = {
            "tag": f"{product}-v{version}", "title": f"Mana-Agent {title} {version}",
            "version": version, "prerelease": prerelease,
        }
    runtime = read_json(root / "scripts/release/runtime_sources.json")
    if set(runtime["sha256"]) != set(TARGETS.values()):
        raise ValueError("Runtime sources must cover the full native matrix")
    return {
        "schema": 1, "repository": REPO, "source_commit": commit,
        "core_version": core_version, "desktop_version": desktop_version,
        "python_version": runtime["version"], "python_release": runtime["release"], "releases": releases,
    }


def require_runtime(runtime: dict, target: str, plan: dict, core: dict) -> None:
    system, arch = target.rsplit("-", 1)
    wheel = core["wheel"]
    expected = {
        "source_commit": plan["source_commit"], "core_version": plan["core_version"],
        "python_version": plan["python_version"], "python_release": plan["python_release"],
        "platform": system, "architecture": arch, "python_target": TARGETS[target],
        "wheel": wheel, "wheel_sha256": core["files"][wheel]["sha256"],
    }
    if any(runtime.get(key) != value for key, value in expected.items()):
        raise ValueError(f"Bundled runtime identity differs from the verified Core artifact for {target}")
    if target in NATIVE_CRYPTO_TARGETS:
        from native_cryptography import identity

        native = runtime.get("native_cryptography") or {}
        if any(native.get(key) != value for key, value in identity(target, plan["source_commit"]).items()):
            raise ValueError(f"Bundled native cryptography identity differs from the verified sources for {target}")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--commit", required=True)
    parser.add_argument("--products", choices=PRODUCTS, required=True)
    parser.add_argument("--channel", choices=("stable", "beta", "auto"), required=True)
    args = parser.parse_args()
    print(json.dumps(resolve(args.commit, args.products, args.channel), separators=(",", ":")))


if __name__ == "__main__":
    main()
