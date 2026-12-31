"""Explicitly user-run regression coverage for the deterministic execution gate."""
from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
import json
from pathlib import Path
import subprocess
import sys
import threading

import pytest
from mana_agent.coding.models import WorkspaceContext
from mana_agent.coding.programmatic import ToolExecutionDispatcher
from mana_agent.execution_supervisor.config import ExecutionSupervisorConfig
from mana_agent.execution_supervisor.models import (
    ActionRequestState, CompletionContract, CompletionContractType, ExecutionState,
)
from mana_agent.execution_supervisor.supervisor import ExecutionSupervisor
from mana_agent.multi_agent.agents.tool_runner_agent import (
    ExecutionAuthorityError, ToolRunnerAgent, bind_tool_authority,
)
from mana_agent.multi_agent.core.types import AgentRole
from mana_agent.multi_agent.registry.agent_registry import AgentRegistry
from mana_agent.multi_agent.tools.operation_policy import OperationPolicy
from mana_agent.services.activity_context import ActivityContext, activity_scope
from mana_agent.utils.process_stream import run_streaming_process


def make_runner(root, *, effect="read_only", sandbox="workspaceWrite", cancel=lambda: False):
    registry = AgentRegistry()
    owner = registry.find_by_role(AgentRole.CODING)
    authority = bind_tool_authority(registry=registry, actor_id=owner.agent_id, task_id="task-test",
        workspace=WorkspaceContext(repository_path=root, worktree_path=root, allow_in_place_write=True, sandbox=sandbox),
        policies={"selected": OperationPolicy("repository_read" if effect == "read_only" else "repository_write", effect)},
        schemas={"selected": {"type": "object"}}, cancel=cancel)
    return ToolRunnerAgent(authority)


def invoke(runner, arguments, callback, identity="call-one"):
    request = runner.request("selected", arguments, call_id=identity, decision_id="decision-one")
    return runner.execute(request, callback)


def test_unbound_dispatcher_cannot_execute(tmp_path):
    dispatcher = ToolExecutionDispatcher(repo_root=tmp_path)
    result = dispatcher.dispatch("write_file", {"path": "file.py", "content": "x"})
    assert result["error_code"] == "EXECUTION_AUTHORITY_REQUIRED"
    assert not (tmp_path / "file.py").exists()


@pytest.mark.parametrize("role", [AgentRole.MAIN, AgentRole.HEAD_DECISION, AgentRole.VERIFIER])
def test_wrong_level_cannot_bind_repository_tools(tmp_path, role):
    registry = AgentRegistry()
    with pytest.raises(ExecutionAuthorityError):
        bind_tool_authority(registry=registry, actor_id=registry.find_by_role(role).agent_id,
            task_id="task", workspace=WorkspaceContext(repository_path=tmp_path, worktree_path=tmp_path, allow_in_place_write=True),
            policies={"read": OperationPolicy("repository_read", "read_only")}, schemas={})


@pytest.mark.parametrize("field,value", [
    ("task_id", "foreign-task"), ("agent_id", "agent_tool_worker_forged"),
    ("requested_by_agent_id", "main"), ("authorization_scope", "approved"),
    ("attempt_id", "retired"), ("attempt_generation", 99), ("workspace_root", "/outside"),
    ("root_task_id", "foreign-root"), ("execution_id", "foreign-execution"), ("cancellation_id", "foreign-cancel"),
])
def test_forged_requests_fail_before_calling_implementation(tmp_path, field, value):
    runner = make_runner(tmp_path)
    request = runner.request("selected", {}, call_id="one", decision_id="decision")
    called = []
    with pytest.raises(ExecutionAuthorityError):
        runner.execute(request.model_copy(update={field: value}), lambda args: called.append(args))
    assert not called


def test_duplicate_delivery_is_single_execution_even_when_concurrent(tmp_path):
    runner = make_runner(tmp_path)
    calls = []
    def execute(args):
        calls.append(args)
        return {"ok": True, "content": "observed"}
    with ThreadPoolExecutor(max_workers=4) as pool:
        results = list(pool.map(lambda _: invoke(runner, {}, execute), range(4)))
    assert len(calls) == 1
    assert all(result.result["content"] == "observed" for result in results)
    with pytest.raises(ExecutionAuthorityError):
        invoke(runner, {"different": True}, execute)


def test_schema_and_readonly_scope_are_enforced(tmp_path):
    runner = make_runner(tmp_path, effect="mutation", sandbox="readOnly")
    with pytest.raises(ExecutionAuthorityError):
        invoke(runner, {}, lambda args: {"ok": True})
    dispatcher = ToolExecutionDispatcher.for_coding_task(repo_root=tmp_path, task_id="typed")
    result = dispatcher.dispatch("read_file", {"path": 12})
    assert result["error_code"] == "EXECUTION_AUTHORITY_REJECTED"


def test_mutation_diff_uses_immediate_dirty_baseline(tmp_path):
    target = tmp_path / "dirty.py"
    target.write_text("preexisting user work\nold\n")
    runner = make_runner(tmp_path, effect="mutation")
    def edit(args):
        target.write_text("preexisting user work\nnew\n")
        return {"ok": True}
    result = invoke(runner, {"path": "dirty.py"}, edit)
    mutation = result.mutations[0]
    assert "-old" in mutation.diff and "+new" in mutation.diff
    assert "+preexisting user work" not in mutation.diff
    assert mutation.added_lines == mutation.removed_lines == 1


def test_partial_failure_preserves_real_changes_and_rename_evidence(tmp_path):
    (tmp_path / "src").mkdir()
    (tmp_path / "old.txt").write_text("content\n")
    runner = make_runner(tmp_path, effect="mutation")
    def partial(args):
        (tmp_path / "old.txt").rename(tmp_path / "src" / "new.txt")
        return {"ok": False, "error": "second operation failed"}
    result = invoke(runner, {"moves": [{"source": "old.txt", "destination": "src/new.txt"}]}, partial)
    assert result.status == "failed"
    assert len(result.mutations) == 1
    assert result.mutations[0].operation == "move"
    assert result.mutations[0].old_path == "old.txt"
    assert result.mutations[0].path == "src/new.txt"
    assert result.mutations[0].status == "partial"


def test_failed_noop_and_rollback_do_not_fabricate_changes(tmp_path):
    path = tmp_path / "same.txt"
    path.write_text("original")
    runner = make_runner(tmp_path, effect="mutation")
    def rolled_back(args):
        path.write_text("temporary")
        path.write_text("original")
        return {"ok": False, "rollback_performed": True}
    result = invoke(runner, {"path": "same.txt"}, rolled_back)
    assert result.status == "failed" and not result.mutations


@pytest.fixture
def supervised_tools(tmp_path, monkeypatch):
    monkeypatch.setenv("MANA_HOME", str(tmp_path / "mana"))
    root = tmp_path / "repo"
    root.mkdir()
    (root / "app.py").write_text("original\n", encoding="utf-8")
    registry = AgentRegistry()
    owner = registry.find_by_role(AgentRole.CODING)
    supervisor = ExecutionSupervisor(ExecutionSupervisorConfig(
        root=tmp_path / "execution", startup_recovery=False,
    ))

    def start_task(parent_id=None):
        task = supervisor.create_task(
            parent_task_id=parent_id, workspace_path=root,
            completion_contract=[CompletionContract(
                contract_type=CompletionContractType.FILE_EXISTS, path="app.py",
            )],
        )
        supervisor.queue(task.task_id)
        leased, token = supervisor.acquire_lease(task.task_id, owner=owner.agent_id)
        supervisor.start(task.task_id, attempt_id=leased.attempt_id, lease_token=token)
        return ActivityContext(
            conversation_id="chat", execution_id="turn", task_id=task.task_id,
            root_task_id=task.root_task_id, parent_task_id=parent_id or "",
            attempt_id=leased.attempt_id, attempt_generation=leased.attempt_generation,
            lease_token=token, supervisor=supervisor, execution_registry=registry,
        )

    parent = start_task()
    return root, supervisor, parent, start_task(parent.task_id)


