"""A standalone program's own status file, turned into the desk's snapshot.

The built-in engine publishes a snapshot every two seconds, and every box on
the deck — equity, day P&L, the index strip, the card's position, the Angel
rate budget — is drawn from it. A program only prints, so those boxes stayed
empty while it traded. Programs that keep a status file beside themselves
(any ``*status*.json`` in their folder, rewritten as they run) now feed the
same snapshot: this reads the newest one and fills the engine's shape, with a
safe default for anything the program does not say.

Nothing here calls Angel. It reads what the program already wrote.

A value that is not what docs/PROGRAM_FORMAT.md says counts as not given, and costs only itself: a program
that writes one odd figure has a bug, and its open position is what the desk must not lose sight of then.
"""

from __future__ import annotations

import json
import re
import time
from datetime import datetime, timedelta
from fnmatch import fnmatchcase
from pathlib import Path

from app.program_trades import LARGEST
from engine.clock import IST, now_ist
from engine.config import RATE_LIMITS as ENGINE_CAPS
from shared.redact import redact

PHASES = {
    "MARKET CLOSED", "IN POSITION", "HALTED", "SCANNING",
    "PRE-ENTRY WINDOW", "ENTRY WINDOW CLOSED",
}
# A status file this old belongs to a program that has stopped writing: the
# desk should say nothing rather than show numbers that stopped being true.
MAX_AGE_SEC = 120.0
# A status is about 3 KB and is read every second or two; one this large is something else.
MAX_BYTES = 1_000_000
FIRST_DAY = datetime(2020, 1, 1)
FLAT_WORDS = {"", "none", "null", "flat", "no", "-"}


STATUS_FILES = "*status*.json"


def is_status_file(name: str) -> bool:
    return fnmatchcase(name, STATUS_FILES)


def find_status_file(folder: Path) -> Path | None:
    """The status file the program is writing now: the newest of its kind."""
    try:
        files = [p for p in folder.glob(STATUS_FILES) if p.is_file()]
    except OSError:
        return None
    if not files:
        return None
    return max(files, key=lambda p: p.stat().st_mtime)


def read_status(folder: Path, pid: int | None) -> dict | None:
    """The program's latest status, or None if there is none from this run."""
    path = find_status_file(folder)
    if path is None:
        return None
    try:
        st = path.stat()
        if time.time() - st.st_mtime > MAX_AGE_SEC or st.st_size > MAX_BYTES:
            return None
        raw = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError, RecursionError):
        return None
    if not isinstance(raw, dict):
        return None
    # A file left by an earlier run of the program must not stand in for this one.
    if pid is not None and raw.get("pid") not in (None, pid):
        return None
    return raw


def has_figures(raw: dict) -> bool:
    """Whether a status carries the account at all.

    A program's periodic status always has its equity (and v8's, Angel's money).
    The one it writes on the way out — ``write_status(state="STOPPED", reason=...)``
    — has neither: it says the program stopped, not that the account is at zero.
    """
    return _equity(raw) is not None


def own_equity(raw: dict) -> float | None:
    """The account's value as the program gives it, or None: what the books may take from a status."""
    return _num(raw.get("equity"))


def _equity(raw: dict) -> float | None:
    """The account's value to show: the program's, else Angel's own from the same status."""
    m = _dict(raw.get("money"))
    return next((v for v in (own_equity(raw), _num(m.get("equity")), _num(m.get("balance"))) if v is not None), None)


def status_time(raw: dict) -> str | None:
    """When the program wrote this, in IST without a zone, or None when what it says cannot be that. The day
    is kept with the account's value for good: a wrong one put a day into the books that never was."""
    at = _clock(raw.get("ts"))
    if at is None or not FIRST_DAY <= at <= now_ist() + timedelta(days=1):
        return None
    return at.isoformat(timespec="milliseconds" if at.microsecond else "seconds")


def _clock(v) -> datetime | None:
    """A time a program wrote, in IST without a zone, so that any two can be compared; None if it is none
    (a date alone is not one)."""
    if not isinstance(v, str) or len(v.strip()) <= len("2026-12-22"):
        return None
    try:
        at = datetime.fromisoformat(v.strip().replace("Z", "+00:00"))
        return at.astimezone(IST).replace(tzinfo=None) if at.tzinfo else at
    except (ValueError, OverflowError):
        return None


def _no_zone(text: str) -> str:
    """A time written with its zone, as the format has it: in IST without one. Any other text as it is."""
    at = _clock(text) if "+" in text or text.endswith("Z") or text.count("-") > 2 else None
    return at.isoformat(timespec="seconds") if at else text


