# Desktop writer ownership and legacy import

Gateway turns can originate from separate local processes. The checkout
writer uses OS locks for the canonical directory and Git common directory.
The locks are reentrant in the originating execution context and release
when the handles close.

Desktop previously acquired the writer in the sidecar before opening the
gateway. An existing writer therefore rejected the entire message before
model routing. The renderer and Electron main process also kept a single
active run per window. Desktop now reserves the session across processes,
routes ordinary turns concurrently, and queues protected dispatch in ready
order within the sidecar. It rechecks the session under the acquired writer.
Other frontends retain their existing full-turn checkout guard. Sidecar
protocol 2 adds scoped activity messages with journal replay for missed events.
Repository inspection uses staged index entries for its routing fingerprint.
The previous `git write-tree` fingerprint could write Git objects, so moving
that inspection ahead of the writer would have allowed a checkout mutation.

Session removal uses the shared deletion service and an external tombstone.
Message, session-record, and activity writers check the tombstone under a
short cross-process write lock. This covers late publishers whose in-memory
state predates the deletion.

The original conversation importer removed a pre-existing destination when its
migration receipt was absent. An interruption between writing the session and
writing the receipt could therefore erase newer session work on retry. The
importer now resumes against the same destination, preserves source files,
copies in-scope attachments and public activity, and writes the receipt after
the import. Legacy data with missing source files stays in its original store.

**Do not reintroduce** process-local admission as the sole guard for shared
checkout writes, or destination deletion as recovery for a missing receipt.
Keep queued checkout work cancellable and reject late writes to a deleted
session even when the publisher still has an earlier copy of the record.
Keep Git inventory side-effect-free while building a routing request.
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
