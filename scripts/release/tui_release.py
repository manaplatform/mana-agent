"""Validate the portable TUI inventory and the Core identity inside each archive."""

from __future__ import annotations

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
            return json.loads(bundle.read(RUNTIME_METADATA))
    with tarfile.open(archive, "r:gz") as bundle:
        member = bundle.extractfile(RUNTIME_METADATA)
        if member is None:
            raise ValueError(f"Missing runtime metadata in {archive.name}")
        return json.load(member)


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
