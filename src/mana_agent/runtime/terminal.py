"""Own the workspace write admission for an explicitly opened local PTY."""

from __future__ import annotations

import os
from pathlib import Path
import signal
import subprocess
import sys

from mana_agent.runtime.ownership import WorkspaceBusyError, workspace_writer


def main() -> int:
    root = Path.cwd().resolve()
    if sys.platform == "win32":
        shell = [os.getenv("ComSpec") or "cmd.exe", "/D"]
    else:
        binary = os.getenv("SHELL") or ("/bin/zsh" if sys.platform == "darwin" else "/bin/sh")
        shell = [binary, "-i"]
    try:
        with workspace_writer(root), subprocess.Popen(shell, cwd=root) as process:
            signals = [signal.SIGINT, signal.SIGTERM]
            if hasattr(signal, "SIGHUP"):
                signals.append(signal.SIGHUP)
            for signum in signals:
                # The terminal sends keyboard signals to its foreground group.
                # The guard must wait for the shell to stop before releasing.
                signal.signal(signum, signal.SIG_IGN)
            return process.wait()
    except WorkspaceBusyError as exc:
        print(str(exc), file=sys.stderr)
        return 12
    except OSError:
        print("Could not start the configured project shell.", file=sys.stderr)
        return 126


if __name__ == "__main__":
    raise SystemExit(main())
