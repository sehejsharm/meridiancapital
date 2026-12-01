"""RecordedBars: what the desk kept of the market, for any past day (and today, once kept).

* the day's one-minute NIFTY candles archived through the session (``market:bars:{day}``,
  app/replay.py's Archiver), labelled with the feed they came from;
* after the close, Angel's one-minute candles of the index and of the contracts traded or
  tradeable (``research/candles-{day}.json.gz``, app/angel_after_close.py);
* the option chain once a minute (``chain_minutes``, app/chain_flow.py), from the chain the
  running program publishes: every contract around the money, each minute.

Read-only: nothing here asks a broker for anything.
"""

from __future__ import annotations

import threading

from app.marketdata.base import Bars, Contract, MarketDataProvider, Series, bar_hhmm, chart_bar_time, minute_of

CANDLES_LABEL = "Recorded: Angel One one-minute candles, kept after the close"
CHAIN_LABEL = "Recorded: the option chain the program published, one reading a minute"
CHAIN_LOOSE_LABEL = CHAIN_LABEL + " (matched by strike and side; older minutes did not keep the symbol)"
STALE_AFTER_SEC = 180.0

_chain_cache: dict[tuple, list] = {}
_chain_lock = threading.Lock()


def _archive_label(source: str | None) -> str:
    return {"angel": "Recorded: Angel One candles, kept through the session",
            "yahoo": "Recorded: Yahoo Finance public candles (delayed), kept through the session"}.get(
        str(source or ""), "Recorded: candles kept through the session")


def _chain_rows(db, day: str) -> list[tuple[str, dict]]:
    """A day's chain minutes, read once per change of the day's table."""
    version = db.chain_minutes_version(day)
    if not version[0]:
        return []
    key = (str(getattr(db, "path", id(db))), day)
    with _chain_lock:
        hit = _chain_cache.get(key)
        if hit and hit[0] == version:
            return hit[1]
    rows = db.chain_minutes(day)
    with _chain_lock:
        if len(_chain_cache) > 8:
            _chain_cache.clear()
        _chain_cache[key] = (version, rows)
    return rows


class RecordedBars(MarketDataProvider):
    key = "recorded"
    label = "Recorded history"

    def index_bars(self, db, day: str) -> Bars | None:
        from app import research
        from engine.clock import is_market_hours, now_ist

        now = now_ist()
        today = now.date().isoformat()
        candles = research.candles(db, day)
        index = (candles or {}).get("index") or []
        if index:
            bars = [{"t": chart_bar_time(day, b[0]), "o": float(b[1]), "h": float(b[2]), "l": float(b[3]),
                     "c": float(b[4])} for b in index if len(b) >= 5]
            if bars:
                return Bars(self.key, CANDLES_LABEL, bars, "angel")
        archived = db.kv_get(f"market:bars:{day}", None) or {}
        bars = archived.get("bars") or []
        if not bars:
            return None
        source = archived.get("source")
        if day == today and source != "angel":
            return None      # today's public candles: the public feed itself is fresher
        stale = False
        if day == today and is_market_hours(now):
            last = bar_hhmm(bars[-1])
            stale = last is None or (now.hour * 60 + now.minute) - minute_of(last) > STALE_AFTER_SEC / 60
        return Bars(self.key, _archive_label(source), bars, source, stale=stale)

    def option_series(self, db, contract: Contract, day: str, start: str, end: str) -> Series | None:
        from app import research

        lo, hi = start[:5], end[:5]
        bars = research.contract_bars(research.candles(db, day), contract.tsym)
        if bars:
            pts = [(b[0], float(b[4])) for b in bars if lo <= b[0] <= hi and b[4] is not None]
            if pts:
                return Series(self.key, CANDLES_LABEL, pts)
        return self._from_chain(db, contract, day, lo, hi)

    def _from_chain(self, db, contract: Contract, day: str, lo: str, hi: str) -> Series | None:
        if not (contract.tsym or (contract.strike and contract.side)):
            return None
        pts, loose = [], False
        for hhmm, snap in _chain_rows(db, day):
            if not (lo <= hhmm <= hi):
                continue
            price = None
            for tok, v in snap.items():
                if tok.startswith("_") or not isinstance(v, list) or len(v) < 5 or v[0] is None:
                    continue
                tsym = str(v[5]).upper() if len(v) > 5 and v[5] else None
                if tsym and contract.tsym:
                    if tsym == contract.tsym:
                        price = float(v[0])
                        break
                    continue
                if contract.strike is not None and v[3] is not None and int(float(v[3])) == contract.strike \
                        and str(v[4]).upper() == contract.side:
                    price, loose = float(v[0]), True
                    break
            if price is not None:
                pts.append((hhmm, price))
        if not pts:
            return None
        return Series(self.key, CHAIN_LOOSE_LABEL if loose else CHAIN_LABEL, pts)

    def index_minutes(self, db, day: str, start: str, end: str) -> Series | None:
        got = super().index_minutes(db, day, start, end)
        if got:
            return got
        # The chain kept NIFTY's level with each minute (from the day the symbol was kept too).
        pts = []
        for hhmm, snap in _chain_rows(db, day):
            spot = snap.get("_spot")
            if start[:5] <= hhmm <= end[:5] and isinstance(spot, list) and spot and spot[0] is not None:
                pts.append((hhmm, float(spot[0])))
        return Series(self.key, CHAIN_LABEL, pts) if pts else None
