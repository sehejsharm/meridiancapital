"""Room kept back for the day the server's disk fills up.

With the disk full whatever writes next fails: the desk's records, and the trading program's own state, trade log and
printed lines. A program that does not expect that ends there, with its trade open. So a piece of the disk is held in
a file. When a quarter of its size or less is left free the file is given up: everything can write again, and the
operator is told how much that is. It is taken again once there is plenty.

How much: MERIDIAN_RESERVE_MB (deploy/meridian-api.service). Without it nothing is held.
"""

from __future__ import annotations

import contextlib
import logging
import os
import threading
from collections.abc import Callable
from pathlib import Path

NAME = "kept-for-a-full-disk"        # beside the database; whoever finds it may delete it too
MB = 1024 * 1024

log = logging.getLogger("meridian.room")


def configured() -> int:
    """Bytes to hold."""
    try:
        return max(0, int(os.environ.get("MERIDIAN_RESERVE_MB", "").strip() or 0)) * MB
    except ValueError:
        return 0


class Room:
    def __init__(self, folder: Path, size: int, tell: Callable[[bool, int], None] | None = None):
        self.path = Path(folder) / NAME
        self.size = size
        self.tell = tell                # (given up?, bytes free now), on a thread of its own
        self.given_up = False

    def free(self) -> int:
        st = os.statvfs(self.path.parent)
        return st.f_bavail * st.f_frsize        # what the service may still write, root's own share left out

    def check(self) -> None:
        """Every couple of seconds (one look at the disk's figures, no reading and no writing). Never raises."""
        if not self.size:
            return
        try:
            free, held = self.free(), self.path.exists()
            if held and free < self.size // 4:
                self.path.unlink()
                self.given_up = True
                self._say(True, self.free())
            elif not held and free > 5 * self.size:
                self._take()
                if self.given_up:
                    self.given_up = False
                    self._say(False, self.free())
        except OSError as e:
            log.warning("room for a full disk: %s", e)

    def _take(self) -> None:
        fd = os.open(self.path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        try:
            os.posix_fallocate(fd, 0, self.size)        # the blocks are taken, nothing is written
        except OSError:
            with contextlib.suppress(OSError):
                self.path.unlink()
            raise
        finally:
            os.close(fd)

    def _say(self, given_up: bool, free: int) -> None:
        log.warning("the disk is full: the %d MB held for this %s", self.size // MB,
                    "are given up" if given_up else "are held again")
        if self.tell is not None:               # an alert can take seconds to go
            threading.Thread(target=self.tell, args=(given_up, free), name="meridian-room", daemon=True).start()
