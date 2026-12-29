# False "Shared settings changed" error after switching providers

## Symptom and reproduction

In the configuration TUI, switching the inference provider (for example from
OpenAI or an OpenAI-compatible provider to xAI), choosing a Main model, and
pressing **Save** failed with:

> Configuration not saved. Shared settings changed. Reload configuration before saving.

No other process had edited the settings, and reloading did not help because
the next switch failed the same way. The switch should have saved.

## Root cause

`ConfigurationDraft.load()` and the refresh at the end of
`ConfigurationDraft.save()` in `src/mana_agent/config/session.py` copied
settings with `dict(...)`. That shallow copy left `original` and `values`
sharing the same nested tables and lists. When a table was absent from
`config.toml`, it was also shared with `DEFAULT_USER_CONFIG`.

On a provider change, `ManaConfigurationApp.on_select_changed()` clears the
previous provider's `media` and `live` models in place. Those edits also
changed `original`. `save()` then passed the altered `original` as `expected`
to `save_effective_user_config()`, which compared it with the untouched
settings on disk and reported a conflict. An in-place edit that validation
left unchanged would instead have been skipped silently.

The existing provider-switch test built `original` and `values` from separate
literals and never saved, and the existing xAI save test bypassed the TUI.

## Permanent fix and regression prevention

`ConfigurationDraft` now keeps an independent deep copy as `original` when it
is constructed, loaded, and refreshed after a save. Loaded `values` are also
detached from `DEFAULT_USER_CONFIG`. The conflict check itself is unchanged,
so a real concurrent edit to the same setting is still rejected. The stored
configuration format is unchanged and needs no migration.

Regression tests cover in-place nested edits before and after a save,
directly constructed drafts, a genuine concurrent conflict, and the full TUI
flow that switches to xAI and saves.

**Do not reintroduce:** Do not build `ConfigurationDraft.original` and
`values` with a shallow copy or share nested objects between them. `original`
must remain the snapshot loaded from storage, and the `expected` conflict
check must stay enabled.

## Verification

This fix is unverified until the user runs:

```sh
venv/bin/python -m pytest -q tests/test_configuration_session.py tests/test_xai_provider.py::test_configuration_app_saves_switch_to_xai
```
