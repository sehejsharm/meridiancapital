"""Market data for the desk, from one interface and in one order.

    ProgramFeed  →  RecordedBars  →  [VendorProvider, when one is registered]  →  Yahoo (if enabled)

* **ProgramFeed** — Angel One's data as the running program publishes it (no second login).
* **RecordedBars** — what was kept: archived candles, after-close candles, chain minutes.
* **VendorProvider** — an empty slot documented in app/marketdata/vendor.py.
* **Yahoo** — the public, delayed ^NSEI series; ``MERIDIAN_MARKETDATA_PUBLIC_FALLBACK=0`` turns it off.

The first fresh answer wins; when every answer is stale, the first one is returned marked
stale. Every answer carries ``provider``, ``source`` and ``label``.
"""

from __future__ import annotations

from app.marketdata.base import Bars, Contract, MarketDataProvider, Series, coverage
from app.marketdata.program_feed import ProgramFeed
from app.marketdata.recorded import RecordedBars
from app.marketdata.vendor import VendorProvider
from app.marketdata.yahoo import Yahoo, enabled as public_fallback_enabled

__all__ = ["Bars", "Contract", "MarketDataProvider", "ProgramFeed", "RecordedBars", "Series", "VendorProvider",
           "Yahoo", "index_bars", "index_minutes", "option_series", "providers", "public_fallback_enabled",
           "register_vendor"]

GOOD_COVERAGE = 0.8     # a window answered for this share of its minutes needs no other provider

_vendor: VendorProvider | None = None


def register_vendor(provider: VendorProvider | None) -> None:
    """Put a licensed vendor in the chain (None takes it out)."""
    global _vendor
    _vendor = provider


def providers(fetch=None) -> list[MarketDataProvider]:
    """The chain, in the order it is asked. Yahoo is left out when switched off."""
    chain: list[MarketDataProvider] = [ProgramFeed(), RecordedBars()]
    if _vendor is not None and _vendor.available():
        chain.append(_vendor)
    yahoo = Yahoo(fetch)
    if yahoo.available():
        chain.append(yahoo)
    return chain


def describe() -> list[dict]:
    return [{"key": p.key, "label": p.label, "public": p.public} for p in providers()]


def index_bars(db, day: str | None = None, fetch=None, skip: tuple[str, ...] = ()) -> dict:
    """One day's one-minute NIFTY candles (today when ``day`` is None), as the chart reads them."""
    from engine.clock import now_ist

    day = day or now_ist().date().isoformat()
    first_stale: Bars | None = None
    error = None
    for p in providers(fetch):
        if p.key in skip:
            continue
        try:
            got = p.index_bars(db, day)
        except Exception as e:  # one provider failing never blanks the chart
            error = type(e).__name__
            continue
        if isinstance(p, Yahoo):
            error = p.error or error
        if not got or not got.bars:
            continue
        if not got.stale:
            return got.as_chart()
        first_stale = first_stale or got
    if first_stale is not None:
        return first_stale.as_chart()
    if not public_fallback_enabled() and error is None:
        error = "no Angel data for this day, and the public fallback is switched off"
    return {"source": None, "provider": None, "label": None, "bars": [], "error": error or "no source available"}


def _best(answers: list[Series], start: str, end: str) -> Series | None:
    best, best_cov = None, -1.0
    for s in answers:
        cov = coverage(s.points, start, end)
        if cov >= GOOD_COVERAGE:
            return s
        if cov > best_cov:
            best, best_cov = s, cov
    return best if best and best.points else None


def index_minutes(db, day: str, start: str, end: str) -> Series | None:
    """NIFTY's minute closes between two times: the first provider that covers the window, else the best."""
    answers = []
    for p in providers():
        try:
            got = p.index_minutes(db, day, start, end)
        except Exception:
            continue
        if got and got.points:
            answers.append(got)
            if coverage(got.points, start, end) >= GOOD_COVERAGE:
                break
    return _best(answers, start, end)


def option_series(db, contract: Contract, day: str, start: str, end: str) -> Series | None:
    """One contract's prices between two times (HH:MM:SS): the first provider that covers the window, else the best."""
    answers = []
    for p in providers():
        try:
            got = p.option_series(db, contract, day, start, end)
        except Exception:
            continue
        if got and got.points:
            answers.append(got)
            if coverage(got.points, start, end) >= GOOD_COVERAGE:
                break
    return _best(answers, start, end)