@pytest.mark.parametrize("case", ["allowed", "paged", "fragmented", "truncated", "changed",
                                 "denied", "foreign", "joined", "revoked_join", "joined_journal", "joined_symbol",
                                 "joined_retired"])
def test_durable_native_job_and_scoped_sibling_observation(supervised_tools, monkeypatch, case):
    from mana_agent.coding.runtime_observations import NativeObservationInbox
    from mana_agent.multi_agent.communication.broadcast import BroadcastScope, hub_for
    from mana_agent.multi_agent.taskboard.taskboard import TaskBoard
    from mana_agent.repository_evidence.service import EvidenceConflict
    from mana_agent.repository_evidence.tool_queue import ToolQueueStore

    root, supervisor, parent, producer = supervised_tools
    board = TaskBoard(root)
    registry = producer.execution_registry
    owner = registry.find_by_role(AgentRole.CODING)
    recipient = registry.create_subagent(AgentRole.CODING, owner.parent_agent_id, list(owner.capabilities))
    board.create_task(task_id=parent.task_id, title="Mission", owner_agent_id=owner.agent_id)
    board.create_child_task(parent.task_id, task_id=producer.task_id, title="Producer", owner_agent_id=owner.agent_id)
    receiver_task = supervisor.create_task(parent_task_id=parent.task_id, workspace_path=root)
    supervisor.queue(receiver_task.task_id)
    claimed, lease = supervisor.acquire_lease(receiver_task.task_id, owner=recipient.agent_id)
    supervisor.start(receiver_task.task_id, attempt_id=claimed.attempt_id, lease_token=lease)
    board.create_child_task(parent.task_id, task_id=receiver_task.task_id, title="Receiver",
                            owner_agent_id=recipient.agent_id)
    hub = hub_for(root, db=board.store.db)
    store = ToolQueueStore(board.store.db)
    common = {"taskboard": board, "repository_id": board.store.repository_id, "broadcast_hub": hub}
    producer = replace(producer, **common)
    receiver = replace(producer, task_id=receiver_task.task_id, attempt_id=claimed.attempt_id,
                       attempt_generation=claimed.attempt_generation, lease_token=lease,
                       root_task_id="unrelated" if case == "foreign" else parent.root_task_id)

    def dispatcher_for(context, agent):
        dispatcher = ToolExecutionDispatcher(repo_root=root, task_id=context.task_id)
        dispatcher.bind_runtime(registry=registry, actor_id=agent.agent_id, task_id=context.task_id, taskboard=board)
        return dispatcher

    marker = "UNIQUE_NATIVE_BROADCAST_OBSERVATION"
    (root / "app.py").write_text(f"VALUE = '{marker}'\n")
    if case in {"fragmented", "truncated"}:
        from mana_agent.multi_agent.agents.tool_runner_agent import RunningOperation

        retain = RunningOperation.retain

        def retain_result(operation, channel, data):
            if channel != "result":
                return retain(operation, channel, data)
            retain(operation, channel, data[:64])
            if case == "fragmented":
                retain(operation, channel, data[64:])
            else:
                operation.omitted_bytes += len(data[64:].encode())
                operation.trace_complete = False

        monkeypatch.setattr(RunningOperation, "retain", retain_result)
    if case in {"joined", "revoked_join", "joined_journal", "joined_symbol", "joined_retired"}:
        from mana_agent.coding.scheduler import NativeToolWorkers
        from mana_agent.tool_runtime.gateway import schedule_admitted

        workers = NativeToolWorkers(2)
        follower_workers = NativeToolWorkers(2) if case == "joined_journal" else workers
        started, release = threading.Event(), threading.Event()
        physical = []
        name = "read_symbol" if case == "joined_symbol" else "read_file"
        arguments = {"path": "app.py", **({"symbol": "VALUE"} if case == "joined_symbol" else {})}

        def source(args):
            physical.append(args["path"])
            started.set()
            assert release.wait(5)
            return {"ok": True, "content": (root / args["path"]).read_text()}

        def submit(context, actor, call_id):
            with activity_scope(context):
                runner = dispatcher_for(context, actor).runner
                if case == "revoked_join" and call_id == "consumer-read":
                    consume = runner.consume_joined_read

                    def revoke_before_read(request, producer_key, **options):
                        board.update_task(producer.task_id, owner_agent_id=recipient.agent_id)
                        return consume(request, producer_key, **options)

                    monkeypatch.setattr(runner, "consume_joined_read", revoke_before_read)
                return schedule_admitted(
                    workers if call_id == "producer-read" else follower_workers, runner, name, arguments, source,
                    call_id=call_id, decision_id=call_id, defer=True, read_output_bytes=16000,
                )

        try:
            first = submit(producer, owner, "producer-read")
            assert started.wait(5)
            second = submit(receiver, recipient, "consumer-read")
            assert workers.status()["active"] == 1
            if follower_workers is not workers:
                assert follower_workers.status()["active"] == 0
                assert not second.done()
            assert follower_workers.submit(lambda: "free").result(timeout=5) == "free"
            if case == "joined_retired":
                supervisor.cancel_attempt(producer.task_id, attempt_id=producer.attempt_id, reason="Retire test owner")
            release.set()
            if case == "joined_retired":
                from mana_agent.execution_supervisor.errors import StaleLeaseError

                with pytest.raises(StaleLeaseError):
                    first.result(timeout=5)
            else:
                assert first.result(timeout=5).status == "success"
            reply = second.result(timeout=5)
            assert reply.tool_call_id == "consumer-read"
            receipt, = store.operation_receipts(receiver.task_id)
            if case == "joined_retired":
                assert physical == ["app.py", "app.py"]
                assert reply.status == "success" and marker in reply.result["content"]
                assert "joined_producer" not in receipt
                assert receipt["replaced_producer"].endswith(":producer-read")
                assert store.shared_read_status(
                    f"{producer.task_id}:{producer.attempt_generation}:producer-read",
                    root_task_id=parent.root_task_id,
                ) == (producer.task_id, "expired", producer.attempt_generation)
                return
            assert physical == ["app.py"]
            assert receipt["joined_producer"].endswith(":producer-read")
            if case != "revoked_join":
                assert reply.result["joined_inflight"] and marker in reply.result["content"]
                assert receipt["joined_inflight"]
            else:
                assert reply.result["error_code"] == "SHARED_READ_UNAVAILABLE"
        finally:
            release.set()
            workers.shutdown()
            if follower_workers is not workers:
                follower_workers.shutdown()
        return
    with activity_scope(producer):
        dispatcher = dispatcher_for(producer, owner)
        runner = dispatcher.runner
        request = runner.request("repo_search", {"query": "VALUE", "paths": ["app.py"]},
                                 call_id="fast", decision_id="model-fast")
        key = runner.submit_job(request)
        events = hub.snapshot(BroadcastScope(hub.workspace_id, parent.root_task_id))["events"]
        assert [row["event_type"] for row in events if row.get("job_id") == key] == ["job.ready"]
        forged = request.model_copy(update={"agent_id": "other-worker"})
        with pytest.raises(EvidenceConflict):
            store.claim_operation(forged, broadcast_hub=hub)
        result = runner.execute(request, lambda args: dispatcher._execute_builtin_tool("repo_search", args), queued=True)
        assert result.result["matches"][0]["text"].find(marker) >= 0
        if case != "truncated":
            reference = result.result["consultation_evidence_ref"]
            assert runner.consultation_source_is_current(reference)
    recorded = [row for row in hub.snapshot(BroadcastScope(hub.workspace_id, parent.root_task_id))["events"]
                if row.get("job_id") == key]
    assert [row["event_type"] for row in recorded] == ["job.ready", "job.claimed", "job.running", "tool.settled"]
    result_id = recorded[-1]["event_id"]
    if case in {"paged", "fragmented", "truncated"}:
        monkeypatch.setattr("mana_agent.coding.runtime_observations.INLINE_SOURCE_BYTES", 128)
    if case == "changed":
        (root / "app.py").write_text("VALUE = 'updated'\n")
    with activity_scope(receiver):
        dispatcher = dispatcher_for(receiver, recipient)
        if case == "denied":
            dispatcher.allowed_tools = frozenset({"read_file"})
        inbox = NativeObservationInbox(dispatcher, receiver)
        try:
            observations = list(inbox.drain())
            assert not list(inbox.drain())
            if case in {"paged", "fragmented", "truncated"}:
                observation, = observations
                assert observation["page_available"] and "result" not in observation
                assert observation["complete_result_retained"] is (case != "truncated")
                chunks = []
                offset = 0
                while offset is not None:
                    page = inbox.read_page(result_id, offset=offset, limit=128)
                    assert page["ok"] and len(page["result_page"]) <= 128
                    chunks.append(page["result_page"])
                    offset = page["next_offset"]
                if case == "truncated":
                    assert not page["complete_result_retained"] and page["total_characters"] is None
                    assert sum(map(len, chunks)) == 64
                else:
                    assert marker in json.loads("".join(chunks))["matches"][0]["text"]
            elif case != "allowed":
                assert inbox.read_page(result_id, offset=0, limit=128)["error_code"] == "OBSERVATION_PAGE_UNAVAILABLE"
        finally:
            inbox.close()
    if case == "allowed":
        observation, = observations
        assert marker in observation["result"]["matches"][0]["text"]
        assert observation["producer_task_id"] == producer.task_id
    elif case not in {"paged", "fragmented", "truncated"}:
        assert observations == []
    if case == "changed":
        with activity_scope(producer):
            assert not runner.consultation_source_is_current(reference)


