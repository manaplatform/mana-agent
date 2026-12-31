# Tool System

## Lazy capabilities and reversible results

In `soft` and `enforce` modes the model starts with `capability_search`,
`capability_load`, `capability_unload`, and `context_read_artifact`, plus tools
explicitly required by the validated route/tool policy. Loading validates the
manifest and existing allow-list; it cannot grant permission or make a mutation
legal. Binding is rebuilt only when the schema revision changes, and idle
non-core schemas are unloaded. `observe` retains prior binding behavior.

Oversized permitted results are normalized and redacted, stored in a
session/repository/workspace-scoped SHA-256 artifact, and replaced with a
deterministic type-aware envelope. Exact bounded offset, line-range, JSON-path,
and search reads remain available; arbitrary paths and cross-session reads are
rejected.

Fleet verification is an orchestration service, not a broad remote-command
tool. CLI and chat inputs compile into typed selection and verification
contracts. Provider execution, argv validation, artifact confinement, and
cleanup remain within the existing execution tool boundary.

## Computer tools

When `[computer_control].enabled` is true, the normal model-selected tool loop
loads narrow `computer_*`, `calendar_*`, `media_*`, `notes_*`, desktop
`browser_*`, and `clipboard_*` contracts. No raw computer-command tool exists.
Every call carries the validated source decision ID; the runtime supplies the
authenticated gateway client identity outside model arguments. High/critical
calls require an exact-action token. See
[`22-computer-control.md`](22-computer-control.md) for the full tool, permission,
risk, and provider contract.

`mana-agent` includes a repository-aware tool system for search, inspection, and
controlled file changes during agent workflows.

## Purpose

The tool system lets the agent gather evidence from the repository before it
acts. It supports codebase search, targeted reads, batch reads/searches, symbol
inspection, file patching, file writing, and verification steps.

## Evidence Flow

1. Search for relevant code or text, using `repo_batch_search` for independent queries.
2. Read the files that contain the evidence, using `repo_batch_read` for multiple files. Supply at least one repository-relative path in `files`.
3. Use symbols or call graphs when structural detail is needed.
4. Apply constrained edits with edit, patch, or `apply_patch_batch` tools.
   `apply_patch` recovers stale context deterministically: re-read → match unique
   anchors → rebuild → bounded retry. Ambiguous locations fail without writing.
5. Run checks to confirm the change, using `run_script_once` for grouped checks.

## Desktop chat and events

Desktop reads canonical workspace sessions under `~/.mana/sessions/<session_id>/`.
The Python sidecar exposes redacted `ExecutionEventHub` activity over the private
Electron bridge. The Desktop uses the same TaskBoard and approval services as
the terminal. Independent API clients can still use the conversation event
WebSocket and its replay cursor.

Desktop repository analysis invokes the same `ProjectAnalyzeService` as the CLI.
See [Desktop development](electron-desktop.md).

## Available Tool Categories

- Search tools: repository text search, grouped text search, and file and symbol search.
- Inspection tools: file listing, file reads, batch file reads, chunked reads,
  symbol lookup, and call graph inspection.
- Change tools: exact string edits, multi-edit batches, Codex-style patch
  application, batch patch application, guarded whole-file writes, file creation,
  and file deletion.
- Validation tools: project verification, single command execution, grouped
  script execution, and git status or diff review.
- Browser tools: model-selected page navigation, DOM and accessibility
  inspection, interaction, screenshots, tabs, uploads, downloads, and isolated
  session cleanup. Sensitive final actions require exact-action confirmation.
- Reporting tools: the in-chat `/analyze` slash command runs the existing
  analysis services (dependency graph, project structure, static checks) and
  writes report artifacts under `.mana/` (`analyze.json`, `analyze.md`,
  `analyze.html`, `analyze.dot`, `analyze.graphml`, `diagram.mmd`). It is
  read-only apart from those artifacts and never calls the model. See
  [src/mana_agent/commands/chat_analyze_command.py](../src/mana_agent/commands/chat_analyze_command.py)
  and [src/mana_agent/commands/analyze_formats.py](../src/mana_agent/commands/analyze_formats.py).

## Tool Use Rules

Native Internal Coding offers the contracts admitted by ToolRunner for the
current assignment. Scoped text search can help locate the owning package.
Structural tools can find a declaration or read a qualified symbol without
loading the surrounding file. Select focused verification against the
current source and bind each exact approval to its check inputs.

- Prefer `repo_batch_search` when searching more than one pattern.
- Prefer `repo_batch_read` when reading more than one file. `files` must list at least one path.
- Prefer `run_script_once` when several safe commands/checks are needed.
- Prefer `apply_patch_batch` for multiple related patches.
- Prefer search before reading broad files.
- Read files before editing them.
- Keep edits focused and traceable.
- Verify changes when the repository supports it.
- Use repository-local tools only for repository work.

## Related Docs

- [Architecture](./08-architecture.md)
- [Agent Behavior](./09-agent-behavior.md)
- [README](../README.md)
- [Browser Automation](./17-browser-automation.md)
