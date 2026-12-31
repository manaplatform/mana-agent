# Coding facade cancel on a live event loop

## Ctrl+C left InternalCodingEngine.cancel unawaited

On 2026-12-28, `mana-agent --full-access` printed:

```text
src/mana_agent/coding/facade.py: RuntimeWarning: coroutine 'InternalCodingEngine.cancel' was never awaited
```

The interactive CLI and TUI already run an event loop. Gateway cancellation
calls the synchronous `UnifiedCodingAgentFacade.cancel`. That method created
`engine.cancel(task_id)` and passed it to `asyncio.run()`. `asyncio.run()`
cannot start a second loop on the same thread, so it raised. The bare
`except Exception: pass` swallowed the error and dropped the coroutine.
Python then warned that `InternalCodingEngine.cancel` was never awaited, and
the in-flight coding turn was not cancelled through the engine.

The facade now awaits engine cancel and close through a helper that uses
`asyncio.run()` when no loop is running and a helper thread when a loop is
already live. A failed start closes any coroutine that was never awaited.
`InternalCodingEngine.close` is a no-op that satisfies the coding-engine
protocol used by facade shutdown.

**Do not reintroduce** `asyncio.run(engine.cancel(...))` on the facade cancel
path, or a bare `except` that drops an unawaited engine coroutine.

User-owned check:
`venv/bin/python -m pytest -q tests/test_coding_engine_modes.py -k 'facade_cancel_awaits_internal_engine or engine_cancellation'`.

The agent did not run the tests or replay the live Ctrl+C interrupt.