@pytest.mark.parametrize("change_finished_source", [False, True])
@pytest.mark.parametrize("started_shared_read", [False, True])
def test_native_restart_restores_settled_read_and_requeues_unstarted_read(
        supervised_tools, monkeypatch, change_finished_source, started_shared_read):
    from datetime import timedelta
    from mana_agent.coding.native_recovery import dispatch_checkpoint, restore_pending_tools
    from mana_agent.execution_supervisor.models import RecoveryAction, RecoveryDecision, RetryCategory
    from mana_agent.llm.messages import AssistantMessage, UserMessage
    from mana_agent.multi_agent.communication.broadcast import hub_for
    from mana_agent.multi_agent.taskboard.taskboard import TaskBoard
    from mana_agent.repository_evidence.tool_queue import ToolQueueStore

    root, supervisor, parent, old = supervised_tools
    board = TaskBoard(root)
    owner = old.execution_registry.find_by_role(AgentRole.CODING)
    board.create_task(task_id=parent.task_id, title="Mission", owner_agent_id=owner.agent_id)
    board.create_child_task(parent.task_id, task_id=old.task_id, title="Read sources", owner_agent_id=owner.agent_id)
    (root / "pending.py").write_text("pending source\n")
    hub = hub_for(root, db=board.store.db)
    old = replace(old, taskboard=board, repository_id=board.store.repository_id, broadcast_hub=hub)
    calls = [
        {"id": "finished", "name": "read_file", "args": {"path": "app.py"}},
        {"id": "pending", "name": "read_file", "args": {"path": "pending.py"}},
    ]
    history = [UserMessage("Read the two paths."), AssistantMessage(content="", tool_calls=calls)]
    with activity_scope(old):
        dispatcher = ToolExecutionDispatcher.for_coding_task(repo_root=root, task_id=old.task_id)
        runner = dispatcher.runner
        manifest = dispatch_checkpoint(runner, calls, None)
        first = runner.request("read_file", calls[0]["args"], call_id="finished", decision_id="finished")
        second = runner.request("read_file", calls[1]["args"], call_id="pending", decision_id="pending")
        runner.submit_job(first)
        if started_shared_read:
            store = ToolQueueStore(board.store.db)
            runner.admit_job(second, read_key="shared-source-fixture")
            with old.publication():
                store.claim_operation(second, broadcast_hub=hub)
                store.begin_operation(second, queued=True, broadcast_hub=hub)
        else:
            runner.submit_job(second)
        runner.execute(first, lambda args: dispatcher._execute_builtin_tool("read_file", args), queued=True)

    if change_finished_source:
        (root / "app.py").write_text("current version\n")
    supervisor.transition(old.task_id, ExecutionState.FAILED, reason="Offline fixture lost the worker")
    retry = supervisor.retry(old.task_id, RecoveryDecision(
        decision_id="recover-tools", task_id=old.task_id, action=RecoveryAction.RETRY,
        retry_category=RetryCategory.LEASE_LOSS, reason="Recover the authorized turn", same_task_retry_authorized=True,
        safe_to_continue=True,
    ))
    monkeypatch.setattr(supervisor, "clock", lambda: retry.retry_not_before + timedelta(seconds=1))
    supervisor.release_retry(old.task_id)
    new, token = supervisor.acquire_lease(old.task_id, owner=owner.agent_id)
    supervisor.start(old.task_id, attempt_id=new.attempt_id, lease_token=token)
    resumed = replace(old, attempt_id=new.attempt_id, attempt_generation=new.attempt_generation, lease_token=token)
    executed = []
    execute = ToolExecutionDispatcher._execute_builtin_tool

    def observe(self, name, args):
        executed.append(args.get("path"))
        return execute(self, name, args)

    monkeypatch.setattr(ToolExecutionDispatcher, "_execute_builtin_tool", observe)
    with activity_scope(resumed):
        dispatcher = ToolExecutionDispatcher.for_coding_task(repo_root=root, task_id=old.task_id)
        messages, operations = restore_pending_tools(dispatcher, {
            "native_pending_calls": ["finished", "pending"], "native_dispatch": manifest,
        }, history)
    assert executed == ([] if started_shared_read else ["pending.py"])
    assert [m.tool_call_id for m in messages[-2:]] == ["finished", "pending"]
    restored, resumed_result = (json.loads(m.content) for m in messages[-2:])
    assert restored["recovered_receipt"] and restored["execution"]["attempt_id"] == old.attempt_id
    assert restored.get("content") == (None if change_finished_source else "original\n")
    if started_shared_read:
        assert resumed_result["error_code"] == "INTERRUPTED_READ"
    else:
        assert resumed_result["content"] == "pending source\n"
    assert [row["call_id"] for row in operations] == ["finished", "pending"]
    retired = ToolQueueStore(board.store.db).recovery_operation(
        old.task_id, "pending", first_generation=old.attempt_generation, current_generation=new.attempt_generation,
    )
    assert retired["status"] == "expired"
    if started_shared_read:
        from mana_agent.repository_evidence.service import EvidenceConflict

        with pytest.raises(EvidenceConflict):
            store.begin_operation(second, queued=True, broadcast_hub=hub)
        with activity_scope(resumed):
            next_read = dispatcher.runner.request("read_file", calls[1]["args"], call_id="new", decision_id="new")
            _, producer = dispatcher.runner.admit_job(next_read, read_key="shared-source-fixture")
            assert not producer
            dispatcher.runner.abandon_job(next_read)


