"""Install or extract Desktop artifacts in an isolated directory and exercise the packaged UI."""

from __future__ import annotations

import argparse
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile

from bundle import ROOT, runtime_target
from desktop_release import expected_name

APP_NAME = "Mana-Agent Desktop"
APP_ROOT = ROOT / "apps/desktop"


def run(args, **options):
    return subprocess.run(args, check=True, timeout=300, **options)


def smoke(binary: Path) -> None:
    if not binary.is_file():
        raise FileNotFoundError(binary)
    env = {**os.environ, "MANA_DESKTOP_PYTHON": sys.executable,
           "MANA_DESKTOP_E2E_EXECUTABLE": str(binary)}
    npm = shutil.which("npm.cmd" if sys.platform == "win32" else "npm")
    if not npm:
        raise RuntimeError("npm is required for packaged Desktop smoke tests")
    command = [npm, "run", "test:e2e"]
    if sys.platform == "linux" and not os.environ.get("DISPLAY"):
        command = ["xvfb-run", "-a", *command]
    run(command, cwd=APP_ROOT, env=env)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--tag", required=True)
    parser.add_argument("--artifacts", type=Path, required=True)
    args = parser.parse_args()
    version = args.tag.removeprefix("desktop-v")
    system, arch, _ = runtime_target()
    artifacts = args.artifacts.resolve(strict=True)

    def package(extension):
        return artifacts / expected_name(version, system, arch, extension)

    with tempfile.TemporaryDirectory(prefix="mana-desktop-release-") as scratch:
        root = Path(scratch)
        if system == "macos":
            mounted = root / "mounted"
            mounted.mkdir()
            run(["hdiutil", "attach", "-readonly", "-nobrowse", "-mountpoint", mounted, package("dmg")])
            app = root / f"{APP_NAME}.app"
            try:
                run(["ditto", mounted / app.name, app])
            finally:
                run(["hdiutil", "detach", mounted])
            smoke(app / "Contents/MacOS" / APP_NAME)
            expanded = root / "update"
            run(["ditto", "-x", "-k", package("zip"), expanded])
            smoke(expanded / app.name / "Contents/MacOS" / APP_NAME)
        elif system == "windows":
            install = root / "installation"
            run([package("exe"), "/S", f"/D={install}"])
            try:
                smoke(install / f"{APP_NAME}.exe")
            finally:
                run([install / f"Uninstall {APP_NAME}.exe", "/S"])
            if (install / f"{APP_NAME}.exe").exists():
                raise RuntimeError("The Desktop executable remains after uninstallation")
        else:
            image = package("AppImage")
            image.chmod(0o755)
            run([image, "--appimage-extract"], cwd=root, stdout=subprocess.DEVNULL)
            smoke(root / "squashfs-root" / "mana-agent-desktop")
            deb = root / "deb"
            run(["dpkg-deb", "--extract", package("deb"), deb])
            binary, = (deb / "opt").glob("*/mana-agent-desktop")
            smoke(binary)


if __name__ == "__main__":
    main()
