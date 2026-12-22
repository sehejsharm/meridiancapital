"""Large writes that leave the disk to everyone else. Used by backup.sh.

    python gently.py snapshot DB FILE     a consistent copy of the live database, verified
    python gently.py write FILE           what comes in on stdin, to FILE

The disk confirms each piece before the next is written, and is then left free for twice as long as the piece
took. Written in one go, a copy fills the disk's queue and every other write on the machine waits behind it,
whatever the writer's priority: they share one file-system journal. With a year of data (380 MB) on a disk as
fast as the VM's (48 MB/s), each backup of the session held up the trading program's own status file for up to
7.7 s, and a journal line for up to 7.6 s. In pieces: 2.4 ms and 38 ms, and the backup takes 20 s instead of 15
(measured 22 Dec 2026).
"""

from __future__ import annotations

import os
import sqlite3
import sys
import time
from typing import BinaryIO

PIECE = 256 * 1024
REST = 2.0             # times as long as the piece took
MAX_REST = 1.0         # seconds: a disk held up by something else must not stop the copy altogether

_flush = getattr(os, "fdatasync", os.fsync)


class _Pieces:
    """Writes to one file, a piece at a time."""

    def __init__(self, path: str) -> None:
        self.file = open(path, "ab", buffering=0)   # noqa: SIM115 (open for as long as the process)
        self.began = time.monotonic()

    def done(self, *_: object) -> None:
        """The piece begun at ``began`` is written: wait for the disk, then leave it alone for a while."""
        _flush(self.file.fileno())
        time.sleep(min(MAX_REST, REST * (time.monotonic() - self.began)))
        self.began = time.monotonic()


def snapshot(db: str, path: str) -> None:
    pieces = _Pieces(path)
    src = sqlite3.connect(f"file:{db}?mode=ro", uri=True, isolation_level=None)
    # One view of the database for the whole copy. Made in pieces without it, the copy begins again each time
    # the desk writes something, and never ends.
    src.execute("BEGIN")
    src.execute("SELECT COUNT(*) FROM sqlite_master").fetchone()
    dst = sqlite3.connect(path, isolation_level=None)
    dst.execute("PRAGMA journal_mode=OFF")          # a scratch file: thrown away if anything goes wrong
    dst.execute("PRAGMA synchronous=OFF")           # done() is what waits for the disk
    page = src.execute("PRAGMA page_size").fetchone()[0]
    src.backup(dst, pages=max(1, PIECE // page), progress=pieces.done)
    src.close()
    check = dst.execute("PRAGMA integrity_check").fetchone()[0]
    dst.close()
    if check != "ok":
        raise SystemExit(f"integrity check failed: {check}")


def write(stream: BinaryIO, path: str) -> None:
    pieces = _Pieces(path)
    while piece := stream.read(PIECE):
        pieces.began = time.monotonic()             # the wait for the piece itself was not the disk's doing
        while piece:
            piece = piece[pieces.file.write(piece):]
        pieces.done()


if __name__ == "__main__":
    if len(sys.argv) == 4 and sys.argv[1] == "snapshot":
        snapshot(sys.argv[2], sys.argv[3])
    elif len(sys.argv) == 3 and sys.argv[1] == "write":
        write(sys.stdin.buffer, sys.argv[2])
    else:
        raise SystemExit(__doc__)
