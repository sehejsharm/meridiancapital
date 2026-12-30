"""How the desk's service ended the last time, said when it is back.

systemd starts the service again within seconds of any end. One that crashed, was ended for lack of memory or went
down with the whole machine therefore came back as if nothing had happened: the one trace was "API started", a line
the Journal page leaves out unless asked, and nobody was told. (On 29 Dec 2026 it came back in the middle of a
session, which was noticed a day later, from the uptime on the Deck.)

So a running service leaves a file beside the database, and shutting it down renames that file. One that is still
there at the next start belongs to a run that ended without being told to. A file, not a row in the database: a
backup put back, or a database on another machine, says nothing about this service. And ending needs no space on the
disk, so a full one does not turn an ordered stop into a crash.

What is said (``level``):

* the service ended without being told to: ``warn``, whenever it was;
* it was told to (an update, a command on the server): nothing, unless a session's hours fell into it: ``warn``;
* the machine itself was restarted while a session was on: ``critical``. The programs are processes of their own and
  trade on without the desk, but not without the machine.
"""

from __future__ import annotations

import json
import logging
import os
import time
from datetime import datetime, timedelta
from pathlib import Path

from app import feed
from app.server_address import boot_id
from engine.clock import IST, now_ist
from shared.market_calendar import is_trading_day

RUNNING, ENDED = "api.running.json", "api.ended.json"
SESSION = ((9, 0), (15, 30))        # armed programs are started from 09:05
SAY_AGAIN_SEC = 600.0               # a service that keeps ending is not a message on the phone each time
TITLES = {"machine": "THE SERVER RESTARTED", "ended": "The desk's service ended by itself, and is back",
          "told": "The desk's service was restarted during the session"}
log = logging.getLogger("meridian.last_run")

_folder: Path | None = None
_found: dict | None = None


def found() -> dict | None:
    """How the run before this one ended, as ``begin`` found it."""
    return _found


def begin(db, now: datetime | None = None) -> dict | None:
    """As the service starts: how the run before this one ended, or None when there is none on record."""
    global _folder, _found
    now, _folder, _found = now or now_ist(), Path(db.path).parent, None
    try:
        last, told = _read(_folder / RUNNING), False
        if last is None:
            last, told = _read(_folder / ENDED), True
        if last is not None:
            _found = _look(db, last, told, now)
        ends = _found["ends"] if _found else []
        _write({"started": _iso(now), "boot": boot_id(), "ends": ends, "said_at": (last or {}).get("said_at") or 0})
        (_folder / ENDED).unlink(missing_ok=True)
    except Exception:                                 # the desk starts, whatever this could not find out
        log.exception("how the last run ended could not be read or written down")
    return _found


def end() -> None:
    """As the service is told to end: the next start has nothing to report."""
    if _folder is None:
        return
    try:
        os.utime(_folder / RUNNING)                   # when it ended
        os.replace(_folder / RUNNING, _folder / ENDED)
    except OSError as e:
        log.warning("the end of this run could not be written down: %s", e)


def to_say(clock: float | None = None) -> dict | None:
    """What goes out on the phone, once a run, and not again within SAY_AGAIN_SEC of the last."""
    clock = time.time() if clock is None else clock
    if _found is None or _found["level"] == "info" or _found.get("said") or _folder is None:
        return None
    _found["said"] = True
    mine = _read(_folder / RUNNING) or {}
    if 0 <= clock - float(mine.get("said_at") or 0) < SAY_AGAIN_SEC:
        return None
    try:
        _write({**mine, "said_at": clock})
    except OSError as e:
        log.warning("that the restart was said could not be written down: %s", e)
    return _found


def title(f: dict) -> str:
    return TITLES["machine" if f["machine"] else "told" if f["told"] else "ended"]


