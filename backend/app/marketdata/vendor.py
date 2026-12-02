"""VendorProvider: the slot for a licensed market-data vendor. Empty today.

The desk's market data is Angel One's (through the running program, or recorded)
with Yahoo's public series as a labelled fallback. A licensed vendor (an NSE
data redistributor, or a broker's market-data-only API with its *own* key) would
fill gaps neither covers: past days' option prices for contracts the program
never held, and a live index when no program is running.

What an implementation needs
----------------------------
1. **Its own credential, never Angel's trading key.** Angel allows one session per
   API key; logging in with the trading credentials would log the live program out.
   Read the vendor's key from its own environment variable in
   ``/etc/meridian/meridian.env`` (for example ``MERIDIAN_VENDOR_KEY``) and never
   log it, print it or return it in an answer.
2. **A licence that covers display on the desk** (and, if it is ever used for
   backtests, for research use). Record the vendor and the licence in the docs.
3. **Real data only.** Return what the vendor sent, unaltered; never fill a gap
   with an estimate. A missing minute stays missing.
4. **The answer shapes in app/marketdata/base.py.** ``index_bars`` returns a
   ``Bars`` with ``t`` as IST wall-clock seconds (engine.market_feed.chart_time);
   ``option_series`` returns a ``Series`` of (HH:MM[:SS], price). Set
   ``source`` to the vendor's name and ``label`` to what the screen should say,
   e.g. "Acme Data (licensed, real time)".
5. **Time limits.** Each call runs inside a request: finish in a couple of seconds,
   cache per day, and return None on any failure rather than raising.
6. **Switch it on** with ``app.marketdata.register_vendor(MyVendor())`` at start-up
   (app/main.py). It is asked after the program's feed and the recorded history and
   before the public fallback, and ``available()`` must say False when its key is unset.

Tests must use recorded fixtures, never live calls.
"""

from __future__ import annotations

from abc import abstractmethod

from app.marketdata.base import Bars, Contract, MarketDataProvider, Series


class VendorProvider(MarketDataProvider):
    """Subclass this for a licensed vendor. Unconfigured, it is never asked."""

    key = "vendor"
    label = "Licensed vendor"

    def available(self) -> bool:
        return False

    @abstractmethod
    def index_bars(self, db, day: str) -> Bars | None:
        """One day's one-minute NIFTY candles from the vendor."""

    @abstractmethod
    def option_series(self, db, contract: Contract, day: str, start: str, end: str) -> Series | None:
        """One contract's prices from the vendor, for any day the licence covers."""
