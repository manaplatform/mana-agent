from __future__ import annotations

import io
import os
import signal
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor

import pytest

from mana_agent.runtime.ownership import workspace_writer
from mana_agent.runtime.protocol import PROTOCOL_VERSION, InvalidFrame, encode_frame, read_frame


def test_frame_round_trip_and_truncated_input():
    payload = {"id": "request", "result": {"message": "درود"}}
    frame = encode_frame(payload)
    assert read_frame(io.BytesIO(frame)) == frame[4:]
    with pytest.raises(InvalidFrame):
        read_frame(io.BytesIO(frame[:-1]))
    with pytest.raises(InvalidFrame):
        read_frame(io.BytesIO(b"\xff\xff\xff\xff"))


def test_sidecar_subprocess_cannot_read_the_protocol_pipe():
    script = """
import os
import subprocess
import sys
from mana_agent.runtime import __main__ as runtime

def probe(source, destination):
    child = subprocess.run(
        [sys.executable, "-c", "import sys; sys.stdout.buffer.write(sys.stdin.buffer.read())"],
        check=True, capture_output=True, timeout=10,
    )
    assert child.stdout == b""
    os.write(1, b"child-tool diagnostics\\n")
    destination.write(runtime.encode_frame({"frame": runtime.read_frame(source).decode("utf-8")}))
    return 0

runtime.run = probe
raise SystemExit(runtime.main())
"""
    frame = encode_frame({"id": "request", "method": "runtime.health", "params": {}})
    child = subprocess.run(
        [sys.executable, "-c", script], input=frame, capture_output=True, timeout=20,
        env={**os.environ, "PYTHONPATH": os.path.abspath("src")},
    )
    assert child.returncode == 0, child.stderr.decode(errors="replace")
    assert b"child-tool diagnostics" in child.stderr
    assert child.stdout == encode_frame({"frame": frame[4:].decode("utf-8")})


def test_sidecar_handshake_validation_and_project_access(tmp_path, monkeypatch):
    monkeypatch.setenv("MANA_HOME", str(tmp_path / "home"))
    project = tmp_path / "project"
    project.mkdir()
    with ThreadPoolExecutor(max_workers=1) as reader, subprocess.Popen(
        [sys.executable, "-m", "mana_agent.runtime"],
        stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
        env={**os.environ, "PYTHONPATH": os.path.abspath("src")},
    ) as child:
        import json
        assert child.stdin is not None and child.stdout is not None

        def call(method, **params):
            child.stdin.write(encode_frame({"id": "request", "method": method, "params": params}))
            child.stdin.flush()
            response = reader.submit(read_frame, child.stdout).result(timeout=30)
            assert response is not None, f"Desktop sidecar exited before replying to {method}"
            return json.loads(response)

        try:
            assert call("runtime.health")["error"]["code"] == "not_initialized"
            assert call("runtime.hello", protocol=9)["error"]["code"] == "protocol_mismatch"
            assert call("runtime.hello", protocol=1)["error"]["code"] == "protocol_mismatch"
            assert call("runtime.hello", protocol=PROTOCOL_VERSION)["result"]["protocol"] == PROTOCOL_VERSION
            catalog = call("tools.catalog")
            assert "result" in catalog, catalog
            assert any(tool["name"] == "read_file" for tool in catalog["result"])
            assert call("settings.models", provider="openai", base_url="https://example.test")["error"]["code"] == "invalid_parameters"
            assert call("settings.models", provider="openai")["error"]["code"] == "request_failed"
            assert call("settings.model_capabilities", provider="openai")["error"]["code"] == "invalid_parameters"
            assert call("project.open", directory=str(project), shell=True)["error"]["code"] == "invalid_parameters"
            assert call("terminal.execute")["error"]["code"] == "unknown_method"
            assert call("session.list", project="unselected")["error"]["code"] == "request_failed"
            selected = call("project.open", directory=str(project))["result"]
            with workspace_writer(project):
                # Creating an empty chat only writes session metadata in Mana home.
                session = call("session.create", project=selected["id"])["result"]
            assert call("session.read", project=selected["id"], session=session["session_id"])["result"]["messages"] == []
            assert call("session.events", project=selected["id"], session="../../other")["error"]["code"] == "invalid_parameters"
            assert call("settings.read")["result"]["providers"]
            assert call("session.watch", project=selected["id"], session=session["session_id"])["result"]["watching"]
            from mana_agent.services.execution_event_hub import ExecutionEventHub

            hub = ExecutionEventHub()
            observed = hub.publish({"type": "agent.routing", "title": "Route started"},
                                   repository_id=selected["id"], conversation_id=session["session_id"],
                                   execution_id="streamed")
            pushed = json.loads(reader.submit(read_frame, child.stdout).result(timeout=5))
            assert pushed["event"] == "session.activity"
            assert pushed["activity"]["event_id"] == observed["event_id"]
            assert pushed["activity"]["conversation_id"] == session["session_id"]
            assert pushed["activity"]["sequence"] == observed["sequence"]
        finally:
            child.stdin.close()
            try:
                child.wait(timeout=20)
            except subprocess.TimeoutExpired:
                child.kill()
                child.wait()
                raise
        assert child.returncode == 0


