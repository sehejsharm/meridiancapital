"""What could not be written down at the time, kept until it can be.

With the disk full, or the database held by something else, nothing can be saved. That must not stop what
matters: a stop still reaches its program, and a loop that keeps the desk running does not end because it
could not report its own trouble. Both used to happen (22 Dec 2026): every stop began with its audit line, so
with the disk full Stop, Flatten and Emergency stop answered an error while the program traded on; and the
loop that follows a running program ended for good, long after there was room again.

So a record (a journal line, an audit entry, the end of a run) is tried once, for WAIT_SEC at most. When the
database will not take it, it goes to the service log at once and is kept here, and ``flush`` writes it as
soon as there is room, saying when it happened. It is memory only: stopping the API loses what still waits.

Records, never settings (armed, on hold, the schedule): applied late, a setting could undo what was chosen
since. Whoever sets one deals with a failure on the spot.

The alerts are read from the journal, so while nothing can be written none would go out. When it has lasted
ALARM_SEC, ``on_trouble`` (app/notify.py database_trouble) is called: that message needs no database.
"""

from __future__ import annotations

import logging
import sqlite3
import threading
import time
from collections import deque
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from dataclasses import dataclass, field
from typing import Any

from engine.clock import now_ist
from shared.db import Damaged

WAIT_SEC = 1.0         # for a database another write is holding; a full disk fails at once
AGAIN_SEC = 10.0       # ...and not even that so soon after a refusal: a stop makes several saves, and waits once
KEEP = 500             # records kept; past that the oldest go (they are in the service log)
ALARM_SEC = 15.0       # refused for this long: said on the phone
# What a database (or a file) that cannot be written raises: full, held by something else, or damaged
# (shared.db.Damaged is an OperationalError). Not a mistake in what was to be written
# (sqlite3.IntegrityError and the like): that is a fault of ours, and hiding it here would keep it one.
FAILED = (sqlite3.OperationalError, OSError)

log = logging.getLogger("meridian.late")


@dataclass
class _Record:
    what: str                       # the method of Database
    args: tuple
    kw: dict
    text: int                       # which argument says it: when it happened is added there
    at: str = field(default_factory=lambda: now_ist().strftime("%H:%M:%S"))
    times: int = 1

    def write(self, db, late: bool) -> None:
        args = list(self.args)
        if late:
            again = f", {self.times} times" if self.times > 1 else ""
            args[self.text] = f"{args[self.text]} (at {self.at} IST{again}; the database could not be written then)"
        with trying(db):
            getattr(db, self.what)(*args, **self.kw)


_waiting: dict[str, deque[_Record]] = {}      # database path -> its records, oldest first
_lock = threading.Lock()
_flushing = threading.Lock()
_refused_at: dict[str, float] = {}            # database path -> since when it has been refusing
_refused_last: dict[str, float] = {}          # ...and the last time it did
_damaged: set[str] = set()                    # ...because it is damaged: waiting will not help
_busy: set[str] = set()                       # ...and the last time only because another save was holding it
_alarmed: set[str] = set()                    # ...and that this has been said
on_trouble: Callable[[bool, str], Any] | None = None      # (it began, what happened) -> tell the operator


@contextmanager
def trying(db) -> Iterator[None]:
    """Around a save that must hold nothing up. Raises what refused it (FAILED), within WAIT_SEC."""
    path = str(db.path)
    soon = time.monotonic() - _refused_last.get(path, float("-inf")) < AGAIN_SEC
    try:
        with db.brief(0.0 if soon else WAIT_SEC):
            yield
    except FAILED as e:
        _refused_last[path] = time.monotonic()
        (_busy.add if "locked" in str(e) else _busy.discard)(path)
        raise


def event(db, level: str, message: str, **kw: Any) -> bool:
    """A journal line (Database.add_event). True when it is written now, False when it waits."""
    return _put(db, _Record("add_event", (level, message), kw, text=1))