@pytest.mark.parametrize("change_source", [False, True])
def test_finalize_streamed_read_executes_once_before_provider_turn_settles(supervised_tools, monkeypatch, change_source):
    from mana_agent.coding.native_stream import NativeStreamRead
    from mana_agent.coding.programmatic import ProgrammaticExecutionSession
    from mana_agent.coding.scheduler import NativeToolWorkers
    from mana_agent.llm.messages import ToolCall
    from mana_agent.multi_agent.taskboard.taskboard import TaskBoard

    root, _, parent, child = supervised_tools
    board = TaskBoard(root)
    owner = child.execution_registry.find_by_role(AgentRole.CODING)
    board.create_task(task_id=parent.task_id, title="Mission", owner_agent_id=owner.agent_id)
    board.create_child_task(parent.task_id, task_id=child.task_id, title="Read source", owner_agent_id=owner.agent_id)
    child = replace(child, taskboard=board, repository_id=board.store.repository_id)
    executed = []
    execute = ToolExecutionDispatcher._execute_builtin_tool

    def observe(self, name, args):
        executed.append(name)
        return execute(self, name, args)

    monkeypatch.setattr(ToolExecutionDispatcher, "_execute_builtin_tool", observe)
    workers = NativeToolWorkers(2)
    try:
        with activity_scope(child):
            dispatcher = ToolExecutionDispatcher.for_coding_task(repo_root=root, task_id=child.task_id)
            dispatcher.native_tool_workers = workers
            (root / "other.py").write_text("other\n")
            read = NativeStreamRead(dispatcher, {"read_file", "edit_file"}, threading.Event(), limit=3)
            read.admit(ToolCall(id="first", name="read_file", args={"path": "app.py"}))
            read.admit(ToolCall(id="second", name="read_file", args={"path": "other.py"}))
            read.admit(ToolCall(id="effect", name="edit_file", args={"path": "app.py"}))
            read.admit(ToolCall(id="after-effect", name="read_file", args={"path": "app.py"}))
            assert set(read.reads) == {"first", "second"}
            assert read.reads["first"].pending.future.result(timeout=5).result["content"] == "original\n"
            assert read.reads["second"].pending.future.result(timeout=5).result["content"] == "other\n"
            assert executed == ["read_file", "read_file"]
            if change_source:
                (root / "app.py").write_text("current\n")
            session = ProgrammaticExecutionSession(task_id=child.task_id, dispatcher=dispatcher)
            reply = session.handle_function_call({"name": "read_file", "arguments": {"path": "app.py"},
                                                  "call_id": "first"}, prepared_result=read.project)
            result = json.loads(reply["output"])
            assert executed == ["read_file", "read_file"]
            if change_source:
                assert result["error_code"] == "STALE_SOURCE_OBSERVATION"
            else:
                assert result["content"] == "original\n"
    finally:
        workers.shutdown()


def test_admitted_realtime_reads_reuse_current_overlap_and_reject_changed_source(supervised_tools, monkeypatch):
    from mana_agent.repository_evidence import observations

    root, _, _, child = supervised_tools
    source = root / "app.py"
    source.write_text("one\ntwo\nthree\nfour\n")
    loads = []
    read_bytes = observations._source_bytes

    def count_read(root, path):
        loads.append(path)
        return read_bytes(root, path)

    monkeypatch.setattr(observations, "_source_bytes", count_read)
    with activity_scope(child):
        dispatcher = ToolExecutionDispatcher.for_coding_task(repo_root=root, task_id=child.task_id)
        dispatcher.count_admitted_tools = True
        first = dispatcher.dispatch("read_file", {"path": "app.py", "start_line": 1, "end_line": 2}, call_id="first")
        second = dispatcher.dispatch("read_file", {"path": "app.py", "start_line": 2, "end_line": 3}, call_id="overlap")
        cached = dispatcher.dispatch("read_file", {"path": "app.py", "start_line": 2, "end_line": 2}, call_id="covered")
        source.write_text("one\nTWO\nthree\nfour\n")
        current = dispatcher.dispatch("read_file", {"path": "app.py", "start_line": 2, "end_line": 3}, call_id="changed")
    assert first["content"] == "one\ntwo\n"
    assert second["content"] == "two\nthree\n" and second["reused_source_lines"] == second["new_source_lines"] == 1
    assert cached["content"] == "two\n" and cached["reused"] and cached["new_source_lines"] == 0
    assert cached["execution"]["operation_id"] == "covered"
    assert current["content"] == "TWO\nthree\n" and not current.get("reused_source_lines")
    assert current["sha256"] != first["sha256"]
    assert loads[0] == "app.py" and loads[-1] == "app.py"
    assert 1 <= len(loads) <= 2


def test_exact_file_search_reuse_checks_current_scope_bytes(supervised_tools):
    root, _, _, child = supervised_tools
    source = root / "app.py"
    query = {"query": "target", "paths": ["app.py"]}
    with activity_scope(child):
        dispatcher = ToolExecutionDispatcher.for_coding_task(repo_root=root, task_id=child.task_id)
        dispatcher.count_admitted_tools = True
        absent = dispatcher.dispatch("repo_search", query, call_id="absent")
        repeated = dispatcher.dispatch("repo_search", query, call_id="reused-absence")
        source.write_text("target\n")
        present = dispatcher.dispatch("repo_search", query, call_id="present")
    assert absent["search_status"] == repeated["search_status"] == "no_matches"
    assert repeated["reused"] and repeated["execution"]["operation_id"] == "reused-absence"
    assert present["search_status"] == "matches" and not present.get("reused")


@pytest.mark.parametrize(("tool", "arguments", "error_code"), [
    pytest.param("run_command", {"argv": ["python", "-V"], "cmd": "python -V"},
                 "TOOL_EXECUTION_ERROR", id="mixed-command-forms"),
    pytest.param("edit_file", {"path": "app.py", "old_string": "missing", "new_string": "updated"},
                 "old_string_not_found", id="unmatched-edit"),
    pytest.param("multi_edit_file", {"path": "app.py", "edits": [
        {"old_string": "original", "new_string": "updated"},
        {"old_string": "missing", "new_string": "next"},
    ]}, "old_string_not_found", id="unmatched-later-edit"),
])
def test_pre_execution_rejection_allows_verified_child_completion(supervised_tools, monkeypatch, tool, arguments, error_code):
    root, supervisor, parent, child = supervised_tools

    def unexpected_action(*_args, **_kwargs):
        pytest.fail("A preflight rejection must never reach the transactional action")

    monkeypatch.setattr("mana_agent.transactional_actions.runtime.default_action_gateway", unexpected_action)
    monkeypatch.setattr("mana_agent.transactional_actions.runtime.execute_file_action", unexpected_action)
    with activity_scope(child):
        dispatcher = ToolExecutionDispatcher.for_coding_task(repo_root=root, task_id=child.task_id)
        observation = dispatcher.dispatch(tool, arguments, call_id="rejected-operation")

    assert observation["ok"] is False
    assert observation["error_code"] == error_code
    assert (root / "app.py").read_text(encoding="utf-8") == "original\n"
    action, = supervisor.store.actions_for_task(child.task_id)
    assert action.request_state is ActionRequestState.RECONCILED
    assert action.verification_state["status"] == "failed"
    assert action.verification_state["execution_started"] is False

    child_result = supervisor.submit_result(
        child.task_id, attempt_id=child.attempt_id, lease_token=child.lease_token, payload={},
    )
    assert child_result.state is ExecutionState.COMPLETED
    parent_result = supervisor.submit_result(
        parent.task_id, attempt_id=parent.attempt_id, lease_token=parent.lease_token, payload={},
    )
    assert parent_result.state is ExecutionState.COMPLETED
    ack = supervisor.store.get_acknowledgement(child_result.result_id)
    assert ack is not None and ack.consumer_execution_id == parent.task_id


