"""Bounded scoring and source validation for already authorized memory."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from functools import cached_property
import hashlib
import math
from pathlib import Path
import re
import subprocess
from typing import Mapping

_DEPENDENCIES = (
    "pyproject.toml", "uv.lock", "poetry.lock", "requirements.txt", "requirements.lock",
    "package.json", "package-lock.json", "pnpm-lock.yaml", "yarn.lock", "Cargo.toml", "Cargo.lock",
    "go.mod", "go.sum", "Gemfile.lock", "composer.lock",
)
_WORD = re.compile(r"[\w.-]+")
_MAX_SOURCE_BYTES = 16 * 1024 * 1024
_MAX_SNAPSHOT_BYTES = 32 * 1024 * 1024


def terms(value: str) -> set[str]:
    return {word.casefold() for word in _WORD.findall(value[:16000]) if len(word) > 2}


def score(*, similarity: float, scope_fit: float, evidence_quality: float, age_days: float,
          verified_reuse: int, byte_cost: int = 0, stable: bool = False) -> float:
    recency = 1.0 if stable else 2 ** (-max(0.0, age_days) / 90.0)
    return (0.55 * similarity + 0.16 * scope_fit + 0.14 * evidence_quality + 0.10 * recency
            + 0.05 * min(1.0, math.log1p(verified_reuse) / 3)
            - 0.05 * min(1.0, byte_cost / 16000))


def age_days(now: datetime, value: datetime) -> float:
    stamp = value.replace(tzinfo=now.tzinfo) if value.tzinfo is None else value
    return (now - stamp).total_seconds() / 86400


@dataclass
class WorkspaceFreshness:
    """A per-read snapshot. Never use an earlier task's workspace observations."""

    root: Path
    _digests: dict[str, str] = field(default_factory=dict, init=False)
    _bytes_read: int = field(default=0, init=False)

    def __post_init__(self) -> None:
        self.root = self.root.resolve()

    @cached_property
    def revision(self) -> str:
        if not (self.root / ".git").exists():
            return ""
        try:
            head = subprocess.run(["git", "rev-parse", "--verify", "HEAD"], cwd=self.root,
                                  capture_output=True, text=True, timeout=2, check=False)
            branch = subprocess.run(["git", "symbolic-ref", "--quiet", "HEAD"], cwd=self.root,
                                    capture_output=True, text=True, timeout=2, check=False)
        except (OSError, subprocess.TimeoutExpired):
            return ""
        if head.returncode or branch.returncode not in {0, 1}:
            return ""
        return f"{branch.stdout.strip()}@{head.stdout.strip()}"

    def digest(self, relative: str) -> str:
        if relative in self._digests:
            return self._digests[relative]
        value = "unavailable"
        candidate = Path(relative)
        if not candidate.is_absolute() and ".." not in candidate.parts and candidate.parts:
            path = self.root / candidate
            try:
                if path.resolve() == path and path.is_relative_to(self.root):
                    if not path.exists():
                        value = "missing"
                    elif path.is_file():
                        limit = min(_MAX_SOURCE_BYTES, _MAX_SNAPSHOT_BYTES - self._bytes_read)
                        status = path.stat()
                        if limit > 0 and status.st_size <= limit and status.st_nlink == 1:
                            with path.open("rb") as handle:
                                data = handle.read(limit + 1)
                            self._bytes_read += len(data)
                            if len(data) <= limit:
                                value = hashlib.sha256(data).hexdigest()
            except (OSError, RuntimeError, ValueError):
                pass
        self._digests[relative] = value
        return value

    def matches(self, bound: Mapping[str, str]) -> bool:
        return bool(bound) and all(isinstance(path, str) and isinstance(value, str)
                                   and value != "unavailable" and self.digest(path) == value
                                   for path, value in bound.items())

    def dependencies(self) -> dict[str, str]:
        return {name: self.digest(name) for name in _DEPENDENCIES}
