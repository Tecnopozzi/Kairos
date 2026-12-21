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
    # Limite Windows: LK_LOCK ritenta dieci volte (un secondo tra i tentativi),
    # poi solleva OSError; non equivale all'attesa illimitata di flock.
    mode = msvcrt.LK_NBLCK if nonblocking else msvcrt.LK_LOCK
    try:
        msvcrt.locking(fh.fileno(), mode, 1)
    except OSError as exc:
        if nonblocking and exc.errno in {errno.EACCES, errno.EDEADLK}:
            raise BlockingIOError(exc.errno, exc.strerror) from exc
        raise


def lock_sh(fh: BinaryIO) -> None:
    if fcntl is not None:
        fcntl.flock(fh.fileno(), fcntl.LOCK_SH)
        return
    # Limite Windows: msvcrt non offre lock condivisi. Anche i lettori prendono
    # un lock esclusivo e una contesa prolungata puo' fallire dopo circa 10 s.
    lock_ex(fh)


def unlock(fh: BinaryIO) -> None:
    if fcntl is not None:
        fcntl.flock(fh.fileno(), fcntl.LOCK_UN)
        return

    assert msvcrt is not None
    fh.seek(0)
    msvcrt.locking(fh.fileno(), msvcrt.LK_UNLCK, 1)