def _num(v) -> float | None:
    try:
        f = float(v)
    except (TypeError, ValueError, OverflowError):
        return None
    return f if abs(f) < LARGEST else None               # not for "not a number" either


def _int(v, default: int = 0) -> int:
    f = _num(v)
    return int(f) if f is not None else default


def _dict(v) -> dict:
    return v if isinstance(v, dict) else {}


def _text(v, most: int = 80) -> str:
    """A short word or a number a program wrote; "" for anything else."""
    if isinstance(v, str):
        return " ".join(v.split())[:most]
    return str(v) if v and not isinstance(v, bool) and _num(v) is not None else ""


def _words(v) -> str:
    """The same for what a program says in its own words: blanked like the journal, because every account sees it."""
    return redact(_text(v))


def _api(raw: dict) -> dict | None:
    api = raw.get("api")
    if not isinstance(api, dict):
        return None
    calls = {str(k)[:40]: _int(v) for k, v in _dict(api.get("calls")).items()}
    caps, recent, throttled = _dict(api.get("caps")), _dict(api.get("recent")), _dict(api.get("throttled"))
    cooling = {str(k) for k in api["cooling_off"]} if isinstance(api.get("cooling_off"), list) else set()
    window = _num(api.get("window_sec")) or 60.0
    endpoints = []
    for key in sorted(set(calls) | set(caps))[:60]:
        cap = _num(caps.get(key)) or _num(ENGINE_CAPS.get(key)) or 0.0
        rate = (_num(recent.get(key)) or 0.0) / window
        endpoints.append({
            "endpoint": key,
            "cap_per_sec": cap,
            "rate_per_sec": round(rate, 2),
            "utilisation": round(min(rate / cap, 1.0), 3) if cap else 0.0,
            "calls": calls.get(key, 0),
            "throttled": _int(throttled.get(key)),
            "cooling_off": key in cooling,
            "account_calls_this_second": None,
        })
    return {
        "calls": calls,
        "total_calls": sum(calls.values()),
        "waited_sec": round(_num(api.get("waited_sec")) or 0.0, 1),
        "throttles": _int(api.get("throttles")),
        "rejected": _int(api.get("rejected")),
        "per_min": _int(api.get("per_min")),
        "window_sec": window,
        "shared_budget": False,
        "shared_waited_sec": 0.0,
        "endpoints": endpoints,
        "peak_utilisation": round(max((e["utilisation"] for e in endpoints), default=0.0), 3),
        "feed": _feed(raw),
    }


def _money(raw: dict) -> dict | None:
    """Angel's own money figures (v8 programs): the trading balance, the opening
    balance, the day's P&L before charges and the charges Angel took — the
    same lines as the Angel app's Trading Balance Summary."""
    m = raw.get("money")
    if not isinstance(m, dict):
        return None
    rms = m.get("rms") if isinstance(m.get("rms"), dict) else {}
    return {
        "balance": _num(m.get("balance")),
        "opening_balance": _num(m.get("opening_balance")),
        # In Angel's trading balance but not its available cash: funds paid in
        # that Angel has not settled yet, or collateral.
        "added": _num(m.get("added")),
        "day_gross": _num(m.get("day_gross")),
        "realised_gross": _num(m.get("realised_gross")),
        "charges": _num(m.get("charges")),
        "charges_estimated": bool(m.get("charges_estimated")),
        "equity": _num(m.get("equity")),
        "day_net": _num(m.get("day_net")),
        "source": str(m.get("source") or "")[:80] or None,
        "rms": {str(k)[:40]: _num(v) for k, v in list(rms.items())[:30] if _num(v) is not None},
    }


def _feed(raw: dict) -> dict | None:
    """Where the program's one-minute closes come from (v6 and later): Angel's live
    stream, or candle requests. Older programs write nothing, and the deck shows nothing."""
    f = raw.get("feed")
    if not isinstance(f, dict):
        return None
    s = f.get("stream") if isinstance(f.get("stream"), dict) else {}

    def text(v):
        return " ".join(str(v).split())[:160] if v else None

    return {
        "source": "stream" if f.get("source") == "stream" else "candles",
        "stream_connected": bool(s.get("connected")),
        "stream_verified": bool(s.get("verified")),
        "stream_off_reason": text(s.get("disabled")),
        "stream_error": text(s.get("last_error")),
        "tick_age_sec": _num(s.get("tick_age_sec")),
        "reconnects": max(0, _int(s.get("connects")) - 1),
        "stream_minutes": _int(f.get("stream_bars")),
        "candle_reads": _int(f.get("candle_reads")),
        "fallbacks": _int(f.get("fallbacks")),
        "checks": _int(f.get("checks")),
        "check_refused": _int(f.get("check_refused")),
        "check_max_diff": _num(f.get("check_max_diff")),
        "refused": _int(f.get("refused")),
        "last_refusal": text(f.get("last_refusal")),
    }


