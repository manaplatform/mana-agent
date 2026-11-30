"""Validate the portable TUI inventory and the Core identity inside each archive."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
import tarfile
import zipfile

from bundle import sha256
from release_plan import TARGETS, require_runtime

RUNTIME_METADATA = "mana-agent/runtime/mana-runtime.json"


def runtime_metadata(archive: Path) -> dict:
    if archive.suffix == ".zip":
        with zipfile.ZipFile(archive) as bundle:
            return verify_archive_wheel(json.loads(bundle.read(RUNTIME_METADATA)), bundle.open)
    with tarfile.open(archive, "r:gz") as bundle:
        member = bundle.extractfile(RUNTIME_METADATA)
        if member is None:
            raise ValueError(f"Missing runtime metadata in {archive.name}")
        with member:
            return verify_archive_wheel(json.load(member), bundle.extractfile)


def verify_archive_wheel(runtime: dict, open_member) -> dict:
    wheel = runtime["wheel"]
    if Path(wheel).name != wheel or not wheel.endswith(".whl"):
        raise ValueError("Invalid portable TUI wheel filename")
    member = open_member(f"mana-agent/runtime/core-dist/{wheel}")
    if member is None:
        raise ValueError("Missing verified Core wheel in the portable TUI")
    digest = hashlib.sha256()
    with member:
        for block in iter(lambda: member.read(1024 * 1024), b""):
            digest.update(block)
    if digest.hexdigest() != runtime["wheel_sha256"]:
        raise ValueError("Portable TUI contains a different Core wheel")
    return runtime


def verify(version: str, directory: Path, plan: dict, core: dict) -> None:
    expected = set()
    for target in TARGETS:
        system = target.rsplit("-", 1)[0]
        extension = "zip" if system == "windows" else "tar.gz"
        archive = f"mana-agent-tui-{version}-{target}.{extension}"
        checksum = archive + ".sha256"
        expected.update({archive, checksum, f"tui-{target}.cdx.json", f"tui-{target}-notices.txt"})
        path = directory / archive
        if (directory / checksum).read_text(encoding="ascii") != f"{sha256(path)}  {archive}\n":
            raise ValueError(f"SHA-256 mismatch for {archive}")
        runtime = runtime_metadata(path)
        require_runtime(runtime, target, plan, core)
        if system == "linux" and not runtime["glibc_minimum"]:
            raise ValueError(f"Missing glibc requirement for {archive}")
    if expected != {path.name for path in directory.iterdir()}:
        raise ValueError("The portable TUI inventory has unexpected files")
