"""Build the pinned cryptography wheel where PyPI lacks a native wheel."""

from __future__ import annotations

import argparse
from email import message_from_bytes
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tarfile
import tempfile
from urllib.request import urlopen
import zipfile

from release_plan import COMMIT, NATIVE_CRYPTO_TARGETS, ROOT, read_json, sha256, write_json

CRYPTO_VERSION = "50.0.2"
CRYPTO_SHA256 = "7b46165bb56eb4704e2eaaf86f3c940d19154535d9b0ca7d6d590b04060e00d5"
CRYPTO_URL = ("https://files.pythonhosted.org/packages/9d/af/182eb91b0df3fe75c4d9f26fe70684569566745f6ba7e5c9c73a862c5252/"
              f"cryptography-{CRYPTO_VERSION}.tar.gz")
OPENSSL_VERSION = "4.0.3"
OPENSSL_SHA256 = "325b5c806167c13b40b1ffeadfe0248197c00eccc4cf123ec1e28d2d2fd216d9"
OPENSSL_URL = f"https://github.com/openssl/openssl/releases/download/openssl-{OPENSSL_VERSION}/openssl-{OPENSSL_VERSION}.tar.gz"
OPENSSL_OPTIONS = ("no-shared", "no-module", "no-tests", "no-docs")
RUST_VERSION = "1.99.0"
MANIFEST = "native-cryptography.json"
LICENSE = "LICENSE.OpenSSL.txt"
LOCK = ROOT / "scripts/release/runtime-requirements.txt"
CRYPTO_LOCK = re.compile(r"^cryptography==(?P<version>\d+(?:\.\d+)+) \\\n(?:    --hash=sha256:[a-f0-9]{64}(?: \\)?\n)+", re.M)
PLATFORM_TAG = {"macos-x64": r"macosx_[0-9]+_[0-9]+_x86_64", "windows-arm64": "win_arm64"}
SMOKE = (
    "from cryptography.hazmat.primitives.ciphers.aead import AESGCM; "
    "aes = AESGCM(bytes(16)); assert aes.decrypt(bytes(12), aes.encrypt(bytes(12), b'mana', None), None) == b'mana'"
)


def lock_entry(text: str) -> re.Match[str]:
    entry = CRYPTO_LOCK.search(text)
    if not entry or entry["version"] != CRYPTO_VERSION or CRYPTO_SHA256 not in entry[0]:
        raise ValueError("The native cryptography source does not match the runtime lock")
    return entry


def identity(target: str, commit: str) -> dict:
    return {
        "target": target, "source_commit": commit,
        "cryptography_version": CRYPTO_VERSION, "cryptography_source_sha256": CRYPTO_SHA256,
        "openssl_version": OPENSSL_VERSION, "openssl_source_sha256": OPENSSL_SHA256, "rust_version": RUST_VERSION,
        "openssl_options": list(OPENSSL_OPTIONS),
    }


def verify_wheel(wheel: Path, target: str) -> None:
    platform = PLATFORM_TAG[target]
    if not re.fullmatch(rf"cryptography-{re.escape(CRYPTO_VERSION)}-cp[0-9]+-(?:abi3|cp312)-{platform}\.whl", wheel.name):
        raise ValueError(f"Invalid native cryptography wheel tag: {wheel.name}")
    with zipfile.ZipFile(wheel) as archive:
        entry, = (name for name in archive.namelist() if name.endswith(".dist-info/METADATA"))
        metadata = message_from_bytes(archive.read(entry))
        if (metadata["Name"], metadata["Version"]) != ("cryptography", CRYPTO_VERSION):
            raise ValueError("Native cryptography wheel metadata disagrees with the lock")


def verified(directory: Path, target: str, commit: str) -> tuple[Path, dict]:
    if target not in NATIVE_CRYPTO_TARGETS:
        raise ValueError(f"No locally built dependency is allowed for {target}")
    wheel, = directory.glob("*.whl")
    verify_wheel(wheel, target)
    actual = {**identity(target, commit), "wheel": wheel.name, "wheel_sha256": sha256(wheel),
              "openssl_license_sha256": sha256(directory / LICENSE)}
    if actual != read_json(directory / MANIFEST):
        raise ValueError("Native cryptography dependency does not match the verified build")
    return wheel.resolve(), actual


