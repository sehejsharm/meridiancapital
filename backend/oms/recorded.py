"""Recorded real market prices for one day: the only prices the paper broker fills at.

Two sources the control plane already keeps (see ``app/marketdata/recorded.py``):

* ``research/candles-{day}.json.gz`` beside the database: Angel One's one-minute
  candles of the contracts traded or tradeable, kept after the close (the close of
  each minute is used);
* the ``chain_minutes`` table: the option chain the running program published, the
  last reading of each minute (``snap = {token: [ltp, volume, oi, strike, side, tsym]}``).

Candles win where both have a contract. A chain minute without a symbol (older rows)
is keyed ``@<strike><side>``, so it can never be confused with a real symbol.

The database is opened **read-only** (``mode=ro``): building a market from the VM's
data cannot change it. Nothing here asks a broker for anything, and nothing here
makes a price up: a symbol or minute with no recording simply has no price.
"""

from __future__ import annotations

import gzip
import json
import sqlite3
from bisect import bisect_left, bisect_right
from datetime import datetime, timedelta
from pathlib import Path

CANDLES = "recorded: Angel One one-minute candles kept after the close"
CHAIN = "recorded: the option chain the program published, last reading of each minute"


def hhmm_of(ts: str) -> str:
    """'2021-06-09T11:56:30' -> '11:56'."""
    return str(ts)[11:16]


def minute_end(day: str, hhmm: str) -> datetime:
    """When a recorded minute's last reading is known: the end of that minute."""
    return datetime.fromisoformat(f"{day}T{hhmm}:00") + timedelta(minutes=1)


class RecordedMinutes:
    """``{symbol: [(hhmm, price), ...]}`` for one day, oldest first."""

    def __init__(self, day: str, series: dict[str, list[tuple[str, float]]], sources: dict[str, str] | None = None):
        self.day = day
        self._series: dict[str, list[tuple[str, float]]] = {}
        for sym, pts in series.items():
            clean = sorted({str(t)[:5]: float(p) for t, p in pts if p is not None and float(p) > 0}.items())
            if clean:
                self._series[sym.upper()] = clean
        self._keys = {s: [t for t, _ in pts] for s, pts in self._series.items()}
        self.sources = {k.upper(): v for k, v in (sources or {}).items() if k.upper() in self._series}

    # ── building ──────────────────────────────────────────────────────────────
    @classmethod
    def from_control_plane(cls, db_path: Path | str, day: str) -> "RecordedMinutes":
        """What the control plane recorded for ``day``, read without writing anything."""
        db_path = Path(db_path)
        series: dict[str, list[tuple[str, float]]] = {}
        sources: dict[str, str] = {}
        if db_path.exists():
            with sqlite3.connect(f"file:{db_path}?mode=ro", uri=True) as c:
                try:
                    rows = c.execute("SELECT hhmm, snap FROM chain_minutes WHERE day = ? ORDER BY hhmm",
                                     (day,)).fetchall()
                except sqlite3.OperationalError:
                    rows = []
            for hhmm, raw in rows:
                try:
                    snap = json.loads(raw)
                except ValueError:
                    continue
                for tok, v in (snap or {}).items():
                    if str(tok).startswith("_") or not isinstance(v, list) or len(v) < 5 or v[0] is None:
                        continue
                    sym = str(v[5]).upper() if len(v) > 5 and v[5] else None
                    if not sym:
                        if v[3] is None or not v[4]:
                            continue
                        sym = f"@{int(float(v[3]))}{str(v[4]).upper()}"
                    series.setdefault(sym, []).append((str(hhmm)[:5], float(v[0])))
                    sources[sym] = CHAIN
        candles = db_path.parent / "research" / f"candles-{day}.json.gz"
        try:
            with gzip.open(candles, "rt", encoding="utf-8") as fh:
                data = json.load(fh)
        except (OSError, ValueError, EOFError):
            data = None
        contracts = (data.get("contracts") or []) if isinstance(data, dict) else []
        for c in contracts:
            if not isinstance(c, dict):
                continue
            sym = str(c.get("tsym") or "").upper()
            pts = [(str(b[0])[:5], float(b[4])) for b in c.get("bars") or []
                   if isinstance(b, list) and len(b) >= 5 and b[4] is not None]
            if sym and pts:
                series[sym] = pts
                sources[sym] = CANDLES
        return cls(day, series, sources)

    # ── reading ───────────────────────────────────────────────────────────────
    def symbols(self) -> list[str]:
        return sorted(self._series)

    def has(self, symbol: str) -> bool:
        return symbol.upper() in self._series

    def minutes(self, symbol: str) -> list[tuple[str, float]]:
        return list(self._series.get(symbol.upper(), []))

    def all_minutes(self) -> list[str]:
        return sorted({t for pts in self._series.values() for t, _ in pts})

    def first_after(self, symbol: str, hhmm: str) -> list[tuple[str, float]]:
        """The recorded minutes strictly after ``hhmm``."""
        sym = symbol.upper()
        keys = self._keys.get(sym)
        if not keys:
            return []
        return self._series[sym][bisect_right(keys, hhmm[:5]):]

    def last_known(self, symbol: str, now: str) -> tuple[float, float, str] | None:
        """The newest price that had been recorded by ``now``: ``(price, age_seconds, hhmm)``.

        A minute's reading is known only once the minute is over, so at 11:56:30 the
        newest known price is 11:55's, never 11:56's (no look-ahead)."""
        sym = symbol.upper()
        keys = self._keys.get(sym)
        if not keys or str(now)[:10] != self.day:
            return None
        i = bisect_left(keys, hhmm_of(now)) - 1
        if i < 0:
            return None
        hhmm, price = self._series[sym][i]
        age = (datetime.fromisoformat(str(now)[:19]) - minute_end(self.day, hhmm)).total_seconds()
        return price, max(0.0, age), hhmm
