# Testing

The deterministic Fleet smoke suite is `python -m pytest tests/fleet -q`. It
uses fake/local providers and temporary Git repositories; it requires no public
network, cloud account, or remote host. CI runs the project on Ubuntu with
Python 3.10 through 3.15, plus Windows and macOS with Python 3.12.

The Ubuntu Python 3.15 job installs `libxml2-dev` and `libxslt1-dev` before pip
resolves dependencies. When `python-docx` selected `lxml` 6.2.1 without a
compatible wheel, installation failed before tests could start because the
runner lacked these headers. The job now supplies them when pip selects the
source distribution. [Failed install](https://github.com/manaplatform/mana-agent/actions/runs/46303571512/job/141473737238),
[lxml build requirements](https://lxml.de/installation.html)

**Do not reintroduce** a Python 3.15 install job that assumes a compatible
`lxml` wheel is available on every release. Verify in the Ubuntu Python 3.15
job or run `python -m pip install --no-binary=lxml ".[dev]" build twine`
with Python 3.15 after installing the headers. The updated job has yet to run.

`mana-agent` should be tested at the unit, integration, and smoke-test levels
so repository changes can be validated with confidence.

## Test Layers

- Unit tests for small functions and helpers.
- Integration tests for command flows, services, and repository interactions.
- Smoke checks for CLI commands and end-to-end verification.

## Testing Goals

- catch regressions early,
- verify behavior after edits,
- protect repository-specific workflows,
- document assumptions with repeatable checks.

## Expectations

- Add or update tests when behavior changes.
- Keep tests focused on observable outcomes.
- Prefer deterministic fixtures for repository workflows.
- Run the narrowest useful verification first, then expand if needed.
- Report any skipped checks and why they were skipped.

## Coding workspace fixtures

Coding backend tests should import `WorkspaceContext` from
`mana_agent.coding.models` and provide both `repository_path` and
`worktree_path`. Tests that intentionally use the same temporary directory for
both paths must opt into `sandbox="readOnly"` (or explicitly authorize the
in-place write workflow); do not rely on a nonexistent `mana_agent.coding.workspace`
module or omit the repository path. This preserves the workspace isolation
contract while keeping fixtures aligned with the production model.

## Async tests and dispatcher path handling

The approval/TUI regression tests keep async coverage independent of an optional
pytest async plugin: async application methods are invoked from ordinary test
functions with `anyio.run` or `asyncio.run`. Do not mark a test with
`pytest.mark.asyncio` unless `pytest-asyncio` is declared and installed for the
test environment. The `ToolExecutionDispatcher` also uses the explicit
`FilePath` alias for path construction so a function-local `Path` import cannot
shadow the filesystem path type and trigger `UnboundLocalError` during initialization.

**Do not reintroduce:** keep dispatcher path references unshadowable and keep
async tests compatible with the dependencies declared by the project.

The live-steering TUI integration tests previously used `pytest.mark.asyncio`
without declaring the plugin in the `dev` extra installed by CI. A clean CI
environment therefore reported an unknown marker and could not execute the two
coroutines. The tests now use synchronous pytest entry points that run their
unchanged async scenarios with `asyncio.run`; no runtime or dependency change
is required. Do not reintroduce async test markers without installing their
plugin in the test environment. User-owned verification (not run by the agent):
`python -m pytest tests/execution/test_live_steering_integration.py -q`.

## Concurrent TUI Markdown at startup

The full Ubuntu Python 3.12 suite failed when the `/models` modal test rendered
an earlier test's process-global transcript. Textual parsed the mounted
Markdown widgets on workers. With a cold `mdurl` cache, one worker could read
the shared lookup table before another finished populating it, raising
`IndexError` while normalizing a link such as `other.py`. A single isolated
widget or a warm cache can miss the race.

`ManaMarkdown` initializes the encoder and decoder through MarkdownIt's public
URL methods before widgets queue worker parses. The modal test uses a fresh
`ChatHistory`, and a cold-cache test mounts several transcript messages with
links and checks that both lookup tables were initialized before worker use.

A later Windows Python 3.12 run observed zero Markdown paragraphs immediately
after `pilot.pause()`. `ChatLog` replays the transcript after a refresh and
Textual mounts the parsed Markdown blocks asynchronously. The test now uses
the shared widget readiness fixture to wait for all three laid-out paragraphs
before checking both cold-cache tables. The guarded lookups still reject first
use from a worker thread. [Windows CI failure](https://github.com/manaplatform/mana-agent/actions/runs/46690564412/job/142796485469)

**Do not reintroduce** worker-side initialization of the shared Markdown URL
caches, process-global history in the isolated modal test, or a single idle
pause as a substitute for mounted Markdown paragraphs. Verify with
`python -m pytest -q tests/test_chat_first_configuration.py -k warms_markdown_url_caches`
and run `python -m pytest -q` on Windows and Ubuntu with Python 3.12 to check
the full CI cases.

## Browser Integration

Browser integration coverage runs against a deterministic local HTTP server,
not a public website. Install Chromium to enable it:

```bash
python -m playwright install chromium
python -m pytest tests/integration/test_browser_playwright.py -q
```

The integration module skips cleanly when Playwright or Chromium is absent.

## Related Docs

- [Error Handling](./10-error-handling.md)
- [Logging](./11-logging.md)
- [Tool System](./13-tool-system.md)
