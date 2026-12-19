# Adaptive planning and scheduling

## Confirmed predecessor gaps

The P1-E0 coding scheduler built a turn-local DAG from the current tool-call
group. Commands, unknown tools, and verification claimed repository-wide
scope. ToolRunner already classified some shell invocations as read-only for
approval, but the scheduler still serialized those commands as execute
operations. Ready work launched in FIFO order. A failed operation skipped
success-dependents and left independent siblings running, then discarded the
graph. Recovery reused executed-operation fingerprints and blocked mutating
replay, but it did not restore a validated scheduling ledger. The executor
read cache was keyed only by tool name and arguments and had no capacity
bound. Production reads were already versioned by the dispatcher cache.

Unknown shell, Git, and verification serialization was conservative and
correct. The exclusive ToolRunner workspace lock for non-read-only repository
work also remains in force.

## Permanent fix

Policy `p1-e1-v1` extends `DependencyGraph` and `ParallelToolExecutor`. Edges
carry type and provenance. Host-proven read-only commands may overlap
independent reads. Local repair preserves current completed receipts and does
not invent replacement operations. Checkpoints store an assignment-scoped
scheduling ledger. Cache keys include workspace and task identity and the
cache is capacity-bounded.

**Do not reintroduce** command-name independence, dropped `depends_on` edges,
automatic replay of uncertain mutations, or a second scheduler beside the
existing DAG, lane coordinator, and supervisor.

User verification:

```sh
venv/bin/python -m pytest -q tests/test_parallel_tool_scheduler.py
venv/bin/python scripts/benchmark_adaptive_scheduling.py --split calibration --output /tmp/p1-e1-calibration
venv/bin/python scripts/benchmark_adaptive_scheduling.py --split held-out --output /tmp/p1-e1-held-out
```
