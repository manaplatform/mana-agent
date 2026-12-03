"""Install or extract Desktop packages and exercise their private runtime and UI."""

from __future__ import annotations

import argparse
from collections.abc import Iterator
from contextlib import contextmanager
import json
import os
from pathlib import Path
import plistlib
import re
import shutil
import subprocess
import sys
import tempfile
import time

from bundle import runtime_target, verify_bundled_wheel, verify_installed_python
from desktop_release import expected_name
from native_check import MACHO, check_runtime
from release_plan import ROOT, read_json, write_json
from supply_chain import component, desktop_components, runtime_components, write_supply_chain

APP_NAME = "Mana-Agent Desktop"
APP_ROOT = ROOT / "apps/desktop"


def run(args, **options):
    return subprocess.run(args, check=True, timeout=600, **options)


@contextmanager
def smoke_workspace() -> Iterator[Path]:
    scratch = tempfile.TemporaryDirectory(prefix="mana-desktop-release-")
    smoke_failed = False
    try:
        yield Path(scratch.name).resolve()
    except BaseException:
        smoke_failed = True
        raise
    finally:
        # Windows can briefly deny deletion of the copied NSIS executable after it exits.
        attempts = 20
        for attempt in range(attempts):
            try:
                scratch.cleanup()
                break
            except OSError as error:
                if getattr(error, "winerror", None) in (5, 32) and attempt + 1 < attempts:
                    time.sleep(0.25)
                    continue
                if not smoke_failed:
                    raise
                print(f"Desktop smoke workspace cleanup failed: {error}", file=sys.stderr)
                break


def uninstall_windows(install: Path, scratch: Path) -> None:
    uninstaller = scratch / "desktop-uninstaller.exe"
    shutil.copy2(install / f"Uninstall {APP_NAME}.exe", uninstaller)
    # NSIS otherwise relaunches from TEMP and exits before the uninstall is done.
    # Its final _?= argument takes the absolute path without quotes, even with spaces.
    command = subprocess.list2cmdline([str(uninstaller), "/S"]) + f" _?={install}"
    run(command, executable=uninstaller, cwd=scratch)
    if install.exists():
        raise RuntimeError(f"The Desktop installation remains after uninstallation at {install}")


@contextmanager
def sandbox_profile(binary: Path, scratch: Path):
    apparmor = Path("/sys/module/apparmor/parameters/enabled")
    restriction = Path("/proc/sys/kernel/apparmor_restrict_unprivileged_userns")
    if (sys.platform != "linux" or os.getenv("GITHUB_ACTIONS") != "true"
            or not apparmor.exists() or apparmor.read_text().strip() != "Y"
            or not restriction.exists() or restriction.read_text().strip() != "1"):
        yield
        return
    profile = scratch / "mana-agent-apparmor"
    profile.write_text(
        f"abi <abi/4.0>,\nprofile mana-agent-release {json.dumps(str(binary.resolve()))} "
        "flags=(unconfined) {\n  userns,\n}\n",
        encoding="utf-8",
    )
    run(["sudo", "apparmor_parser", "-r", profile])
    try:
        yield
    finally:
        run(["sudo", "apparmor_parser", "-R", profile])


def verify_macos_bundle_layout(app: Path) -> None:
    contents = app / "Contents"
    resources = contents / "Resources"
    with (contents / "Info.plist").open("rb") as handle:
        bundle = plistlib.load(handle)
    if bundle.get("CFBundleDisplayName") != "Mana-Agent":
        raise ValueError("The macOS Desktop bundle must display the name Mana-Agent")
    for key in ("CFBundleName", "CFBundleExecutable"):
        if bundle.get(key) != APP_NAME:
            raise ValueError(f"The macOS Desktop {key} must match the packaged name {APP_NAME!r}")
    # Electron builds child process paths from CFBundleName and the helper suffix.
    for suffix in ("", " (GPU)", " (Plugin)", " (Renderer)"):
        helper_name = f"{APP_NAME} Helper{suffix}"
        helper = contents / "Frameworks" / f"{helper_name}.app" / "Contents/MacOS" / helper_name
        if not helper.is_file():
            raise ValueError(f"The macOS Desktop bundle is missing the helper executable {helper_name!r}")
    if bundle.get("CFBundleIconName") != "Icon" or not (resources / "Assets.car").is_file():
        raise ValueError("The macOS Desktop bundle is missing its Icon Composer catalog")
    if bundle.get("CFBundleIconFile") != "icon.icns" or not (resources / "icon.icns").is_file():
        raise ValueError("The macOS Desktop bundle is missing its fallback icon")


