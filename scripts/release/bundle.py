"""Build native Desktop sidecars and portable TUI archives from a Core wheel."""

from __future__ import annotations

import argparse
import hashlib
import json
import os
from pathlib import Path
import platform
import shutil
import subprocess
import sys
import tarfile
import tempfile
from urllib.request import urlopen

ROOT = Path(__file__).resolve().parents[2]
SOURCES = Path(__file__).with_name("runtime_sources.json")
RUNTIME_REQUIREMENTS = Path(__file__).with_name("runtime-requirements.txt")
TRIPLES = {"Darwin": "apple-darwin", "Linux": "unknown-linux-gnu", "Windows": "pc-windows-msvc"}


def runtime_target() -> tuple[str, str, str]:
    system = platform.system()
    machine = platform.machine().lower()
    arch = {"amd64": "x86_64", "arm64": "aarch64", "aarch64": "aarch64", "x86_64": "x86_64"}[machine]
    return system.lower().replace("darwin", "macos"), ("x64" if arch == "x86_64" else "arm64"), f"{arch}-{TRIPLES[system]}"


def sha256(path: Path) -> str:
    with path.open("rb") as handle:
        return hashlib.file_digest(handle, "sha256").hexdigest()


def run(command: list[str | Path], *, cwd: Path, env=None) -> None:
    subprocess.run(command, cwd=cwd, env=env, check=True)


def stage_runtime(destination: Path, triple: str) -> Path:
    manifest = json.loads(SOURCES.read_text(encoding="utf-8"))
    release, version = manifest["release"], manifest["version"]
    digest = manifest["sha256"][triple]
    filename = f"cpython-{version}+{release}-{triple}-install_only_stripped.tar.gz"
    url = f"https://github.com/astral-sh/python-build-standalone/releases/download/{release}/{filename}"
    with tempfile.TemporaryDirectory(prefix="mana-python-") as scratch:
        work = Path(scratch)
        archive = work / filename
        with urlopen(url, timeout=120) as source, archive.open("wb") as output:
            shutil.copyfileobj(source, output)
        if sha256(archive) != digest:
            raise RuntimeError("The standalone Python archive does not match its pinned checksum.")
        with tarfile.open(archive, "r:gz") as bundle:
            bundle.extractall(work, filter="data")
        shutil.move(work / "python", destination)
    return destination / ("python.exe" if sys.platform == "win32" else "bin/python3")


def verify_runtime(binary: Path, wheel: Path, work: Path) -> None:
    env = os.environ.copy()
    for name in ("PYTHONPATH", "PYTHONHOME", "PYTHONUSERBASE", "VIRTUAL_ENV"):
        env.pop(name, None)
    env["PYTHONNOUSERSITE"] = "1"
    run([binary, "-I", "-m", "ensurepip", "--upgrade"], cwd=work, env=env)
    run([binary, "-I", "-m", "pip", "install", "--require-hashes", "--only-binary=:all:",
         "--no-compile", "-r", RUNTIME_REQUIREMENTS], cwd=work, env=env)
    run([binary, "-I", "-m", "pip", "install", "--no-deps", "--no-compile", wheel], cwd=work, env=env)
    run([binary, "-I", "-m", "pip", "check"], cwd=work, env=env)
    run([binary, "-I", "-m", "mana_agent", "--help"], cwd=work, env=env)
    run([binary, "-I", "-c", "import mana_agent.runtime.protocol; import textual; import rich"],
        cwd=work, env=env)


def archive_tui(work: Path, output: Path, system: str, arch: str) -> Path:
    version = json.loads((ROOT / "apps/tui/release.json").read_text(encoding="utf-8"))["version"]
    source = ROOT / "apps/tui/launcher.c"
    launcher = work / ("mana-agent.exe" if system == "windows" else "mana-agent")
    if system == "windows":
        run(["cl", "/nologo", "/O2", "/std:c11", f"/Fe{launcher}", source], cwd=work)
        (work / "launcher.obj").unlink(missing_ok=True)
    else:
        run(["cc", "-Wall", "-Wextra", "-Werror", "-O2", "-o", launcher, source], cwd=work)
    (work / "INSTALL.txt").write_text(
        "Extract the entire archive to one folder. Run the mana-agent launcher from a terminal.\n"
        "Use mana-agent --help to see commands. Keep the runtime directory beside the launcher.\n",
        encoding="utf-8",
    )
    clean_env = {key: value for key, value in os.environ.items() if key.upper() not in {"PATH", "PYTHONPATH", "PYTHONHOME", "VIRTUAL_ENV"}}
    run([launcher, "--help"], cwd=work, env=clean_env)
    output.mkdir(parents=True, exist_ok=True)
    name = f"mana-agent-tui-{version}-{system}-{arch}"
    return Path(shutil.make_archive(str(output / name), "zip" if system == "windows" else "gztar",
                                    root_dir=work.parent, base_dir=work.name))


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("product", choices=("desktop", "tui"))
    parser.add_argument("--wheel", required=True, type=Path)
    parser.add_argument("--output", required=True, type=Path)
    args = parser.parse_args()
    wheel, output = args.wheel.resolve(strict=True), args.output.resolve()
    if wheel.suffix != ".whl":
        parser.error("--wheel must point to a built Core wheel")
    system, arch, triple = runtime_target()
    with tempfile.TemporaryDirectory(prefix="mana-bundle-") as scratch:
        work = Path(scratch) / "mana-agent"
        work.mkdir()
        runtime = work / "runtime"
        binary = stage_runtime(runtime, triple)
        verify_runtime(binary, wheel, work)
        (runtime / "mana-runtime.json").write_text(json.dumps({
            "python_target": triple, "wheel": wheel.name, "wheel_sha256": sha256(wheel),
            "runtime_requirements_sha256": sha256(RUNTIME_REQUIREMENTS), "protocol": 1,
        }, indent=2) + "\n", encoding="utf-8")
        if args.product == "desktop":
            output.parent.mkdir(parents=True, exist_ok=True)
            if output.exists():
                parser.error("desktop output directory must not exist")
            shutil.move(runtime, output)
        else:
            artifact = archive_tui(work, output, system, arch)
            artifact.with_name(artifact.name + ".sha256").write_text(
                f"{sha256(artifact)}  {artifact.name}\n", encoding="ascii",
            )


if __name__ == "__main__":
    main()
