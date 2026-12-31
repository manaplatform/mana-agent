"""Opt-in monotonic timing for terminal startup."""

from __future__ import annotations

from contextvars import ContextVar
import logging
import os
import traceback
from pathlib import Path
from threading import Event
from time import monotonic
from typing import Callable, TypeVar
from uuid import uuid4

_import_started = monotonic()
_launch: ContextVar[tuple[str, float] | None] = ContextVar("tui_startup_launch", default=None)
_runtime_startup: ContextVar[tuple[Event, Callable[[str], None]] | None] = ContextVar(
    "tui_runtime_startup", default=None,
)
_logger = logging.getLogger(__name__)
_Result = TypeVar("_Result")


def start_timing() -> None:
    if os.environ.get("MANA_STARTUP_TIMING") == "1":
        _launch.set((uuid4().hex[:12], _import_started))


def mark_startup(stage: str, status: str = "ok") -> None:
    scope = _runtime_startup.get()
    if scope is not None:
        scope[1](stage)
    launch = _launch.get()
    if launch is not None:
        launch_id, started = launch
        _logger.info("TUI startup launch=%s stage=%s elapsed_ms=%.1f status=%s",
                     launch_id, stage, (monotonic() - started) * 1000, status)


def runtime_startup_cancellation() -> Event | None:
    scope = _runtime_startup.get()
    return scope[0] if scope is not None else None


def check_runtime_startup() -> None:
    cancelled = runtime_startup_cancellation()
    if cancelled is not None and cancelled.is_set():
        raise InterruptedError("TUI runtime initialization was cancelled")


def run_startup(
    factory: Callable[[Event, str | None], _Result],
    cancelled: Event,
    model: str | None,
    progress: Callable[[str], None],
) -> _Result:
    last_stage = "runtime_initialization"

    def report(stage: str) -> None:
        nonlocal last_stage
        last_stage = stage
        progress(stage)

    token = _runtime_startup.set((cancelled, report))
    try:
        return factory(cancelled, model)
    except Exception as error:
        if not cancelled.is_set():
            frame = traceback.extract_tb(error.__traceback__)[-1]
            # Exception messages can contain configuration values. The stage
            # and source location identify the failure without logging them.
            _logger.error("TUI runtime setup failed after %s: %s at %s:%d (%s)",
                          last_stage, type(error).__name__, Path(frame.filename).name,
                          frame.lineno, frame.name)
        raise
    finally:
        _runtime_startup.reset(token)
