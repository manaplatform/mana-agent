"""OS-backed admission locks for local project writers."""

from __future__ import annotations

import errno
import hashlib
import os
from contextlib import ExitStack, contextmanager
from contextvars import ContextVar
from dataclasses import dataclass
from functools import wraps
from pathlib import Path

from mana_agent.workspaces.paths import mana_home


class WorkspaceBusyError(RuntimeError):
    """Another local client holds the project's execution lock."""


@dataclass
class Claim:
    paths: frozenset[Path]
    active: bool = True


_current_claims: ContextVar[tuple[Claim, ...]] = ContextVar("workspace_writers", default=())


def _lock_path(target: Path) -> Path:
    identity = target.stat()
    key = f"{identity.st_dev}:{identity.st_ino}" if identity.st_ino else os.path.normcase(str(target))
    digest = hashlib.sha256(key.encode()).hexdigest()
    return mana_home() / "runtime" / "workspace-locks" / f"{digest}.lock"


def _lock_paths(root: Path) -> frozenset[Path]:
    root = Path(root).resolve()
    paths = {_lock_path(root)}
    # Preserve admission if Git is initialized while a terminal holds the root
    # lock. Git worktrees also share the common directory's mutable refs.
    for parent in (root, *root.parents):
        git_dir = parent / ".git"
        if git_dir.is_file():
            with git_dir.open(encoding="utf-8") as stream:
                pointer = stream.read(4096).strip()
            if pointer.startswith("gitdir: "):
                worktree = (git_dir.parent / pointer.removeprefix("gitdir: ")).resolve()
                common = worktree / "commondir"
                git_dir = (worktree / common.read_text(encoding="utf-8").strip()).resolve() if common.is_file() else worktree
        if git_dir.is_dir():
            paths.add(_lock_path(git_dir.resolve()))
            break
    return frozenset(paths)


def _acquire_lock(handle) -> None:
    handle.seek(0)
    try:
        if os.name == "nt":
            import msvcrt

            msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)
        else:
            import fcntl

            fcntl.flock(handle.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError as exc:
        if exc.errno in (errno.EACCES, errno.EAGAIN, errno.EDEADLK):
            raise WorkspaceBusyError("Another Mana-Agent client is writing to this project.") from None
        raise


@contextmanager
def _write_claim(paths: frozenset[Path]):
    current = _current_claims.get()
    owned: set[Path] = set()
    for claim in current:
        if not claim.active and claim.paths & paths:
            raise WorkspaceBusyError("The originating workspace writer has exited.")
        if claim.active:
            owned.update(claim.paths)

    pending = paths - owned
    if not pending:
        yield
        return
    with ExitStack() as locks:
        for path in sorted(pending):
            path.parent.mkdir(parents=True, exist_ok=True)
            handle = locks.enter_context(path.open("a+b"))
            _acquire_lock(handle)
        claim = Claim(frozenset(pending))
        token = _current_claims.set((*current, claim))
        try:
            yield
        finally:
            claim.active = False
            _current_claims.reset(token)
            # Closing releases kernel locks. Keep each file on the same inode
            # for waiting contenders.


def workspace_writer(root: Path):
    return _write_claim(_lock_paths(root))


@contextmanager
def session_writer(session_id: str):
    """Fence a session across sidecars, independently of its checkout."""
    key = hashlib.sha256(session_id.encode()).hexdigest()
    path = mana_home() / "runtime" / "session-locks" / f"{key}.lock"
    with ExitStack() as claim:
        try:
            claim.enter_context(_write_claim(frozenset({path})))
        except WorkspaceBusyError:
            raise WorkspaceBusyError("This session already has an active turn or is being deleted.") from None
        yield


def requires_workspace_writer(method):
    @wraps(method)
    def guarded(self, *args, **kwargs):
        with workspace_writer(self.root):
            return method(self, *args, **kwargs)

    return guarded
