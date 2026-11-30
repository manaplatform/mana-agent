"""Assemble the attestable inventory for one published GitHub Release."""

from __future__ import annotations

import argparse
import json
from pathlib import Path
import re
import shutil
import tempfile

from desktop_release import FORMATS, expected_name, verify_set
from release_plan import ROOT, TARGETS, read_json, sha256, validate_identity, validate_versions, write_json
from supply_chain import core_supply_chain
from tui_release import verify as verify_tui

MANIFEST = "release-manifest.json"
CHECKSUMS = "SHA256SUMS"
BUNDLE = "release-provenance.sigstore.json"
CORE_MANIFEST = "core-distributions.json"
CORE_METADATA = ("core.cdx.json", "core-notices.txt")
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


def native_paths(native: Path, product: str) -> list[Path]:
    folder = native / product
    expected = {f"{product}-{target}" for target in TARGETS}
    if {path.name for path in folder.iterdir()} != expected:
        raise ValueError(f"The {product} artifact directories do not match the native build matrix")
    paths = []
    for directory in sorted(folder.iterdir()):
        if directory.is_symlink() or not directory.is_dir():
            raise ValueError(f"Invalid native artifact directory: {directory.name}")
        paths.extend(sorted(directory.iterdir()))
    return paths


def unique_files(paths: list[Path]) -> dict[str, Path]:
    files = {}
    for path in paths:
        if path.is_symlink() or not path.is_file() or path.name in files:
            raise ValueError(f"Unexpected or duplicate release asset: {path.name}")
        files[path.name] = path
    return files


def payload_paths(core: Path, native: Path, metadata: Path) -> dict[str, Path]:
    return unique_files([
        *native_paths(native, "desktop"), *native_paths(native, "tui"),
        *(core / "dist").iterdir(), core / CORE_MANIFEST, *(metadata / name for name in CORE_METADATA),
        metadata / CHECKSUMS,
    ])


def verify_payload(manifest: dict, core: Path, native: Path, metadata: Path) -> dict[str, Path]:
    paths = payload_paths(core, native, metadata)
    if paths.keys() != manifest["files"].keys():
        raise ValueError("Local release asset names differ from the verified inventory")
    for name, path in paths.items():
        verify_file(path, manifest["files"][name])
    return paths


def checksum_lines(files: dict) -> str:
    return "".join(f"{entry['sha256']}  {name}\n" for name, entry in sorted(files.items()))


def inventory(plan: dict, run_id: str, core: Path, native: Path, output: Path) -> dict:
    from core_dist import inspect, metadata

    core_manifest = read_json(core / CORE_MANIFEST)
    if inspect(core / "dist", plan) != core_manifest:
        raise ValueError("Core distribution bytes or metadata changed since verification")
    with tempfile.TemporaryDirectory(prefix="mana-inventory-") as scratch:
        for product in ("desktop", "tui"):
            directory = Path(scratch) / product
            directory.mkdir()
            for source in unique_files(native_paths(native, product)).values():
                shutil.copyfile(source, directory / source.name)
            if product == "desktop":
                verify_set(plan["desktop_version"], directory, plan, core_manifest)
            else:
                verify_tui(plan["tui_version"], directory, plan, core_manifest)

    output.mkdir(exist_ok=False, parents=True)
    _, raw_metadata = metadata(core / "dist" / core_manifest["wheel"])
    core_supply_chain(output, plan["core_version"], raw_metadata, ROOT / "LICENSE")
    checksums = output / CHECKSUMS
    checksums.touch()
    files = {name: file_record(path) for name, path in payload_paths(core, native, output).items()
             if name != CHECKSUMS}
    checksums.write_text(checksum_lines(files), encoding="ascii")
    files[CHECKSUMS] = file_record(checksums)
    manifest = {**plan, "workflow_run_id": run_id, "files": files, "core_distributions": core_manifest}
    validate_manifest(manifest)
    write_json(output / MANIFEST, manifest)
    return manifest


def expected_native_names(plan: dict) -> set[str]:
    names = set()
    for target in TARGETS:
        system, arch = target.rsplit("-", 1)
        names.update((f"desktop-update-{target}.json", f"desktop-build-{target}.json"))
        for product in ("desktop", "tui"):
            names.update((f"{product}-{target}.cdx.json", f"{product}-{target}-notices.txt"))
        extension = "zip" if system == "windows" else "tar.gz"
        archive = f"mana-agent-tui-{plan['tui_version']}-{target}.{extension}"
        names.update((archive, archive + ".sha256"))
        for extension in FORMATS[system]:
            package = expected_name(plan["desktop_version"], system, arch, extension)
            names.update((package, package + ".sha256"))
    return names


def validate_manifest(manifest: dict) -> None:
    validate_identity(manifest)
    validate_versions(manifest)
    if not RUN_ID.fullmatch(manifest["workflow_run_id"]):
        raise ValueError("Invalid release workflow run ID")
    core = manifest["core_distributions"]
    wheel, sdist = core["wheel"], core["sdist"]
    if (core["schema"] != 2 or any(core[key] != manifest[key] for key in ("source_commit", "core_version", "release_id", "tag"))
            or not wheel.endswith(".whl") or not sdist.endswith(".tar.gz")
            or set(core["files"]) != {wheel, sdist}):
        raise ValueError("Core identity disagrees with the release inventory")
    files = manifest["files"]
    if set(files) != expected_native_names(manifest) | {CHECKSUMS, CORE_MANIFEST, *CORE_METADATA, wheel, sdist}:
        raise ValueError("Manifest asset names differ from the expected release inventory")
    for name, entry in files.items():
        if not NAME.fullmatch(name) or not DIGEST.fullmatch(entry["sha256"]) or type(entry["size"]) is not int or entry["size"] <= 0:
            raise ValueError(f"Invalid release inventory entry: {name}")
    if any(files[name] != entry for name, entry in core["files"].items()):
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
