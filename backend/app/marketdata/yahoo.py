"""Yahoo: Yahoo Finance's public ^NSEI series. A fallback, never Angel's data.

No key and no login; it may lag a minute, and Yahoo can change or withdraw it at
any time. It is used only for looking at the index when no Angel data is at hand,
never for a trading decision, and every answer says so in its label.

``MERIDIAN_MARKETDATA_PUBLIC_FALLBACK=0`` switches it off: the desk then shows
only Angel data (live or recorded) and says when it has none.
"""

from __future__ import annotations

import os

from app.marketdata.base import Bars, MarketDataProvider

ENV = "MERIDIAN_MARKETDATA_PUBLIC_FALLBACK"
LABEL = "Yahoo Finance (public feed, may lag a minute)"


def enabled() -> bool:
    return os.environ.get(ENV, "1").strip().lower() not in ("0", "false", "no", "off")


class Yahoo(MarketDataProvider):
    key = "yahoo"
    label = LABEL
    public = True

    def __init__(self, fetch=None):
        self.fetch = fetch
        self.error: str | None = None

    def available(self) -> bool:
        return enabled()

    def index_bars(self, db, day: str) -> Bars | None:
        from app import market
        from engine.clock import now_ist

        if not self.available():
            self.error = "the public fallback is switched off"
            return None
        if day != now_ist().date().isoformat():
            return None          # the public series served here is the latest session only
        bars, error = market._yahoo_bars(self.fetch)
        self.error = error
        return Bars(self.key, LABEL, bars, "yahoo") if bars else None
