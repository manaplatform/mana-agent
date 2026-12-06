"""Own the workspace write admission for an explicitly opened local PTY."""

from __future__ import annotations

import os
from pathlib import Path
import signal
import subprocess
import sys

from mana_agent.runtime.ownership import WorkspaceBusyError, workspace_writer


class _ShellShutdown(Exception):
    """Interrupt the guard's wait when the PTY host closes."""


def main() -> int:
    root = Path.cwd().resolve()
    if sys.platform == "win32":
        shell = [os.getenv("ComSpec") or "cmd.exe", "/D"]
    else:
        binary = os.getenv("SHELL") or ("/bin/zsh" if sys.platform == "darwin" else "/bin/sh")
        shell = [binary, "-i"]
    closing = False
    waiting = False

    def request_shutdown(_signum, _frame):
        nonlocal closing
        if not closing:
            closing = True
            if waiting:
                raise _ShellShutdown

    # Keyboard interrupts belong to the foreground terminal group. The PTY
    # host sends its shutdown signal to this guard process specifically.
    signals = [signal.SIGTERM]
    if hasattr(signal, "SIGHUP"):
        signals.append(signal.SIGHUP)
    handlers = {signum: signal.signal(signum, request_shutdown) for signum in signals}
    try:
        with workspace_writer(root):
            if closing:
                return 0
            with subprocess.Popen(shell, cwd=root) as process:
                handlers[signal.SIGINT] = signal.signal(signal.SIGINT, signal.SIG_IGN)
                try:
                    waiting = True
                    if not closing:
                        return process.wait()
                except _ShellShutdown:
                    pass
                finally:
                    waiting = False
                process.send_signal(getattr(signal, "SIGHUP", signal.SIGTERM))
                try:
                    return process.wait(timeout=2)
                except subprocess.TimeoutExpired:
                    process.kill()
                    return process.wait()
    except WorkspaceBusyError as exc:
        print(str(exc), file=sys.stderr)
        return 12
    except OSError:
        print("Could not start the configured project shell.", file=sys.stderr)
        return 126
    finally:
        for signum, handler in handlers.items():
            signal.signal(signum, handler)


if __name__ == "__main__":
    raise SystemExit(main())
