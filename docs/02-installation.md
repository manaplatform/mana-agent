# Installation

## Install a distribution

**Core and TUI from PyPI.** Use `pip install mana-agent` in a supported Python
environment, or `pipx install mana-agent` for an isolated CLI installation. Both
expose the `mana-agent` command. Use `pip install --pre mana-agent` to opt into beta
releases.

On Intel macOS and Windows ARM64, PyPI may build the pinned `cryptography`
dependency from source. Source builds require a compatible C and Rust
toolchain and OpenSSL libraries. The standalone TUI ships the native
dependency already built. [Cryptography build requirements](https://cryptography.io/en/latest/installation/)

**Desktop.** Download the DMG, EXE, AppImage, or DEB for your system and
architecture from a completed, date-tagged release. Desktop includes its own Python and
Electron runtimes.

**Standalone TUI.** Download the matching archive from the same release.
Extract the whole archive and keep `runtime` next to the `mana-agent` launcher.
Start the launcher from a terminal. The archive includes its own Python.

For the Coding Intelligence release, the Core and standalone TUI version
is 0.18.0. Desktop 0.2.0 bundles Core 0.18.0. Use the verified downloads
after publication. [Coding Intelligence release notes](coding-intelligence-release-notes.md)

### Verify a GitHub download

Choose an asset from [Mana-Agent GitHub Releases](https://github.com/manaplatform/mana-agent/releases).
With GitHub CLI, verify the local file and its build provenance:

```sh
gh attestation verify ./DOWNLOADED_FILE -R manaplatform/mana-agent \
  --signer-workflow manaplatform/mana-agent/.github/workflows/release-all.yml \
  --source-ref refs/tags/RELEASE_TAG --deny-self-hosted-runners
```

Compare the output of `shasum -a 256 DOWNLOADED_FILE` (macOS),
`sha256sum DOWNLOADED_FILE` (Linux), or
`Get-FileHash DOWNLOADED_FILE -Algorithm SHA256` (PowerShell) with the
matching entry in the verified release's `SHA256SUMS`. Historical immutable
Desktop releases also support `gh release verify-asset`.

### Desktop platform notes

- **macOS.** After verifying the DMG or ZIP, put the app in Applications and
  try opening it. If Gatekeeper blocks the verified ad-hoc build, use **Open
  Anyway** in **System Settings → Privacy & Security** where available. That
  grants a per-app exception. [Apple instructions](https://support.apple.com/en-us/102445)
- **Windows.** Verify the unsigned installer first. SmartScreen can show a
  warning. Where policy allows, **More info → Run anyway** grants permission
  for that installer. Smart App Control or managed policy may block it. Ask your
  administrator about the approved installation path on a managed device.
  [Microsoft SmartScreen guidance](https://learn.microsoft.com/en-us/windows/apps/package-and-deploy/smartscreen-reputation)
- **Linux.** Ubuntu 24.04 LTS with glibc 2.39 is the target verification
  baseline. Each Linux Desktop release includes a `desktop-build-linux-*.json`
  report with the measured glibc floor and runner distribution. Use
  `sudo apt install ./DOWNLOADED_FILE.deb` on supported Debian-family systems
  or `chmod u+x DOWNLOADED_FILE.AppImage` and launch it on a host with
  AppImage/FUSE support. The Desktop renderer uses the Electron sandbox. If the
  host restricts namespaces for mounted AppImages, use the DEB or extract the
  AppImage to a stable directory. An administrator can apply an AppArmor
  profile to the extracted executable, then users launch `AppRun` there.
  The portable TUI records its glibc floor in `runtime/mana-runtime.json`.

## Install from source

1. Clone the repository.
2. Create and activate a virtual environment.
3. Install the project in editable mode:

```bash
pip install -e .
```

Install the broad optional runtime on workstations or headless servers with:

```bash
pip install -e ".[full]"
```

On Linux, `full` deliberately excludes native global keyboard/pointer capture.
That capability depends on `pynput` and the source-built `evdev` bindings, which
require Linux input headers and are not needed for server management, the
Desktop, automations, protocols, browser tools, or semantic Teach Mode.

Install Linux desktop capture explicitly only on a graphical workstation:

```bash
sudo apt-get install build-essential python3-dev linux-libc-dev
pip install -e ".[teach-desktop]"
```

The system package names vary by distribution. A headless server should use
`.[full]` without `.[teach-desktop]`.

## Verify the installation

Run the project checks if available in your environment:

```bash
pytest
```

If the repository provides additional validation commands, run them as well to confirm the environment is ready.
