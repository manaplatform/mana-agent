"""Validate and stage Mana-Agent Desktop installers and update manifests."""

from __future__ import annotations

import argparse
import shutil
from pathlib import Path

from bundle import ROOT, runtime_target, sha256
from release_plan import DESKTOP_VERSION, read_json, require_runtime, write_json

FORMATS = {
    "macos": ("dmg", "zip"),
    "windows": ("exe",),
    "linux": ("AppImage", "deb"),
}


def expected_name(version: str, system: str, arch: str, extension: str) -> str:
    return f"mana-agent-desktop-{version}-{system}-{arch}.{extension}"


def write_stage(version: str, folder: Path, output: Path, runtime: Path) -> None:
    system, arch, _ = runtime_target()
    output.mkdir(exist_ok=False, parents=True)
    installers = {}
    for extension in FORMATS[system]:
        candidates = list(folder.glob(f"*.{extension}"))
        if len(candidates) != 1:
            raise ValueError(f"Expected exactly one native {extension} installer in {folder}")
        artifact = output / expected_name(version, system, arch, extension)
        shutil.copy2(candidates[0], artifact)
        checksum = sha256(artifact)
        installers[extension] = {"name": artifact.name, "sha256": checksum}
        artifact.with_name(artifact.name + ".sha256").write_text(f"{checksum}  {artifact.name}\n", encoding="ascii")
    manifest = output / f"desktop-update-{system}-{arch}.json"
    write_json(manifest, {"schema": 1, "version": version, "platform": system, "architecture": arch,
                          "runtime": read_json(runtime), "installers": installers})


def verify_set(version: str, folder: Path, plan: dict, core: dict) -> None:
    expected = set()
    for system, formats in FORMATS.items():
        for arch in ("x64", "arm64"):
            manifest_name = f"desktop-update-{system}-{arch}.json"
            target = f"{system}-{arch}"
            report_name = f"desktop-build-{target}.json"
            expected.update({manifest_name, report_name, f"desktop-{target}.cdx.json", f"desktop-{target}-notices.txt"})
            manifest = read_json(folder / manifest_name)
            report = read_json(folder / report_name)
            require_runtime(manifest["runtime"], target, plan, core)
            if report["runtime"] != manifest["runtime"] or set(report["formats"]) != set(formats):
                raise ValueError(f"Packaged Desktop smoke evidence disagrees with {manifest_name}")
            if system == "linux" and not report["glibc_minimum"]:
                raise ValueError(f"Missing glibc requirement for {target}")
            if (manifest.get("schema"), manifest.get("version"), manifest.get("platform"), manifest.get("architecture")) != (
                1, version, system, arch,
            ):
                raise ValueError(f"Incorrect update manifest scope for {manifest_name}")
            assets = manifest.get("installers") or {}
            if set(assets) != set(formats):
                raise ValueError(f"Missing formats for {system}-{arch}")
            for extension in formats:
                artifact = expected_name(version, system, arch, extension)
                checksum_name = artifact + ".sha256"
                expected.update({artifact, checksum_name})
                digest = sha256(folder / artifact)
                if assets[extension] != {"name": artifact, "sha256": digest}:
                    raise ValueError(f"Update manifest checksum differs for {artifact}")
                if (folder / checksum_name).read_text(encoding="ascii") != f"{digest}  {artifact}\n":
                    raise ValueError(f"Checksum differs for {artifact}")
    if expected != {path.name for path in folder.iterdir()}:
        raise ValueError("The Desktop release artifacts contain unexpected files")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--tag", required=True)
    parser.add_argument("--stage", type=Path)
    parser.add_argument("--output", type=Path)
    parser.add_argument("--runtime", type=Path, default=ROOT / "apps/desktop/runtime-bundle/mana-runtime.json")
    args = parser.parse_args()
    tag = args.tag
    version = tag.removeprefix("desktop-v")
    if not tag.startswith("desktop-v") or not DESKTOP_VERSION.fullmatch(version):
        parser.error("expected desktop-vMAJOR.MINOR.PATCH or desktop-vMAJOR.MINOR.PATCH-beta.N")
    package = read_json(ROOT / "apps/desktop/package.json")
    if package["version"] != version:
        parser.error("Desktop tag and package.json version disagree")
    if args.stage:
        if args.output is None:
            parser.error("--stage requires --output")
        write_stage(version, args.stage, args.output, args.runtime)


if __name__ == "__main__":
    main()
