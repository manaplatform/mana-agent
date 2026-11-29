"""Validate the standalone TUI version and the complete release inventory."""

from __future__ import annotations

import argparse
import json
import re
from pathlib import Path

from bundle import sha256

MANIFEST = Path(__file__).resolve().parents[2] / "apps/tui/release.json"
VERSION = re.compile(
    r"(?:0|[1-9][0-9]*)\.(?:0|[1-9][0-9]*)\.(?:0|[1-9][0-9]*)"
    r"(?:-(?:alpha|beta|rc)\.(?:0|[1-9][0-9]*))?"
)


def verify(version: str, directory: Path) -> None:
    archives = [
        f"mana-agent-tui-{version}-{system}-{arch}.{extension}"
        for system, extension in (("macos", "tar.gz"), ("windows", "zip"), ("linux", "tar.gz"))
        for arch in ("arm64", "x64")
    ]
    expected = set(archives + [f"{name}.sha256" for name in archives])
    present = {path.name for path in directory.iterdir() if path.is_file()}
    if expected != present:
        raise ValueError(f"Incomplete or conflicting TUI artifact set. Missing {expected - present}, extra {present - expected}")
    for artifact in archives:
        expected_sum = f"{sha256(directory / artifact)}  {artifact}\n"
        if (directory / f"{artifact}.sha256").read_text(encoding="ascii") != expected_sum:
            raise ValueError(f"SHA-256 mismatch for {artifact}")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--tag", required=True)
    parser.add_argument("--verify", type=Path)
    args = parser.parse_args()
    tag = args.tag
    version = tag.removeprefix("tui-v")
    if not tag.startswith("tui-v") or not VERSION.fullmatch(version):
        parser.error("expected tui-vMAJOR.MINOR.PATCH or a numbered alpha, beta, or rc")
    if args.verify is None:
        manifest = json.loads(MANIFEST.read_text(encoding="utf-8"))
        if manifest.get("version") != version:
            parser.error("TUI release tag and version manifest disagree")
    else:
        verify(version, args.verify)


if __name__ == "__main__":
    main()
