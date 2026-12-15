"""Build native Desktop sidecars and portable TUI archives from a Core wheel."""

from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import platform
import shutil
import subprocess
import sys
import tarfile
import tempfile
import zipfile
from urllib.request import urlopen

from native_check import check_runtime
from native_cryptography import SMOKE as CRYPTOGRAPHY_SMOKE
from release_plan import NATIVE_CRYPTO_TARGETS, ROOT, TARGETS, project, read_json, sha256, write_json
from supply_chain import component, runtime_components, write_supply_chain

SOURCES = Path(__file__).with_name("runtime_sources.json")
RUNTIME_REQUIREMENTS = Path(__file__).with_name("runtime-requirements.txt")
TRIPLES = {"Darwin": "apple-darwin", "Linux": "unknown-linux-gnu", "Windows": "pc-windows-msvc"}
ARM64EC_VCRUNTIME140_1_SHA256 = "60c70e34e2e156f8bd214b92c2125c252e17d86ac8a25799ea1a4ecabde1d97c"


def runtime_target() -> tuple[str, str, str]:
    system = platform.system()
    machine = platform.machine().lower()
    arch = {"amd64": "x86_64", "arm64": "aarch64", "aarch64": "aarch64", "x86_64": "x86_64"}[machine]
    return system.lower().replace("darwin", "macos"), ("x64" if arch == "x86_64" else "arm64"), f"{arch}-{TRIPLES[system]}"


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
        runtime = work / "python"
        if triple == TARGETS["windows-arm64"]:
            # The pinned archive includes this ARM64EC redistributable, which native Python cannot load.
            redist = runtime / "vcruntime140_1.dll"
            if redist.is_file() and sha256(redist) == ARM64EC_VCRUNTIME140_1_SHA256:
                redist.unlink()
        shutil.move(runtime, destination)
    return destination / ("python.exe" if sys.platform == "win32" else "bin/python3")


def verify_runtime(binary: Path, wheel: Path, work: Path, requirements: Path) -> None:
    env = os.environ.copy()
    for name in ("PYTHONPATH", "PYTHONHOME", "PYTHONUSERBASE", "VIRTUAL_ENV"):
        env.pop(name, None)
    env["PYTHONNOUSERSITE"] = "1"
    env["MANA_HOME"] = str(work.parent / "smoke-mana")
    run([binary, "-I", "-m", "ensurepip", "--upgrade"], cwd=work, env=env)
    run([binary, "-I", "-m", "pip", "install", "--require-hashes", "--only-binary=:all:",
         "--no-compile", "-r", requirements], cwd=work, env=env)
    run([binary, "-I", "-m", "pip", "install", "--no-deps", "--no-compile", wheel], cwd=work, env=env)
    run([binary, "-I", "-m", "pip", "check"], cwd=work, env=env)
    run([binary, "-I", "-m", "mana_agent", "--help"], cwd=work, env=env)
    run([binary, "-I", "-c", "import mana_agent.runtime.protocol; import textual; import rich; " + CRYPTOGRAPHY_SMOKE],
        cwd=work, env=env)


def verify_installed_python(binary: Path, metadata: dict) -> None:
    run([binary, "-I", "-B", "-c",
         "import platform, sys; from importlib.metadata import version; "
         "assert platform.python_version() == sys.argv[1]; assert version('mana-agent') == sys.argv[2]",
         metadata["python_version"], metadata["core_version"]], cwd=binary.parent)


def verify_bundled_wheel(runtime: Path, metadata: dict) -> None:
    name = metadata["wheel"]
    if Path(name).name != name or not name.endswith(".whl"):
        raise ValueError("Invalid bundled wheel filename")
    wheel = runtime / "core-dist" / name
    if wheel.is_symlink() or sha256(wheel) != metadata["wheel_sha256"]:
        raise ValueError("Bundled wheel differs from the verified Core wheel")