def mac_signature(app: Path, runtime: Path) -> None:
    run(["codesign", "--verify", "--deep", "--strict", "--verbose=2", app])
    identity = run(["codesign", "--display", "--verbose=2", app], capture_output=True, text=True)
    if "Signature=adhoc" not in identity.stderr:
        raise ValueError("The macOS package does not carry the expected ad-hoc signature")
    for path in runtime.rglob("*"):
        if path.is_file() and not path.is_symlink():
            with path.open("rb") as handle:
                if handle.read(4) not in MACHO:
                    continue
            run(["codesign", "--verify", "--strict", path])


def smoke(binary: Path, resources: Path, package_root: Path, scratch: Path,
          manifest: dict, launcher: Path | None = None) -> tuple[str | None, Path]:
    if not binary.is_file():
        raise FileNotFoundError(binary)
    system, arch, _ = runtime_target()
    runtime = resources / "runtime"
    if system == "macos":
        verify_macos_bundle_layout(package_root)
        mac_signature(package_root, runtime)
    if read_json(runtime / "mana-runtime.json") != manifest["runtime"]:
        raise ValueError("The packaged Desktop runtime differs from its verified input")
    verify_bundled_wheel(runtime, manifest["runtime"])
    python = runtime / ("python.exe" if system == "windows" else "bin/python3")
    verify_installed_python(python, manifest["runtime"])
    unpacked = resources / "app.asar.unpacked"
    prebuild = ({"macos": "darwin", "windows": "win32", "linux": "linux"}[system] + "-" + arch)
    native_modules = [path for path in unpacked.rglob("*.node")
                      if "prebuilds" not in path.parts or prebuild in path.parts]
    if not any("node-pty" in path.parts for path in native_modules):
        raise ValueError("Packaged node-pty is missing the native module for this architecture")
    library_names = ("chrome-sandbox", "chrome_crashpad_handler")
    desktop_libraries = [path for path in binary.parent.iterdir() if path.is_file() and
                         (path.suffix in {".dll", ".so"} or path.name in library_names)]
    glibc = check_runtime(runtime, system, arch, [binary, *native_modules, *desktop_libraries])

    npm = shutil.which("npm.cmd" if system == "windows" else "npm")
    git = shutil.which("git")
    if npm is None or git is None:
        raise RuntimeError("The smoke harness requires npm and Git on the runner")
    if system == "windows":
        isolated_path = Path(git).parent
    else:
        isolated_path = scratch / "desktop-smoke-bin"
        isolated_path.mkdir(exist_ok=True)
        link = isolated_path / "git"
        if not link.exists():
            link.symlink_to(Path(git).resolve())
    if any(shutil.which(tool, path=str(isolated_path)) for tool in ("node", "python", "python3")):
        raise RuntimeError("The packaged smoke environment must not expose system Python or Node")
    env = {**os.environ, "MANA_DESKTOP_E2E_PYTHON": str(python),
           "MANA_DESKTOP_E2E_EXECUTABLE": str(launcher or binary), "MANA_DESKTOP_E2E_PATH": str(isolated_path),
           "MANA_DESKTOP_E2E_CORE_VERSION": manifest["runtime"]["core_version"],
           "MANA_DESKTOP_E2E_DESKTOP_VERSION": manifest["version"]}
    if launcher:
        env["APPDIR"] = str(package_root)
    command = [npm, "run", "test:e2e"]
    if system == "linux" and not os.environ.get("DISPLAY"):
        command = ["xvfb-run", "-a", *command]
    with sandbox_profile(binary, scratch):
        run(command, cwd=APP_ROOT, env=env)
    if system == "macos":
        run(["codesign", "--verify", "--deep", "--strict", "--verbose=2", package_root])
    return glibc, runtime


