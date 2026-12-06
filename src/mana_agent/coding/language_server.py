"""Optional LSP from a scoped, authorized local sandbox, with bounded stdio."""
from __future__ import annotations

import json
import queue
import re
import threading
import time
from dataclasses import dataclass
from hashlib import sha256
from pathlib import Path, PurePosixPath
from urllib.parse import quote, unquote, urlsplit

from mana_agent.multi_agent.tools.tool_result import PreExecutionRejection
from mana_agent.tools.structural_analysis import checkout_marker, checked_source, language_for, source_bytes

_ROOT_URI = "file:///workspace"
_MAX_MESSAGE_BYTES = 512_000
_SESSION_IDLE_SECONDS = 60
_MAX_SNAPSHOT_BYTES = 8_000_000
_METHODS = {
    "definition": ("textDocument/definition", "definitionProvider"),
    "references": ("textDocument/references", "referencesProvider"),
    "implementations": ("textDocument/implementation", "implementationProvider"),
    "related_types": ("textDocument/typeDefinition", "typeDefinitionProvider"),
    "hover": ("textDocument/hover", "hoverProvider"),
    "document_symbols": ("textDocument/documentSymbol", "documentSymbolProvider"),
    "workspace_symbols": ("workspace/symbol", "workspaceSymbolProvider"),
    "diagnostics": ("textDocument/diagnostic", "diagnosticProvider"),
    "callers": ("callHierarchy/incomingCalls", "callHierarchyProvider"),
    "callees": ("callHierarchy/outgoingCalls", "callHierarchyProvider"),
}
_POSITIONLESS = {"document_symbols", "workspace_symbols", "diagnostics"}
_LSP_LANGUAGE_IDS = {"jsx": "javascriptreact", "tsx": "typescriptreact"}


class LanguageServerError(RuntimeError):
    pass


@dataclass(frozen=True)
class ServerConfig:
    image: str
    argv: tuple[str, ...]

    @classmethod
    def from_settings(cls, config):
        image, argv = config.get("image"), config.get("argv")
        if (not isinstance(image, str) or not re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9./:@_-]{0,255}", image)
                or not isinstance(argv, list) or not 1 <= len(argv) <= 24
                or any(not isinstance(arg, str) or not arg or len(arg) > 500 or "\x00" in arg for arg in argv)
                or not PurePosixPath(argv[0]).is_absolute()
                or ".." in PurePosixPath(argv[0]).parts):
            raise LanguageServerError("Configure a local image and an absolute server executable with fixed argv")
        return cls(image, tuple(argv))


def _frame(message):
    body = json.dumps(message, ensure_ascii=False, separators=(",", ":")).encode()
    if len(body) > _MAX_MESSAGE_BYTES:
        raise LanguageServerError("Language-server request exceeds its message limit")
    return f"Content-Length: {len(body)}\r\n\r\n".encode() + body


def _read_frame(stream):
    headers = {}
    for _ in range(12):
        line = stream.readline(1025)
        if line == b"\r\n":
            break
        if not line:
            raise EOFError
        if len(line) > 1024 or not line.endswith(b"\r\n") or b":" not in line:
            raise LanguageServerError("Invalid language-server framing")
        name, value = line.split(b":", 1)
        if name.lower() in headers:
            raise LanguageServerError("Duplicate language-server header")
        headers[name.lower()] = value.strip()
    else:
        raise LanguageServerError("Too many language-server headers")
    size = headers.get(b"content-length", b"")
    if not size.isdigit() or len(size) > 8 or not 0 < int(size) <= _MAX_MESSAGE_BYTES:
        raise LanguageServerError("Language-server message exceeds its size limit")
    data = stream.read(int(size))
    if len(data) != int(size):
        raise EOFError
    message = json.loads(data)
    if not isinstance(message, dict) or message.get("jsonrpc") != "2.0":
        raise LanguageServerError("Invalid language-server protocol response")
    return message


def _uri(path: str) -> str:
    return _ROOT_URI + "/" + quote(path, safe="/")


def _path(uri: str, documents: dict) -> str | None:
    try:
        parsed = urlsplit(uri)
    except ValueError:
        return None
    prefix = "/workspace/"
    if parsed.scheme != "file" or parsed.netloc or parsed.query or parsed.fragment or not parsed.path.startswith(prefix):
        return None
    path = unquote(parsed.path[len(prefix):])
    return path if path in documents else None


def _lines(document: bytes):
    return document.decode("utf-8").split("\n")