def archive_tui(work: Path, output: Path, system: str, arch: str, metadata: dict) -> Path:
    version = read_json(ROOT / "apps/tui/release.json")["version"]
    if version != metadata["core_version"]:
        raise ValueError("TUI version differs from the bundled Core wheel")
    source = ROOT / "apps/tui/launcher.c"
    launcher = work / ("mana-agent.exe" if system == "windows" else "mana-agent")
    if system == "windows":
        run(["cl", "/nologo", "/O2", "/std:c11", f"/Fe{launcher}", source], cwd=work)
        (work / "launcher.obj").unlink(missing_ok=True)
    else:
        architecture = ["-arch", "arm64" if arch == "arm64" else "x86_64"] if system == "macos" else []
        run(["cc", *architecture, "-Wall", "-Wextra", "-Werror", "-O2", "-o", launcher, source], cwd=work)
    (work / "INSTALL.txt").write_text(
        "Extract the entire archive to one folder. Run the mana-agent launcher from a terminal.\n"
        "Use mana-agent --help to see commands. Keep the runtime directory beside the launcher.\n",
        encoding="utf-8",
    )
    output.mkdir(parents=True, exist_ok=True)
    name = f"mana-agent-tui-{version}-{system}-{arch}"
    metadata["glibc_minimum"] = check_runtime(work / "runtime", system, arch, [launcher])
    write_json(work / "runtime/mana-runtime.json", metadata)
    archive = Path(shutil.make_archive(str(output / name), "zip" if system == "windows" else "gztar",
                                       root_dir=work.parent, base_dir=work.name))
    extracted = work.parent / "smoke portable TUI"
    if system == "windows":
        with zipfile.ZipFile(archive) as bundle:
            bundle.extractall(extracted)
    else:
        with tarfile.open(archive) as bundle:
            bundle.extractall(extracted, filter="data")
    unpacked = extracted / work.name
    verify_bundled_wheel(unpacked / "runtime", metadata)
    env = {key: value for key, value in os.environ.items()
           if key.upper() not in {"PATH", "PYTHONPATH", "PYTHONHOME", "VIRTUAL_ENV", "MANA_HOME"}}
    env.update(PATH=str(extracted), MANA_HOME=str(extracted / "mana-home"))
    run([unpacked / launcher.name, "--help"], cwd=extracted, env=env)
    packages, notices = runtime_components(work / "runtime", metadata)
    write_supply_chain(output, f"tui-{system}-{arch}", component("mana-agent-tui", version, "generic"),
                       packages, notices)
    return archive


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("product", choices=("desktop", "tui"))
    source = parser.add_mutually_exclusive_group(required=True)
    source.add_argument("--wheel", type=Path, help="Local development wheel")
    source.add_argument("--core-artifact", type=Path, help="Verified Core artifact directory")
    parser.add_argument("--plan", default=os.getenv("RELEASE_PLAN"), help="Pinned release plan JSON")
    parser.add_argument("--target", choices=TARGETS)
    parser.add_argument("--native-crypto", type=Path, default=os.getenv("NATIVE_CRYPTO_DIR") or None)
    parser.add_argument("--output", required=True, type=Path)
    args = parser.parse_args()
    output = args.output.resolve()
    plan = json.loads(args.plan) if args.plan else None
    core_version = project()["version"]
    manifest = None
    if args.core_artifact:
        if not plan or not args.target:
            parser.error("--core-artifact requires --plan and --target")
        manifest = read_json(args.core_artifact / "core-distributions.json")
        wheel, = (args.core_artifact / "dist").glob("*.whl")
        if (any(manifest[key] != plan[key] for key in ("source_commit", "core_version", "release_id", "tag"))
                or manifest["core_version"] != core_version or manifest["wheel"] != wheel.name
                or manifest["files"].get(wheel.name) != {"sha256": sha256(wheel), "size": wheel.stat().st_size}):
            raise ValueError("Core wheel differs from the verified distribution for this release")
    else:
        wheel = args.wheel
    wheel = wheel.resolve(strict=True)
    if wheel.suffix != ".whl":
        parser.error("--wheel must point to a built Core wheel")
    system, arch, triple = runtime_target()
    if args.target and TARGETS[args.target] != triple:
        raise ValueError(f"Expected native runner {args.target}, got {system}-{arch}")
    target = f"{system}-{arch}"
    if target in NATIVE_CRYPTO_TARGETS and not args.native_crypto:
        parser.error(f"{target} requires the verified --native-crypto artifact")
    source = read_json(SOURCES)
    if plan and (plan["python_version"], plan["python_release"]) != (source["version"], source["release"]):
        raise ValueError("Standalone interpreter disagrees with the release plan")
    with tempfile.TemporaryDirectory(prefix="mana-bundle-") as scratch:
        work = Path(scratch) / "mana-agent"
        work.mkdir()
        runtime = work / "runtime"
        binary = stage_runtime(runtime, triple)
        requirements = RUNTIME_REQUIREMENTS
        native_crypto = None
        if args.native_crypto:
            from native_cryptography import LICENSE, MANIFEST, replace_lock, verified

            commit = plan["source_commit"] if plan else read_json(args.native_crypto / MANIFEST)["source_commit"]
            crypto_wheel, native_crypto = verified(args.native_crypto, target, commit)
            requirements = Path(scratch) / "runtime-requirements.txt"
            replace_lock(crypto_wheel, native_crypto["wheel_sha256"], requirements)
            shutil.copyfile(args.native_crypto / LICENSE, runtime / LICENSE)
        verify_runtime(binary, wheel, work, requirements)
        wheel_directory = runtime / "core-dist"
        wheel_directory.mkdir()
        shutil.copyfile(wheel, wheel_directory / wheel.name)
        metadata = {
            "source_commit": manifest["source_commit"] if manifest else None,
            "release_id": manifest["release_id"] if manifest else None,
            "tag": manifest["tag"] if manifest else None,
            "core_version": core_version, "python_version": source["version"], "python_release": source["release"],
            "platform": system, "architecture": arch, "python_target": triple,
            "wheel": wheel.name, "wheel_sha256": sha256(wheel),
            "runtime_requirements_sha256": sha256(RUNTIME_REQUIREMENTS),
            "protocol": int(subprocess.check_output([
                binary, "-I", "-B", "-c", "from mana_agent.runtime.protocol import PROTOCOL_VERSION; print(PROTOCOL_VERSION)",
            ], cwd=work, text=True).strip()),
        }
        if native_crypto:
            metadata["native_cryptography"] = native_crypto
        verify_installed_python(binary, metadata)
        if args.product == "desktop":
            write_json(runtime / "mana-runtime.json", metadata)
            output.parent.mkdir(parents=True, exist_ok=True)
            if output.exists():
                parser.error("desktop output directory must not exist")
            shutil.move(runtime, output)
        else:
            artifact = archive_tui(work, output, system, arch, metadata)
            artifact.with_name(artifact.name + ".sha256").write_text(
                f"{sha256(artifact)}  {artifact.name}\n", encoding="ascii",
            )


if __name__ == "__main__":
    main()
