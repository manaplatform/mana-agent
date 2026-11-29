"""Validate and stage Mana-Agent Desktop installers and update manifests."""

from __future__ import annotations

import argparse
import json
import shutil
from pathlib import Path

from bundle import ROOT, runtime_target, sha256
from tui_release import VERSION

FORMATS = {
    "macos": ("dmg", "zip"),
    "windows": ("exe",),
    "linux": ("AppImage", "deb"),
}


def expected_name(version: str, system: str, arch: str, extension: str) -> str:
    return f"mana-agent-desktop-{version}-{system}-{arch}.{extension}"


def write_stage(version: str, folder: Path, output: Path) -> None:
    system, arch, _ = runtime_target()
    output.mkdir(exist_ok=False, parents=True)
    installers = {}
    for extension in FORMATS[system]:
        candidates = list(folder.glob(f"*.{extension}"))
        if len(candidates) != 1:
            raise ValueError(f"Expected exactly one native {extension} installer in {folder}")
        artifact = output / expected_name(version, system, arch, extension)
        shutil.copyfile(candidates[0], artifact)
        checksum = sha256(artifact)
        installers[extension] = {"name": artifact.name, "sha256": checksum}
        artifact.with_name(artifact.name + ".sha256").write_text(f"{checksum}  {artifact.name}\n", encoding="ascii")
    manifest = output / f"desktop-update-{system}-{arch}.json"
    manifest.write_text(json.dumps({"schema": 1, "version": version, "platform": system,
                                    "architecture": arch, "installers": installers}, indent=2) + "\n", encoding="utf-8")


def verify_set(version: str, folder: Path) -> None:
    expected = set()
    for system, formats in FORMATS.items():
        for arch in ("x64", "arm64"):
            manifest_name = f"desktop-update-{system}-{arch}.json"
            expected.add(manifest_name)
            manifest = json.loads((folder / manifest_name).read_text(encoding="utf-8"))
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
    command = parser.add_mutually_exclusive_group()
    command.add_argument("--stage", type=Path)
    command.add_argument("--verify", type=Path)
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    tag = args.tag
    version = tag.removeprefix("desktop-v")
    if not tag.startswith("desktop-v") or not VERSION.fullmatch(version):
        parser.error("expected desktop-vMAJOR.MINOR.PATCH or a numbered alpha, beta, or rc")
    if args.verify:
        verify_set(version, args.verify)
        return
    package = json.loads((ROOT / "apps/desktop/package.json").read_text(encoding="utf-8"))
    if package["version"] != version:
        parser.error("Desktop tag and package.json version disagree")
    if args.stage:
        if args.output is None:
            parser.error("--stage requires --output")
        write_stage(version, args.stage, args.output)


if __name__ == "__main__":
    main()