def _greeks(live, spot, strike, expiry, side, ts, qty) -> dict | None:
    """IV and Greeks of the held contract at its live premium, or None."""
    from datetime import date

    from engine import greeks as G

    if not (live and spot and strike) or side not in ("CE", "PE"):
        return None
    now = _clock(ts)
    try:
        exp = date.fromisoformat(str(expiry)[:10])
    except ValueError:
        return None
    if now is None:
        return None
    g = G.greeks(live, spot, float(strike), G.years_to_expiry(now, exp), side)
    if g is None:
        return None
    return {
        "iv": round(g.iv * 100, 2), "delta": round(g.delta, 3), "gamma": round(g.gamma, 5),
        "theta": round(g.theta, 2), "vega": round(g.vega, 2),
        # For the whole position, in rupees and index-point exposure.
        "theta_position": round(g.theta * qty, 0) if qty else None,
        "delta_position": round(g.delta * qty, 1) if qty else None,
        "dte": (exp - now.date()).days,
    }


# What a broker calls an order that will not fill any more.
_ORDER_GONE = ("reject", "cancel", "complete", "expire", "fail")


def _stop_resting(leg) -> bool:
    """Whether the stop order a program reports is waiting at the exchange now."""
    if not isinstance(leg, dict) or not (leg.get("oid") or leg.get("trig")):
        return False
    status = str(leg.get("status") or "").lower()
    return not any(word in status for word in _ORDER_GONE)


_ADD_STATES = ("waiting", "due", "sent", "bought", "none")


def _added(a) -> dict | None:
    """The lots a program buys later in the same trade, if it goes its way (Ganesh Kavach v25: 1 lot, then 3 more at
    +18%). None for a program, or a trade, without such a plan."""
    a = _dict(a)
    planned, lots, until = max(0, _int(a.get("planned"))), max(0, _int(a.get("lots"))), _text(a.get("by"), 5)
    if a.get("state") not in _ADD_STATES or not (planned or lots):
        return None
    return {"state": a["state"], "planned": planned, "lots": lots, "at_price": _num(a.get("at")) or None,
            "price": _num(a.get("px")) or None, "stop": _num(a.get("stop")) or None,
            "until": until if re.fullmatch(r"\d\d:\d\d", until) else None, "why": redact(_text(a.get("why"), 160)) or None}


