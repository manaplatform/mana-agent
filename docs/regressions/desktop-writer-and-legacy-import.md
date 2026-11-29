# Desktop writer ownership and legacy import

Gateway turns can originate from separate local processes. An in-process lock
cannot protect a shared checkout from a turn admitted by a different process.
The gateway now acquires an OS lock identified by the checkout's canonical
directory or Git common directory before admitting a turn. Project reads can
continue through the existing stores. The lock is reentrant only in the
originating execution context and releases when its file handle closes.

The original conversation importer removed a pre-existing destination when its
migration receipt was absent. An interruption between writing the session and
writing the receipt could therefore erase newer session work on retry. The
importer now resumes against the same destination, preserves source files,
copies in-scope attachments and public activity, and writes the receipt after
the import. Legacy data with missing source files stays in its original store.

**Do not reintroduce** process-local admission as the sole guard for shared
checkout writes, or destination deletion as recovery for a missing receipt.
Continue using the supervisor's attempt fencing for work that can outlive its
originating process.

The Desktop inspector reads the durable supervisor record to report execution
state, attempts, usage, and verification. The local test records a finished
execution plus records attached to another session and another project. It
checks that the visible projection excludes private lease and result fields and
does not disclose either unrelated record.

**Do not reintroduce** renderer-side execution state inferred from activity
or a raw supervisor or TaskBoard record on the IPC bridge.

```sh
python -m pytest -q tests/runtime/test_desktop_protocol.py tests/runtime/test_legacy_import.py
```