def audit(db, actor: str, action: str, detail: str = "", ip: str = "", algo_id: str | None = None) -> bool:
    """An audit entry (Database.audit). True when it is written now, False when it waits."""
    return _put(db, _Record("audit", (actor, action, detail, ip), {"algo_id": algo_id}, text=2))


def end_run(db, run_id: int, exit_code: int | None, reason: str, at: str | None = None) -> bool:
    """The end of a program's run (Database.end_run). True when it is written now, False when it waits."""
    return _put(db, _Record("end_run", (run_id, exit_code, reason),
                            {"at": at or now_ist().isoformat(timespec="seconds")}, text=2))


def waiting(db) -> int:
    """How many records the database has not taken yet."""
    return len(_waiting.get(str(db.path), ()))


def answer(db, text: str) -> str:
    """An answer to the operator, which adds that it is not on record yet while records wait."""
    if not waiting(db):
        return text
    if str(db.path) in _damaged:
        return (f"{text.rstrip('. ')}. This is not on record: the server's database is damaged, and a backup has to be "
                f"put back (docs/RUNBOOK.md, section 5).")
    why = "its database was busy" if str(db.path) in _busy else "its disk may be full"
    return (f"{text.rstrip('. ')}. The server could not record this yet ({why}) and will as soon as it can. If the "
            f"server restarts before that, check this again.")


def _put(db, record: _Record) -> bool:
    if not waiting(db):                       # in the order things happened: behind what already waits
        try:
            record.write(db, late=False)
            return True
        except FAILED as e:
            if isinstance(e, Damaged):
                _damaged.add(str(db.path))
            log.error("the database could not be written (%s); kept for later: %s %s", e, record.what,
                      " ".join(str(a) for a in record.args)[:300])
    with _lock:
        _refused_at.setdefault(str(db.path), time.monotonic())
        kept = _waiting.setdefault(str(db.path), deque(maxlen=KEEP))
        # Loops say the same few things every round: kept once, with how often. Every audit entry is kept.
        same = next((r for r in kept if (r.what, r.args, r.kw) == (record.what, record.args, record.kw)), None) \
            if record.what == "add_event" else None
        if same:
            same.times += 1
        else:
            kept.append(record)
    return False


def _tell(began: bool, text: str) -> None:
    if on_trouble is not None:                # on a thread of its own: an alert can take seconds to go
        threading.Thread(target=on_trouble, args=(began, text), name="meridian-late", daemon=True).start()


def flush(db) -> int:
    """Write what waits, oldest first, until the database refuses again. Returns how many were written."""
    kept = _waiting.get(str(db.path))
    if not kept or not _flushing.acquire(blocking=False):
        return 0
    done = 0
    try:
        while kept:
            record = kept[0]
            try:
                record.write(db, late=True)
                done += 1
            except FAILED as e:
                if time.monotonic() - _refused_at.get(str(db.path), time.monotonic()) >= ALARM_SEC \
                        and str(db.path) not in _alarmed:
                    _alarmed.add(str(db.path))
                    _tell(True, f"{e}. First not written, at {kept[0].at}: {' '.join(str(a) for a in kept[0].args)}"[:600])
                break
            except Exception:                 # not a record at all: it must not keep the ones behind it waiting
                log.exception("dropped a record that can never be written: %s", record)
            with _lock:
                if kept and kept[0] is record:       # not pushed out meanwhile
                    kept.popleft()
        if not kept:
            _refused_at.pop(str(db.path), None)
            _damaged.discard(str(db.path))
            if str(db.path) in _alarmed:
                _alarmed.discard(str(db.path))
                _tell(False, f"{done} record{'s' if done != 1 else ''} that waited for it {'are' if done != 1 else 'is'} written.")
    finally:
        _flushing.release()
    return done


def reset() -> None:
    """For tests: nothing waits, nothing was refused."""
    with _lock:
        for memory in (_waiting, _refused_at, _refused_last, _damaged, _busy, _alarmed):
            memory.clear()
