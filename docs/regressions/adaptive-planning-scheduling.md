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

## Stabilization after CI run 51649362936

The Core matrix failed the same 12 test cases on all eight jobs. The approval
fixture attempted to reuse a lease cleared by durable human suspension. The
supervisor's generic resume method also allowed a queued worker to replace a
cleared lease using an arbitrary token. The method now verifies an existing
live lease. A durable inbox response queues the branch for a new lease.
ToolRunner validates the lease on duplicate results as well as new calls.

The usage-estimate fixture declared a pytest project and returned a passing
script result with no test coverage. P1-E0 correctly rejected that result.
The fixture now supplies the required test file and a verbose receipt. The
gateway checks that verification receipts identify settled operations for the
same child assignment and applies current input fingerprints and required scope.
The recovery fixture now expects opportunistic investigation to remain available,
the discovery spy accepts and checks the deadline, and the read-only workflow
reports a configured-but-forbidden tool as an authorization error.

Earlier scheduling reuse treated absent bindings as wildcards and marked a node
complete before prerequisites were settled. Reuse now requires exact scoped
operation and source identities and the current workspace and ToolRunner grant.
Local repair follows failed success edges at runtime. The retry regression
exercises the real gateway, TaskBoard and supervisor, including a failed read,
an unexecuted success-dependent read, a completed ordering-only successor, and
a resumed verification check under a different attempt.
