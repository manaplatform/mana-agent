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

## Working while a run is active

Desktop supports four active turns per window, with one turn per chat. Send a
message in another chat while the first one is working. Each chat can start
routing right away. Work that needs the same checkout or Git common directory
waits for the current writer, including an open project shell. A tool-free chat
reply can finish during that wait.

Each run shows its current stage and elapsed time. Use **Return to run** to
reopen the originating chat or **Cancel run** to stop its routing, checkout
wait, or execution. Drafts, approvals, previews, and replies follow the chat.
Desktop pushes activity to the box under the originating message and replays
the journal after reconnecting.

Earlier releases reserved the checkout before routing and tracked one active
turn for the whole window. Two chats could compete for the writer even before
the model decided what work to do. A rejected lock acquisition surfaced as
“Another Mana-Agent client is writing to this project.” In the December 15
`mana-agent-test` investigation, the running Desktop sidecar held both the
project-directory lock and the Git common-directory lock. That observation
identified the writer at inspection time. The request in the reported stack
trace was unavailable for correlation.

**Do not reintroduce** window-wide run admission or take the checkout writer
before ordinary Desktop model routing. Keep command execution, approved
plans, and repository changes under OS-backed writer admission. See the
[writer regression notes](regressions/desktop-writer-and-legacy-import.md).

```sh
venv/bin/python -m pytest -q tests/runtime/test_desktop_protocol.py tests/runtime/test_desktop_settings_and_stream.py tests/test_model_routing.py tests/test_package_version.py
npm --prefix apps/desktop run check
npm --prefix apps/desktop run build
MANA_DESKTOP_PYTHON="$PWD/venv/bin/python" npm --prefix apps/desktop run test:e2e -- run-responsiveness.spec.ts workspace.spec.ts
```

### Session titles and deletion

Desktop generates short titles for new chats after their first answered turn
and for existing untitled chats with a message when opened. A background
request uses bounded, redacted message text and the configured provider.
Existing names take precedence. If title generation fails, the chat keeps its
current name and the reply stays available.

Use **Session actions** beside the chat title and choose **Delete session**.
The confirmation names the chat and permanently removes its stored history.
Resolve or cancel active work for that chat before deleting it. Desktop opens
the next chat if one is available.

**Do not reintroduce** titles copied from the user's first message on Desktop,
or recreate saved messages, metadata, or activity after a session tombstone
has been written.

### Waiting for the routing model

On 2026-12-07 a Desktop run took about 30 seconds from the first routing event
to its reply. Metadata refreshed before the first request, and xAI's `grok-4.7`
took about 17 seconds to return the entry decision. The journal recorded a
600-second inference deadline. Since routing takes place before a supervised
task is created, the previous Cancel handler could not interrupt that request.

Desktop starts the 45-second routing budget when the sidecar accepts the turn.
The budget covers setup, model selection and capability checks, inference,
and decision corrections. The checkout wait starts after the routing decision
and remains cancellable. A routing timeout or cancellation before dispatch
settles the turn without admitting execution.

**Do not reintroduce** the general inference timeout for Desktop entry routing
or rely on a Task Board task to cancel a model decision that precedes admission.

```sh
venv/bin/python -m pytest -q tests/llm/test_engine.py -k foreground_entry_deadline
venv/bin/python -m pytest -q tests/runtime/test_desktop_settings_and_stream.py -k active_desktop_entry_decision
```

### Cold model catalog refresh during a run

On 2026-12-15 in the `mana-agent-test` workspace, the first `ping` turn
returned in 21.3 seconds from the routing event. Desktop logged the start of
the entry decision request 13.4 seconds after that event. The public model catalog
and the authenticated provider list were refreshed during that interval.
The decision itself took 6.2 seconds and the answer took 1.5 seconds.
A second turn in the same session returned in 9.1 seconds with the warm cache.

Previously the first prompt could wait for the public catalog to refresh
before the selected model had current capability evidence. Desktop now starts
that public read in the background when it first loads configured provider
settings. If a turn needs it before it finishes, discovery joins the same
bounded read. The authenticated provider check and capability expiry rules
still apply. If foreground inference needs a refresh, the banner shows
**Checking model capabilities** before it shows which model is responding.
The Activity row records the refresh outcome and its duration.

In a follow-up replay using a fresh temporary `mana-agent-test` checkout and
the configured `gpt-6-luna` model, routing activity arrived after 0.29 seconds
on the first turn and 0.01 seconds on the second. The first model request
started after 0.83 and 0.33 seconds respectively. The complete replies took
8.69 and 6.38 seconds, including provider inference. This replay used a fresh
local state directory and observed no in-turn capability refresh.

