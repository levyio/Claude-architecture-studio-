"""One lock per project, so parallel agents cannot lose each other's updates.

The index, workflow state, RFI register and project record are JSON files
that are read, changed and written back. Two processes (or two threads in
the MCP server) doing that at the same time would each write their own
snapshot, and the later write would silently drop the earlier change.

`project_lock` makes each read-modify-write exclusive: an OS file lock on
`_studio/.lock` between processes, and a re-entrant lock between threads.
It is re-entrant, so a locked function may call another locked function.
Long work (rendering, exports) is never done while holding it.
"""
from __future__ import annotations

import contextlib
import functools
import os
import sys
import threading
import time
from pathlib import Path

LOCK_FILE = "_studio/.lock"
_thread_lock = threading.RLock()
_held: dict[str, list] = {}          # project path -> [depth, file descriptor]


def _acquire(fd: int) -> None:
    if sys.platform == "win32":
        import msvcrt
        while True:
            try:
                msvcrt.locking(fd, msvcrt.LK_NBLCK, 1)
                return
            except OSError:
                time.sleep(0.05)
    else:
        import fcntl
        fcntl.flock(fd, fcntl.LOCK_EX)


def _release(fd: int) -> None:
    if sys.platform == "win32":
        import msvcrt
        try:
            os.lseek(fd, 0, os.SEEK_SET)
            msvcrt.locking(fd, msvcrt.LK_UNLCK, 1)
        except OSError:
            pass
    else:
        import fcntl
        fcntl.flock(fd, fcntl.LOCK_UN)


@contextlib.contextmanager
def project_lock(project: Path):
    key = str(Path(project).resolve())
    with _thread_lock:
        entry = _held.get(key)
        if entry is None:
            path = Path(key) / LOCK_FILE
            path.parent.mkdir(parents=True, exist_ok=True)
            fd = os.open(str(path), os.O_RDWR | os.O_CREAT, 0o600)
            _acquire(fd)
            entry = _held[key] = [0, fd]
        entry[0] += 1
        try:
            yield
        finally:
            entry[0] -= 1
            if entry[0] == 0:
                del _held[key]
                _release(entry[1])
                os.close(entry[1])


def locked(fn):
    """Decorator for functions whose first argument is the project folder."""
    @functools.wraps(fn)
    def wrapper(project, *args, **kwargs):
        with project_lock(project):
            return fn(project, *args, **kwargs)
    return wrapper
