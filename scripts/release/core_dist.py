"""Select and validate the Core distributions and exercise isolated installs."""

from __future__ import annotations

import argparse
from email import message_from_bytes
import hashlib
import json
import os
from pathlib import Path, PurePosixPath
import stat
import subprocess
import sys
import tarfile
import tempfile
from typing import BinaryIO
import zipfile

from packaging.requirements import Requirement
from packaging.specifiers import SpecifierSet
from packaging.utils import canonicalize_name, parse_sdist_filename, parse_wheel_filename

from bundle import sha256
from prepare_core_upload import check_public_files, distribution_record, missing_files, snapshot
from release_plan import project, read_json, write_json

MANIFEST = "core-distributions.json"
EXCLUDED = {"node_modules", "runtime-bundle", ".git", ".github", "venv", ".venv", "__pycache__", "_env", ".env",
            "secrets.toml", "python.exe", "python3.exe", "libpython3.12.dylib", "libpython3.12.so.1.0"}


def metadata(archive: Path) -> tuple[list[str], bytes]:
    if archive.suffix == ".whl":
        with zipfile.ZipFile(archive) as wheel:
            names = wheel.namelist()
            if any(name.endswith(".dist-info/WHEEL") for name in names):
                entry, = (name for name in names if name.endswith(".dist-info/METADATA"))
                return names, wheel.read(entry)
    with tarfile.open(archive) as sdist:
        names = sdist.getnames()
        entry, = (name for name in names if name.count("/") == 1 and name.endswith("/PKG-INFO"))
        content = sdist.extractfile(entry)
        if content is not None:
            return names, content.read()
    raise ValueError(f"Missing distribution metadata in {archive.name}")


def inspect(directory: Path, plan: dict) -> dict:
    wheel, = directory.glob("*.whl")
    sdist, = directory.glob("*.tar.gz")
    expected = project()
    wheel_name, wheel_version, _, tags = parse_wheel_filename(wheel.name)
    sdist_name, sdist_version = parse_sdist_filename(sdist.name)
    if (wheel_name, sdist_name, str(wheel_version), str(sdist_version)) != (
        "mana-agent", "mana-agent", plan["core_version"], plan["core_version"],
    ) or {str(tag) for tag in tags} != {"py3-none-any"}:
        raise ValueError("Unexpected Core distribution identity or wheel compatibility tags")
    dependencies = {Requirement(value) for value in expected["dependencies"]}
    files = {}
    for path in (wheel, sdist):
        names, raw = metadata(path)
        if any(PurePosixPath(name).is_absolute() or ".." in PurePosixPath(name).parts for name in names):
            raise ValueError(f"Unsafe archive paths inside {path.name}")
        if any(set(name.split("/")) & EXCLUDED or "/apps/desktop/" in f"/{name}/"
               or "/apps/tui/" in f"/{name}/" for name in names):
            raise ValueError(f"Excluded runtime, configuration, or development files inside {path.name}")
        if path == sdist:
            allowed = {"LICENSE", "MANIFEST.in", "PKG-INFO", "README.md", "pyproject.toml", "setup.cfg", "src"}
            if any(name.partition("/")[2].partition("/")[0] not in allowed | {""} for name in names):
                raise ValueError(f"Unexpected top-level files in {path.name}")
        required = ("mana_agent/commands/cli.py", "mana_agent/tui/app.tcss", "mana_agent/ui/midnight-navy.json")
        if not all(any(name.endswith(suffix) for name in names) for suffix in required):
            raise ValueError(f"Core or TUI package data missing from {path.name}")
        entries = message_from_bytes(raw)
        if (canonicalize_name(entries["Name"]) != "mana-agent" or entries["Version"] != plan["core_version"]
                or SpecifierSet(entries["Requires-Python"]) != SpecifierSet(expected["requires-python"])):
            raise ValueError(f"Distribution metadata disagrees with pyproject.toml in {path.name}")
        requirements = {Requirement(value) for value in entries.get_all("Requires-Dist", [])}
        direct = {item for item in requirements if item.marker is None or "extra" not in str(item.marker)}
        if direct != dependencies:
            raise ValueError(f"Distribution dependencies disagree with pyproject.toml in {path.name}")
        files[path.name] = {"sha256": sha256(path), "size": path.stat().st_size}
    return {"schema": 2, "source_commit": plan["source_commit"], "core_version": plan["core_version"],
            "release_id": plan["release_id"], "tag": plan["tag"],
            "requires_python": expected["requires-python"], "wheel": wheel.name, "sdist": sdist.name, "files": files}


