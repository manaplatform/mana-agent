"""Checkout verification must observe same-size source rewrites."""

import os
from pathlib import Path
import subprocess
import sys

from mana_agent.gateway.mode_workflow import checkout_verification_environment


def test_checkout_verification_observes_same_size_rewrite(tmp_path):
    source = tmp_path / "app.py"
    check = tmp_path / "check.py"
    check.write_text("from app import answer\nassert answer(1) == 3\n")
    source.write_text("def answer(value):\n    return value + 4\n")
    first = subprocess.run([sys.executable, "check.py"], cwd=tmp_path, capture_output=True, text=True)
    assert first.returncode != 0
    source.write_text("def answer(value):\n    return value + 2\n")
    stale = subprocess.run([sys.executable, "check.py"], cwd=tmp_path, capture_output=True, text=True)
    current = subprocess.run(
        [sys.executable, "check.py"], cwd=tmp_path, capture_output=True, text=True,
        env={**os.environ, **checkout_verification_environment()},
    )
    assert current.returncode == 0, current.stderr
    if stale.returncode == 0:
        # A second-boundary rewrite can miss the stale-cache case; the
        # verification environment must still observe the repaired source.
        assert "return value + 2" in source.read_text()
