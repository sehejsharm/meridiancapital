"""Hear from the kernel when a file is written, instead of asking again and again (Linux inotify).

The live feed (app/hub.py) asked SQLite every 20 ms whether anything had been committed, and the program
follower (app/program_output.py) looked at the running programs' status files every 20 ms. A question costs
microseconds, but each one wakes the process, fifty times a second in both, and a change still waited for
the next question. The kernel reports a write as it happens.

A report is a hint, never the only way a change is found: whoever uses this keeps a slower check of its
own beside it, and goes back to its quick one where the kernel cannot be asked (``follow`` says so).
"""

from __future__ import annotations

import asyncio
import contextlib
import ctypes
import os
import struct
from collections.abc import Callable, Iterable

_MODIFY, _CLOSE_WRITE, _MOVED_TO = 0x2, 0x8, 0x80
_OVERFLOW, _IGNORED = 0x4000, 0x8000
# Closed after writing, or moved into place whole (os.replace): all of it is there to be read.
_FINISHED = _CLOSE_WRITE | _MOVED_TO
_REPORT = _MODIFY | _FINISHED
_EVENT = struct.Struct("iIII")       # the watch, what happened, a cookie, the length of the name that follows
_READ_BYTES = 64 * 1024


def _load() -> ctypes.CDLL | None:
    """The C library, when it has inotify (Linux); else None."""
    try:
        lib = ctypes.CDLL(None)
        lib.inotify_init1.argtypes = (ctypes.c_int,)
        lib.inotify_add_watch.argtypes = (ctypes.c_int, ctypes.c_char_p, ctypes.c_uint32)
        lib.inotify_rm_watch.argtypes = (ctypes.c_int, ctypes.c_int)
    except (OSError, AttributeError, TypeError):
        return None
    return lib


_LIBC = _load()


class FileWatch:
    """Calls ``heard(path, name, finished)`` on the event loop when something is written: ``path`` as it was
    given to follow(), ``name`` the file inside it when that is a folder ("" when it is the file itself),
    and ``finished`` when the writer is done with it (False: a write to a file that is still open, of which
    only a part may be there). Reports the kernel had to drop arrive as ("", "", False): anything may have
    been written.

    A file is followed as the file it is now. One that gets replaced (os.replace) is followed through its
    folder. Everything here runs on the event loop's thread."""

    def __init__(self, heard: Callable[[str, str, bool], None]) -> None:
        self._heard = heard
        self._fd: int | None = None
        self._loop: asyncio.AbstractEventLoop | None = None
        self._watches: dict[str, int] = {}

    def follow(self, paths: Iterable[str]) -> bool:
        """Watch exactly these files and folders. False when any of them is not being watched: it is not
        there, or the kernel cannot do it (not Linux, no watches left). Made to be called before every
        rest: with nothing to change it compares two sets, and what failed is tried again."""
        wanted = frozenset(paths)
        if wanted == self._watches.keys():
            return True
        if not wanted:
            self.close()
            return True
        if self._fd is None and not self._open():
            return False
        for path in self._watches.keys() - wanted:
            _LIBC.inotify_rm_watch(self._fd, self._watches.pop(path))
        for path in wanted - self._watches.keys():
            watch = _LIBC.inotify_add_watch(self._fd, os.fsencode(path), _REPORT)
            if watch >= 0:
                self._watches[path] = watch
        return wanted == self._watches.keys()

    def close(self) -> None:
        if self._fd is None:
            return
        fd, self._fd, self._watches = self._fd, None, {}
        with contextlib.suppress(Exception):      # the loop may be on its way out
            self._loop.remove_reader(fd)
        os.close(fd)

    def _open(self) -> bool:
        if _LIBC is None:
            return False
        fd = _LIBC.inotify_init1(os.O_NONBLOCK | os.O_CLOEXEC)
        if fd < 0:
            return False
        try:
            self._loop = asyncio.get_running_loop()
            self._loop.add_reader(fd, self._ready)
        except (NotImplementedError, RuntimeError):
            os.close(fd)
            return False
        self._fd = fd
        return True

    def _ready(self) -> None:
        try:
            data = os.read(self._fd, _READ_BYTES)
        except BlockingIOError:
            return
        except OSError:
            self.close()                          # the next follow() opens it again
            return
        paths = {watch: path for path, watch in self._watches.items()}
        at = 0
        while at < len(data):
            watch, what, _, size = _EVENT.unpack_from(data, at)
            at += _EVENT.size
            name = os.fsdecode(data[at:at + size].rstrip(b"\0"))
            at += size
            path = paths.get(watch)
            if what & _OVERFLOW:
                self._heard("", "", False)
            elif path is None:                    # a last report from one no longer followed
                continue
            elif what & _IGNORED:                 # it is gone; follow() looks for it again
                self._watches.pop(path, None)
            else:
                self._heard(path, name, bool(what & _FINISHED))
