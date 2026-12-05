"""Exercise the LSP wire protocol using a deterministic in-process stdio fixture."""
import socket
import threading
from types import SimpleNamespace

import pytest

from mana_agent.coding.language_server import (
    LanguageServerNavigation, LanguageSession, _frame, _read_frame,
)


class MockTransport:
    def __init__(self, *, respond=True):
        self.client, self.server = socket.socketpair()
        self.stdin = self.client.makefile("wb")
        self.stdout = self.client.makefile("rb")
        self.messages = []
        self.respond = respond
        self.closed = False
        self.worker = threading.Thread(target=self._serve, daemon=True)
        self.worker.start()

    def _serve(self):
        with self.server.makefile("rb") as stream:
            try:
                while True:
                    request = _read_frame(stream)
                    self.messages.append(request)
                    name = request.get("method")
                    if name == "exit":
                        break
                    if "id" not in request or not name:
                        continue
                    if name == "initialize":
                        result = {"capabilities": {"positionEncoding": "utf-16", "textDocumentSync": 2,
                                                   "definitionProvider": True, "referencesProvider": True}}
                    elif name == "textDocument/definition" and self.respond:
                        self.server.sendall(_frame({"jsonrpc": "2.0", "id": "server-id", "method": "workspace/applyEdit",
                                                    "params": {"edit": {}}}))
                        selection_range = {"start": {"line": 0, "character": 2}, "end": {"line": 0, "character": 5}}
                        result = [{"uri": "file:///workspace/selected.ts", "range": selection_range},
                                  {"uri": "file:///workspace/../secret.ts", "range": selection_range},
                                  {"uri": "file:///host/secrets.ts", "range": selection_range}]
                    elif name == "shutdown":
                        result = None
                    else:
                        continue
                    self.server.sendall(_frame({"jsonrpc": "2.0", "id": request["id"], "result": result}))
            except (OSError, EOFError):
                pass

    def finish(self):
        self.worker.join(timeout=0.5)

    def close(self):
        if self.closed:
            return
        self.closed = True
        for channel in (self.client, self.server):
            try:
                channel.shutdown(socket.SHUT_RDWR)
            except OSError:
                pass
            channel.close()
        self.worker.join(timeout=0.5)
        try:
            self.stdin.close()
        except OSError:
            pass
        self.stdout.close()


def test_mock_server_sync_requests_and_filters_untrusted_results():
    transport = MockTransport()
    session = LanguageSession(transport, {"selected.ts": "🙂foo()\n".encode()}, lambda: None)
    session.sync({"selected.ts": "🙂bar()\n".encode()})
    rows, truncated = session.navigate("definition", "selected.ts", {"line": 1, "column": 2}, lambda: None)
    session.close()
    assert not truncated
    assert [(row["file"], row["line"], row["column"]) for row in rows] == [("selected.ts", 1, 2)]
    assert rows[0]["resolution"] == "server_resolved"
    by_method = {row.get("method"): row for row in transport.messages if row.get("method")}
    assert by_method["textDocument/didChange"]["params"]["textDocument"]["version"] == 2
    assert by_method["textDocument/definition"]["params"]["position"]["character"] == 2
    assert by_method["shutdown"]["id"] != by_method["textDocument/definition"]["id"]
    assert any(row.get("id") == "server-id" and row["error"]["code"] == -32601 for row in transport.messages)
    assert transport.closed


def test_lsp_cancellation_and_timeout_release_the_transport():
    transport = MockTransport(respond=False)
    session = LanguageSession(transport, {"selected.ts": b"const a = 1;"}, lambda: None)

    def cancel():
        raise InterruptedError("cancelled")

    try:
        with pytest.raises(InterruptedError, match="cancelled"):
            session.request("textDocument/definition", {}, cancel, timeout=0.1)
        with pytest.raises(TimeoutError, match="deadline"):
            session.request("textDocument/definition", {}, lambda: None, timeout=0.1)
    finally:
        session.close(graceful=False)
    assert transport.closed


def test_lsp_refuses_to_launch_without_existing_command_authority(monkeypatch):
    def unauthorized(*_args, **_kwargs):
        pytest.fail("LSP process creation was attempted")

    monkeypatch.setattr("mana_agent.execution.providers.local_docker.LocalDockerProvider.language_server_launch", unauthorized)
    workspace = SimpleNamespace(sandbox="readOnly")
    authority = SimpleNamespace(workspace=workspace, authorize=None)
    operation = SimpleNamespace(authority=authority)
    result = LanguageServerNavigation({"typescript": {"image": "local", "argv": ["/server"]}}).run(
        operation, {"path": "example.ts", "operation": "definition"})
    assert result["error_code"] == "TOOL_NOT_AUTHORIZED"


def test_lazy_lsp_launch_requires_exact_approval_and_reuses_the_session(tmp_path, monkeypatch):
    root = tmp_path.resolve()
    (root / "selected.ts").write_text("🙂foo()\n", encoding="utf-8")
    launched, approvals, authorized = [], [], []

    class Launch:
        @staticmethod
        def approval_argv():
            return ["docker", "run", "--network=none", "--read-only", "test-image", "/server"]

        @staticmethod
        def open(documents):
            assert list(documents) == ["selected.ts"]
            transport = MockTransport()
            launched.append(transport)
            return transport

    monkeypatch.setattr("mana_agent.execution.providers.local_docker.LocalDockerProvider.language_server_launch",
                        lambda *_: Launch())
    monkeypatch.setattr("mana_agent.transactional_actions.runtime.default_action_gateway", lambda _: object())

    def run_approved(_gateway, adapter, *, approval_id, wait_for_approval):
        assert not wait_for_approval
        action = adapter.build_intent()
        approvals.append(action.normalized_arguments["policy_context"]["admitted_document_hashes"])
        if not approval_id:
            return {"ok": False, "permission_required": True, "action_id": "action", "inbox_item_id": "inbox"}
        assert approval_id == "exact-grant"
        return {"ok": True, **adapter.execute(action)}

    monkeypatch.setattr("mana_agent.coding.programmatic.execute_coding_shell_action", run_approved)
    operation = SimpleNamespace(
        authority=SimpleNamespace(workspace=SimpleNamespace(
            sandbox="workspaceWrite", worktree_path=root, repository_path=root),
            authorize=authorized.append, taskboard=None, actor_id="coding"),
        request=SimpleNamespace(task_id="task", tool_call_id="lookup"),
        check_active=lambda: None, validate_live=lambda: None, emit=lambda *_args, **_kwargs: None,
    )
    navigation = LanguageServerNavigation({"typescript": {"image": "test-image", "argv": ["/server"]}})
    selection = {"path": "selected.ts", "operation": "definition", "line": 1, "column": 2}
    try:
        assert not launched
        pending = navigation.run(operation, selection)
        assert pending["permission_required"] and not launched
        approved = navigation.run(operation, {**selection, "action_approval_id": "exact-grant"})
        assert approved["locations"][0]["file"] == "selected.ts"
        assert navigation.run(operation, selection)["ok"]
        assert len(launched) == 1 and approvals[0] == approvals[1]
        assert authorized == ["run_command"] * 3
    finally:
        navigation.close()
    assert launched[0].closed