def test_desktop_routes_two_chats_before_checkout_admission(tmp_path, monkeypatch):
    from threading import Event
    from types import SimpleNamespace

    from mana_agent.runtime import protocol as p
    from mana_agent.runtime.desktop import DesktopRuntime
    from mana_agent.runtime.turn_admission import current_desktop_admission
    from mana_agent.services.activity_context import emit_activity

    monkeypatch.setenv("MANA_HOME", str(tmp_path / "home"))
    root = tmp_path / "project"
    root.mkdir()
    pushed = Event()
    release_a = Event()
    routed = {name: Event() for name in ("first", "second", "third")}
    entered = []

    def receive(event):
        if event.get("type") == "agent.checkout" and event.get("status") == "running":
            pushed.set()

    runtime = DesktopRuntime(activity_sink=receive)
    project = runtime.project_open(p.OpenProject(directory=str(root)))["id"]
    targets = {name: p.Start(project=project, session=runtime.session_create(p.Workspace(project=project))["session_id"],
                             turn=name, text=name) for name in routed}

    class Gateway:
        settings = SimpleNamespace()

        def process_turn(self, session_id, _text, *, turn_id, entry_routing_control, **_kwargs):
            emit_activity("agent.routing", title="Routed request", status="success")
            entry_routing_control.commit_decision()
            routed[turn_id].set()
            current_desktop_admission(root, session_id).enter_dispatch()
            entered.append(turn_id)
            if turn_id == "first":
                assert release_a.wait(5)
            return SimpleNamespace(answer="", error=None, mode="done", changed_files=[], warnings=[],
                                   execution_id=None, checkpoint_available=False, payload={})

    monkeypatch.setattr(runtime, "_gateway", lambda *_args, **_kwargs: Gateway())
    with ThreadPoolExecutor(max_workers=3) as executor:
        try:
            with workspace_writer(root):
                first = executor.submit(runtime.execution_start, targets["first"])
                assert routed["first"].wait(1)
                assert pushed.wait(1)
                second = executor.submit(runtime.execution_start, targets["second"])
                assert routed["second"].wait(1)
                assert not entered
                scope = p.Execution(project=project, session=targets["second"].session, turn="second")
                assert runtime.execution_cancel(scope) == {"cancelled": True}
                assert second.result(timeout=2)["error"] == "cancelled"
                third = executor.submit(runtime.execution_start, targets["third"])
                assert routed["third"].wait(1)
            deadline = time.monotonic() + 2
            while not entered and time.monotonic() < deadline:
                time.sleep(0.01)
            assert entered == ["first"]
            release_a.set()
            assert first.result(timeout=2)["mode"] == third.result(timeout=2)["mode"] == "done"
            assert entered == ["first", "third"]
        finally:
            release_a.set()
            runtime.close()