def text(f: dict) -> str:
    """The journal line and the message on the phone."""
    left, back = datetime.fromisoformat(f["left"]), datetime.fromisoformat(f["back"])
    day = "" if left.date() == back.date() else f"{left:%d %b} "
    away = f"The desk was away for {_span(f['away_sec'])}: from {'' if f['told'] else 'about '}{day}{left:%H:%M:%S} to {back:%H:%M:%S} IST."
    if f["machine"]:
        said = (f"The server itself was restarted{'' if f['told'] else ' without warning'}. {away} Programs that were running "
                f"ended with it; an armed one is started again during the session. Look in Angel for an open trade.")
    elif f["told"]:
        said = (f"The desk's service was restarted during the session, on an order (an update, or a command on the server). "
                f"{away} Programs run on without it.")
    else:
        said = (f"The desk's service ended without being told to. {away} The server itself ran on, and programs run on without "
                f"the desk. Why it ended is in the server check (docs/RUNBOOK.md).")
    times = len(f["ends"])
    return said + (f" This was the {_nth(times)} time in 24 hours." if times > 1 and not f["told"] else "")


def check(now: datetime | None = None) -> dict | None:
    """The row on the Deck's health card. An end nobody ordered, or one during a session, stays a warning for a day."""
    if _found is None:
        return None
    left, back = datetime.fromisoformat(_found["left"]), datetime.fromisoformat(_found["back"])
    value, unit = _split(_found["away_sec"])
    how = ("the server itself was restarted" if _found["machine"] else
           "restarted on an order" if _found["told"] else f"ended by itself at about {left:%H:%M:%S}; the server ran on")
    fresh = (now or now_ist()) - back < timedelta(hours=24)
    return {"key": "last_restart", "label": "Last restart", "value": value, "unit": f"{unit} away",
            "state": "warning" if fresh and _found["level"] != "info" else "ok", "detail": f"{back:%d %b, %H:%M} IST: {how}"}


# ── inside ───────────────────────────────────────────────────────────────────
def _look(db, last: dict, told: bool, now: datetime) -> dict:
    left = _left(db, last, told, now)
    boot = boot_id()
    machine = bool(boot and last.get("boot") and last["boot"] != boot)
    session = _in_session(left, now, {h["day"] for h in db.holidays()})
    ends = [e for e in last.get("ends") or [] if isinstance(e, str) and e > _iso(now - timedelta(hours=24))][-99:]
    if not told:
        ends.append(_iso(now))
    level = ("critical" if machine else "warn") if session else "info" if told else "warn"
    return {"told": told, "machine": machine, "left": _iso(left), "back": _iso(now),
            "away_sec": max(0.0, (now - left).total_seconds()), "in_session": session, "ends": ends, "level": level}


def _left(db, last: dict, told: bool, now: datetime) -> datetime:
    """When the last run ended: the time of the file it renamed, or its last sign of life (app/feed.py writes the
    status every five seconds at least)."""
    if told:
        at = (_folder / ENDED).stat().st_mtime
    else:
        try:
            started = datetime.fromisoformat(str(last.get("started"))).replace(tzinfo=IST).timestamp()
        except ValueError:                            # the machine went down as the file was written
            started = 0.0
        at = max(started, float((feed.published(db) or {}).get("published_at") or 0.0))
    return min(datetime.fromtimestamp(at, IST).replace(tzinfo=None) if at else now, now)


def _in_session(a: datetime, b: datetime, holidays: set[str]) -> bool:
    """Whether any of a session's hours fell between the two."""
    day = a.date()
    while day <= b.date():
        opens, closes = (datetime(day.year, day.month, day.day, *hm) for hm in SESSION)
        if a < closes and b > opens and is_trading_day(day, holidays):
            return True
        day += timedelta(days=1)
    return False


def _read(path: Path) -> dict | None:
    """None: no such file. One that holds nothing readable is a run nothing more is known of."""
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return None
    except (OSError, ValueError):
        return {}
    return value if isinstance(value, dict) else {}


def _write(value: dict) -> None:
    tmp = _folder / (RUNNING + ".tmp")
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(value, f)
        f.flush()
        os.fsync(f.fileno())
    os.replace(tmp, _folder / RUNNING)


def _iso(t: datetime) -> str:
    return t.isoformat(timespec="seconds")


def _split(sec: float) -> tuple[int, str]:
    return (round(sec), "s") if sec < 120 else (round(sec / 60), "min") if sec < 7200 else (round(sec / 3600), "h")


def _span(sec: float) -> str:
    n, unit = _split(sec)
    return f"{n} {unit}"


def _nth(n: int) -> str:
    return f"{n}{'th' if n % 100 in (11, 12, 13) else {1: 'st', 2: 'nd', 3: 'rd'}.get(n % 10, 'th')}"
