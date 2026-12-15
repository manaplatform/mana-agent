"""Materialize a standalone Git snapshot without sharing source refs or objects."""

from __future__ import annotations

import os
import subprocess
from pathlib import Path

from .manifest import COMMIT


class SnapshotError(RuntimeError):
    pass


def isolated_git(root: Path, *args: str, timeout: int = 120, binary: bool = False) -> str | bytes:
    env = {name: os.environ[name] for name in ("PATH", "SystemRoot", "WINDIR") if name in os.environ}
    env.update(GIT_CONFIG_NOSYSTEM="1", GIT_CONFIG_GLOBAL=os.devnull, GIT_TERMINAL_PROMPT="0")
    try:
        result = subprocess.run(
            ["git", "-c", "core.hooksPath=/dev/null", "-C", str(root), *args],
            env=env, stdin=subprocess.DEVNULL, capture_output=True, timeout=timeout, check=False,
        )
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise SnapshotError(f"Git snapshot operation unavailable: {args[0]}") from exc
    if result.returncode:
        # Arguments containing configuration flags are not useful diagnostics.
        operation = "fetch" if "fetch" in args else args[0]
        raise SnapshotError(f"Git snapshot operation failed: {operation} (exit {result.returncode})")
    return result.stdout if binary else result.stdout.decode("utf-8", errors="surrogateescape").strip()


def create_snapshot(source: Path, target: Path, commit: str) -> None:
    """Fetch one shallow base, then require its exact reachable object inventory."""
    _create_snapshot(source.resolve().as_uri(), target, commit, protocol="file")


def create_public_github_snapshot(repository: str, target: Path, commit: str) -> None:
    """Fetch the exact public base from the trusted, fixed GitHub origin."""
    import re
    if not re.fullmatch(r"[A-Za-z0-9_-][A-Za-z0-9_.-]*/[A-Za-z0-9_-][A-Za-z0-9_.-]*", repository):
        raise SnapshotError("Dataset repository is invalid")
    _create_snapshot(f"https://github.com/{repository}.git", target, commit, protocol="https")


def _create_snapshot(url: str, target: Path, commit: str, *, protocol: str) -> None:
    if not COMMIT.fullmatch(commit):
        raise SnapshotError("snapshot requires a full Git commit")
    target.mkdir(mode=0o700)
    object_format = "sha256" if len(commit) == 64 else "sha1"
    isolated_git(target, "init", "--quiet", "--template=", f"--object-format={object_format}")
    isolated_git(target, "-c", "protocol.allow=never", "-c", f"protocol.{protocol}.allow=always",
                 "-c", "http.followRedirects=false", "fetch", "--no-tags", "--depth=1", "--", url, commit,
                 timeout=600)
    isolated_git(target, "checkout", "--quiet", "--detach", commit)
    (target / ".git" / "FETCH_HEAD").unlink(missing_ok=True)
    verify_snapshot(target, commit)


def verify_snapshot(target: Path, commit: str) -> None:
    if (
        not (target / ".git").is_dir()
        or (target / ".git").is_symlink()
        or (target / ".git" / "objects" / "info" / "alternates").exists()
        or isolated_git(target, "rev-parse", "HEAD") != commit
        or isolated_git(target, "status", "--porcelain", "--untracked-files=all")
        or isolated_git(target, "remote")
        or isolated_git(target, "for-each-ref", "--format=%(refname)")
    ):
        raise SnapshotError("snapshot is dirty or shares Git metadata")
    reachable = set(isolated_git(target, "rev-list", "--objects", "--no-object-names", commit).splitlines())
    inventory = set(isolated_git(target, "cat-file", "--batch-all-objects", "--batch-check=%(objectname)").splitlines())
    if reachable != inventory or isolated_git(target, "rev-list", "--count", commit) != "1":
        raise SnapshotError("snapshot contains objects outside the base commit")