def test_desktop_delete_rejects_wrong_project_and_fences_late_writes(tmp_path, monkeypatch):
    from mana_agent.integrations.codex.runtime_environment import get_codex_session_home
    from mana_agent.integrations.codex.session_store import load_codex_session_thread, save_codex_session_thread
    from mana_agent.runtime import protocol as p
    from mana_agent.runtime.desktop import DesktopRuntime
    from mana_agent.runtime.ownership import WorkspaceBusyError, session_writer

    def reject_gateway_startup(*_args, **_kwargs):
        pytest.fail("Deleting an idle session must not open a model gateway")

    monkeypatch.setenv("MANA_HOME", str(tmp_path / "home"))
    monkeypatch.setattr("mana_agent.runtime.desktop.AgentChatGateway", reject_gateway_startup)
    runtime = DesktopRuntime()
    roots = [tmp_path / name for name in ("first", "second")]
    for root in roots:
        root.mkdir()
    first, second = (runtime.project_open(p.OpenProject(directory=str(root)))["id"] for root in roots)
    session = runtime.session_create(p.Workspace(project=first))["session_id"]
    record = runtime.projects.get_session(session)
    args = p.Session(project=first, session=session)
    codex_home = get_codex_session_home(first, session)
    save_codex_session_thread(first, session, "test-thread")
    try:
        assert load_codex_session_thread(first, session) == "test-thread"
        with pytest.raises(ValueError, match="does not belong"):
            runtime.session_delete(p.Session(project=second, session=session))
        with ThreadPoolExecutor(max_workers=1) as executor, session_writer(session):
            with pytest.raises(WorkspaceBusyError, match="active turn"):
                executor.submit(runtime.session_delete, args).result(timeout=5)
        assert runtime.session_delete(args) == {"deleted": True}
        assert runtime.session_list(p.Workspace(project=first)) == []
        assert not codex_home.exists()
        with pytest.raises(FileNotFoundError):
            runtime.projects.save_session(record)
        with pytest.raises(FileNotFoundError):
            runtime.sessions.history.append(session, role="assistant", content="late", turn_id="late")
        event = runtime.hub.publish({"type": "agent.started", "title": "late"}, conversation_id=session,
                                    execution_id="late", repository_id=first)
        assert event["visibility"] == "internal"
        assert not runtime.sessions.history.path(session).parent.exists()
    finally:
        runtime.close()


def test_execution_inspector_projects_scoped_durable_records(tmp_path, monkeypatch):
    from datetime import datetime, timedelta, timezone

    from mana_agent.execution_supervisor.models import AttemptRecord, EscrowResult, ExecutionState, TaskRecord, VerificationStatus
    from mana_agent.execution_supervisor.store import LocalExecutionStore
    from mana_agent.runtime.desktop import DesktopRuntime
    from mana_agent.runtime.protocol import OpenProject, Session, Workspace

    home = tmp_path / "home"
    monkeypatch.setenv("MANA_HOME", str(home))
    project = tmp_path / "project"
    project.mkdir()
    runtime = DesktopRuntime()
    project_id = runtime.project_open(OpenProject(directory=str(project)))["id"]
    session_id = runtime.session_create(Workspace(project=project_id))["session_id"]
    store = LocalExecutionStore(home / "execution")
    start = datetime.now(timezone.utc)
    attempt = AttemptRecord(task_id="task_visible", number=2, state="completed", lease_token="private-lease")
    result = EscrowResult(task_id="task_visible", payload={"changed_files": ["feature.py"], "private": "concealed"})
    store.create_task(TaskRecord(
        task_id="task_visible", repository_id=project_id, session_id=session_id,
        assigned_agent="lane:coding", attempt_ids=[attempt.attempt_id], result_id=result.result_id,
        state=ExecutionState.COMPLETED, verification_status=VerificationStatus.PASSED,
        started_at=start, finished_at=start + timedelta(seconds=3), token_usage=42,
        estimated_cost=0.001, estimated_cost_known=True, failure_reason="password=sensitive",
    ))
    store.save_attempt(attempt)
    store.save_result(result)
    store.create_task(TaskRecord(task_id="task_other_session", repository_id=project_id, session_id="session_other"))
    store.create_task(TaskRecord(task_id="task_other_project", repository_id="other_project", session_id=session_id))

    assert runtime.execution_inspect(Session(project=project_id, session=session_id)) == [{
        "id": "task_visible", "agent": "coding", "state": "completed", "verification": "passed",
        "waiting": "", "blocker": "password=[REDACTED]", "duration_ms": 3000, "tokens": 42,
        "estimated_cost": 0.001, "actual_cost": None, "files": ["feature.py"],
        "attempts": [{"id": attempt.attempt_id, "number": 2, "state": "completed"}],
    }]


def test_two_processes_cannot_admit_writes_for_the_same_checkout(tmp_path, monkeypatch):
    monkeypatch.setenv("MANA_HOME", str(tmp_path / "home"))
    project = tmp_path / "project"
    project.mkdir()
    runner = [
        sys.executable, "-c",
        """import sys
from pathlib import Path
from mana_agent.runtime.ownership import WorkspaceBusyError, workspace_writer
try:
    with workspace_writer(Path(sys.argv[1])):
        pass
except WorkspaceBusyError:
    sys.exit(12)
""", str(project),
    ]
    env = {**os.environ, "PYTHONPATH": os.path.abspath("src")}
    with workspace_writer(project):
        with workspace_writer(project):
            assert subprocess.run(runner, env=env, timeout=10).returncode == 12
    assert subprocess.run(runner, env=env, timeout=10).returncode == 0