def archive_contents(path: Path) -> dict[str, tuple[int, str | None]]:
    """Compare member paths, permissions and bytes independently of archive timestamps."""
    records: dict[str, tuple[int, str | None]] = {}

    def record(name: str, mode: int, stream: BinaryIO | None) -> None:
        digest = None
        if stream is not None:
            with stream:
                hasher = hashlib.sha256()
                for block in iter(lambda: stream.read(1024 * 1024), b""):
                    hasher.update(block)
                digest = hasher.hexdigest()
        if name in records:
            raise ValueError(f"Duplicate member in {path.name}: {name}")
        records[name] = (mode, digest)

    if path.suffix == ".whl":
        with zipfile.ZipFile(path) as wheel:
            for member in wheel.infolist():
                mode = member.external_attr >> 16
                kind = stat.S_IFDIR if member.is_dir() else stat.S_IFREG
                if stat.S_IFMT(mode) not in (0, kind):
                    raise ValueError(f"Unsupported member type in {path.name}: {member.filename}")
                record(member.filename, mode, None if member.is_dir() else wheel.open(member))
    else:
        with tarfile.open(path) as sdist:
            for member in sdist:
                if member.type not in (tarfile.DIRTYPE, tarfile.REGTYPE, tarfile.AREGTYPE):
                    raise ValueError(f"Unsupported member type in {path.name}: {member.name}")
                record(member.name, member.mode, None if member.isdir() else sdist.extractfile(member))
    return records


def reuse_published(directory: Path, manifest: dict) -> dict:
    """Use the immutable PyPI bytes when the published Core contents match the build."""
    files = manifest["files"]
    version = manifest["core_version"]
    published = snapshot(version)
    if published.keys() != files.keys():
        missing_files(files, published)  # Any partial publication must still match exactly.
        return manifest

    public_files = {name: distribution_record(entry) for name, entry in published.items()}
    if public_files == files:
        return manifest

    with tempfile.TemporaryDirectory(prefix="published-core-", dir=directory.parent) as scratch:
        reuse = Path(scratch)
        check_public_files(published, public_files, destination=reuse)
        for name in files:
            if archive_contents(directory / name) != archive_contents(reuse / name):
                raise ValueError(f"Published Core {version} has different contents in {name}. "
                                 "Bump the Core and TUI versions to release changed Core contents.")
        for name in files:
            (reuse / name).replace(directory / name)
    print(f"Reusing the published Core {version} wheel and source distribution with matching contents.")
    return {**manifest, "files": public_files}


def smoke(directory: Path, manifest: dict, crypto_wheel: Path | None = None) -> None:
    for name in (manifest["wheel"], manifest["sdist"]):
        with tempfile.TemporaryDirectory(prefix="mana-core-smoke-") as scratch:
            work = Path(scratch)
            venv = work / "venv"
            env = {**os.environ, "MANA_HOME": str(work / "mana"), "PYTHONNOUSERSITE": "1"}
            for key in ("PYTHONHOME", "PYTHONPATH", "PYTHONUSERBASE", "VIRTUAL_ENV"):
                env.pop(key, None)

            def run(command):
                subprocess.run(command, check=True, cwd=work, env=env, timeout=900)

            run([sys.executable, "-I", "-m", "venv", venv])
            binary = venv / ("Scripts/python.exe" if sys.platform == "win32" else "bin/python")
            cli = binary.with_name("mana-agent.exe" if sys.platform == "win32" else "mana-agent")
            dependencies = [crypto_wheel] if crypto_wheel else []
            run([binary, "-I", "-m", "pip", "install", *dependencies, directory / name])
            run([binary, "-I", "-m", "pip", "check"])
            expected = manifest["core_version"]
            run([binary, "-I", "-c",
                 f"from importlib.metadata import version; import mana_agent.gateway; import mana_agent.tui; "
                 f"assert version('mana-agent') == {expected!r}"])
            run([cli, "--help"])


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("operation", choices=("write", "smoke"))
    parser.add_argument("--root", required=True, type=Path)
    parser.add_argument("--plan", required=True)
    args = parser.parse_args()
    root = args.root.resolve()
    manifest = inspect(root / "dist", json.loads(args.plan))
    if args.operation == "write":
        manifest = reuse_published(root / "dist", manifest)
        write_json(root / MANIFEST, manifest)
    else:
        if manifest != read_json(root / MANIFEST):
            raise ValueError("Downloaded Core distributions differ from the verified build")
        crypto_wheel = None
        if native := os.getenv("NATIVE_CRYPTO_DIR"):
            from bundle import runtime_target
            from native_cryptography import verified

            system, arch, _ = runtime_target()
            crypto_wheel, _ = verified(Path(native), f"{system}-{arch}", manifest["source_commit"])
        smoke(root / "dist", manifest, crypto_wheel)


if __name__ == "__main__":
    main()
