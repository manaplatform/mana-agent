"""Wait budgets for deterministic fixtures on slower Windows CI workers."""

from __future__ import annotations

import os


def ci_wait_seconds(seconds: float) -> float:
    """Keep POSIX waits short and give Windows CI extra time under four workers."""
    value = float(seconds)
    return value * 4.0 if os.name == "nt" else value