def record_supply_chain(output: Path, target: str, version: str, runtime: Path, package_root: Path) -> None:
    packages, notices = runtime_components(runtime, read_json(runtime / "mana-runtime.json"))
    npm = desktop_components(APP_ROOT, package_root, notices)
    write_supply_chain(output, f"desktop-{target}", component("mana-agent-desktop", version, "generic"),
                       [*packages, *npm], notices)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--version", required=True)
    parser.add_argument("--artifacts", type=Path, required=True)
    args = parser.parse_args()
    version = args.version
    system, arch, _ = runtime_target()
    artifacts = args.artifacts.resolve(strict=True)
    target = f"{system}-{arch}"
    manifest = read_json(artifacts / f"desktop-update-{target}.json")
    formats = {}

    def package(extension):
        return artifacts / expected_name(version, system, arch, extension)

    with smoke_workspace() as root:
        def verify(extension, binary, resources, package_root, launcher=None):
            glibc, runtime = smoke(binary, resources, package_root, root, manifest, launcher)
            if not formats:
                record_supply_chain(artifacts, target, version, runtime, package_root)
            formats[extension] = glibc

        if system == "macos":
            mounted = root / "mounted"
            mounted.mkdir()
            run(["hdiutil", "attach", "-readonly", "-nobrowse", "-mountpoint", mounted, package("dmg")])
            app = root / f"{APP_NAME}.app"
            try:
                run(["ditto", mounted / app.name, app])
            finally:
                run(["hdiutil", "detach", mounted])
            verify("dmg", app / "Contents/MacOS" / APP_NAME, app / "Contents/Resources", app)
            expanded = root / "update"
            run(["ditto", "-x", "-k", package("zip"), expanded])
            app = expanded / app.name
            verify("zip", app / "Contents/MacOS" / APP_NAME, app / "Contents/Resources", app)
        elif system == "windows":
            install = root / "installation"
            run(["powershell.exe", "-NoProfile", "-NonInteractive", "-Command",
                 "if ((Get-AuthenticodeSignature -LiteralPath $env:MANA_SMOKE_INSTALLER).Status -ne 'NotSigned') { exit 1 }"],
                env={**os.environ, "MANA_SMOKE_INSTALLER": str(package("exe"))})
            run([package("exe"), "/S", f"/D={install}"])
            try:
                verify("exe", install / f"{APP_NAME}.exe", install / "resources", install)
            finally:
                uninstall_windows(install, root)
        else:
            image = package("AppImage")
            image.chmod(0o755)
            run([image, "--appimage-extract"], cwd=root, stdout=subprocess.DEVNULL)
            expanded = root / "squashfs-root"
            launcher = expanded / "AppRun"
            original = APP_ROOT / "scripts/appimage-launcher.sh"
            desktop_entry, = expanded.glob("*.desktop")
            if (launcher.read_bytes() != original.read_bytes() or not (expanded / ".DirIcon").is_file()
                    or "--no-sandbox" in desktop_entry.read_text()):
                raise ValueError("AppImage does not preserve the release sandbox policy")
            verify("AppImage", expanded / "mana-agent-desktop", expanded / "resources", expanded, launcher)
            deb = root / "deb"
            expected_arch = {"arm64": "arm64", "x64": "amd64"}[arch]
            field = run(["dpkg-deb", "--field", package("deb"), "Architecture"], capture_output=True, text=True)
            if field.stdout.strip() != expected_arch:
                raise ValueError("DEB package declares an incompatible architecture")
            run(["dpkg-deb", "--extract", package("deb"), deb])
            binary, = (deb / "opt").glob("*/mana-agent-desktop")
            if not list((deb / "usr/share/applications").glob("*.desktop")) or not list((deb / "usr/share/icons").rglob("*.png")):
                raise ValueError("Linux package lacks desktop integration or an application icon")
            verify("deb", binary, binary.parent / "resources", binary.parent)
    floors = [floor for floor in formats.values() if floor]
    glibc = max(floors, key=lambda version: tuple(map(int, version.split("."))), default=None)
    distro = None
    if system == "linux":
        release = Path("/etc/os-release").read_text(encoding="utf-8")
        distro = re.search(r"^PRETTY_NAME=(.*)$", release, re.M)[1].strip('"')
    write_json(artifacts / f"desktop-build-{target}.json", {
        "runtime": manifest["runtime"], "formats": formats, "glibc_minimum": glibc, "tested_distribution": distro,
    })


if __name__ == "__main__":
    main()
