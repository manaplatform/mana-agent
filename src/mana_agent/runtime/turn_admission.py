"""Desktop can route before taking the checkout lock used by execution."""

from __future__ import annotations

from contextlib import ExitStack, contextmanager
from contextvars import ContextVar
from functools import wraps
from pathlib import Path
from threading import Condition
from time import monotonic
from typing import TYPE_CHECKING, Callable, Iterator

from mana_agent.runtime.ownership import WorkspaceBusyError, _lock_paths, session_writer, workspace_writer
from mana_agent.services.activity_context import emit_activity

if TYPE_CHECKING:
    from mana_agent.gateway.entry_routing import EntryRoutingControl


_admission: ContextVar[DesktopTurnAdmission | None] = ContextVar("desktop_turn_admission", default=None)


def current_desktop_admission(root: Path, session_id: str) -> DesktopTurnAdmission | None:
    admission = _admission.get()
    if admission is not None and admission.root == root and admission.session == session_id:
        return admission
    return None


def guard_chat_turn(method):
    @wraps(method)
    def wrapped(gateway, session_id, *args, **kwargs):
        if current_desktop_admission(gateway.root, session_id) is not None:
            return method(gateway, session_id, *args, **kwargs)
        with workspace_writer(gateway.root), session_writer(session_id):
            return method(gateway, session_id, *args, **kwargs)
    return wrapped


class CheckoutWaiters:
    def __init__(self) -> None:
        self.changed = Condition()
        self.waiting: list[tuple[object, frozenset[Path]]] = []
        self.holders: dict[object, tuple[frozenset[Path], str]] = {}


class DesktopTurnAdmission:
    def __init__(
        self, root: Path, session: str, routing: EntryRoutingControl, waiters: CheckoutWaiters,
        *, validate: Callable[[], object], title: str,
    ) -> None:
        self.root = root
        self.session = session
        self.routing = routing
        self.waiters = waiters
        self.validate = validate
        self.title = title
        self.lifetime = ExitStack()
        self.claimed = False
        self.waited = False

    @contextmanager
    def bind(self) -> Iterator[None]:
        with self.lifetime:
            token = _admission.set(self)
            try:
                yield
            finally:
                _admission.reset(token)

    def enter_dispatch(self, *, checkout: bool = True) -> None:
        if self.claimed:
            return
        if not checkout:
            self.validate()
            self.routing.handoff()
            return
        started = monotonic()
        paths = _lock_paths(self.root)
        ticket = (object(), paths)
        changed = self.waiters.changed
        waiting = self.waiters.waiting
        with changed:
            waiting.append(ticket)
        try:
            while True:
                if self.routing.cancelled.is_set():
                    raise self.routing.cancellation_error()
                # Acquire in this thread so the gateway and the supervised
                # execution context inherit the original OS-backed claim.
                with changed:
                    ahead = waiting[:waiting.index(ticket)]
                    if not any(paths & earlier for _, earlier in ahead):
                        try:
                            with ExitStack() as claim:
                                claim.enter_context(workspace_writer(self.root))
                                self.validate()
                                self.routing.handoff()
                                self.waiters.holders[ticket[0]] = (paths, self.title)
                                self.lifetime.callback(self._release, ticket[0])
                                self.lifetime.enter_context(claim.pop_all())
                        except WorkspaceBusyError:
                            pass
                        else:
                            self.claimed = True
                            break
                    holder = next((title for held, title in self.waiters.holders.values() if paths & held), "")
                if not self.waited:
                    emit_activity("agent.checkout", title="Waiting for the checkout writer", status="running",
                                  summary=f"Current writer: {holder}" if holder else "Another client or an open shell holds the checkout.",
                                  operation_id=f"{self.routing.turn_id}:checkout")
                    self.waited = True
                with changed:
                    changed.wait(timeout=0.25)
        finally:
            with changed:
                waiting.remove(ticket)
                changed.notify_all()
            if self.waited:
                emit_activity("agent.checkout", title="Checkout acquired" if self.claimed else "Checkout wait ended",
                              status="success" if self.claimed else "cancelled",
                              operation_id=f"{self.routing.turn_id}:checkout",
                              duration_ms=int((monotonic() - started) * 1000))

    def _release(self, ticket: object) -> None:
        with self.waiters.changed:
            self.waiters.holders.pop(ticket, None)
            self.waiters.changed.notify_all()
