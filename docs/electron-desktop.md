# Mana-Agent Desktop development

The Electron workspace uses the Python runtime shipped by Mana-Agent. The Python
sidecar reads and writes the existing workspace, session, TaskBoard, activity,
and approval stores. Desktop starts no web dashboard server. It can import older web conversations into canonical sessions without changing the source files.

## Run from a checkout

Install the Core dependencies in a local Python environment and install the
Desktop's Node dependencies. Point Desktop at the interpreter that has the
Core dependencies.

```sh
npm --prefix apps/desktop ci
npm --prefix apps/desktop run build
MANA_DESKTOP_PYTHON="$PWD/venv/bin/python" npm --prefix apps/desktop start
```

Desktop's Git views and clone operation require Git on the system. A configured
Codex CLI is needed when using the existing external Codex engine.

## Appearance

Choose System, Light, or Dark in **Settings → Appearance**. Mana Midnight Navy
also styles captured command output, the live shell, and the Git diff viewer.
Electron applies the appearance preference to native window chrome and dialogs
where the operating system supports it. [Mana Midnight Navy](midnight-navy.md)

## Verify

```sh
python -m pytest -q tests/runtime
npm --prefix apps/desktop run check
MANA_DESKTOP_PYTHON="$PWD/venv/bin/python" npm --prefix apps/desktop run test:e2e
```

The Electron smoke test opens a real workspace, checks renderer isolation,
rejects Git access to an unselected project, and reads persisted session,
TaskBoard, execution, and Git data through the Python process. The execution
inspector reads attempts, blockers, and verification status from the existing
supervisor. Usage and cost come from recorded accounting data. The inspector
links to the conversation's Activity panel for tool output and to the inbox for
pending approvals.

On an Apple Silicon checkout, a missing execute bit on node-pty's downloaded
helper can prevent the live shell from opening while command history still
works. Confirm the mode with
`test -x apps/desktop/node_modules/node-pty/prebuilds/darwin-arm64/spawn-helper`.
If it is missing, restore it with
`chmod u+x apps/desktop/node_modules/node-pty/prebuilds/darwin-arm64/spawn-helper`
before rerunning the shell check.

## Build local standalone artifacts

Build a Core wheel, then stage the appropriate private CPython runtime on the
target platform. The first command below expects the current Core version.

```sh
python -m pip wheel --no-deps --wheel-dir dist .
python scripts/release/bundle.py desktop --wheel dist/mana_agent-0.17.0-py3-none-any.whl --output apps/desktop/runtime-bundle
npm --prefix apps/desktop run package
python scripts/release/bundle.py tui --wheel dist/mana_agent-0.17.0-py3-none-any.whl --output dist/tui
```

The TUI archive includes its native launcher and interpreter. Keep the runtime
folder beside the launcher. Install Git separately for coding workspaces. The
bundler validates the Python archive against
the pinned source checksum and smoke-tests the resulting CLI with a private
runtime. Local packaging does not publish artifacts.

## Runtime boundaries

The sandboxed renderer sees an allowlisted preload API. Electron Main validates
its origin and active project, owns native file selection, and invokes the
sidecar over bounded, versioned stdio frames. The sidecar forwards operations
to the shared Python services and returns redacted activity. A disconnected
sidecar can reopen the selected project, while execution and approval requests
require a fresh user action.

The project writer lock covers gateway turns, Desktop Git operations, and the
embedded shell. Open the shell explicitly from the Terminal view. It runs in a
dedicated sandboxed renderer.
Desktop reads the same durable activity journal as the terminal. The supervisor
still owns attempt leases and publication fencing. The supervisor still fences background and recovered attempts independently of the frontend connection.


## Credentials and updates

Save a provider key from Desktop Settings. Desktop and standalone TUI use the
system credential store. A Python-only installation can install
`mana-agent[secure-storage]` to resolve the same stored keys. Desktop reports
that the store is unavailable if a secure system backend cannot be opened.

Settings can check the stable or prerelease channel and download the matching
Desktop installer. Electron Main verifies SHA-256 before saving the installer.
Run that installer to apply the update.
