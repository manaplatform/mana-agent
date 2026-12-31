"""Serve the bundled local runtime over the parent process's private pipes."""

from __future__ import annotations

import logging
import os
import sys
import threading
from concurrent.futures import ThreadPoolExecutor
from queue import Empty, Full, Queue

from pydantic import ValidationError

from mana_agent._version import get_version
from mana_agent.runtime.protocol import METHODS, PROTOCOL_VERSION, InvalidFrame, Request, encode_frame, read_frame

logger = logging.getLogger(__name__)


def run(source, destination) -> int:
    from mana_agent.chat.activity import safe_text
    from mana_agent.chat.activity import is_public_activity
    from mana_agent.runtime.desktop import MAX_ACTIVE_TURNS, DesktopRuntime, public_payload
    from mana_agent.runtime.ownership import WorkspaceBusyError

    writer = threading.Lock()
    inflight = threading.Lock()
    slots = set()
    runtime = None
    activity = Queue(maxsize=256)
    closing = threading.Event()

    def send_activity():
        while not closing.is_set():
            try:
                event = activity.get(timeout=0.25)
            except Empty:
                continue
            try:
                frame = encode_frame({"event": "session.activity", "activity": public_payload(event)})
            except (InvalidFrame, ValueError):
                continue
            try:
                with writer:
                    destination.write(frame)
                    destination.flush()
            except (BrokenPipeError, ValueError):
                return

    def publish(event):
        if closing.is_set() or not is_public_activity(event):
            return
        try:
            activity.put_nowait(event)
        except Full:
            # The durable session journal supplies replay when the renderer falls behind.
            pass

    def reply(request_id, *, result=None, code=None, message=None):
        response = {"id": request_id, "error": {"code": code, "message": message}} if code else {
            "id": request_id, "result": public_payload(result),
        }
        try:
            frame = encode_frame(response)
        except (InvalidFrame, ValueError):
            frame = encode_frame({"id": request_id, "error": {
                "code": "response_limit", "message": "The runtime response exceeded its transport limit.",
            }})
        with writer:
            destination.write(frame)
            destination.flush()

    def dispatch(request, params, routing=None):
        try:
            response = {"result": runtime.execution_start(params, routing=routing) if routing is not None
                        else runtime.dispatch(request.method, params)}
        except (WorkspaceBusyError, FileNotFoundError, PermissionError, ValueError, LookupError) as exc:
            response = {"code": "workspace_busy" if isinstance(exc, WorkspaceBusyError) else "request_failed",
                        "message": safe_text(exc)}
        except Exception as exc:
            logger.warning("Desktop runtime operation %s failed (%s)", request.method, type(exc).__name__)
            response = {"code": "runtime_error", "message": "The runtime operation failed."}
        with inflight:
            slots.remove(request.id)
        try:
            reply(request.id, **response)
        except BrokenPipeError:
            pass

    with (
        ThreadPoolExecutor(max_workers=6, thread_name_prefix="desktop-runtime") as pool,
        ThreadPoolExecutor(max_workers=MAX_ACTIVE_TURNS, thread_name_prefix="desktop-turn") as turns,
        ThreadPoolExecutor(max_workers=2, thread_name_prefix="desktop-model-metadata") as metadata,
    ):
        try:
            while (frame := read_frame(source)) is not None:
                try:
                    request = Request.model_validate_json(frame)
                except ValidationError:
                    # An untrusted or missing request id cannot be correlated.
                    raise InvalidFrame("Malformed request envelope") from None
                model = METHODS.get(request.method)
                if model is None:
                    reply(request.id, code="unknown_method", message="This runtime operation is unavailable.")
                    continue
                try:
                    params = model.model_validate(request.params)
                except ValidationError:
                    reply(request.id, code="invalid_parameters", message="The runtime request has invalid parameters.")
                    continue
                if request.method == "runtime.hello":
                    if runtime is not None or params.protocol != PROTOCOL_VERSION:
                        reply(request.id, code="protocol_mismatch", message="The Desktop and runtime protocol versions differ.")
                        continue
                    runtime = DesktopRuntime(activity_sink=publish)
                    reply(request.id, result={"protocol": PROTOCOL_VERSION, "runtime_version": get_version()})
                    threading.Thread(target=send_activity, name="desktop-activity", daemon=True).start()
                    continue
                if runtime is None:
                    reply(request.id, code="not_initialized", message="Negotiate the runtime protocol first.")
                    continue
                with inflight:
                    if request.id in slots:
                        raise InvalidFrame("A request id is already in use")
                    if len(slots) >= 24:
                        reply(request.id, code="busy", message="The runtime request queue is full.")
                        continue
                    slots.add(request.id)
                if request.method == "execution.start":
                    try:
                        routing = runtime.reserve_turn(params)
                    except (WorkspaceBusyError, ValueError) as exc:
                        with inflight:
                            slots.remove(request.id)
                        reply(request.id, code="workspace_busy" if isinstance(exc, WorkspaceBusyError) else "request_failed",
                              message=safe_text(exc))
                    else:
                        turns.submit(dispatch, request, params, routing)
                elif request.method == "settings.model_capabilities":
                    metadata.submit(dispatch, request, params)
                else:
                    pool.submit(dispatch, request, params)
        except (InvalidFrame, BrokenPipeError):
            return 1
        finally:
            closing.set()
            if runtime is not None:
                runtime.close()
    return 0


def main() -> int:
    # Keep both protocol pipes private. In particular, Git for Windows probes
    # inherited stdin at startup, which can hang while the sidecar reads it.
    stdin_fd = sys.stdin.fileno()
    stdout_fd = sys.stdout.fileno()
    with (
        os.fdopen(os.dup(stdin_fd), "rb") as source,
        os.fdopen(os.dup(stdout_fd), "wb") as destination,
    ):
        with open(os.devnull, "rb") as empty_input:
            os.dup2(empty_input.fileno(), stdin_fd)
        os.dup2(sys.stderr.fileno(), stdout_fd)
        return run(source, destination)


if __name__ == "__main__":
    raise SystemExit(main())