@pytest.mark.parametrize("writes_file", [False, True])
def test_execution_failure_without_preflight_proof_still_blocks_completion(supervised_tools, monkeypatch, writes_file):
    root, supervisor, _parent, child = supervised_tools

    def failed_action(**_kwargs):
        if writes_file:
            (root / "app.py").write_text("partial\n", encoding="utf-8")
        return {"ok": False, "error": "Write could not be verified", "execution_started": False}

    monkeypatch.setattr("mana_agent.transactional_actions.runtime.execute_file_action", failed_action)
    with activity_scope(child):
        dispatcher = ToolExecutionDispatcher.for_coding_task(repo_root=root, task_id=child.task_id)
        outcome = dispatcher.dispatch("edit_file", {
            "path": "app.py", "old_string": "original", "new_string": "updated",
        }, call_id="failed-action")

    assert outcome["ok"] is False
    action, = supervisor.store.actions_for_task(child.task_id)
    expected = ActionRequestState.OUTCOME_UNKNOWN if writes_file else ActionRequestState.FAILED
    assert action.request_state is expected
    result = supervisor.submit_result(
        child.task_id, attempt_id=child.attempt_id, lease_token=child.lease_token, payload={},
    )
    assert result.state is ExecutionState.COMPLETED_PENDING_VERIFICATION
    manifest = supervisor.store.artifact_manifest(child.task_id)
    gate, = manifest["verification"]["checks"]
    assert gate["observed_condition"]["unresolved_action_ids"] == [action.action_id]


@pytest.mark.parametrize(("executable", "exit_code", "observation", "expected_state"), [
    pytest.param("rg", 2, "unchanged", ActionRequestState.RECONCILED, id="invalid-pattern"),
    pytest.param("rg", 1, "unchanged", ActionRequestState.RECONCILED, id="no-matches"),
    pytest.param("rg", -15, "unchanged", ActionRequestState.FAILED, id="signal"),
    pytest.param("./rg", 2, "unchanged", ActionRequestState.FAILED, id="unverified-executable"),
    pytest.param("rg", 2, "changed", ActionRequestState.OUTCOME_UNKNOWN, id="observed-write"),
    pytest.param("rg", 2, "incomplete", ActionRequestState.FAILED, id="incomplete-observation"),
])
def test_scoped_search_exit_reconciliation(supervised_tools, monkeypatch, executable, exit_code,
                                           observation, expected_state):
    from mana_agent.multi_agent.agents import tool_runner_agent
    from mana_agent.transactional_actions.approvals import ApprovalRegistry
    from mana_agent.transactional_actions.gateway import ActionGateway
    from mana_agent.transactional_actions.models import ActionState
    from mana_agent.transactional_actions.policy import ActionPolicy, PolicyConfig
    from mana_agent.transactional_actions.store import ActionStore

    root, supervisor, parent, child = supervised_tools
    state = root.parent / "transactions"
    gateway = ActionGateway(
        store=ActionStore(state), approvals=ApprovalRegistry(state / "approvals"),
        policy=ActionPolicy(PolicyConfig(workspace_roots=(root,), always_approve=True)),
    )
    pattern = "absent" if exit_code == 1 else "("
    search_args = ["-n", "-e", pattern, "--", "app.py"]
    original_snapshot = tool_runner_agent._snapshot

    def run_search(argv, *, cwd, **_kwargs):
        assert cwd == root.resolve()
        assert argv == [executable, "--no-config", *search_args]
        if observation == "changed":
            (root / "app.py").write_text("changed during search\n", encoding="utf-8")
        elif observation == "incomplete":
            def incomplete_snapshot(*args, **kwargs):
                snapshot = original_snapshot(*args, **kwargs)
                snapshot.complete = False
                return snapshot

            monkeypatch.setattr(tool_runner_agent, "_snapshot", incomplete_snapshot)
        return subprocess.CompletedProcess(argv, exit_code, "", "search diagnostic")

    monkeypatch.setattr("mana_agent.transactional_actions.runtime.default_action_gateway", lambda _: gateway)
    monkeypatch.setattr("mana_agent.utils.process_stream.run_streaming_process", run_search)
    with activity_scope(replace(child, defer_action_approval=True)):
        dispatcher = ToolExecutionDispatcher.for_coding_task(repo_root=root, task_id=child.task_id)
        outcome = dispatcher.dispatch("run_command", {
            "argv": [executable, *search_args],
        }, call_id="search-exit")

    assert outcome["ok"] is False
    assert outcome["returncode"] == exit_code
    assert outcome["stderr"] == "search diagnostic"
    command = gateway.store.get_action(outcome["action_id"])
    assert command.state is ActionState.FAILED
    assert command.execution_result["returncode"] == exit_code
    action, = supervisor.store.actions_for_task(child.task_id)
    assert action.request_state is expected_state
    assert action.verification_state["status"] == "failed"

    child_result = supervisor.submit_result(
        child.task_id, attempt_id=child.attempt_id, lease_token=child.lease_token, payload={},
    )
    if expected_state is ActionRequestState.RECONCILED:
        assert action.verification_state["transactional_action_id"] == command.action_id
        assert action.verification_state["exit_code"] == exit_code
        assert child_result.state is ExecutionState.COMPLETED
        parent_result = supervisor.submit_result(
            parent.task_id, attempt_id=parent.attempt_id, lease_token=parent.lease_token, payload={},
        )
        assert parent_result.state is ExecutionState.COMPLETED
        ack = supervisor.store.get_acknowledgement(child_result.result_id)
        assert ack is not None and ack.consumer_execution_id == parent.task_id
    else:
        assert child_result.state is ExecutionState.COMPLETED_PENDING_VERIFICATION
        gate, = supervisor.store.artifact_manifest(child.task_id)["verification"]["checks"]
        assert gate["observed_condition"]["unresolved_action_ids"] == [action.action_id]


def test_command_output_streams_before_exit_with_separate_channels(tmp_path, monkeypatch):
    import mana_agent.coding.live_events as live
    events = []
    finished = threading.Event()
    monkeypatch.setattr(live, "publish_coding_event", lambda event: events.append((event, finished.is_set())))
    script = tmp_path / "streams.py"
    script.write_text("import sys,time\nprint('out',flush=True)\nprint('err',file=sys.stderr,flush=True)\ntime.sleep(.1)\n")
    runner = make_runner(tmp_path, effect="command")
    def execute(args):
        completed = run_streaming_process([sys.executable, str(script)], cwd=tmp_path, timeout=5)
        finished.set()
        return {"ok": completed.returncode == 0, "returncode": completed.returncode,
                "stdout": completed.stdout, "stderr": completed.stderr}
    result = invoke(runner, {"argv": [sys.executable, str(script)]}, execute)
    assert result.exit_code == 0
    assert any(event.event_type == "tool.stdout" and not done for event, done in events)
    assert any(event.event_type == "tool.stderr" and not done for event, done in events)
    commands = [event for event, _ in events if event.event_type == "command.started"]
    assert commands[0].payload["display_argv"] == [sys.executable, str(script)]
    assert commands[0].payload["cwd"] == str(tmp_path)


