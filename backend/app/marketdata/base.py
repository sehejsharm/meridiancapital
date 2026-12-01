"""What every market-data provider answers, and the shape of its answers.

A provider is a *read-only* source of prices the desk already has, or can have
without touching the trading session:

* ``index_bars(db, day)`` — one day's one-minute NIFTY candles for the chart
  (``t`` is IST wall-clock as epoch seconds, as engine.market_feed.chart_time);
* ``index_minutes(db, day, start, end)`` — the index's minute closes in a window;
* ``option_series(db, contract, day, start, end)`` — one option contract's prices
  in a window, as finely as the provider has them.

Every answer says where it came from (``provider``, ``source``, ``label``) and
whether it is stale, so the screen can always say which feed it is drawing.

No provider may log in to Angel One. Angel allows one session per API key: a
provider that logged in with the trading credentials would log the live program
out. Angel data reaches the desk only through what the running program publishes
(``ProgramFeed``) or what was kept of it (``RecordedBars``).
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from datetime import datetime, timezone


@dataclass
class Contract:
    """An option contract as a trade records it. Any field may be missing on an old trade."""
    tsym: str | None = None
    strike: int | None = None
    side: str | None = None          # "CE" | "PE"
    expiry: str | None = None        # ISO date
    holder: str | None = None        # the algorithm that held it, when known (its own readings first)

    @classmethod
    def of(cls, trade: dict) -> "Contract":
        strike = trade.get("strike")
        try:
            strike = int(float(strike)) if strike is not None else None
        except (TypeError, ValueError):
            strike = None
        return cls(
            tsym=str(trade["tsym"]).upper() if trade.get("tsym") else None,
            strike=strike,
            side=str(trade.get("side") or "").upper() or None,
            expiry=str(trade["expiry"])[:10] if trade.get("expiry") else None,
            holder=trade.get("algo_id") or None,
        )


@dataclass
class Bars:
    """A day of one-minute candles for a chart."""
    provider: str
    label: str
    bars: list[dict]
    source: str | None = None        # the feed underneath: "angel", "yahoo", a vendor's name
    stale: bool = False
    age_seconds: float | None = None

    def as_chart(self) -> dict:
        out = {"source": self.source, "provider": self.provider, "label": self.label, "bars": self.bars,
               "age_seconds": self.age_seconds}
        if self.stale:
            out["stale"] = True
        return out


@dataclass
class Series:
    """Prices in a window: ``points`` are (time, price), time "HH:MM" or "HH:MM:SS", oldest first."""
    provider: str
    label: str
    points: list[tuple[str, float]] = field(default_factory=list)
    resolution: str = "minute"       # "tick" (finer than a minute) | "minute"


def minute_of(hhmm: str) -> int:
    return int(hhmm[:2]) * 60 + int(hhmm[3:5])


def coverage(points: list[tuple[str, float]], start: str, end: str) -> float:
    """The share of the window's minutes (start to end, inclusive) that have a price."""
    try:
        a, b = minute_of(start), minute_of(end)
    except (ValueError, IndexError):
        return 0.0
    if b < a:
        return 0.0
    have = {minute_of(t) for t, _ in points if a <= minute_of(t) <= b}
    return round(len(have) / (b - a + 1), 3)


def hms(ts) -> str:
    """'2026-11-10T11:20:07' -> '11:20:07'; '2026-11-10 11:20' -> '11:20:00'; '' when unreadable."""
    s = str(ts or "").replace(" ", "T")
    t = s[11:19] if len(s) >= 16 else ""
    if len(t) == 8:
        return t
    return t[:5] + ":00" if len(t) >= 5 else ""


def bar_hhmm(bar: dict) -> str | None:
    try:
        return datetime.fromtimestamp(int(bar["t"]), tz=timezone.utc).strftime("%H:%M")
    except (KeyError, TypeError, ValueError, OSError):
        return None


def chart_bar_time(day: str, hhmm: str) -> int:
    from engine.market_feed import chart_time

    return chart_time(datetime.fromisoformat(f"{day}T{hhmm[:5]}:00"))


class MarketDataProvider(ABC):
    """One source of market data. Subclasses answer what they can and None for the rest."""

    key: str = "provider"
    label: str = "a market-data provider"
    public: bool = False             # a public, delayed feed: never Angel's own data

    def available(self) -> bool:
        return True

    @abstractmethod
    def index_bars(self, db, day: str) -> Bars | None:
        """One day's one-minute NIFTY candles, or None."""

    def index_minutes(self, db, day: str, start: str, end: str) -> Series | None:
        """NIFTY's minute closes from ``start`` to ``end`` (HH:MM), from this provider's candles."""
        from app.replay import bars_day

        got = self.index_bars(db, day)
        if not got or not got.bars:
            return None
        pts = []
        for b in got.bars:
            hhmm = bar_hhmm(b)
            if hhmm and bars_day(b) == day and start[:5] <= hhmm <= end[:5] and b.get("c") is not None:
                pts.append((hhmm, float(b["c"])))
        return Series(self.key, got.label, pts) if pts else None

    def option_series(self, db, contract: Contract, day: str, start: str, end: str) -> Series | None:
        """One contract's prices from ``start`` to ``end`` (HH:MM:SS). Most providers have none."""
        return None
