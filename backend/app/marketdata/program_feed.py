"""ProgramFeed: Angel One's data as the running program itself publishes it.

The program is already logged in to Angel; the desk never logs in a second time
(Angel allows one session per key, so a second login would log the program out).
What the program hands the desk costs Angel nothing extra:

* the day's one-minute NIFTY candles (``market:nifty_bars``, every 15 s while it runs);
* its status every few seconds: NIFTY and, while it holds a trade, that option's
  premium (kept as ``position_ticks`` and ``equity_samples.spot``).
"""

from __future__ import annotations

from app.marketdata.base import Bars, Contract, MarketDataProvider, Series, hms

LIVE_LABEL = "Angel One, via the running engine"
STALE_LABEL = "Angel One — last candles from before the engine stopped"
DAY_LABEL = "Angel One, as the program published it that day"
TICKS_LABEL = "the program's own readings (Angel One, every few seconds)"
STATUS_LABEL = "the program's status (Angel One NIFTY at each sample)"


class ProgramFeed(MarketDataProvider):
    key = "program_feed"
    label = "Angel One, via the running program"

    def index_bars(self, db, day: str) -> Bars | None:
        from app import market
        from app.replay import bars_day
        from engine.clock import now_ist
        from engine.market_feed import K_BARS

        engine = db.kv_get(K_BARS, None) or {}
        bars = engine.get("bars") or []
        if not bars:
            return None
        if day != now_ist().date().isoformat():
            bars = [b for b in bars if bars_day(b) == day]
            return Bars(self.key, DAY_LABEL, bars, "angel") if bars else None
        age = market._age(engine.get("ts"))
        if age is not None and age < market.ENGINE_FRESH_SEC:
            return Bars(self.key, LIVE_LABEL, bars, "angel", age_seconds=round(age, 1))
        return Bars(self.key, STALE_LABEL, bars, "angel", stale=True,
                    age_seconds=round(age, 1) if age else None)

    def index_minutes(self, db, day: str, start: str, end: str) -> Series | None:
        """The published candles, with any minute they miss filled from the program's status samples."""
        got = super().index_minutes(db, day, start, end)
        pts = dict(got.points) if got else {}
        filled = False
        lo, hi = f"{day}T{start[:5]}:00", f"{day}T{end[:5]}:59"
        try:
            with db.conn() as c:
                rows = c.execute(
                    "SELECT ts, spot FROM equity_samples WHERE session_date = ? AND spot IS NOT NULL "
                    "AND REPLACE(ts, ' ', 'T') BETWEEN ? AND ? ORDER BY id", (day, lo, hi)).fetchall()
                rows += c.execute(
                    "SELECT ts, spot FROM position_ticks WHERE session_date = ? AND spot IS NOT NULL "
                    "AND REPLACE(ts, ' ', 'T') BETWEEN ? AND ? ORDER BY id", (day, lo, hi)).fetchall()
        except Exception:
            rows = []
        for r in sorted(rows, key=lambda r: str(r["ts"])):
            m = hms(r["ts"])[:5]
            if m and m not in pts:
                pts[m] = float(r["spot"])
                filled = True
        if not pts:
            return None
        label = got.label if got and not filled else (f"{got.label}; gaps from {STATUS_LABEL}" if got else STATUS_LABEL)
        return Series(self.key, label, sorted(pts.items()))

    def option_series(self, db, contract: Contract, day: str, start: str, end: str) -> Series | None:
        """The contract's premium as the program read it while it held it (position_ticks)."""
        if not (contract.tsym or (contract.strike and contract.side)):
            return None
        lo, hi = f"{day}T{start}", f"{day}T{end}"
        try:
            with db.conn() as c:
                rows = c.execute(
                    "SELECT ts, premium FROM position_ticks WHERE session_date = ? "
                    "AND (UPPER(tsym) = ? OR (strike = ? AND side = ?)) AND (? IS NULL OR algo_id = ?) "
                    "AND REPLACE(ts, ' ', 'T') BETWEEN ? AND ? ORDER BY id",
                    (day, contract.tsym or "", contract.strike, contract.side, contract.holder, contract.holder, lo, hi)).fetchall()
        except Exception:
            return None
        pts = [(hms(r["ts"]), float(r["premium"])) for r in rows if r["premium"] is not None and hms(r["ts"])]
        return Series(self.key, TICKS_LABEL, pts, "tick") if pts else None
