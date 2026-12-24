"""A standalone program's own trade log, carried into the blotter and reports.

The built-in engine records each trade in the database as it closes. A program
writes its own CSV beside itself instead, so its trades — real ones, booked to
the paisa against Angel's trade book — never reached the blotter, the reports
or the equity-and-fills chart, which all read "0 trades" while it traded.

Every ``*trades*.csv`` in a program's folder is read; ``paper`` in the file name
marks paper trades. So does a run the desk itself started on paper: a simulated
trade must never be booked as real money because of what its file is called.
A trade already recorded (same algorithm, entry time,
side, strike and mode) is never added twice, so the file can be read as often
as it changes, whether or not the program is running.

It is never corrected either, so a row is read only when all of it is there. The
last one without its line end may be half written: it waits until it has one, or
until the file has been left alone for ``STILL_SEC``.

A line that cannot be read costs that line only, and the journal says once which
it is: one number too large to store used to keep every trade of its log out of
the blotter, and a row cut off by a full disk ran into the next one and was
booked as a trade that never happened.
"""

from __future__ import annotations

import csv
import hashlib
import re
import time
from datetime import date, datetime
from fnmatch import fnmatchcase
from pathlib import Path

from app import late
from shared.redact import redact

SOURCE = "program trade log"
TRADE_LOGS = "*trades*.csv"
# A last line without its line end is still being written, or was cut off. It is left alone this long: less than
# a stop waits for the sale to be on record (app/trade_watch.py SALE_WAIT_SEC).
STILL_SEC = 2.0
_TIME = r"\d{4}-\d\d-\d\d[T ]\d\d:\d\d(?::\d\d(?:\.\d+)?)?(?:Z|[+-]\d\d:?\d\d)?"
_ROW_START = re.compile(rf"(?={_TIME},{_TIME})")          # an entry time and an exit time, side by side
LARGEST = 1e12          # no price, quantity or amount of a trade is this large; the desk's sums cannot hold any number
_NOTHING = ("", "nan", "none", "n/a", "-", "—")          # how programs write "no figure"


def is_trade_log(name: str) -> bool:
    return fnmatchcase(name, TRADE_LOGS)


def _f(v) -> float | None:
    try:
        x = float(v)
    except (TypeError, ValueError):
        return None
    return x if abs(x) < LARGEST else None               # not for nan either


def _i(v) -> int | None:
    x = _f(v)
    return int(x) if x is not None else None


def _is_time(text: str) -> bool:
    try:
        datetime.fromisoformat(text.replace("Z", "+00:00"))
    except ValueError:
        return False
    return True


def tsym_for(strike: int | None, right: str, expiry: str) -> str | None:
    """Angel's symbol for a NIFTY option, e.g. NIFTY06OCT2622700CE."""
    if not strike or right not in ("CE", "PE"):
        return None
    try:
        d = date.fromisoformat(str(expiry)[:10])
    except ValueError:
        return f"NIFTY {strike} {right}"
    return f"NIFTY{d:%d}{d:%b}{d:%y}".upper() + f"{strike}{right}"


# The numbers the desk's money figures are made of: one that is there but cannot be read is worth saying.
_MONEY = {"strike": _i, "qty": _i, "entry_prem": _f, "exit_prem": _f, "gross": _f, "charges": _f, "net": _f}


def _cells(line: str) -> tuple[list[str], bool]:
    """A line's fields, and whether it ends inside a quoted one."""
    try:
        next(csv.reader([line], strict=True), [])
        quote_open = False
    except csv.Error as e:
        quote_open = "unexpected end" in str(e)
    try:
        return next(csv.reader([line]), []), quote_open
    except csv.Error:                                     # a field of more than 128 KB
        return [line[:40]], quote_open


def _second_row(line: str, header: list[str]) -> list[str] | None:
    """The second trade of a line that holds two: a write was cut off (a full disk), and the next trade was
    written on the same line. None for an ordinary line, one with more columns than the header included."""
    if header[:2] != ["entry_ts", "exit_ts"]:
        return None
    for start in _ROW_START.finditer(line):
        if start.start() > 0:
            cells, _ = _cells(line[start.start():])
            if len(cells) == len(header):
                return cells
    return None


def read_trade_log(path: Path) -> list[dict]:
    """The trades in one CSV, in the dashboard's trade shape."""
    return read_rows(path)[0]