**Do not reintroduce** a serial first-prompt public catalog read when Desktop
can start it ahead of the run, or use a failed refresh to renew expired facts.
To check the live timing, start Desktop with expired model catalog evidence,
open the workspace, and send `ping` with the same configured model. Compare
the session journal timestamps for `agent.routing`, `model.metadata`,
`model.started`, and `turn.response_ready`.

```sh
venv/bin/python -m pytest -q tests/llm/test_discovery_and_probes.py tests/llm/test_engine.py tests/runtime/test_desktop_settings_and_stream.py -k 'public_catalog or luna_entry_route_refreshes or desktop_catalog_reuses'
npm --prefix apps/desktop run build
MANA_DESKTOP_PYTHON="$PWD/venv/bin/python" npm --prefix apps/desktop run test:e2e -- run-responsiveness.spec.ts
```

### macOS application name

The old checkout launcher started the stock Electron bundle, whose display
name appeared in the macOS Dock. On Mac, `npm start` prepares and reuses a
locally signed `Mana-Agent.app` under the Desktop dependency cache. Both that
bundle and the installer declare **Mana-Agent** as their display name. The
checkout retains `Electron` as its internal bundle name. The installer uses
`Mana-Agent Desktop` for its internal bundle name, executable, helper prefix,
and existing Desktop profile.

**Do not reintroduce** a checkout launcher that opens the stock Mac bundle
directly. Verify after a build with the start command above and check the Dock
label. The workspace smoke test checks the Mac bundle names and the window title.

The first branded launcher renamed the executable inside `Mana-Agent.app`.
Electron classified that checkout as a packaged build, so it skipped the
development Dock logo on macOS 26 and newer and selected the packaged Python
runtime path. The checkout bundle now declares the Mana-Agent name and logo
in its metadata and keeps the original `Electron` executable. The workspace
smoke test checks the bundled icon and Electron's packaged status.

**Do not reintroduce** a renamed Electron executable inside the checkout
bundle. Electron uses that basename to identify development launches.

## Settings

Open **Settings** from the Welcome toolbar or the workspace sidebar. Use
**Ctrl or ⌘ + K** to focus Settings search. Each section has a renderer route,
such as `#/settings/models-and-providers`. Back and Forward navigate those
routes. In a narrow window, the current-section button opens Settings
navigation.

Appearance and the release channel apply immediately in Desktop. **Save
changes** applies the shared runtime draft across the settings sections after
native confirmation. **Cancel** resets that draft to the last saved values.
Computer Control uses a separate save action under **Tools & Permissions**
and becomes available when a session is open. The **About** page reports the
installed Desktop and Core versions.

### Provider URLs and legacy custom connections

In **Models & Providers**, changing the inference provider used to refresh the
catalog without exposing the saved API URL. OpenAI and the custom
OpenAI-compatible provider shared the same URL and credential slots. An
installation configured with QwenCloud could therefore show QwenCloud's catalog
under OpenAI, and replacing the OpenAI settings could overwrite the custom
connection. OpenRouter also supports its own explicit URL override, which the
old Desktop settings could read but could not edit.

