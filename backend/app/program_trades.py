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
until the file has been left alone for ``WRITING_SEC``.
"""

from __future__ import annotations

import csv
import time
from datetime import date
from fnmatch import fnmatchcase
from pathlib import Path

SOURCE = "program trade log"
TRADE_LOGS = "*trades*.csv"
WRITING_SEC = 2.0


def is_trade_log(name: str) -> bool:
    return fnmatchcase(name, TRADE_LOGS)


def _f(v) -> float | None:
    try:
        x = float(v)
    except (TypeError, ValueError):
        return None
    return x if x == x else None


def _i(v) -> int | None:
    x = _f(v)
    return int(x) if x is not None else None


def tsym_for(strike: int | None, right: str, expiry: str) -> str | None:
    """Angel's symbol for a NIFTY option, e.g. NIFTY06OCT2622700CE."""
    if not strike or right not in ("CE", "PE"):
        return None
    try:
        d = date.fromisoformat(str(expiry)[:10])
    except ValueError:
        return f"NIFTY {strike} {right}"
    return f"NIFTY{d:%d}{d:%b}{d:%y}".upper() + f"{strike}{right}"


def read_trade_log(path: Path) -> list[dict]:
    """The trades in one CSV, in the dashboard's trade shape."""
    return _read(path, being_written=False)[0]


def _read(path: Path, being_written: bool) -> tuple[list[dict], bool]:
    """The trades in one CSV, and whether its last row was left out: that of a file ``being_written`` counts only
    once it has its line end."""
    mode = "paper" if "paper" in path.name.lower() else "live"
    out: list[dict] = []
    try:
        with path.open(newline="", encoding="utf-8") as fh:
            lines = fh.read().splitlines(keepends=True)
        half = being_written and bool(lines) and not lines[-1].endswith(("\n", "\r"))
        rows = list(csv.DictReader(lines[:-1] if half else lines))
    except (OSError, csv.Error, UnicodeDecodeError):
        return out, False
    for r in rows:
        entry = (r.get("entry_ts") or "").strip()
        if len(entry) < 10:
            continue
        right = (r.get("right") or r.get("side") or "").strip().upper()
        strike = _i(r.get("strike"))
        expiry = (r.get("expiry") or "").strip()
        out.append({
            "entry_ts": entry,
            "exit_ts": (r.get("exit_ts") or "").strip() or None,
            "session_date": entry[:10],
            "mode": mode,
            "view": (r.get("view") or "").strip() or None,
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
            "reason": (r.get("reason") or "").strip() or None,
            "hold_min": _f(r.get("hold_min")),
            "equity": _f(r.get("equity")),
            "pnl_source": SOURCE,
        })
    return out, half


class TradeLogs:
    """Follows every program's trade logs into the trades table."""

    def __init__(self, db):
        self.db = db
        self._seen: dict[str, tuple[float, int]] = {}  # file -> (mtime, size) last read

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
            trades, half = _read(path, being_written=time.time() - st.st_mtime < WRITING_SEC)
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
                self.db.add_event("warn", f"{unmarked} trade{'s' if unmarked != 1 else ''} in {path.name} booked as paper: "
                                          f"the program was started on paper, though the file's name has no 'paper' in it "
                                          f"(docs/PROGRAM_FORMAT.md, section 5)", source="api", algo_id=algo_id)
            if not half:            # else it is looked at again, changed or not
                self._seen[str(path)] = stamp
        return added
