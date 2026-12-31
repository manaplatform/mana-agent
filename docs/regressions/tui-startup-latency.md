# The Mana banner delayed interactive startup

## Symptoms and cause

With a configured profile and a cold or expired model catalog, launching
`mana-agent` could leave the banner on screen for almost a minute. On December 2
and 5, 2026, the local logs showed 64.83 and 50.87 seconds respectively between
workspace preparation and the resolved runtime-model log. A cold-cache terminal
probe reached its 88-second cutoff inside provider catalog discovery. Three
cached launches on the same Mac accepted input in 1.68–1.77 seconds.

The CLI constructed the full chat gateway before mounting Textual. The routing
authority waited for every configured provider's catalog refresh. The timeout
applied to individual HTTP requests, which could include catalog pages and
model detail requests. Fresh setup had a separate block. The configuration
screen ran `gh auth status` while composing a hidden tab. A controlled
comparison showed a five-second subprocess wait on that path.

Chat-service startup also depends on execution recovery. Gateway construction
shares one supervisor across Fleet and the lane coordinator, runs initialization
recovery once per process and store, and looks up escrow results through the
identity index. See [chat startup recovery](chat-startup-recovery.md).

## Startup contract

- Interactive chat mounts and focuses the composer using local settings.
  A new chat starts its gateway on the first runtime-dependent action. An
  explicitly resumed chat restores the recent transcript and reattaches its
  session after the first frame. Sending that first message clears the
  composer, shows the sent message in the transcript, and paints chat-service
  startup under it. The pending message and its attachments stay available
  until the gateway accepts them. A preparation error keeps the sent message
  visible for `/retry`. Escape restores the draft to the composer and quit
  stops a pending handoff.
- Initializing the TUI never depends on provider connectivity. Chat launch
  starts a background public models.dev catalog read that first-turn refresh
  can join. On-demand metadata refresh shares work for the same authenticated
  connection and requested model set. It requests details for those models,
  uses a twenty-second total deadline, and preserves existing capability
  checks and cache expiry. Expired catalog evidence stays stale until that
  refresh succeeds. The coding engine starts on demand, and repository
  preparation for coding remains in the existing gateway execution path.
- Setup queries GitHub CLI status when the GitHub tab opens. It can leave the
  tab while the check runs, and closing setup cancels the subprocess.

**Do not reintroduce** a network request, repository scan, or optional
integration check that the Textual startup screen must await. Keep a submitted
draft and its attachments until the initialized gateway can accept them.
Do not leave that submitted draft in the composer, and do not hide the sent
message until chat services finish starting. Do not treat an expired public
catalog as current capability evidence, and do not make composer readiness
wait for the background catalog warmup.

## Gateway and setup regression fixtures

The full suite exposed three fixture failures during startup checks. The
lane-budget test set a cost ceiling while relying on a default model profile
with unknown prices. The routing guard rejected the model before the lane
budget could be checked. The fixture now supplies explicit test prices and
token limits so the assertion reaches the lane contract.

The session test counted calls to the workspace service's compatibility
factory. Normal chat opening saves through a different entry point, so the
test now compares persisted session IDs after opening a chat and after each
turn. The GitHub timeout test now simulates the async process used by setup
and checks that setup reports the unavailable status, kills the process, and
awaits its exit.

**Do not reintroduce** reliance on catalog prices in the budget fixture,
session factory call counts as a proxy for persisted sessions, or synchronous
GitHub CLI probes in setup.

## Verification

The focused fixture checks are:

```sh
venv/bin/python -m pytest -q \
  tests/gateway/test_chat_gateway.py::test_gateway_keeps_task_policy_when_lane_has_no_explicit_cap \
  tests/gateway/test_chat_gateway.py::test_gateway_does_not_create_sessions_per_message \
  tests/test_memory_architecture.py::test_configuration_tui_survives_github_status_timeout
```

## Chat setup failed while saving the session

On 2026-12-30, the interactive launcher started normally and showed
`Chat setup failed` after first submission. The daily log stopped at
`Chat command started` because the deferred startup handler swallowed the
exception. An isolated reproduction reached settings initialization, then
raised an `ImportError` in `session_write_fence` while saving the session.