def _position(raw: dict, ts: str, mode: str = "live") -> dict | None:
    pos = raw.get("position")
    if not isinstance(pos, dict):
        if not pos or (isinstance(pos, str) and pos.strip().lower() in FLAT_WORDS):
            return None
        pos = {}                    # it holds something and does not say what: never shown as flat
    side = _text(pos.get("right") or pos.get("side"))
    strike = _int(pos.get("strike"))
    qty = _int(pos.get("qty"))
    entry = _num(pos.get("entry")) or _num(pos.get("entry_premium")) or 0.0
    live = _num(pos.get("live_premium"))
    # Lots bought later at another price: `entry` is the average paid, and the program's rules go by the first price.
    first = _num(pos.get("rule_entry"))
    first = first if first and first > 0 and entry and abs(first - entry) >= 0.01 else None
    legs = pos.get("exchange_orders")
    sl = legs.get("sl") if isinstance(legs, dict) else None
    # True or False when the program says what it has at the exchange; None when it does not, and on paper,
    # where nothing is ever sent there.
    resting = _stop_resting(sl) if isinstance(legs, dict) and mode == "live" else None
    stop = _num(pos.get("stop_price")) or (_num(sl.get("trig")) if isinstance(sl, dict) else None) or 0.0
    stop_pct = round(100 * (1 - stop / entry), 2) if stop and entry else 0.0
    opened = _no_zone(_text(pos.get("opened_ts") or pos.get("ts"))) or ts
    at, now = _clock(opened), _clock(ts)
    hold = max(0.0, (now - at).total_seconds() / 60) if at and now else 0.0
    spot_entry = _num(pos.get("spot"))
    spot = _num(raw.get("spot"))
    move = None
    if spot_entry and spot:
        move = (spot - spot_entry) if side == "CE" else (spot_entry - spot)
    return {
        # Live mark-to-market Greeks, solved from the premium the program itself
        # reads (no Angel request): what the card shows beside the unrealised P&L.
        "greeks": _greeks(live, spot, strike, pos.get("expiry"), side, ts, qty),
        "tsym": _text(pos.get("tsym")) or (f"NIFTY {strike} {side}".strip() if strike else "Unnamed contract"),
        "side": side,
        "strike": strike,
        "expiry": _text(pos.get("expiry")) or "—",
        "view": _words(raw.get("signal")),
        "lots": _int(pos.get("lots")),
        "qty": qty,
        "entry_premium": entry,
        "live_premium": live,
        "overnight": pos.get("overnight") is True,      # shares kept for days (app/trade_watch.py)
        "gain_pct": round(100 * (live / entry - 1), 2) if live is not None and entry else None,
        "peak_pct": _num(pos.get("peak_pct")) or 0.0,
        # Only when lots were added at another price: what the exit rules count from (entry_premium is the average).
        "rule_entry": first,
        "rule_peak_pct": (_num(pos.get("rule_peak_pct")) or 0.0) if first else None,
        "added": _added(pos.get("added")),
        "unrealised": round((live - entry) * qty, 2) if live is not None and entry else None,
        "notional": round(entry * qty, 2),
        "stop_price": stop,
        "stop_pct": stop_pct,
        # The label said "resting at Angel" for any stop with a price, a refused order's included.
        "stop_state": "resting at Angel" if resting else "held by the program",
        "exchange_stop": resting,
        # None: no fixed target, the stop trails (v7 and later)
        "target_pts": _num(pos.get("target_pts")) or None,
        "trail_pct": _num(pos.get("trail_pct")),
        "index_move_pts": round(move, 1) if move is not None else None,
        "spot_entry": spot_entry or 0.0,
        "opened_ts": opened,
        "hold_min": round(hold, 1),
    }


def program_snapshot(raw: dict, *, name: str, mode: str, pid: int | None,
                     uptime_sec: float = 0.0) -> dict:
    """The deck's snapshot shape, filled from a program's status file."""
    ts = status_time(raw) or now_ist().isoformat(timespec="seconds")
    equity = _equity(raw)
    day = _num(raw.get("day_pnl"))
    start = (equity - day) if equity is not None and day is not None else equity
    realised_today = _num(raw.get("realised_today")) or 0.0
    realised_week = _num(raw.get("realised_week")) or 0.0
    spot, hi, lo = _num(raw.get("spot")), _num(raw.get("channel_high")), _num(raw.get("channel_low"))
    if spot is not None and hi is not None and lo is not None:
        state = "break_up" if spot > hi else "break_down" if spot < lo else "inside"
    else:
        state = "unknown"
    bar_close = _num(raw.get("bar_close"))
    guards = _dict(raw.get("guards"))
    phase = _text(raw.get("phase"))
    win = _dict(raw.get("entry_window"))

    snap = {
        "ts": ts,
        "source": "program",
        "engine": {
            "version": _words(raw.get("version")) or "program",
            "mode": "live" if mode == "live" else "paper",
            "phase": phase if phase in PHASES else "SCANNING",
            "pid": pid or _int(raw.get("pid")),
            "uptime_sec": round(uptime_sec, 1),
            "banner": name,
            "build": "standalone program",
        },
        "market": {
            "open": bool(raw.get("market_open")),
            "session_date": ts[:10],
            "entry_window": {
                "start": _text(win.get("start")) or "—",
                "cutoff": _text(win.get("cutoff")) or "—",
                "force_close": _text(win.get("force_close")) or "—",
                "open_now": phase in ("SCANNING", "IN POSITION"),
            },
        },
        "account": {
            "equity": equity or 0.0,
            "start_equity": start or 0.0,
            "peak_equity": _num(raw.get("peak_equity")) or equity or 0.0,
            "week_start_equity": (equity - realised_week) if equity is not None else 0.0,
            "day_pl": day or 0.0,
            "day_pl_pct": round(100 * day / start, 2) if day is not None and start else 0.0,
            "realised_today": realised_today,
            "realised_week": realised_week,
            "drawdown_pct": _num(raw.get("drawdown_pct")) or 0.0,
            "currency": "INR",
            "money": _money(raw),
        },
        "signal": {
            "spot": spot,
            "channel_high": hi,
            "channel_low": lo,
            "lookback": _int(raw.get("lookback"), 90),
            "view": _words(raw.get("signal")),
            "state": state,
            "room_up": round(hi - spot, 2) if hi is not None and spot is not None else None,
            "room_down": round(spot - lo, 2) if lo is not None and spot is not None else None,
            "bar_close": bar_close,
            "bar_age_sec": _num(raw.get("bar_age_sec")),
            "bars_loaded": _int(raw.get("bars_loaded")),
            "divergence_pts": round(abs(bar_close - spot), 1) if bar_close is not None and spot is not None else None,
            "divergence_limit": _num(raw.get("divergence_limit")) or 25.0,
            "next_strike": None,
        },
        "position": _position(raw, ts, mode),
        "guards": {
            "halted": bool(raw.get("halted")),
            "week_halted": bool(raw.get("week_halted")),
            "locked_profit": bool(raw.get("locked_profit")),
            "trades_today": _int(raw.get("trades_today")),
            "max_trades_day": _int(raw.get("max_trades"), 1),
            "consec_losses": _int(raw.get("consec_losses")),
            "consec_loss_halt": _int(guards.get("streak_halt")),
            "daily_loss_used": max(0.0, -realised_today),
            "daily_loss_limit": _num(guards.get("daily_kill")) or 0.0,
            "weekly_loss_used": max(0.0, -realised_week),
            "weekly_loss_limit": _num(guards.get("weekly_kill")) or 0.0,
            "profit_lock_progress": max(0.0, realised_today),
            "profit_lock_target": _num(guards.get("profit_lock")) or 0.0,
            "drawdown_stop": (_num(guards.get("dd_halt_pct")) or 0.0) / 100,
            "min_capital": _num(guards.get("capital_floor")) or 0.0,
            "capital_ok": True,
            "deploy_fraction": _num(guards.get("deploy_fraction")) or 0.0,
            "per_trade_equity_cap": _num(guards.get("equity_cap")) or 0.0,
            "per_trade_risk_rs": _num(guards.get("per_trade_risk")) or 0.0,
            "max_lots": _int(guards.get("max_lots")),
        },
        "health": {
            "clock_drift_sec": None,
            "broker_connected": str(raw.get("state") or "RUNNING").upper() == "RUNNING",
            "broker_client_id": None,
            "api": _api(raw),
            "contracts_loaded": 0,
            "telemetry_dropped": 0,
            "last_error": None,
        },
    }
    return snap


