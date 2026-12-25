# Chat turns waited on cleanup and hid the reply until the end

## Symptoms and cause

On 2026-12-18, sending `ping` in interactive chat still took about ten seconds
after the composer was ready. Session events for that turn show about two
seconds of local work, a 5.5-second routing model call, and a 2.0-second
conversation model call. The TUI did not show the reply until both model calls
finished.

Two local costs sat on the message path:

- Every TUI and CLI turn ran a full workspace retention pass before routing.
  Desktop already moved that cleanup onto a throttled background thread.
- A first conversation turn still bound `conversation_context_read` even when
  there was no prior history to retrieve. Conversation streaming also stayed
  off whenever any context tool was bound, and the TUI never forwarded
  provider answer deltas.

The routing and conversation model calls remain model-directed. Expired
capability evidence is still not treated as current, and streaming stays off
unless the selected model has verified `streaming` support.

## Permanent fix

- Gateway turns schedule retention in the background and reuse Desktop's
  fifteen-minute throttle. The turn does not wait for cleanup to finish.
- First-turn conversation omits `conversation_context_read` when there is no
  prior dialogue and no truncated-history retrieval requirement.
- Conversation streams provider text deltas when streaming is verified, and
  when context tools are bound it also requires verified `tool_call_streaming`.
- The TUI forwards those deltas into the live assistant reply.

## Background retention deleted a newly registered repository

On 2026-12-19, Ubuntu Python 3.10 CI failed
`tests/gateway/test_entry_routing.py::test_browser_capability_manifest_uses_live_runtime_status`
with `FileNotFoundError` for
`~/.mana/repositories/<id>/repository.json` while constructing the chat
gateway.

Gateway turns now start retention on a background thread. That pass listed
known repositories, later listed repository directories, and deleted any
directory whose id was missing from the earlier snapshot. A checkout
registered between those two listings lost its `repository.json`. The next
TaskBoard open then failed while resolving the workspace for that repository.

Orphan cleanup now refreshes the live repository records after listing
directories and keeps every directory that still contains `repository.json`.
Directories with no record can still be pruned.

**Do not reintroduce** orphan deletion based only on a repository listing
taken before the directory scan.

```sh
venv/bin/python -m pytest -q tests/test_workspace_retention.py tests/gateway/test_entry_routing.py::test_browser_capability_manifest_uses_live_runtime_status tests/gateway/test_entry_routing.py::test_direct_url_is_a_browser_signal_and_executes_only_browser
```

## Do not reintroduce

Do not run a blocking workspace retention pass on the interactive message
path. Do not bind an empty-history conversation lookup on a first turn. Do
not treat unknown streaming evidence as permission to stream.

## User-owned verification

```sh
venv/bin/python -m pytest -q tests/gateway/test_chat_gateway.py tests/runtime/test_desktop_settings_and_stream.py -k 'first_conversation_turn_omits_empty_history_lookup or followup_conversation_keeps_history_lookup or gateway_retention_does_not_block_the_turn or conversation_publishes_provider_assistant_deltas or conversation_streams_when_context_tools or conversation_does_not_stream_without_verified_support'
```

Restart chat, send `ping`, and confirm the turn is no longer delayed by
workspace cleanup. If the selected model has verified streaming support, reply
tokens should appear before the turn finishes. The agent did not run these
checks.