def test_split_secrets_are_redacted_before_trace_publication(tmp_path, monkeypatch):
    import mana_agent.coding.live_events as live
    events = []
    monkeypatch.setenv("EXAMPLE_API_KEY", "private-split-credential")
    monkeypatch.setattr(live, "publish_coding_event", lambda event: events.append(event.model_dump(mode="json")))
    script = tmp_path / "secret.py"
    script.write_text("import sys,time\nsys.stdout.write('private-split-');sys.stdout.flush();time.sleep(.02)\nprint('credential')\n")
    runner = make_runner(tmp_path, effect="command")
    invoke(runner, {}, lambda args: {"ok": True, "stdout": run_streaming_process([sys.executable, str(script)], cwd=tmp_path).stdout})
    serialized = json.dumps(events, default=str)
    assert "private-split-credential" not in serialized
    assert "private-split-" not in serialized


def test_timeout_and_cancellation_keep_partial_output(tmp_path):
    script = tmp_path / "long.py"
    script.write_text("import time\nprint('partial',flush=True)\ntime.sleep(10)\n")
    runner = make_runner(tmp_path, effect="command")
    result = invoke(runner, {}, lambda args: {"ok": True, "stdout": run_streaming_process(
        [sys.executable, str(script)], cwd=tmp_path, timeout=3).stdout})
    assert result.status == "timed_out"
    assert "partial" in result.result["stdout"]
    cancelled = make_runner(tmp_path, cancel=lambda: True)
    with pytest.raises(InterruptedError):
        invoke(cancelled, {}, lambda args: {"ok": True})


@pytest.mark.parametrize("changes_source", [False, True])
def test_command_deadline_preserves_checkout_observation(tmp_path, changes_source):
    source = tmp_path / "app.py"
    source.write_text("original", encoding="utf-8")
    unchanged = tmp_path / "keep.py"
    unchanged.write_text("keep", encoding="utf-8")
    runner = make_runner(tmp_path, effect="command")
    request = runner.request("selected", {}, call_id="checkout-timeout", decision_id="inspect", timeout_seconds=1)

    def execute(_arguments):
        # The worker must still observe the checkout after the process closes
        # its streams and waits past the operation deadline.
        script = "import os,time\n"
        if changes_source:
            script += "from pathlib import Path\nPath('app.py').write_text('changed')\n"
        script += "print('started', flush=True)\nos.close(1)\nos.close(2)\ntime.sleep(2)\n"
        return {"ok": True, "stdout": run_streaming_process([sys.executable, "-c", script], cwd=tmp_path).stdout}

    result = runner.execute(request, execute)
    assert result.status == "timed_out"
    assert "started" in result.result["stdout"]
    if changes_source:
        mutation, = result.mutations
        assert (mutation.path, mutation.status) == ("app.py", "partial")
        assert source.read_text() == "changed"
    else:
        assert not result.mutations
        assert source.read_text() == "original"


def test_baseline_timeout_does_not_leave_started_action(supervised_tools, monkeypatch):
    from mana_agent.multi_agent.agents import tool_runner_agent

    root, supervisor, _parent, child = supervised_tools
    def expired(*_args, **_kwargs):
        raise TimeoutError("Baseline observation expired")

    with activity_scope(child):
        dispatcher = ToolExecutionDispatcher.for_coding_task(repo_root=root, task_id=child.task_id)
        arguments = {"path": "app.py", "old_string": "original", "new_string": "updated"}
        with monkeypatch.context() as patch:
            patch.setattr(tool_runner_agent, "_snapshot", expired)
            result = dispatcher.dispatch("edit_file", arguments, call_id="first-edit")
        assert result["ok"] is False
        assert "Baseline observation expired" in result["error"]
        assert not supervisor.store.actions_for_task(child.task_id)
        assert (root / "app.py").read_text() == "original\n"
        result = dispatcher.dispatch("edit_file", arguments, call_id="second-edit")

    assert result["ok"] is True
    action, = supervisor.store.actions_for_task(child.task_id)
    assert action.request_state is ActionRequestState.SUCCEEDED
    assert (root / "app.py").read_text() == "updated\n"


def test_unknown_custom_tools_have_no_implicit_capability(tmp_path):
    calls = []
    dispatcher = ToolExecutionDispatcher.for_coding_task(repo_root=tmp_path, task_id="custom",
        extra_tools={"unknown": lambda **args: calls.append(args)})
    assert dispatcher.dispatch("unknown", {})["error_code"] == "UNKNOWN_TOOL"
    assert not calls


def test_nonzero_exit_without_ok_is_not_success(tmp_path):
    result = invoke(make_runner(tmp_path), {}, lambda args: {"returncode": 9, "stdout": "failed"})
    assert result.status == "failed"
    assert result.exit_code == 9


def test_unknown_binary_and_overflow_have_honest_evidence(tmp_path):
    path = tmp_path / "binary.dat"
    path.write_bytes(b"\xff\xfeold")
    runner = make_runner(tmp_path, effect="mutation")
    runner.capture_limit = 32
    result = invoke(runner, {"path": "binary.dat"}, lambda args: (path.write_bytes(b"\xff\xfenew") and {"ok": True, "stdout": "x" * 100}))
    assert result.mutations[0].binary is True
    assert result.mutations[0].diff == ""
    assert result.omitted_bytes > 0
    assert result.trace_complete is False


def test_mutation_digests_survive_exhausted_diff_capture(tmp_path):
    from hashlib import sha256

    (tmp_path / "a.txt").write_bytes(b"a" * 32)
    (tmp_path / "b.txt").write_bytes(b"b" * 32)
    runner = make_runner(tmp_path, effect="command")
    runner.capture_limit = 8

    def edit(_arguments):
        (tmp_path / "b.txt").write_bytes(b"c" * 32)
        (tmp_path / "c.txt").write_bytes(b"new")
        return {"ok": True}

    result = invoke(runner, {}, edit)

    changed, created = result.mutations
    assert (changed.path, changed.status) == ("b.txt", "applied")
    assert changed.before_sha256 == sha256(b"b" * 32).hexdigest()
    assert changed.after_sha256 == sha256(b"c" * 32).hexdigest()
    assert not changed.diff
    assert (created.path, created.operation, created.status) == ("c.txt", "create", "applied")
    assert not result.trace_complete


def test_git_command_hashes_source_past_byte_budget_without_reading_ignored_build_output(tmp_path, monkeypatch):
    from hashlib import sha256

    tmp_path = tmp_path.resolve()
    subprocess.run(["git", "init", "--quiet"], cwd=tmp_path, check=True)
    (tmp_path / ".gitignore").write_text("build/\n", encoding="utf-8")
    build = tmp_path / "build"
    build.mkdir()
    artifact = build / "artifact.bin"
    artifact.write_bytes(b"a" * 128)
    tracked = build / "tracked.txt"
    tracked.write_bytes(b"tracked input")
    subprocess.run(["git", "add", "--force", "build/tracked.txt"], cwd=tmp_path, check=True)
    source = tmp_path / "source.txt"
    source.write_bytes(b"s" * 64)

    open_file = Path.open

    def observe_open(path, *args, **kwargs):
        if path == artifact:
            pytest.fail("An ignored build artifact entered the source snapshot")
        return open_file(path, *args, **kwargs)

    monkeypatch.setattr(Path, "open", observe_open)
    monkeypatch.setattr("mana_agent.multi_agent.agents.tool_runner_agent._MAX_MUTATION_HASH_BYTES", 8)
    runner = make_runner(tmp_path, effect="command")
    runner.capture_limit = 8

    def create_branch(_arguments):
        subprocess.run(["git", "checkout", "-b", "report-fix"], cwd=tmp_path,
                       check=True, capture_output=True)
        return {"ok": True, "returncode": 0}

    result = invoke(runner, {}, create_branch)
    assert result.status == "success"
    assert not result.mutations

    def edit_and_remove_from_index(_arguments):
        subprocess.run(["git", "rm", "--cached", "--", "build/tracked.txt"], cwd=tmp_path,
                       check=True, capture_output=True)
        source.write_bytes(b"t" * 64)
        return {"ok": True, "returncode": 0}

    result = invoke(runner, {}, edit_and_remove_from_index, identity="call-two")
    mutation, = result.mutations
    assert (mutation.path, mutation.status) == ("source.txt", "applied")
    assert mutation.before_sha256 == sha256(b"s" * 64).hexdigest()
    assert mutation.after_sha256 == sha256(b"t" * 64).hexdigest()
    assert not mutation.diff
    assert not result.trace_complete