@pytest.mark.skipif(not hasattr(signal, "SIGHUP"), reason="Unix PTY host signals its guard with SIGHUP")
def test_terminal_guard_forwards_host_hangup_and_releases_writer(tmp_path, monkeypatch):
    from mana_agent.runtime.ownership import WorkspaceBusyError

    monkeypatch.setenv("MANA_HOME", str(tmp_path / "home"))
    project = tmp_path / "project"
    project.mkdir()
    shell = tmp_path / "fixture-shell"
    shell.write_text(
        "#!/bin/sh\ntrap 'printf closed > stopped; exit 0' HUP\nprintf '%s' \"$$\" > ready\n"
        "while true; do sleep 0.1; done\n",
        encoding="utf-8",
    )
    shell.chmod(0o700)
    env = {**os.environ, "PYTHONPATH": os.path.abspath("src"), "SHELL": str(shell)}
    guard = subprocess.Popen([sys.executable, "-m", "mana_agent.runtime.terminal"], cwd=project, env=env)
    ready = project / "ready"
    try:
        deadline = time.monotonic() + 6
        while not ready.is_file() and guard.poll() is None and time.monotonic() < deadline:
            time.sleep(0.01)
        assert ready.is_file()
        with pytest.raises(WorkspaceBusyError), workspace_writer(project):
            pass
        guard.send_signal(signal.SIGHUP)
        assert guard.wait(timeout=6) == 0
        assert (project / "stopped").read_text() == "closed"
        with workspace_writer(project):
            pass
    finally:
        if guard.poll() is None:
            if ready.is_file() and (pid := ready.read_text()).isdigit():
                try:
                    os.kill(int(pid), signal.SIGHUP)
                except ProcessLookupError:
                    pass
            try:
                guard.wait(timeout=3)
            except subprocess.TimeoutExpired:
                guard.kill()
                guard.wait()


def test_git_commit_uses_approved_index_and_rejects_a_changed_preview(tmp_path, monkeypatch):
    import shutil

    from mana_agent.runtime.desktop import DesktopRuntime
    from mana_agent.runtime.protocol import GitApply, GitPreview, OpenProject

    if shutil.which("git") is None:
        pytest.skip("Git is required for Git operation coverage")
    monkeypatch.setenv("MANA_HOME", str(tmp_path / "home"))
    project = tmp_path / "project"
    project.mkdir()

    def git(*args):
        return subprocess.run(["git", *args], cwd=project, check=True, capture_output=True, text=True).stdout.strip()

    git("init", "-q")
    git("config", "user.name", "Test")
    git("config", "user.email", "test@example.org")
    git("config", "commit.gpgsign", "false")
    file = project / "test.txt"
    file.write_text("before\n")
    git("add", "--", "test.txt")
    git("commit", "-qm", "Initial")
    runtime = DesktopRuntime()
    selected = runtime.project_open(OpenProject(directory=str(project)))["id"]
    file.write_text("first\n")
    git("add", "--", "test.txt")
    preview = runtime.git_preview(GitPreview(project=selected, operation="commit", value="Stale change"))

    file.write_text("second\n")
    git("add", "--", "test.txt")
    with pytest.raises(ValueError, match="changed"):
        runtime.git_apply(GitApply(project=selected, action=preview["action"], digest=preview["digest"]))
    assert git("log", "-1", "--format=%s") == "Initial"

    preview = runtime.git_preview(GitPreview(project=selected, operation="commit", value="Approved change"))
    assert runtime.git_apply(GitApply(project=selected, action=preview["action"], digest=preview["digest"]))["ok"]
    assert git("log", "-1", "--format=%s") == "Approved change"
    assert git("show", "HEAD:test.txt") == "second"


def test_writer_keeps_the_project_locked_when_git_is_initialized(tmp_path, monkeypatch):
    import shutil

    if shutil.which("git") is None:
        pytest.skip("Git is required for checkout ownership coverage")
    monkeypatch.setenv("MANA_HOME", str(tmp_path / "home"))
    project = tmp_path / "project"
    project.mkdir()
    with workspace_writer(project):
        subprocess.run(["git", "init", "-q"], cwd=project, check=True)
        env = {**os.environ, "PYTHONPATH": os.path.abspath("src")}
        denied = subprocess.run(
            [sys.executable, "-c", "from pathlib import Path; from mana_agent.runtime.ownership import workspace_writer; "
             "workspace_writer(Path.cwd()).__enter__()"], cwd=project, env=env, capture_output=True,
            text=True, timeout=10,
        )
        assert denied.returncode != 0 and "WorkspaceBusyError" in denied.stderr