def _position(document, line, column, encoding):
    lines = _lines(document)
    if not 1 <= line <= len(lines):
        raise LanguageServerError("Selected line is outside the admitted document")
    text = lines[line - 1].removesuffix("\r")
    if not 1 <= column <= len(text) + 1:
        raise LanguageServerError("Selected column is outside the admitted line")
    return {"line": line - 1, "character": _units(text[:column - 1], encoding)}


def _units(text: str, encoding: str) -> int:
    if encoding == "utf-32":
        return len(text)
    if encoding == "utf-8":
        return len(text.encode("utf-8"))
    return len(text.encode("utf-16-le")) // 2


def _column(text: str, units: int, encoding: str) -> int:
    if units < 0:
        raise ValueError("negative language-server position")
    for index, char in enumerate(text):
        if units == 0:
            return index + 1
        units -= _units(char, encoding)
    if units != 0:
        raise ValueError("position exceeds the document")
    return len(text) + 1


class LanguageSession:
    def __init__(self, transport, documents, check):
        self.transport = transport
        self.documents = {}
        self.versions = {}
        self.digests = {}
        self.received = queue.Queue(maxsize=32)
        self.writes = queue.Queue(maxsize=8)
        self.stopped = threading.Event()
        self.sequence = 0
        self.idle_timer = None
        self.diagnostics = {}
        self.encoding = "utf-16"
        self.lock = threading.RLock()
        self.reader = threading.Thread(target=self._read, name="mana-lsp-reader", daemon=True)
        self.writer = threading.Thread(target=self._write, name="mana-lsp-writer", daemon=True)
        self.reader.start()
        self.writer.start()
        try:
            result = self.request("initialize", {"processId": None, "rootUri": _ROOT_URI,
                "workspaceFolders": [{"uri": _ROOT_URI, "name": "workspace"}],
                "capabilities": {"general": {"positionEncodings": ["utf-8", "utf-16", "utf-32"]},
                    "workspace": {"configuration": False, "applyEdit": False},
                    "textDocument": {"synchronization": {"dynamicRegistration": False},
                                     "documentSymbol": {"hierarchicalDocumentSymbolSupport": True}}}}, check, timeout=8)
            self.capabilities = result.get("capabilities", {}) if isinstance(result, dict) else {}
            if not isinstance(self.capabilities, dict):
                raise LanguageServerError("Invalid language-server capabilities")
            self.encoding = self.capabilities.get("positionEncoding", "utf-16")
            if self.encoding not in {"utf-8", "utf-16", "utf-32"}:
                raise LanguageServerError("Unsupported language-server position encoding")
            self.send({"method": "initialized", "params": {}})
            self.sync(documents, check)
        except BaseException:
            self.close(graceful=False)
            raise

    def _read(self):
        try:
            while not self.stopped.is_set():
                message = _read_frame(self.transport.stdout)
                self.received.put(message, timeout=0.5)
        except (EOFError, OSError, ValueError, RecursionError, LanguageServerError, queue.Full):
            self.stopped.set()

    def _write(self):
        try:
            while not self.stopped.is_set():
                try:
                    frame = self.writes.get(timeout=0.2)
                except queue.Empty:
                    continue
                self.transport.stdin.write(frame)
                self.transport.stdin.flush()
        except (OSError, ValueError):
            self.stopped.set()

    def send(self, message):
        if self.stopped.is_set():
            raise LanguageServerError("Language server has stopped")
        try:
            self.writes.put(_frame({"jsonrpc": "2.0", **message}), timeout=0.3)
        except queue.Full as exc:
            raise LanguageServerError("Language server is not reading its input") from exc

    def request(self, method, params, check, *, timeout=5):
        self.sequence += 1
        request_id = self.sequence
        self.send({"id": request_id, "method": method, **({"params": params} if params is not None else {})})
        deadline = time.monotonic() + timeout
        try:
            while time.monotonic() < deadline:
                check()
                if self.stopped.is_set() and self.received.empty():
                    raise LanguageServerError("Language server closed before replying")
                try:
                    message = self.received.get(timeout=0.05)
                except queue.Empty:
                    continue
                if "method" in message:
                    self._server_message(message)
                elif message.get("id") == request_id:
                    if "error" in message:
                        raise LanguageServerError("Language server rejected the selected request")
                    if "result" not in message:
                        raise LanguageServerError("Language server returned an incomplete reply")
                    return message["result"]
            raise TimeoutError("Language-server request exceeded its deadline")
        except (InterruptedError, TimeoutError):
            if not self.stopped.is_set():
                try:
                    self.send({"method": "$/cancelRequest", "params": {"id": request_id}})
                except LanguageServerError:
                    pass
            raise

    def _server_message(self, message):
        method = message["method"]
        if "id" in message:
            # In particular, never execute workspace/applyEdit, configuration, or commands.
            self.send({"id": message["id"], "error": {"code": -32601, "message": "Client method unavailable"}})
        elif method == "textDocument/publishDiagnostics":
            params = message.get("params")
            if isinstance(params, dict):
                path = _path(str(params.get("uri", "")), self.documents)
                if path and (params.get("version") == self.versions.get(path)
                             or params.get("version") is None and self.versions.get(path) == 1):
                    rows = params.get("diagnostics", [])
                    self.diagnostics[path] = rows[:40] if isinstance(rows, list) else []

    def sync(self, documents, check=lambda: None):
        sync = self.capabilities.get("textDocumentSync")
        sync_kind = sync.get("change", 0) if isinstance(sync, dict) else sync
        should_open = sync.get("openClose", False) if isinstance(sync, dict) else sync in {1, 2}
        for path, data in documents.items():
            check()
            old = self.documents.get(path)
            if old == data:
                continue
            self.versions[path] = self.versions.get(path, 0) + 1
            version = self.versions[path]
            document = {"uri": _uri(path), "version": version}
            if old is None and should_open:
                language = language_for(path)
                self.send({"method": "textDocument/didOpen", "params": {"textDocument": {
                    **document, "text": data.decode("utf-8"), "languageId": _LSP_LANGUAGE_IDS.get(language, language)}}})
            elif old is not None:
                self.diagnostics.pop(path, None)
                if sync_kind not in {1, 2}:
                    raise LanguageServerError("Server does not support updating an open document")
                change = {"text": data.decode("utf-8")}
                if sync_kind == 2:
                    old_lines = _lines(old)
                    change["range"] = {"start": {"line": 0, "character": 0},
                                       "end": {"line": len(old_lines) - 1,
                                               "character": _units(old_lines[-1], self.encoding)}}
                self.send({"method": "textDocument/didChange", "params": {
                    "textDocument": document, "contentChanges": [change]}})
            self.documents[path] = data
            self.digests[path] = sha256(data).hexdigest()

    def schedule_close(self):
        if self.idle_timer:
            self.idle_timer.cancel()
        self.idle_timer = threading.Timer(_SESSION_IDLE_SECONDS, self.close)
        self.idle_timer.daemon = True
        self.idle_timer.start()

    def close(self, graceful=True):
        with self.lock:
            if self.idle_timer:
                self.idle_timer.cancel()
            if graceful and not self.stopped.is_set():
                try:
                    self.request("shutdown", None, lambda: None, timeout=0.5)
                    self.send({"method": "exit"})
                    self.transport.finish()
                except (TimeoutError, LanguageServerError, OSError):
                    pass
            self.stopped.set()
            self.transport.close()
            for thread in (self.reader, self.writer):
                thread.join(timeout=0.25)

    def navigate(self, action, path, arguments, check):
        method, capability = _METHODS[action]
        if not self.capabilities.get(capability):
            if action == "diagnostics" and path in self.diagnostics:
                return self._observations(action, path, {"items": self.diagnostics[path]}, arguments)
            raise LanguageServerError("The configured server does not advertise this operation")
        params = {"textDocument": {"uri": _uri(path)}}
        if action not in _POSITIONLESS:
            params["position"] = _position(self.documents[path], arguments.get("line", 1), arguments.get("column", 1), self.encoding)
        if action == "workspace_symbols":
            params = {"query": str(arguments.get("query") or arguments.get("symbol") or "")}
        if action == "references":
            params["context"] = {"includeDeclaration": False}
        if action in {"callers", "callees"}:
            items = self.request("textDocument/prepareCallHierarchy", params, check) or []
            if len(items) != 1 or not isinstance(items[0], dict) or _path(str(items[0].get("uri", "")), self.documents) != path:
                raise LanguageServerError("Select a single call hierarchy item in the admitted document")
            params = {"item": items[0]}
        raw = self.request(method, params, check)
        return self._observations(action, path, raw, arguments)

    def _observations(self, action, path, raw, arguments):
        if action == "hover":
            if not isinstance(raw, dict):
                return [], False
            position = {"line": arguments.get("line", 1) - 1, "character": 0}
            ranged = raw.get("range") or {"start": position, "end": position}
            return self._locations([{"uri": _uri(path), "range": ranged,
                                     "hover": json.dumps(raw.get("contents"), ensure_ascii=False)[:1800]}], path)
        if action == "diagnostics":
            items = raw.get("items", []) if isinstance(raw, dict) else []
            raw = [{"uri": _uri(path), "range": row["range"], "diagnostic": str(row.get("message", ""))[:500],
                    "code": str(row.get("code", ""))[:80], "severity": row.get("severity")}
                   for row in items[:100] if isinstance(row, dict) and "range" in row] if isinstance(items, list) else []
        rows = raw if isinstance(raw, list) else [raw] if isinstance(raw, dict) else []
        return self._locations(rows, path)

    def _locations(self, rows, default_path):
        locations = []
        stack = [(row, "") for row in reversed(rows[:100])]
        examined = 0
        while stack and examined < 100:
            examined += 1
            row, parent = stack.pop()
            if not isinstance(row, dict):
                continue
            item = row.get("from") or row.get("to") or row.get("location") or row
            if not isinstance(item, dict):
                continue
            uri = item.get("uri") or item.get("targetUri") or (_uri(default_path) if ("selectionRange" in item or "children" in row) else "")
            path = _path(str(uri), self.documents)
            ranged = item.get("targetSelectionRange") or item.get("selectionRange") or item.get("range")
            if not path or not isinstance(ranged, dict):
                continue
            try:
                start, end = ranged["start"], ranged["end"]
                first, last = start["line"], end["line"]
                lines = _lines(self.documents[path])
                if (type(first) is not int or type(last) is not int or not 0 <= first <= last < len(lines)
                        or type(start["character"]) is not int or type(end["character"]) is not int):
                    continue
                column = _column(lines[first].removesuffix("\r"), start["character"], self.encoding)
                end_column = _column(lines[last].removesuffix("\r"), end["character"], self.encoding)
                if first == last and end_column < column:
                    continue
            except (KeyError, ValueError, TypeError):
                continue
            name = str(row.get("name", item.get("name", "")))[:240]
            qualified = f"{parent}.{name}" if name and parent else name
            revision = self.digests[path]
            end_line = max(first + 1, last + bool(end_column > 1))
            locations.append({"file": path, "line": first + 1, "start_line": first + 1, "end_line": end_line,
                "column": column, "name": name, "qualified_name": qualified, "parent": parent,
                "kind": row.get("kind", item.get("kind")), "resolution": "server_resolved", "backend": "lsp",
                "language": language_for(path), "sha256": revision,
                **{field: row[field] for field in ("hover", "diagnostic", "code", "severity") if field in row},
                "source_evidence": {"path": path, "source_kind": "file", "sha256": revision,
                                    "start_line": first + 1, "end_line": end_line, "symbol": qualified}})
            children = row.get("children", [])
            if isinstance(children, list):
                stack.extend((child, qualified) for child in reversed(children[:100]))
        return locations, bool(stack or len(rows) > 100)