def live_snapshot_key(db, fleet) -> str:
    """Which algorithm's snapshot the desk shows.

    The built-in's while it runs. Otherwise the algorithm trading real money;
    failing that, the running algorithm that published most recently. With nothing running, the most recent snapshot
    any algorithm left — the last recorded state, which the desk labels as
    such — rather than blank boxes or the built-in's months-old one.
    """
    from shared.db import DEFAULT_ALGO, K_SNAPSHOT, snapshot_key

    if fleet is None:
        return K_SNAPSHOT
    running = [aid for aid, sup in fleet.all().items() if sup.state.running]
    if DEFAULT_ALGO in running:
        return K_SNAPSHOT
    # Real money first: a paper algorithm publishing more often must never put
    # its figures on the desk's headline while another algorithm trades live.
    live = [aid for aid, sup in fleet.all().items() if sup.state.running and getattr(sup.state, "mode", None) == "live"]
    candidates = live or running or [a["id"] for a in db.algos()]
    best, best_ts = None, ""
    for aid in candidates:
        snap = db.kv_get(snapshot_key(aid), None) or {}
        ts = str(snap.get("ts") or "")
        if ts > best_ts:
            best, best_ts = aid, ts
    return snapshot_key(best) if best else K_SNAPSHOT


def compact_snapshot(snap: dict | None) -> dict | None:
    """What an algorithm card shows from its last snapshot, kept with the algorithm."""
    if not isinstance(snap, dict) or not snap.get("ts"):
        return None
    acct = snap.get("account") or {}
    pos = snap.get("position") or None
    eng = snap.get("engine") or {}
    return {
        "ts": snap.get("ts"),
        "pid": eng.get("pid"),
        "mode": eng.get("mode"),
        "phase": eng.get("phase"),
        "account": {**{k: acct.get(k) for k in ("equity", "day_pl", "day_pl_pct", "peak_equity",
                                                "realised_today", "realised_week")},
                    # Angel's own figures, so the card names its numbers as the deck does.
                    "money": acct.get("money")} if acct else None,
        "position": {k: pos.get(k) for k in ("tsym", "side", "strike", "lots", "qty", "entry_premium",
                                             "live_premium", "gain_pct", "unrealised", "greeks",
                                             "stop_price", "opened_ts")} if pos else None,
    }