def read_rows(path: Path, still: bool = True) -> tuple[list[dict], list[str], bool]:
    """(the trades in one CSV, what to say about the lines that could not be read, whether its last line is
    being written). ``still``: the file has not changed for a while, so its last line is as it will be."""
    mode = "paper" if "paper" in path.name.lower() else "live"
    out: list[dict] = []
    unread: list[str] = []
    # A power cut can leave zero bytes in a file, and one odd byte is no reason to lose the rest. Each line is
    # read by itself, so that a quote left open in one does not swallow those after it.
    lines = re.split(r"\r\n|\n|\r", path.read_bytes().decode("utf-8-sig", "replace").replace("\0", ""))
    last = lines.pop()                                    # "" when the file ends with a line end, as it should
    writing = bool(last) and not still
    if last and still:
        lines.append(last)
    header = next(csv.reader(lines[:1]), [])
    for n, line in enumerate(lines[1:], 2):
        cells, quote_open = _cells(line)
        second = _second_row(line, header)
        if second or quote_open or (last and n == len(lines) and len(cells) < len(header)):
            unread.append(f"line {n} of {path.name} was cut off while it was written: that trade is not in the blotter")
            if not second:
                continue
            cells = second
        r = dict(zip(header, cells, strict=False))
        entry = (r.get("entry_ts") or "").strip()
        if len(entry) < 10:
            continue
        if not _is_time(entry):
            unread.append(f"line {n} of {path.name} has no readable entry time ({entry[:30]!r}): it is not in the blotter")
            continue
        odd = [k for k, read in _MONEY.items()
               if (r.get(k) or "").strip().lower() not in _NOTHING and read(r[k]) is None]
        if odd:
            unread.append(f"line {n} of {path.name}: {', '.join(odd)} cannot be read, so the blotter shows the trade "
                          f"without {'it' if len(odd) == 1 else 'them'}")
        right = (r.get("right") or r.get("side") or "").strip().upper()
        strike = _i(r.get("strike"))
        expiry = (r.get("expiry") or "").strip()
        out.append({
            "entry_ts": entry,
            "exit_ts": (r.get("exit_ts") or "").strip() or None,
            "session_date": entry[:10],
            "mode": mode,
            "view": redact((r.get("view") or "").strip()) or None,
            "side": right or None,
            "strike": strike,
            "expiry": expiry or None,
            "tsym": (r.get("tsym") or "").strip() or tsym_for(strike, right, expiry),
            "lots": _i(r.get("lots")),
            "qty": _i(r.get("qty")),
            "entry_prem": _f(r.get("entry_prem")),
            "exit_prem": _f(r.get("exit_prem")),
            "spot_entry": _f(r.get("spot_entry")),
            "spot_exit": _f(r.get("spot_exit")),
            "peak_pct": _f(r.get("peak_pct")),
            "gross": _f(r.get("gross")),
            "charges": _f(r.get("charges")),
            "net": _f(r.get("net")),
            "reason": redact((r.get("reason") or "").strip()) or None,
            "hold_min": _f(r.get("hold_min")),
            "equity": _f(r.get("equity")),
            "pnl_source": SOURCE,
        })
    return out, unread, writing


class TradeLogs:
    """Follows every program's trade logs into the trades table."""

    def __init__(self, db):
        self.db = db
        self._seen: dict[str, tuple[float, int]] = {}  # file -> (mtime, size) last read

    def _say(self, algo_id: str, unread: list[str]) -> None:
        """In the journal, once for each line: a restart reads every log again."""
        if not unread:
            return
        key = f"trade_log:said:{algo_id}"
        said = list(self.db.kv_get(key, None) or [])
        new = {hashlib.sha256(u.encode()).hexdigest()[:16]: u for u in unread}
        for u in [u for h, u in new.items() if h not in said][:20]:
            late.event(self.db, "warn", f"Trade log: {u}", source="api", algo_id=algo_id)
        if set(new) - set(said):
            self.db.kv_set(key, [*said, *(h for h in new if h not in said)][-500:])

    def _on_record(self, algo_id: str, trade: dict) -> bool:
        return self.db.has_trade(algo_id, trade["entry_ts"], trade["side"], trade["strike"], trade["mode"])

    def ingest(self, algo_id: str, folder: Path) -> int:
        """Record any trades in the folder's logs not yet recorded. Returns how many."""
        added = 0
        try:
            files = sorted(p for p in folder.glob(TRADE_LOGS) if p.is_file())
        except OSError:
            return 0
        for path in files:
            try:
                st = path.stat()
            except OSError:
                continue
            stamp = (st.st_mtime, st.st_size)
            if self._seen.get(str(path)) == stamp:
                continue
            trades, unread, writing = read_rows(path, still=time.time() - st.st_mtime > STILL_SEC)
            unmarked = 0
            for trade in trades:
                if self._on_record(algo_id, trade):
                    continue
                if trade["mode"] == "live" and self.db.run_mode_at(algo_id, trade["entry_ts"]) == "paper":
                    trade["mode"] = "paper"
                    if self._on_record(algo_id, trade):
                        continue
                    unmarked += 1
                self.db.add_trade({**trade, "algo_id": algo_id})
                added += 1
            if unmarked:
                late.event(self.db, "warn", f"{unmarked} trade{'s' if unmarked != 1 else ''} in {path.name} booked as paper: "
                                            f"the program was started on paper, though the file's name has no 'paper' in it "
                                            f"(docs/PROGRAM_FORMAT.md, section 5)", source="api", algo_id=algo_id)
            real = "paper" not in path.name.lower()
            self._say(algo_id, [f"{u}. Compare that day with Angel One" if real else u for u in unread])
            if not writing:         # else it is looked at again, changed or not
                self._seen[str(path)] = stamp
        return added