class LanguageServerNavigation:
    """Own at most one reusable process for the current assignment."""
    def __init__(self, settings):
        self.settings = settings
        self.session = None
        self.key = None
        self.lock = threading.Lock()

    def close(self):
        with self.lock:
            if self.session is not None:
                self.session.close()
                self.session = None
                self.key = None

    def run(self, operation, arguments):
        from mana_agent.coding.programmatic import execute_coding_shell_action
        from mana_agent.execution.providers.local_docker import LocalDockerProvider
        from mana_agent.transactional_actions.adapters import ShellActionAdapter
        from mana_agent.transactional_actions.runtime import default_action_gateway

        authority = operation.authority
        if authority.workspace.sandbox == "readOnly" or authority.authorize is None:
            return PreExecutionRejection(ok=False, error_code="TOOL_NOT_AUTHORIZED",
                                         error="An authorized coding command scope is required to start a language server")
        authority.authorize("run_command")
        operation.validate_live()
        root = authority.workspace.worktree_path.resolve()
        path = arguments.get("path")
        language = language_for(path or "")
        selected = self.settings.get(language) or self.settings.get({"tsx": "typescript", "jsx": "javascript"}.get(language))
        if not selected or not path:
            return PreExecutionRejection(ok=False, error_code="MISSING_DEPENDENCY",
                                         error="No language server is configured for this file. Select structural or text navigation.")
        configuration = ServerConfig.from_settings(selected)
        action = arguments["operation"]
        if action not in _METHODS:
            return PreExecutionRejection(ok=False, error_code="UNSUPPORTED_OPERATION",
                                         error="Select a supported language-server operation")
        names = tuple(sorted({path, *(arguments.get("paths") or [])}))
        task = authority.taskboard.get_task(operation.request.task_id) if authority.taskboard else None
        allowed = (getattr(task, "coding_assignment", {}) or {}).get("allowed_scope") or ()
        if allowed and "." not in allowed and any(
            not any(name == scope or name.startswith(scope + "/") for scope in allowed) for name in names
        ):
            raise PermissionError("Language-server documents exceed the assigned source scope")
        if len(names) > 32:
            raise LanguageServerError("Select at most 32 explicit documents for a language-server session")
        documents = {}
        size = 0
        for name in names:
            operation.check_active()
            if not language_for(name):
                raise LanguageServerError("Only source documents can enter the language-server snapshot")
            data = source_bytes(checked_source(root, name))
            size += len(data)
            if len(data) > 200_000 or size > _MAX_SNAPSHOT_BYTES:
                raise LanguageServerError("Selected documents exceed the language-server snapshot limit")
            data.decode("utf-8")
            documents[name] = data
        expected = arguments.get("sha256")
        if expected and sha256(documents[path]).hexdigest() != expected:
            return {"ok": False, "stale": True, "error_code": "STALE_EVIDENCE",
                    "error": "Selected symbol no longer matches the observed source revision."}
        marker = checkout_marker(root, authority.workspace.repository_path)
        key = (configuration, names, marker)
        with self.lock:
            active = self.session
            if active and (self.key != key or active.stopped.is_set()):
                active.close()
                self.session = active = None
            if active is None:
                provider = LocalDockerProvider()
                try:
                    launch = provider.language_server_launch(configuration.image, configuration.argv)
                except (OSError, RuntimeError, TimeoutError) as exc:
                    raise LanguageServerError("A local Docker daemon and the configured server image are required") from exc
                hashes = {name: sha256(data).hexdigest() for name, data in documents.items()}
                started = time.monotonic()

                class ApprovedServer(ShellActionAdapter):
                    def execute(adapter, _action):
                        operation.validate_live()
                        transport = launch.open(documents)
                        try:
                            session = LanguageSession(transport, documents, operation.check_active)
                        except BaseException:
                            transport.close()
                            raise
                        self.session, self.key = session, key
                        return {"returncode": 0, "stdout": "Language-server initialization acknowledged", "stderr": ""}

                adapter = ApprovedServer(argv=launch.approval_argv(), cwd=root, environment={}, expected_outputs=[],
                    parent_task_id=operation.request.task_id, actor="tool_worker", originating_agent=authority.actor_id,
                    idempotency_key=f"language-server:{operation.request.task_id}:{operation.request.tool_call_id}",
                    allow_command_result_verification=True,
                    policy_context={"kind": "language_server", "network": "none", "read_only": True,
                                    "admitted_document_hashes": hashes})
                approval = execute_coding_shell_action(default_action_gateway(root), adapter,
                    approval_id=arguments.get("action_approval_id", ""), wait_for_approval=False)
                if approval.get("permission_required") or not approval.get("ok"):
                    return approval
                active = self.session
                if active is None:
                    raise LanguageServerError("The previous launch is settled. Select a new request to start another session.")
                operation.emit("tool.language_server", backend="lsp", language=language,
                               startup_ms=round((time.monotonic() - started) * 1000))
            with active.lock:
                if active.idle_timer:
                    active.idle_timer.cancel()
                try:
                    if active.documents != documents:
                        for name, data in documents.items():
                            if active.documents.get(name) != data:
                                active.transport.update(name, data)
                        active.sync(documents, operation.check_active)
                    rows, truncated = active.navigate(action, path, arguments, operation.check_active)
                    for name, version in documents.items():
                        operation.check_active()
                        if source_bytes(checked_source(root, name)) != version:
                            return {"ok": False, "stale": True, "error_code": "STALE_EVIDENCE",
                                    "error": "Selected source changed while the language server was working."}
                    operation.validate_live()
                    if checkout_marker(root, authority.workspace.repository_path) != marker:
                        return {"ok": False, "stale": True, "error_code": "STALE_EVIDENCE",
                                "error": "The checkout changed while the language server was working."}
                    limit = max(1, min(arguments.get("limit", 100), 100))
                    return {"ok": True, "backend": "lsp", "resolution": "server_resolved", "scope": list(names),
                            "locations": rows[:limit], "truncated": truncated or len(rows) > limit}
                except BaseException:
                    active.close(graceful=False)
                    self.session = self.key = None
                    raise
                finally:
                    if self.session is active:
                        active.schedule_close()