The execution-store reentrancy change had removed
`_thread_lock_for_store_path`. Both session persistence and the
non-session activity journal still imported it. Both paths now use the
shared reentrant file fence. Session tombstones and cross-process exclusion
continue to use their existing lock paths. Startup logs now record the
last completed stage, exception type, and source location without raw
exception messages.

Do not reintroduce separate file-lock acquisition for a session or journal
on a path already held by the same thread. When changing lock helpers,
exercise deferred session creation and both durable journal paths.

```sh
venv/bin/python -m pytest -q tests/test_tui_startup.py tests/test_activity_stream.py tests/execution_supervisor/test_escrow_index.py
```

## Startup checks and measurements

Run the targeted checks:

```sh
venv/bin/python -m pytest -q tests/test_tui_startup.py tests/test_chat_first_configuration.py tests/test_tui_auto_chat_tool_events.py tests/test_codex_tui_lifecycle.py tests/llm/test_discovery_and_probes.py tests/llm/test_engine.py tests/llm/test_registry.py tests/test_package_version.py
```

The catalog-warmup checks are:

```sh
venv/bin/python -m pytest -q tests/test_tui_startup.py tests/llm/test_discovery_and_probes.py tests/llm/test_engine.py tests/llm/test_registry.py -k 'terminal_entry_opens_tui or warm_public_catalog or expired_public_catalog or metadata_refresh_has_a_total_deadline or luna_entry_route_refreshes or capability_cache_is_written'
```

Run `MANA_STARTUP_TIMING=1 venv/bin/mana-agent` in a terminal, and repeat
using the unpacked portable launcher. Open a configured scratch profile with
its normal model cache, then repeat with a copied configuration and empty
cache. Leave the original profile and credentials in place. Measure process
launch to first displayed frame and to the first visible character separately.
Before sending input, the local timing log should contain `composer_ready`
and `first_frame` followed by `first_input` when a character is typed.
Gateway and metadata timing should appear only after a runtime-dependent
submission. Startup timing contains stage names, status, launch ID, and
elapsed milliseconds.

Repeat using a fresh `MANA_HOME` to check setup. Then test a configured
offline profile, submit while preparation is pending, and cancel. Confirm the
terminal stays responsive, the composer clears on send, the sent message and
startup line appear in the transcript, the draft survives cancellation, and
no turn runs after cancelling. Target median usable input under one second warm and two
seconds cold on the reference Mac, plus a setup screen under two seconds.

## Local measurements

Five launches per condition on macOS ARM64 with provider connections blocked
gave these medians in seconds:

| Launcher | Warm frame / input | Cold model cache frame / input | First-time setup frame |
| --- | ---: | ---: | ---: |
| Installed wheel | 0.75 / 0.77 | 0.71 / 0.73 | 0.80 |
| Portable archive | 0.66 / 0.68 | 0.66 / 0.68 | 0.76 |

The first launch from each of three freshly extracted portable copies took
2.60–3.31 seconds to accept input. A separate import profile put the first
CLI import at 1.92 seconds and its repeat at 0.59 seconds. The first
extraction also incurred process startup time before the CLI's monotonic
timer started. The two-second target remains open for a freshly unpacked
portable archive. A stalled catalog was cancelled in about 0.17 seconds in
the portable terminal probe, with the draft preserved. Linux and Windows
timings remain unverified.

### Python 3.15 setup and operation rendering

The [Part 3 Linux Python 3.15 rerun](https://github.com/manaplatform/mana-agent/actions/runs/47651768964/job/146089208035)
passed with both updated fixtures and the optional grammar tests. The
[Part 4 integration report](../coding-intelligence-part4.md) records launch
probes and candidate verification separately.

The feature-branch CI run at `9d137584` reported two TUI test failures in the
Ubuntu Python 3.15 job. The operation-row test queried the widget after a
fixed pause even though the panel schedules rendering and mounts the row
asynchronously. The GitHub setup test attempted to switch tabs while the
provider field's startup focus could still select its tab.

The fixtures now wait for the mounted operation rows and the corresponding
rendered status. The setup test settles startup and clicks the GitHub and
Overview tabs in a viewport that keeps both visible. The original checks
for row identity, expansion, deferred GitHub status, and worker cancellation
remain in place.

**Do not reintroduce** a fixed render delay as proof that an operation row is
mounted, or test tab activation while startup focus is still pending.

```bash
venv/bin/python -m pytest -q tests/test_execution_trace.py tests/test_tui_startup.py
```
