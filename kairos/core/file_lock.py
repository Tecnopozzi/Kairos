"""Lock file cross-platform condivisi tra le estensioni."""

from __future__ import annotations

import errno
from typing import BinaryIO

try:
    import fcntl
except ModuleNotFoundError:  # pragma: no cover - esercitato su Windows
    fcntl = None
    import msvcrt
else:
    msvcrt = None


def lock_ex(fh: BinaryIO, *, nonblocking: bool = False) -> None:
    if fcntl is not None:
        flags = fcntl.LOCK_EX | (fcntl.LOCK_NB if nonblocking else 0)
        fcntl.flock(fh.fileno(), flags)
        return

    assert msvcrt is not None
    fh.seek(0)
    # LK_LOCK tries ten times, one second apart, then raises: asking again on contention
    # gives the unbounded wait of flock. Any other error is not contention and is raised.
    mode = msvcrt.LK_NBLCK if nonblocking else msvcrt.LK_LOCK
    while True:
        try:
            msvcrt.locking(fh.fileno(), mode, 1)
            return
        except OSError as exc:
            if nonblocking and exc.errno in {errno.EACCES, errno.EDEADLK}:
                raise BlockingIOError(exc.errno, exc.strerror) from exc
            if nonblocking or exc.errno != errno.EDEADLK:
                raise


def lock_sh(fh: BinaryIO) -> None:
    if fcntl is not None:
        fcntl.flock(fh.fileno(), fcntl.LOCK_SH)
        return
    # Windows ceiling: msvcrt has no shared lock. Readers take the exclusive one too, so
    # they wait for each other instead of reading together.
    lock_ex(fh)


def unlock(fh: BinaryIO) -> None:
    if fcntl is not None:
        fcntl.flock(fh.fileno(), fcntl.LOCK_UN)
        return

    assert msvcrt is not None
    fh.seek(0)
    msvcrt.locking(fh.fileno(), msvcrt.LK_UNLCK, 1)