def test_unobserved_file_versions_remain_uncertain(tmp_path, monkeypatch):
    path = tmp_path.resolve() / "unreadable.txt"
    path.write_bytes(b"before")
    open_file = Path.open

    def deny_read(candidate, mode="r", *args, **kwargs):
        if candidate == path and mode == "rb":
            raise PermissionError("The file cannot be observed")
        return open_file(candidate, mode, *args, **kwargs)

    monkeypatch.setattr(Path, "open", deny_read)
    runner = make_runner(tmp_path, effect="mutation")

    def edit(_arguments):
        path.write_bytes(b"after")
        return {"ok": True}

    result = invoke(runner, {"path": "unreadable.txt"}, edit)

    mutation, = result.mutations
    assert (mutation.path, mutation.status) == ("unreadable.txt", "unknown")
    assert not mutation.after_sha256


def test_cancelled_post_command_snapshot_preserves_output_and_uncertainty(tmp_path):
    source = tmp_path / "file.txt"
    source.write_bytes(b"before")
    cancelled = threading.Event()
    runner = make_runner(tmp_path, effect="command", cancel=cancelled.is_set)

    def edit(_arguments):
        source.write_bytes(b"after")
        cancelled.set()
        return {"ok": True, "returncode": 0, "stdout": "command exited"}

    result = invoke(runner, {}, edit)
    assert result.status == "cancelled"
    assert result.exit_code == 0
    assert result.result["stdout"] == "command exited"
    mutation, = result.mutations
    assert (mutation.path, mutation.status) == ("file.txt", "unknown")
    assert mutation.before_sha256 and not mutation.after_sha256


def test_registered_actor_revocation_and_path_confinement(tmp_path):
    from mana_agent.multi_agent.core.types import AgentState
    runner = make_runner(tmp_path)
    with pytest.raises(ExecutionAuthorityError):
        invoke(runner, {"repo_path": "/outside"}, lambda args: {"ok": True})
    with pytest.raises(ExecutionAuthorityError):
        invoke(runner, {"path": ".env"}, lambda args: {"ok": True})
    runner.authority.registry.agents[runner.authority.actor_id].state = AgentState.DONE
    with pytest.raises(ExecutionAuthorityError):
        invoke(runner, {}, lambda args: {"ok": True})


def test_schema_reference_validation_is_not_skipped():
    from mana_agent.multi_agent.tools.operation_policy import validate_arguments
    schema = {"type": "object", "properties": {"item": {"$ref": "#/$defs/Item"}},
        "$defs": {"Item": {"type": "object", "required": ["count"], "properties": {"count": {"type": "integer", "minimum": 1}}}}}
    validate_arguments({"item": {"count": 2}}, schema)
    with pytest.raises(ValueError):
        validate_arguments({"item": {"count": "two"}}, schema)


def test_worker_single_operation_has_no_model_calls_and_deduplicates(tmp_path, monkeypatch):
    from types import SimpleNamespace
    from mana_agent.multi_agent.runtime import tool_worker_process as worker
    from mana_agent.llm.tools import ToolBinding
    from mana_agent.tool_runtime.registry import ToolRegistration
    from mana_agent.tool_runtime.worker import worker_proof

    calls = []
    registration = ToolRegistration(
        "selected", "Read selected evidence.", "fixture", "repository",
        "repository_read", "read_only", {"type": "object"}, repository=True,
    )

    def selected():
        calls.append({})
        return {"ok": True, "content": "observed"}

    binding = ToolBinding.registered(definition=registration, name="selected", func=selected)
    server = worker._ToolWorkerServer()
    server._operation_key = "test-worker-key"
    server._repo_root = str(tmp_path)
    server._ask_agent = SimpleNamespace(_build_tools=lambda **kwargs: ([binding], [], [], []))
    replies = []
    monkeypatch.setattr(server, "_emit", replies.append)
    request = make_runner(tmp_path).request("selected", {}, call_id="one", decision_id="decision")
    operation = request.model_copy(update={
        "tool_identity": registration.identity, "registration_revision": registration.revision,
    }).model_dump(mode="json")
    proof = worker_proof(server._operation_key, operation)

    def submit(payload):
        server._handle_execute_operation(worker.WorkerEnvelope(
            type="execute_operation", request_id="ipc", payload=payload,
        ))

    submit(operation)
    submit({"operation": {**operation, "arguments": {"changed": True}}, "proof": proof})
    submit({"operation": operation, "proof": proof})
    submit({"operation": operation, "proof": proof})
    assert calls == [{}]
    assert [reply.type for reply in replies] == ["error", "error", "ok", "ok"]


def test_legacy_redis_payload_does_not_recreate_authority(monkeypatch, tmp_path):
    from mana_agent.multi_agent.runtime import redis_tool_tasks as redis
    from mana_agent.multi_agent.runtime.tool_worker_process import ToolWorkerClient, ToolRunRequest
    monkeypatch.setattr(redis, "run_tool_request_once", lambda **kwargs: pytest.fail("Unbound serialized requests cannot start planning"))
    client = ToolWorkerClient(api_key="test", model="fake", session_id="session", repo_root=tmp_path, project_root=tmp_path)
    result = redis.run_tool_request_task(client.init_payload_dict(), ToolRunRequest(question="read", run_id="old-task").model_dump())
    assert result["ok"] is False
    assert "current registered execution authority" in result["error_message"]


def test_document_dispatch_uses_the_existing_registered_adapter(tmp_path):
    (tmp_path / "sample.csv").write_text("key,value\nexample,1\n")
    dispatcher = ToolExecutionDispatcher.for_coding_task(repo_root=tmp_path, task_id="documents")
    result = dispatcher.dispatch("document_detect", {"path": "sample.csv"})
    assert result["ok"] is True
    assert result["execution"]["tool_name"] == "document_detect"


def test_native_search_activity_reports_command_outcome_and_bounded_preview(tmp_path, monkeypatch):
    import mana_agent.coding.live_events as live
    from mana_agent.tools import repository_search

    rg = repository_search._executable("rg")
    if not rg:
        pytest.skip("native ripgrep is unavailable")
    source = tmp_path / "types.ts"
    source.write_bytes(b"export interface StorageAreaUsage {}\r\n")
    events = []
    monkeypatch.setattr(live, "publish_coding_event", events.append)
    dispatcher = ToolExecutionDispatcher.for_coding_task(repo_root=tmp_path, task_id="search-activity")

    found = dispatcher.dispatch("repo_search", {
        "query": r"StorageAreaUsage \{\}$", "paths": [source.name], "regex": True,
    })
    assert found["search_status"] == "matches"
    missing = dispatcher.dispatch("repo_search", {"query": "UnavailableType", "paths": [source.name]})
    assert missing["search_status"] == "no_matches"

    commands = [event for event in events if event.event_type == "command.completed"]
    assert [event.payload["exit_code"] for event in commands] == [0, 1]
    assert all(event.status == "success" and event.duration_ms >= 0 for event in commands)
    assert all(event.payload["display_argv"][0] == rg for event in commands)
    assert all(event.payload["display_argv"][-1] == "./types.ts" for event in commands)
    assert any("types.ts:1: export interface StorageAreaUsage {}" in event.output_preview for event in events)
    assert not any(event.event_type == "tool.stdout" for event in events)
    started = [event.title for event in events if event.event_type == "tool.started"]
    assert started == ["Searching repository text", "Searching for UnavailableType"]
    completed = [event.summary for event in events if event.event_type == "tool.completed"]
    assert completed == ["Returned 1 matching line", "No matching lines found for UnavailableType"]


