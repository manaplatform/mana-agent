"""Check the native payloads that Desktop and TUI actually execute or load."""

from __future__ import annotations

import re
from pathlib import Path
import subprocess

MACHO = {b"\xfe\xed\xfa\xce", b"\xfe\xed\xfa\xcf", b"\xce\xfa\xed\xfe", b"\xcf\xfa\xed\xfe",
         b"\xca\xfe\xba\xbe", b"\xbe\xba\xfe\xca", b"\xca\xfe\xba\xbf", b"\xbf\xba\xfe\xca"}
GLIBC = re.compile(r"\bGLIBC_(\d+)\.(\d+)(?:\.(\d+))?\b")


def architecture(path: Path, system: str, arch: str) -> tuple[int, ...] | None:
    with path.open("rb") as handle:
        header = handle.read(64)
        if system == "windows" and header.startswith(b"MZ") and len(header) == 64:
            handle.seek(int.from_bytes(header[60:64], "little"))
            pe = handle.read(6)
            expected = b"\x64\xaa" if arch == "arm64" else b"\x64\x86"
            if pe == b"PE\0\0" + expected:
                return None
        if system == "linux" and header.startswith(b"\x7fELF\x02\x01"):
            expected = b"\xb7\0" if arch == "arm64" else b"\x3e\0"
            if header[18:20] == expected:
                result = subprocess.run(["readelf", "--version-info", path], check=True, capture_output=True, text=True)
                return max((tuple(int(part or 0) for part in match) for match in GLIBC.findall(result.stdout)),
                           default=())
        if system == "macos" and header[:4] in MACHO:
            result = subprocess.run(["lipo", "-archs", path], check=True, capture_output=True, text=True)
            if ("arm64" if arch == "arm64" else "x86_64") in result.stdout.split():
                return None
    raise ValueError(f"Incorrect or unrecognized native architecture for {path.name}: expected {system}-{arch}")


def check_runtime(runtime: Path, system: str, arch: str, launchers: list[Path]) -> str | None:
    python = runtime / ("python.exe" if system == "windows" else "bin/python3")
    paths = [python, *launchers]
    for path in runtime.rglob("*"):
        if path.is_symlink() or not path.is_file():
            continue
        is_library = path.suffix in (".pyd", ".dll", ".so", ".dylib") or ".so." in path.name
        if is_library:
            paths.append(path)
    glibc = max((architecture(path, system, arch) or () for path in paths), default=())
    if glibc:
        return ".".join(str(part) for part in (glibc if glibc[-1] else glibc[:-1]))
    return None