def replace_lock(wheel: Path, checksum: str, output: Path) -> None:
    text = LOCK.read_text(encoding="utf-8")
    entry = lock_entry(text)
    output.write_text(text[:entry.start()] + f"cryptography @ {wheel.as_uri()} --hash=sha256:{checksum}\n"
                      + text[entry.end():], encoding="utf-8")


def download(url: str, digest: str, destination: Path) -> None:
    with urlopen(url, timeout=120) as source, destination.open("wb") as output:
        shutil.copyfileobj(source, output)
    if sha256(destination) != digest:
        raise ValueError(f"Source archive digest mismatch: {destination.name}")


def build(target: str, commit: str, output: Path) -> None:
    from bundle import runtime_target

    system, arch, _ = runtime_target()
    if target != f"{system}-{arch}" or not COMMIT.fullmatch(commit):
        raise ValueError("The dependency build requires the requested native runner and source commit")
    lock_entry(LOCK.read_text(encoding="utf-8"))
    output.mkdir(exist_ok=False, parents=True)
    with tempfile.TemporaryDirectory(prefix="mana-crypto-", dir=os.getenv("RUNNER_TEMP")) as directory:
        work = Path(directory).resolve()
        source = work / f"cryptography-{CRYPTO_VERSION}.tar.gz"
        openssl_archive = work / f"openssl-{OPENSSL_VERSION}.tar.gz"
        download(CRYPTO_URL, CRYPTO_SHA256, source)
        download(OPENSSL_URL, OPENSSL_SHA256, openssl_archive)
        with tarfile.open(openssl_archive) as archive:
            archive.extractall(work, filter="data")
        openssl_source = work / f"openssl-{OPENSSL_VERSION}"
        openssl_prefix = work / "openssl-install"
        env = {**os.environ}

        def run(command, cwd=work):
            subprocess.run(command, check=True, cwd=cwd, env=env, timeout=2100)

        toolchain = f"{RUST_VERSION}-{NATIVE_CRYPTO_TARGETS[target]}"
        run(["rustup", "toolchain", "install", toolchain, "--profile", "minimal", "--no-self-update"])
        tools = work / "tools"
        run([sys.executable, "-I", "-m", "venv", tools])
        scripts = tools / ("Scripts" if system == "windows" else "bin")
        python = scripts / ("python.exe" if system == "windows" else "python")
        env["PATH"] = str(scripts) + os.pathsep + env["PATH"]
        run([python, "-I", "-m", "pip", "install", "--only-binary=:all:",
             "maturin==1.14.1", "cffi==2.1.1", "setuptools==84.2.1"])
        if system == "windows":
            config = "VC-WIN64-ARM"
            make = ["nmake", "/NOLOGO"]
        else:
            config = "darwin64-x86_64-cc"
            make = ["make", f"-j{min(os.cpu_count() or 1, 8)}"]
            env["MACOSX_DEPLOYMENT_TARGET"] = "12.0"
            # Keep Apple's linked Mach-O layout intact for strict dyld versions.
            env["CARGO_PROFILE_RELEASE_STRIP"] = "none"
        run(["perl", "Configure", config, *OPENSSL_OPTIONS, "--libdir=lib",
             f"--prefix={openssl_prefix}"], openssl_source)
        run([*make, "build_libs"], openssl_source)
        run([*make, "install_dev"], openssl_source)
        shutil.copyfile(openssl_source / "LICENSE.txt", output / LICENSE)
        env.update(RUSTUP_TOOLCHAIN=toolchain, OPENSSL_DIR=str(openssl_prefix), OPENSSL_STATIC="1", OPENSSL_NO_VENDOR="1")
        run([python, "-I", "-m", "pip", "wheel", "--no-deps", "--no-build-isolation", "--no-cache-dir",
             "--config-settings=build-args=--locked", "--wheel-dir", str(output), str(source)])
        wheel, = output.glob("*.whl")
        verify_wheel(wheel, target)
        run([python, "-I", "-m", "pip", "install", "--no-deps", str(wheel)])
        run([python, "-I", "-W", "error", "-c", SMOKE])
    write_json(output / MANIFEST, {**identity(target, commit), "wheel": wheel.name, "wheel_sha256": sha256(wheel),
                                  "openssl_license_sha256": sha256(output / LICENSE)})


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--target", required=True, choices=NATIVE_CRYPTO_TARGETS)
    parser.add_argument("--commit", required=True)
    parser.add_argument("--output", required=True, type=Path)
    args = parser.parse_args()
    build(args.target, args.commit, args.output.resolve())


if __name__ == "__main__":
    main()