@pytest.mark.parametrize("line_ending", [b"\n", b"\r\n"], ids=["lf", "crlf"])
def test_evidence_activity_uses_returned_ranges_and_omits_private_text(tmp_path, monkeypatch, line_ending):
    from mana_agent.chat.activity import project_activity
    from mana_agent.repository_evidence.observations import read_source
    import mana_agent.coding.live_events as live

    first_line = b"first" + line_ending
    (tmp_path / "app.py").write_bytes(first_line + b"fixture-private-source" + line_ending)
    events = []
    monkeypatch.setattr(live, "publish_coding_event", events.append)
    monkeypatch.setenv("FIXTURE_API_KEY", "fixtureSecretToken")
    dispatcher = ToolExecutionDispatcher.for_coding_task(repo_root=tmp_path, task_id="private-activity")
    dispatcher.source_output_bytes = len(first_line)
    selection = {"path": "app.py", "start_line": 1, "end_line": 2}
    source = read_source(tmp_path, **selection, max_chars=len(first_line))
    assert source["content"].encode() == first_line
    assert source["bytes_read"] == len(first_line) and source["truncated"]
    for call_id in ("read", "cached"):
        read = dispatcher.dispatch("read_file", selection, call_id=call_id)
        assert read["ok"], read
        assert read["content"].encode() == first_line
        assert read["bytes_read"] == len(first_line) and read["truncated"]

    for call_id, query, regex in (("protected", "fixtureSecretToken", False),
                                   ("regex", r"private.*pattern", True)):
        request = dispatcher.runner.request("repo_search", {"query": query, "regex": regex, "paths": ["app.py"]},
                                            call_id=call_id, decision_id=call_id)
        dispatcher.runner.execute(request, lambda _: {
            "ok": False, "error": "private raw error", "reasoning_content": "private reasoning",
            "prompt": "private prompt", "raw_provider_payload": "private payload",
        })

    lifecycle = [project_activity(event) for event in events if event.event_type in {"tool.completed", "tool.failed"}]
    assert [row["title"] for row in lifecycle] == [
        "Read app.py, line 1 (truncated)", "Reused cached read of app.py, line 1 (truncated)",
        "Searching repository text · failed", "Searching repository text · failed",
    ]
    summaries = json.dumps([{key: event[key] for key in ("title", "summary", "detail")} for event in lifecycle])
    for private in ("fixtureSecretToken", "fixture-private-source", "private.*pattern", "private raw error",
                    "private reasoning", "private prompt", "private payload", "Evidence gathered"):
        assert private not in summaries


def test_codex_hosted_reads_keep_their_activity_contract(tmp_path, monkeypatch):
    import mana_agent.coding.live_events as live

    (tmp_path / "app.py").write_text("value = 1\n")
    events = []
    monkeypatch.setattr(live, "publish_coding_event", events.append)
    dispatcher = ToolExecutionDispatcher.for_coding_task(repo_root=tmp_path, task_id="codex-read")
    with live.coding_execution_context(task_id="codex-read", backend="codex"):
        result = dispatcher.dispatch("read_file", {"path": "app.py"}, call_id="codex-call")
    assert result["content"] == "value = 1\n"
    completed, = (event for event in events if event.event_type == "tool.completed")
    assert completed.backend == "codex" and completed.title == "app.py"
    assert "public_summary" not in completed.payload


def test_patch_receipt_does_not_attribute_external_drift_to_the_assignment(tmp_path):
    from hashlib import sha256

    tmp_path = tmp_path.resolve()
    applied = tmp_path / "applied.py"
    external = tmp_path / "external.py"
    applied.write_bytes(b"before")
    external.write_bytes(b"before")
    dispatcher = ToolExecutionDispatcher.for_coding_task(repo_root=tmp_path, task_id="patch-attribution")
    runner = dispatcher.runner
    request = runner.request("apply_patch", {"patch": "*** Begin Patch\n*** Update File: applied.py\n"
        "*** Update File: external.py\n*** End Patch\n"}, call_id="patch", decision_id="selected")

    def interrupted_patch(_):
        applied.write_bytes(b"after")
        external.write_bytes(b"concurrent user edit")
        return {"ok": False, "files_changed": ["applied.py"], "verification": {"checks": [{
            "check": "content_sha256", "path": "applied.py", "expected": sha256(b"after").hexdigest(),
        }]}}

    receipt = runner.execute(request, interrupted_patch)
    assert {mutation.path: mutation.status for mutation in receipt.mutations} == {
        "applied.py": "partial", "external.py": "unknown",
    }


def test_completed_search_reuses_presentation_variants_but_allows_changed_sources(tmp_path, monkeypatch):
    from mana_agent.tools import repository_search

    if not repository_search._executable("rg"):
        pytest.skip("native ripgrep is unavailable")
    (tmp_path / "app.py").write_text("example token\n")
    dispatcher = ToolExecutionDispatcher.for_coding_task(repo_root=tmp_path, task_id="semantic-search")
    commands = []
    process = repository_search._command

    def run(argv, root, deadline):
        commands.append(argv)
        return process(argv, root, deadline)

    monkeypatch.setattr(repository_search, "_command", run)
    query = {"query": "token", "paths": ["app.py"]}
    assert dispatcher.dispatch("repo_search", {**query, "limit": 100})["search_status"] == "matches"
    assert dispatcher.dispatch("repo_search", {**query, "limit": 20})["search_status"] == "repeated_search"
    assert dispatcher.dispatch("repo_batch_search", {"patterns": [{**query, "limit": 10}]})[
        "search_status"] == "repeated_search"
    assert len(commands) == 1
    (tmp_path / "app.py").write_text("changed\n")
    dispatcher.invalidate_searches()
    assert dispatcher.dispatch("repo_search", query)["search_status"] == "no_matches"
    assert len(commands) == 2


def test_admitted_shell_search_and_structured_matches_share_evidence(tmp_path):
    from mana_agent.coding.adaptive_progress import AdaptiveProgress, ProgressKind
    from mana_agent.tools.repository_search import admitted_search_matches

    (tmp_path / "app.py").write_text("first\nreturn token\n")
    args = ["rg", "-n", "-H", "-e", "token", "--", "app.py"]
    parsed = admitted_search_matches(args, "app.py:2:return token\nother.py:1:return token\n", cwd=tmp_path, root=tmp_path)
    assert parsed == [{"file": "app.py", "line": 2, "text": "return token"}]

    progress = AdaptiveProgress()
    goal = "Locate token in app.py"
    first = progress.assess("repo_search", {"query": "token", "paths": ["app.py"]},
                            {"ok": True, "matches": parsed}, goal=goal, targets=set())
    repeat = progress.assess("run_command", {"argv": args}, {"ok": True, "inspection_matches": parsed},
                             goal=goal, targets=set())
    assert first.classification == ProgressKind.INVESTIGATION_PROGRESS
    assert repeat.classification == ProgressKind.REPETITIVE_ACTION
    assert first.evidence == repeat.evidence
