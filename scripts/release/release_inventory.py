"""Assemble a verified, attestable inventory for a single release transaction."""

from __future__ import annotations

import argparse
import json
from pathlib import Path
import re
import shutil

from bundle import sha256
from desktop_release import verify_set
from release_plan import COMMIT, CORE_VERSION, DESKTOP_VERSION, REPO, ROOT, TARGETS, read_json, write_json
from supply_chain import core_supply_chain
from tui_release import verify as verify_tui

MANIFEST = "release-manifest.json"
CHECKSUMS = "SHA256SUMS"
NAME = re.compile(r"[A-Za-z0-9][A-Za-z0-9.+_-]{0,199}")
DIGEST = re.compile(r"[a-f0-9]{64}")
RUN_ID = re.compile(r"[1-9][0-9]*")


def file_record(path: Path) -> dict:
    if path.is_symlink() or not path.is_file() or not NAME.fullmatch(path.name):
        raise ValueError(f"Invalid release asset: {path.name}")
    return {"sha256": sha256(path), "size": path.stat().st_size}


def verify_file(path: Path, expected: dict) -> None:
    if file_record(path) != expected:
        raise ValueError(f"Release asset differs from the verified inventory: {path.name}")


def collect_native(native: Path, product: str, output: Path) -> None:
    if {path.name for path in native.iterdir()} != {f"{product}-{target}" for target in TARGETS}:
        raise ValueError(f"The {product} artifact directories do not match the native build matrix")
    for target in TARGETS:
        for source in (native / f"{product}-{target}").iterdir():
            if source.is_symlink() or not source.is_file() or (output / source.name).exists():
                raise ValueError(f"Unexpected or duplicate native artifact: {source.name}")
            shutil.copyfile(source, output / source.name)


def inventory(plan: dict, run_id: str, core: Path, native: Path, output: Path) -> dict:
    from core_dist import MANIFEST as CORE_MANIFEST, inspect, metadata

    core_manifest = read_json(core / CORE_MANIFEST)
    if inspect(core / "dist", plan) != core_manifest:
        raise ValueError("Core distribution bytes or metadata changed since verification")

    output.mkdir(exist_ok=False, parents=True)
    releases = {}
    for product, release in plan["releases"].items():
        folder = output / product
        folder.mkdir()
        if product == "core":
            collect_native(native / "tui", "tui", folder)
            verify_tui(release["version"], folder, plan, core_manifest)
            for filename in core_manifest["files"]:
                shutil.copyfile(core / "dist" / filename, folder / filename)
            shutil.copyfile(core / CORE_MANIFEST, folder / CORE_MANIFEST)
            _, raw_metadata = metadata(folder / core_manifest["wheel"])
            core_supply_chain(folder, plan["core_version"], raw_metadata, ROOT / "LICENSE")
        else:
            collect_native(native / "desktop", "desktop", folder)
            verify_set(release["version"], folder, plan, core_manifest)
        # The manifest is attested separately. The checksums cover the payload,
        # while the manifest binds both the payload and the checksum file.
        lines = [f"{file_record(path)['sha256']}  {path.name}\n" for path in sorted(folder.iterdir())]
        (folder / CHECKSUMS).write_text("".join(lines), encoding="ascii")
        releases[product] = {**release, "files": {path.name: file_record(path) for path in sorted(folder.iterdir())}}
    manifest = {**plan, "workflow_run_id": run_id, "releases": releases, "core_distributions": core_manifest}
    validate_manifest(manifest)
    write_json(output / MANIFEST, manifest)
    return manifest


def validate_manifest(manifest: dict) -> None:
    if (manifest["schema"] != 1 or manifest["repository"] != REPO
            or not COMMIT.fullmatch(manifest["source_commit"])
            or not RUN_ID.fullmatch(manifest["workflow_run_id"])):
        raise ValueError("Invalid release transaction identity")
    releases = manifest["releases"]
    if not releases or not set(releases) <= {"core", "desktop"}:
        raise ValueError("Invalid release transaction products")
    for product, release in releases.items():
        version = release["version"]
        match = (CORE_VERSION if product == "core" else DESKTOP_VERSION).fullmatch(version)
        if (not match or version != manifest[f"{product}_version"] or release["tag"] != f"{product}-v{version}"
                or release["prerelease"] is not (match[4] is not None)):
            raise ValueError(f"Incorrect release identity for {product}")
        files = release["files"]
        if CHECKSUMS not in files or MANIFEST in files:
            raise ValueError(f"Missing payload checksums or recursive manifest for {product}")
        for name, entry in files.items():
            if not NAME.fullmatch(name) or not DIGEST.fullmatch(entry["sha256"]) or type(entry["size"]) is not int or entry["size"] <= 0:
                raise ValueError(f"Invalid release inventory entry: {name}")
    core = manifest["core_distributions"]
    if (core["source_commit"] != manifest["source_commit"] or core["core_version"] != manifest["core_version"]
            or set(core["files"]) != {core["wheel"], core["sdist"]}):
        raise ValueError("Core identity disagrees with the release transaction")
    if "core" in releases:
        for name, entry in core["files"].items():
            if releases["core"]["files"].get(name) != entry:
                raise ValueError("Release inventory disagrees with the verified Core distributions")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--plan", required=True)
    parser.add_argument("--run-id", required=True)
    parser.add_argument("--core", required=True, type=Path)
    parser.add_argument("--native", required=True, type=Path)
    parser.add_argument("--output", required=True, type=Path)
    args = parser.parse_args()
    inventory(json.loads(args.plan), args.run_id, args.core, args.native, args.output)


if __name__ == "__main__":
    main()