Desktop now shows the selected provider's URL, offers its standard URL when
available, and saves URL changes independently of model assignments and keys.
The native confirmation identifies the destination for the saved key. The
shared settings recognize an older custom selection or the exact QwenCloud
Token Plan URL in the old OpenAI slot and preserve that pair in the custom
slots on related settings writes. Existing named-provider overrides can be
restored in Settings. The credential's original storage tier is retained
when preserving a legacy pair. [Provider configuration](05-configuration.md#provider-urls-and-saved-keys)

**Do not reintroduce** a shared credential slot for OpenAI and the custom
provider. Model refresh and inference must use the selected provider's saved
connection, and a URL edit must preserve its stored key. The regression tests
cover URL isolation, saved-key reuse, invalid and stale edits, and legacy
migration. Verification is user-owned.

```sh
venv/bin/python -m pytest -q tests/runtime/test_desktop_settings_and_stream.py tests/runtime/test_provider_credentials.py tests/test_configuration_session.py
npm --prefix apps/desktop run build
MANA_DESKTOP_PYTHON="$PWD/venv/bin/python" npm --prefix apps/desktop run test:e2e -- settings.spec.ts -g 'edits and restores API URLs'
```

### Settings draft and native shell regressions

The previous settings screen used the workspace content column. Its computer
request refresh replaced the whole policy form from the latest read, which
could discard unsaved fields. An open native shell was drawn above the
renderer and could cover settings controls. Settings now keeps a policy draft
independent of request refresh and temporarily hides the shell view while
leaving the interactive process alive. Leaving Settings restores the
originating workspace view and any composer draft and attachments.

**Do not reintroduce** policy draft replacement during a request refresh or
show the native shell above Settings. The settings and theme tests check draft
preservation, dirty history navigation, and native shell visibility.

```sh
npm --prefix apps/desktop run check
npm --prefix apps/desktop run build
MANA_DESKTOP_PYTHON="$PWD/venv/bin/python" npm --prefix apps/desktop run test:e2e -- settings.spec.ts model-selector.spec.ts theme.spec.ts
```

### Shared settings load after reload

The macOS Desktop smoke test navigated to Tools & Permissions, reloaded the
window, and reopened Settings from Welcome. The failure snapshot showed the
General heading and **Loading shared settings…** after the five-second assertion
expired. The heading renders from the current route while the Python sidecar
loads preferences asynchronously. The test checks the route and then waits up
to 20 seconds for a shared preference control after reload, reopen, or history
navigation that remounts Settings. [macOS CI failure](https://github.com/manaplatform/mana-agent/actions/runs/46688019776/job/142787294896)

**Do not reintroduce** a readiness assertion that treats the heading as evidence
that preferences have loaded. Verify with `npm --prefix apps/desktop run build`
and `MANA_DESKTOP_PYTHON="$PWD/venv/bin/python" npm --prefix apps/desktop run test:e2e -- settings.spec.ts`.

## Appearance

Choose System, Light, or Dark in **Settings → Appearance**. Mana Midnight Navy
also styles captured command output, the live shell, and the Git diff viewer.
Electron applies the appearance preference to native window chrome and dialogs
where the operating system supports it. [Mana Midnight Navy](midnight-navy.md)

Desktop bundles the repository's [Mana-Agent logo](../logo.png) for the
welcome screen. The top bar uses the Midnight Navy panel color for the active
scheme. The [Light icon](../apps/desktop/public/mana-icon-light.png) and
[Dark icon](../apps/desktop/public/mana-icon-dark.png) are square variants of
the same transparent artwork. The top bar, Settings icon, and favicon switch
together when Appearance changes. Bundles with the
[Icon Composer catalog](../apps/desktop/resources/ManaAgent.icon/icon.json)
follow **System Settings → Appearance → Icon & Widget Style** on macOS 26 and
newer. macOS renders the Dock background and selected Clear or Tinted color.
The catalog uses Apple's System Light and System Dark backgrounds. The former
custom Dark fill drew a navy background even when macOS used black for other
Dark icons.
The installer includes this catalog, and `npm start` compiles it for the
checkout bundle on macOS 26 or newer with Xcode 26 or newer. With an older
macOS or an unavailable compiler, the checkout embeds a legacy icon and the
running app uses the Light or Dark artwork selected by Desktop Appearance.
Windows and Linux use that artwork for the window icon.

The previous workspace used one rectangular icon for all themes. Its square
slot stretched the artwork, and the icon source stayed fixed when the
appearance preference changed. The theme smoke test now covers the icon and
top-bar background in Light, Dark, and System. The macOS package smoke check
requires both the native icon catalog and the legacy icon in the DMG and ZIP.

The checkout launcher previously embedded a flat icon and then replaced the
Dock image at startup. That override bypassed the system background and tint.
The workspace smoke test checks for the catalog on macOS 26 or newer with a
compatible Xcode, and for a legacy icon on older hosts.

**Do not reintroduce** custom fills for the macOS icon background, stretched
artwork, or a Dock icon override when macOS can render the bundle's catalog.
Keep the in-app icon palette tied to Desktop Appearance.

To check native icon customization on macOS 26 or newer, run the checkout
commands above with Xcode 26 or newer selected, or install the packaged app.
Try Clear and a custom Tinted color in **Icon & Widget Style**, then switch
between Light and Dark in Mana-Agent and check the in-app icon and top bar.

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

### Desktop smoke regressions

Run 52396006694 reported the same three smoke failures on Linux, macOS, and
Windows. Registered Tools loaded repository evidence lazily and hit a
Python 3.12 import error. The frame validator rejected the underscore in
`settings.model_capabilities`, which closed the sidecar during model selection.
Deleting a chat without a live gateway used to start model routing and failed
without an eligible provider. The idle deletion path uses the session service
with scoped memory and Codex cleanup. The project writer, session fence, and
unfinished-task check still govern deletion. [CI run](https://github.com/manaplatform/mana-agent/actions/runs/52396006694)

After building with `npm --prefix apps/desktop run build`, run
`npm --prefix apps/desktop run test:e2e -- integrations.spec.ts model-selector.spec.ts run-responsiveness.spec.ts`
with `MANA_DESKTOP_PYTHON` pointing to the Python 3.12 runtime under test.

The macOS smoke tests opened projects and reached **Open shell**, but the
terminal view never appeared. The locked node-pty 1.1.0 release ships its
macOS `spawn-helper` prebuilds without execute permission. Desktop's
`postinstall` sets the execute bits on both prebuilt macOS architectures, so a
clean `npm ci` prepares the helpers before a build or smoke run. Source-built
helpers retain the permissions set by their build. [node-pty issue](https://github.com/microsoft/node-pty/issues/850)

On Windows, both smoke tests stalled before the project workspace appeared.
Project registration starts Git subprocesses while the sidecar reads its
request pipe. The sidecar previously exposed that pipe as standard input, and
Git for Windows probes inherited pipe handles at startup. Probing a Windows
pipe with a pending read can block. The sidecar now holds both protocol pipes
on private descriptors and supplies EOF on default subprocess stdin. The
failure logs did not include a Git stack trace, so this diagnosis still needs
confirmation with the Windows smoke run. [CI run](https://github.com/manaplatform/mana-agent/actions/runs/46303571512),
[Git for Windows implementation](https://github.com/git-for-windows/git/blob/v2.56.1.windows.1/compat/winansi.c)

**Do not reintroduce** inheritable protocol pipes or rely on manual permission
changes in `node_modules`. The runtime regression test checks that a child
process sees EOF, a request still reaches the sidecar, and diagnostics stay on
stderr. The Desktop smoke tests cover opening a new and a recent project,
opening the shell, checking live appearance changes, and reading a marker that
only appears after a shell command has run. CI preserves Playwright's error
context as an artifact for a failed smoke run.

Verify the transport with `python -m pytest -q tests/runtime/test_desktop_protocol.py`.
Use a fresh Desktop install and run `npm --prefix apps/desktop run test:e2e -- theme.spec.ts workspace.spec.ts`
after building on macOS and Windows. These checks are pending on the modified
source.

## Integrations

Open **Settings → Integrations** to manage [MCP servers](09-mcp.md), API tokens,
and [GitHub authentication](github-app.md#github-account-authentication-in-desktop).
Desktop uses the same per-user configuration and credential resolvers as Core,
TUI, and CLI. Provider credentials also appear in Models & Providers.

Save integration edits after any active Desktop run ends. Connection checks
can run in the background while you navigate Settings. Secret reads return only
configuration status and source. New Desktop credentials require the OS
credential store. If the backend is locked or unavailable, unlock it or
configure a supported backend before retrying. On Linux, this requires an
available Secret Service or KWallet session.

In **API Tokens**, the **Mana-Agent API** token authenticates clients of the
separately started API server. Generate or rotate a managed token to copy its
new value to the clipboard once. A server running under the same user and
`MANA_HOME` can use the managed token on its existing authenticated routes.
Send it as an `Authorization: Bearer` header. Rotation replaces the old token
immediately, and revocation closes those routes to clients using the managed
token. A server process with `MANA_API_TOKEN` set uses that value first. Keep
deployment-owned tokens in the deployment's secret manager.

Verify with `venv/bin/python -m pytest -q tests/runtime/test_desktop_integrations.py tests/test_mcp.py tests/test_github_provider.py`,
`npm --prefix apps/desktop run check`, and `npm --prefix apps/desktop run build`.
Run the Desktop integration smoke with
`MANA_DESKTOP_PYTHON="$PWD/venv/bin/python" npm --prefix apps/desktop run test:e2e -- integrations.spec.ts settings.spec.ts`.

The macOS Desktop CI run reached MCP Servers while the Python sidecar read
was still pending. Playwright captured `Loading MCP servers` after its default
five-second assertion window. The integration smoke now allows up to 20 seconds
for the empty server list and the API Tokens metadata. It sets
`MANA_MCP_CONFIG_PATH` to a temporary file so the runner's configuration cannot
affect the empty-state or import checks. [macOS CI job](https://github.com/manaplatform/mana-agent/actions/runs/48786682121/job/149988750324)

**Do not reintroduce** the default assertion deadline for the first MCP list
load or allow the smoke to import into an inherited MCP config path. After
building Desktop, verify with `npm --prefix apps/desktop run test:e2e -- integrations.spec.ts`.

The packaged MCP smoke fixture launches the bundled interpreter with
`-I -B`. Without `-B`, the fixture rewrites Python bytecode inside the
signed macOS bundle and the post-launch signature check fails. **Do not
reintroduce** writable bytecode caches for a fixture using packaged Python.

## Build local standalone artifacts

Build a Core wheel, then stage the appropriate private CPython runtime on the
target platform. To match the macOS release jobs, build on macOS 26 or newer
with Xcode 26 or newer. The first command below expects the current Core
version.

```sh
python -m pip wheel --no-deps --wheel-dir dist .
python scripts/release/bundle.py desktop --wheel dist/mana_agent-0.18.2-py3-none-any.whl --output apps/desktop/runtime-bundle
npm --prefix apps/desktop run package
python scripts/release/bundle.py tui --wheel dist/mana_agent-0.18.2-py3-none-any.whl --output dist/tui
```

To exercise the packaged Desktop installers on the current machine, use the
Desktop version in `package.json`.

```sh
python scripts/release/desktop_release.py --version 0.3.0 --stage apps/desktop/artifacts --output dist/desktop
python scripts/release/smoke_desktop.py --version 0.3.0 --artifacts dist/desktop
```

The TUI archive includes its native launcher and interpreter. Keep the runtime
folder beside the launcher. Install Git separately for coding workspaces. The
bundler validates the Python archive against
the pinned source checksum and smoke-tests the resulting CLI with a private
runtime. Local packaging does not publish artifacts.

The packaging command uses the native Node.js architecture. It creates
ad-hoc-signed macOS bundles and unsigned Windows installers by default.
Use an unused output path when staging a fresh runtime. Set
`MANA_DESKTOP_PACKAGE_RUNTIME` and `MANA_DESKTOP_PACKAGE_OUTPUT` to use
dedicated local packaging directories. When staging those installers, pass
the same runtime's `mana-runtime.json` to `desktop_release.py --runtime`.
Otherwise staging would read the checkout's default runtime manifest, and
the packaged smoke test would reject the mismatch. Hosted releases use the immutable
Core artifact described in the [release runbook](14-release.md).

On Intel macOS and Windows ARM64, build the locked dependencies with
`python scripts/release/native_cryptography.py --target TARGET --commit SHA --output DIRECTORY`
using the native compiler. Pass the output directory to the bundler with
`--native-crypto DIRECTORY` for either Desktop or TUI.

### Desktop dependency updates

[Dependabot run 47916001330](https://github.com/manaplatform/mana-agent/actions/runs/47916001330)
could not resolve its grouped Desktop update. Monaco `0.58.0` pins DOMPurify
`3.4.17` and imports an internal copy from its published ESM files. Desktop now
resolves that import to its patched DOMPurify dependency and aligns Monaco's npm
dependency with it. The lock also resolves `cross-spawn` to `7.1.2` within the
declared ranges and moves the Electron packaging tools' affected `minimatch`
9 and 10 ranges to version 11. The range selectors preserve the older
`minimatch` API used by the other packaging dependencies.

The grouped update still has two packaging constraints. `node-gyp` pipes the
headers download through a Node stream returned by `tar.extract()`. The
patched major removed that stream interface. Legacy `glob` callers in
`@electron/asar` and `rimraf` use callbacks, while the patched `glob` major is
promise-based. Those dependency edges need compatible upstream releases or a
packaging migration before the grouped job can be considered resolved.
[tar 8 release notes](https://github.com/isaacs/node-tar/releases/tag/v8.0.0)

**Do not reintroduce** a lockfile-only DOMPurify upgrade while Monaco still
imports a vulnerable bundled copy. Keep dependency overrides scoped to the
calling APIs that support the target versions.

Verify the Desktop changes with Node 24 and the installed Python sidecar.
The workspace smoke test opens Monaco's diff editor. The installer smoke
commands above also exercise the Electron packaging dependencies.

```sh
npm --prefix apps/desktop ci
npm --prefix apps/desktop ls dompurify cross-spawn minimatch glob tar
npm --prefix apps/desktop run check
npm --prefix apps/desktop run build
npm --prefix apps/desktop run test:e2e -- workspace.spec.ts
```

## Runtime boundaries

The interactive shell holds the workspace writer lock through the Python
terminal guard. Closing the pane or quitting Desktop asks the guard to close
its shell and wait for it to exit. A shell that ignores hangup is terminated
after a bounded grace period. This prevents the shell from leaving Electron
waiting for its native PTY cleanup.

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

### Activity under each message

Desktop used to render the entire session's events at the bottom of the chat
using one Activity panel and one Coding activity panel. After a second message,
both turns' events appeared in the same panels even though the sidecar returned
each event's turn identity.

Desktop matches loaded events to the chat turn and places the panels directly
after its user message, ahead of the reply. Live updates and events from earlier
turns use the same placement as saved events. When the prompt is outside the
loaded transcript, matching activity appears above the saved reply. The smoke
test checks replay of interleaved events, a late update to an earlier turn, and
preservation of an expanded activity row.

A follow-up CI run failed on Linux, macOS, and Windows when the test counted
every activity row in the timeline. The separate Live Canvas fixture writes
`createSurface` and `updateComponents` events to the same session journal, so
the two valid session rows changed the transcript assertion's count. The test
now checks exact message and turn-activity order and asserts the session
diagnostic independently. [Desktop CI run](https://github.com/manaplatform/mana-agent/actions/runs/46690564412)

Events with no matching message used to fall back to panels at the end of chat.
This put background events such as cancellation and heartbeat records next to
the composer. Open **Execution inspector → Session activity** to see these
records. The section starts collapsed, uses the recent activity already loaded
for the selected session, and keeps its existing activity controls. The smoke
test covers a session diagnostic and a cancelled coding event with no matching
message, including opening and closing the section.

**Do not reintroduce** a session-wide activity panel in the chat timeline. Keep
turn activity anchored by identity as transcript and activity reads arrive
independently, and keep the session fallback in the inspector.
Verify with `npm --prefix apps/desktop run build` and
`MANA_DESKTOP_PYTHON="$PWD/venv/bin/python" npm --prefix apps/desktop run test:e2e -- workspace.spec.ts`.


### Chat scroll position

While reading chat history, incoming records used to pull the reader back to
the latest message if they had scrolled up less than 160 pixels. Desktop now
follows updates from the bottom of the timeline with a one-pixel allowance for
layout rounding. Scrolling back to the bottom resumes following.

**Do not reintroduce** a broad bottom threshold that overrides a reader's
scroll position. The workspace smoke case moves 48 pixels above the bottom,
appends a saved reply during transcript polling, and checks that the reader's
position stays put. It then returns to the bottom and checks the next reply.
This fixture covers saved transcript updates in Electron. Verify with
`npm --prefix apps/desktop run build` and
`MANA_DESKTOP_PYTHON="$PWD/venv/bin/python" npm --prefix apps/desktop run test:e2e -- workspace.spec.ts`.

## Provider credentials and models

In **Settings → Models & Providers**, select an inference provider and choose Main,
Coding, and Fast/Tool models from its fetched catalog. Capability and pricing
metadata for the selected models loads in the background. **Refresh models**
reloads the provider catalog and requests a fresh evidence check. A diagnostic
appears next to a selection when its role requires missing or unsupported
capability evidence. Coding and Fast/Tool can inherit the Main model.
Saving the selection updates the shared configuration used by
`mana-agent configure`. The chat composer uses that configuration by default
and supports an explicit provider and model override.

Desktop uses the same `MANA_HOME` configuration, saved base URLs, and provider
credentials as Configure. When a key is already saved, Desktop displays its
status and fetches the catalog with the saved key. Use Desktop Settings to save
or replace a key in the system credential store. A Python-only installation can
install `mana-agent[secure-storage]` to resolve keys from that store. Desktop
reports when a secure system backend is unavailable.

### QwenCloud Token Plan models

In `mana-agent configure`, select **OpenAI-compatible provider** and enter
`https://token-plan.maas.qwencloudapi.com/compatible-mode/v1` with the dedicated
Token Plan key. Select **Test**, choose a Main model and save. In Desktop,
select the same provider and use **Refresh models**. The custom and OpenAI
entries share the `OPENAI_BASE_URL` and `OPENAI_API_KEY` settings.
[QwenCloud setup](https://docs.qwencloud.com/developer-guides/clients-and-developer-tools/other-tools)

Existing OpenRouter configurations with the exact Token Plan base URL also
use the Token Plan catalog. The OpenRouter parser previously labeled bare
records as text and queried extra media endpoints. Configure and runtime
discovery now request the plan's `/models` list. The picker reclassifies
previously cached OpenRouter records, and the Chat Completions adapter
omits OpenRouter's routing parameters for this URL.

The December 24, 2026 catalog contained 25 records with only `id`, `object`,
`created` and `owned_by`. The fetch succeeded, but the agent picker required
`text_generation` and the generic classifier could not identify these text
models. Earlier picker tests used records with explicit output modalities.

The shared catalog and Configure wizard now pass the base URL to descriptor
construction. For this endpoint, the picker recognizes exact documented text
IDs in fresh and cached records that lack a classification. It respects
explicit media capabilities and availability. A new ID needs capability
metadata or a documented classification before it appears. Keep the raw
catalog intact and use only returned IDs. No cache migration is required.
[QwenCloud model capabilities](https://docs.qwencloud.com/token-plan/personal/token-plan-personal-overview)

Runtime discovery previously looked for `custom` or `openai` in models.dev.
The public catalog uses `alibaba-token-plan` for this endpoint. Discovery now
checks the catalog's API URL and exact model ID before importing capability
facts under the selected connection. Picker labels use the same public metadata
when the local copy is less than 24 hours old. Provider facts take precedence.
The picker can show text generation from documented IDs while runtime checks
still require current evidence for the requested operation.

The observed public catalog reported tool calling for 15 of the 17 text IDs.
It lacked entries for `auto` and `decision-model`. Tool calling alone grants
no tool-choice modes. Select the exact upstream ID in model settings to trigger
the background check. [Qwen4-Max specifications](https://docs.qwencloud.com/developer-guides/getting-started/latest-model)

For `deepseek-v4.1-flash`, the cached Token Plan entry reports function
calling, reasoning, image input, a 1M-token context and a 384K-token output
limit. It reports structured output as false, while QwenCloud documents JSON
Schema support. Check `native_structured_output` separately for the configured
connection. Client function calls use Chat Completions. The marketplace's
hosted tools use their listed protocols.
[QwenCloud structured output](https://docs.qwencloud.com/developer-guides/text-generation/structured-output)

Verify with
`venv/bin/python -m pytest -q tests/test_single_provider_model_catalog.py tests/llm/test_discovery_and_probes.py tests/llm/test_registry.py tests/llm/test_providers.py -k qwen_token_plan`.
For the observed catalog, check that the picker offers 17 text models including
`qwen4-max` and excludes `happywan` and `qwen-image-3.0-pro`.

### Incomplete provider and model selection

Selecting a provider in chat and sending with an empty model used to clear the
draft before the sidecar raised `Enter a model ID for the selected provider`.
The free-text composer and Settings fields could also retain a model entered
for an earlier provider. Configure already had provider-scoped discovery, but
the Desktop bridge exposed only preferences and credential status.

The sidecar now exposes the shared catalog for the selected provider, and
Desktop clears old selections on provider changes. The composer preserves
text and attachments until the selected override has a model. Settings saves
all role fields consumed by Configure and the runtime. Model qualification
preserves provider-owned catalog IDs such as `nvidia/nemotron-…` and
`openrouter/auto` through to inference.

**Do not reintroduce** submission of a partial provider and model override,
reuse a catalog response after the selected provider changes, or strip the
upstream namespace from a provider-owned catalog ID.

Verify with `python -m pytest -q tests/runtime tests/test_openrouter_provider.py` and
`npm --prefix apps/desktop run check`. After building Desktop, run
`npm --prefix apps/desktop run test:e2e -- model-selector.spec.ts`. The Electron
test uses a local catalog and fixture credentials saved through Configure.

### Model catalog readiness in Desktop CI

One macOS smoke run did not show the live OpenAI fixture option within five
seconds. Another run of the same commit reached the workspace smoke test with
the model-selector test passing. The failure artifact has no renderer snapshot,
so it does not identify which part of the initial load was slow. The smoke test
now waits for the workspace, for the saved provider to load in Settings, and for
the loopback fixture to receive the authenticated OpenAI request before checking
the live option. The waits are bounded and the credentials and provider-change
assertions still run. [Failed macOS job](https://github.com/manaplatform/mana-agent/actions/runs/46690564412/job/142796485284)

**Do not reintroduce** a single short option assertion as the readiness check
for workspace startup and catalog discovery. Run `npm --prefix apps/desktop run build`
and `MANA_DESKTOP_PYTHON="$PWD/venv/bin/python" npm --prefix apps/desktop run test:e2e -- model-selector.spec.ts`.

### Late provider catalog on Windows

The December 25 Windows smoke test held an authenticated OpenAI catalog request
while switching chat to NVIDIA. NVIDIA loaded, but `model_cache.json` retained
the original OpenAI catalog after the fixture released the response. The job
reported a timeout while polling the cache, leaving the sidecar outcome unknown.
[Failed Windows job](https://github.com/manaplatform/mana-agent/actions/runs/51695263000/job/159803270674)

The cache writer made one atomic replacement attempt. A Windows reader or
scanner holding the file open can deny that replacement and leave the previous
catalog in place. The writer now retries Windows access-denied and sharing
violations with bounded backoff, keeping the previous cache intact until the
replacement succeeds. Writers and invalidation use the existing configuration
lock so another provider cannot write between reading the cache and replacing
it.

**Do not reintroduce** single-attempt atomic model-cache replacement on Windows.
The Python regression simulates a denied replacement. The Desktop smoke test
checks that the held connection is still open, the OpenAI reply reaches the
cache, and the active dropdown keeps its NVIDIA options.

```sh
python -m pytest -q tests/test_tui_user_config.py -k model_cache
npm --prefix apps/desktop run build
npm --prefix apps/desktop run test:e2e -- model-selector.spec.ts
```

## Desktop updates

Settings can check the stable or prerelease channel and download the matching
Desktop installer. Electron Main checks the immutable release and asset digests
through the official GitHub API, verifies the manifest bytes, and verifies the
download before saving it. Run the verified installer to apply the update.
Settings and runtime diagnostics show the independent Desktop version and the
Core version reported by the sidecar.

## Packaged Settings and About smoke tests

In the `v2026.12.02` release run, Desktop smoke failed on macOS and Windows
for both x64 and ARM64. The tests timed out on the Model assignments heading
and on the expected Core version. Both Linux jobs passed. The Models &
Providers title can receive focus while the shared settings request is still
pending. About renders the version rows after the Desktop version and Core
health requests settle. The original release workflow did not upload the
Playwright page context, so the logs cannot distinguish a pending request
from a load error at the assertion deadline.
[Release run](https://github.com/manaplatform/mana-agent/actions/runs/46740647269)

The tests now give the inference provider control and About version rows a
bounded readiness wait. They still check the route focus, responsive layout,
contrast, both exact manifest versions, and live shell theme changes. A
failed native job uploads its Playwright error context when available.

**Do not reintroduce** a check that assumes a visible route title means the
sidecar-backed fields are ready. After building Desktop, run
`npm --prefix apps/desktop run test:e2e -- settings.spec.ts theme.spec.ts`.
Use the [native installer smoke commands](#build-local-standalone-artifacts)
to exercise About against the package manifest on each runner architecture.

## Signed bundle regression

The macOS package must pass strict signature verification before and after
the packaged UI and terminal smoke tests. In the initial release smoke run,
running bundled Python with bytecode caching enabled modified the sealed
application resources. The app verified before that launch and failed strict
verification afterward. Packaged Python entry points now use isolated mode
with `-B`. The native smoke launches both the DMG and ZIP with a clean
application `PATH`, exercises the terminal and sidecar, and verifies the seal
again.

**Do not reintroduce** writes by the private interpreter into the packaged
application resources or rebuild Core from a native matrix job. Use the
[release verification commands](14-release.md#verification) and confirm that
both macOS formats report a valid signature after launch.

In the translated Intel smoke run, the Changes view showed the patch counts
while the lazy Monaco editor was still absent at the default assertion
deadline. The workspace smoke gives the editor a bounded 30-second window
and continues to require the real diff to become visible.

## AppImage sandbox regression

Electron Builder 26 can add a sandbox bypass in the legacy AppImage desktop
entry and the generated launcher. The release build supplies an AppRun that
passes arguments directly to Electron and uses a desktop entry with no sandbox
override. Packaged Linux Desktop rejects an explicit sandbox bypass. The Linux
smoke test checks the extracted launcher and starts the packaged app through
it with sandboxing active. **Do not reintroduce** a fallback that launches
Electron with the sandbox disabled when the host denies user namespaces.

### Live shell shutdown on macOS

The full Desktop smoke sequence could hang after the theme assertions
passed. A process sample showed Electron waiting for node-pty's exit
thread, while the Python workspace guard waited for an interactive zsh
process. The PTY sent its hangup to the guard, which ignored it. Forward
shell shutdown and retain the writer lock until the shell process exits.
The focused Python regression sends the same hangup while the shell owns
the lock and checks that a subsequent writer can acquire it.

**Do not reintroduce** ignoring the PTY host's shutdown signal or
releasing the writer lock while its shell remains running.

```sh
python -m pytest -q tests/runtime/test_desktop_protocol.py -k terminal_guard
npm --prefix apps/desktop run build
npm --prefix apps/desktop run test:e2e
```

### Packaged macOS PTY startup blocked in host device lookup

A macOS 27.2 ARM64 DMG build passed its signature checks. During the local
package smoke, the node-pty 1.1.0 helper stalled in the host device lookup
inside `ttyname`, before it ran Python. Electron was waiting for the helper
to exit. The source Desktop suite passed after the separate Python guard
fix. Keep the package smoke open until the installer launches a working
shell on a clean native runner. Preserve the test and signing checks.
[Upstream helper source](https://github.com/microsoft/node-pty/blob/main/src/unix/spawn-helper.cc)
