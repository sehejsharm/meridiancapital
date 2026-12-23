"""MERIDIAN PROGRAM TEMPLATE (format spec v1.1, see docs/PROGRAM_FORMAT.md)

Copy this file, rename it, and fill in the parts marked  >>> STRATEGY.
Everything else (modes, credentials, SIGINT, status file, trades CSV, control file,
guards, orders, self-test) is the plumbing the Meridian dashboard expects: keep it.

Run:
    python my_algo.py --selftest      offline checks, no network, no credentials
    python my_algo.py --paper         real market data, simulated fills
    python my_algo.py --live          REAL MONEY (only one live algorithm at a time)

No credentials in this file. They come from the environment (ANGEL_*).

ORDERS. With real money most goes wrong when a reply is lost, a list is late or the login ends
(docs/RISK_REGISTER.md, F1 to F15 and F22 to F30). What the order code below holds to:
  * an order is written to the state file, with its own tag, before it is sent;
  * until it is known what became of an order, no other is sent. It is looked up by its tag. One
    exception: a sale without an answer for 50 seconds, while the order list is down and the position
    list still shows the units, is sent again; the first is cancelled as soon as it can be seen;
  * our stop is off the exchange before the program sells, so the two can never both sell;
  * a read that failed means "not known", never "nothing there". So does a blank, and an order list that lacks an
    order it should have;
  * what repeats is spaced out: past 1,000 order requests an hour Angel refuses every one, the sale included;
  * a slow answer to anything else (balance, index) never holds up a stop.
It was tested against a simulated Angel with those faults put in (this file's --selftest and
backend/tests/test_program_template_orders.py), NOT against Angel itself. Before real money:
3 paper sessions, then one lot, with the Angel One app open.
"""

from __future__ import annotations

import argparse
import contextlib
import copy
import csv
import io
import json
import logging
import os
import secrets
import signal
import sys
import threading
import time
from dataclasses import asdict, dataclass, field
from datetime import datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace

# ── identity ────────────────────────────────────────────────────────────────
NAME = "My Algo"
VERSION = "MyAlgo v1"

# ── windows (IST) ───────────────────────────────────────────────────────────
ENTRY_START = "10:15"
ENTRY_CUTOFF = "14:00"
FORCE_CLOSE = "15:10"          # must be flat by this; the server stops the program at 15:25
LOOP_SEC = 2.0                 # main loop and status cadence

# ── risk guards (named constants: the owner reviews these) ──────────────────
MAX_TRADES_DAY = 1
DAILY_LOSS_LIMIT = 12_000.0    # stop new entries for the day
WEEKLY_LOSS_LIMIT = 25_000.0
CONSEC_LOSS_HALT = 4           # this many losses in a row: sit out the next session
MAX_DRAWDOWN_STOP = 0.30       # no new entries below peak equity x (1 - this)
RS_PER_LOT = 100_000.0         # one lot per this much equity
PER_LOT_RISK_RS = 6_000.0      # rupee risk cap per lot of the ladder ...
PER_TRADE_RISK_RS = 9_000.0    # ... never below this
MAX_LOTS = 10
LOT_SIZE = 65                  # NIFTY lot size: check the current exchange value
STOP_FRAC = 0.30               # hard stop, fraction of the premium paid
MAX_PREMIUM = 600.0
MAX_BAR_AGE_SEC = 180.0        # no new trade once the newest closed candle began longer ago than this ...
MAX_BAR_GAP_PTS = 25.0         # ... or its close is further than this from NIFTY now: the candles stand still
PAPER_START_EQUITY = 200_000.0   # paper account size when no paper state exists yet

# ── orders ──────────────────────────────────────────────────────────────────
PRODUCT = "INTRADAY"           # Angel squares this off itself if the program cannot; CARRYFORWARD stays open overnight
ORDER_KINDS = ("LIMIT", "MARKET")   # the other one is tried after a refusal. Angel's April 2026 notice bars algorithms
#                                     from market orders (docs/COMPLIANCE.md), so a priced order goes first
PRICE_THROUGH = 0.03           # a LIMIT is sent this far through the last price, so that it fills at once
STOP_LIMIT_BAND = 0.05         # the resting stop sells down to this far below its trigger; below that the program does
JUMP = 0.15                    # a price this far from the one before it counts only once it is read a second time
CONFIRM_SEC = 4.0              # an order is followed this long in one pass, then again on every pass
UNFILLED_SEC = 8.0             # an order still working after this is cancelled, and a sale is sent again
NO_ANSWER_SEC = 10.0           # a cancel nobody answers for this long: Angel's own stop does the selling
UNSOLD_SEC = 90.0              # a sale that is not done after this long is told
HAND_SEC = 15.0                # told to look, the owner may have sold by hand after this long ...
FRESH_SEC = 10.0               # ... and only a list no older than this shows it
OFF_HOLD_SEC = 60.0            # somebody else cancelled the stop: they may be selling the trade in the app. No new stop for this long,
OFF_SELL_SEC = 30.0            # ... and no sale of our own for this long
LOST_ORDER_SEC = 20.0          # an unanswered order that Angel's list does not show is given up after this
LIST_LATE_SEC = 30.0           # Angel's position list can be this late
UNSEEN_SEC = 60.0              # a stop that Angel's list has not shown for this long is asked after
PROBE_PRICE = 0.05             # the lowest price there is: a BUY at it cannot fill. It shows whether Angel's list is up to date
RETRY_SEC, RETRY_SLOW_SEC = 3.0, 15.0   # between tries to sell; the slow one only after 20 refusals in a row
STOP_STEP = 0.01                # the stop at the exchange follows a rising one in steps of 1%. Angel takes 1,000 order
#                                 requests an hour, placed, changed and cancelled together, and then refuses every one
MAX_BUY_REFUSALS = 3           # a day
READ_TIMEOUT, ORDER_TIMEOUT = 4.0, 10.0
BAR_RETRY_SEC = 5.0            # the candle of the minute just past can come late: asked for again after this
LOGIN_GAP_SEC = 30.0           # between tries to log in again
BALANCE_SEC, BALANCE_OLD_SEC = 15.0, 300.0   # read this often; older than this, no new trade is sized on it
STOP_SELL_SEC = 55.0           # after the desk's Stop, which allows 150 seconds

# ── files, all beside this program (its folder is the working directory) ───
HERE = Path(__file__).resolve().parent
ALGO_ID = os.environ.get("MERIDIAN_ALGO_ID") or Path(__file__).stem
STATE_FILE = HERE / f"{ALGO_ID}_state.json"   # set per mode in run(): paper and live never share state
STATUS_FILE = HERE / f"{ALGO_ID}_status.json"
CONTROL_FILE = HERE / "gk50k_control.json"   # name fixed by the desk
CONTROL_MAX_AGE_SEC = 120.0
TRADE_FIELDS = ["entry_ts", "exit_ts", "view", "right", "strike", "expiry", "tsym", "lots", "qty",
                "entry_prem", "exit_prem", "spot_entry", "spot_exit", "peak_pct", "gross", "charges",
                "net", "reason", "hold_min", "equity"]

IST = timezone(timedelta(hours=5, minutes=30))


def now_ist() -> datetime:
    return datetime.now(IST).replace(tzinfo=None)


def hhmm(t: datetime) -> str:
    return t.strftime("%H:%M")


def market_open(t: datetime) -> bool:
    return "09:15" <= hhmm(t) < "15:30"


_UNPRINTED: list[str] = []     # said while nothing could be printed; printed later, with the time it was said


def say(line: str) -> None:
    """Print one line. What is printed goes to a file on the server, so with the server's disk full a print fails:
    an error here must never end the program, least of all with a trade open."""
    _UNPRINTED.append(line)
    del _UNPRINTED[:-200]
    try:
        while _UNPRINTED:
            print(_UNPRINTED[0], flush=True)
            del _UNPRINTED[0]
    except (OSError, ValueError):      # ValueError: the output is closed
        if not _UNPRINTED[0].startswith("\n"):
            _UNPRINTED[0] = "\n" + _UNPRINTED[0]      # half of it may be there already


def log(msg: str) -> None:
    """Every printed line goes to the desk's Journal. Use the forms in the spec (ENTER, EXIT, ...)."""
    say(f"[{now_ist():%H:%M:%S}] {msg}")


def trades_file(mode: str) -> Path:
    return HERE / (f"{ALGO_ID}_trades_paper.csv" if mode == "paper" else f"{ALGO_ID}_trades.csv")


# ═══════════════════════════════════════════════════════════════════════════
# >>> STRATEGY: pure functions, no I/O, so a backtest can call the same code
# ═══════════════════════════════════════════════════════════════════════════
def signal_view(closes: list[float], now: datetime) -> str:
    """'CE', 'PE' or '' (no trade). Replace with the real signal."""
    return ""


def choose_strike(spot: float, right: str) -> int:
    """Which strike to buy. Example: the nearest 50-point strike."""
    return int(round(spot / 50.0) * 50)


def choose_contract(spot: float, right: str, now: datetime) -> dict | None:
    """The contract to buy: {'tsym', 'token', 'right', 'strike', 'expiry'}, or None for no trade. Replace.
    tsym and token (Angel's symboltoken) come from Angel's instrument list, OpenAPIScripMaster.json, as do the
    expiries and the lot size: check LOT_SIZE against it."""
    return None


def ladder_lots(equity: float) -> int:
    return max(1, int(equity // RS_PER_LOT))


def risk_cap_rs(lots: int) -> float:
    return max(PER_TRADE_RISK_RS, PER_LOT_RISK_RS * lots)


def size_position(equity: float, premium: float) -> int:
    """Lots to buy, 0 to decline. Ladder first, then the rupee risk cap."""
    if premium <= 0 or premium > MAX_PREMIUM:
        return 0
    lots = min(ladder_lots(equity), MAX_LOTS)
    cap = risk_cap_rs(lots)
    while lots > 0 and premium * LOT_SIZE * lots * STOP_FRAC > cap:
        lots -= 1
    return lots


def stop_level(entry: float, peak: float, minutes_held: float) -> float:
    """The stop price now. Replace with the real exit rules (break-even, trail, ...)."""
    return round(entry * (1 - STOP_FRAC), 2)


def exit_reason(entry: float, peak: float, price: float, minutes_held: float, now: datetime) -> str:
    """'' to hold, else a short upper-case reason code."""
    if hhmm(now) >= FORCE_CLOSE:
        return "EOD"
    if price <= stop_level(entry, peak, minutes_held):
        return "STOP"
    return ""


def charges_estimate(entry: float, exit_: float, qty: int) -> float:
    """Brokerage + STT (0.15% of the sale since 1 April 2026) + exchange + SEBI + stamp + GST."""
    buy, sell = entry * qty, exit_ * qty
    fees = 40.0 + (buy + sell) * (0.0003503 + 0.000001)
    return round(fees * 1.18 + buy * 0.00003 + sell * 0.0015, 2)


# ═══════════════════════════════════════════════════════════════════════════
# plumbing the desk expects: keep as is
# ═══════════════════════════════════════════════════════════════════════════
@dataclass
class State:
    day: str = ""
    week: str = ""
    equity: float = 0.0            # with nothing held; the open trade's own result is added when it is shown
    peak_equity: float = 0.0
    day_start_equity: float = 0.0
    realised_today: float = 0.0
    realised_week: float = 0.0
    trades_today: int = 0
    buy_refusals: int = 0
    consec_losses: int = 0
    sit_out_day: str = ""
    sit_out_next: bool = False
    handled_exit_ids: list[str] = field(default_factory=list)
    unrecorded: list[dict] = field(default_factory=list)    # closed trades not in the trades file yet
    position: dict | None = None
    intent: dict | None = None     # the order sent, or about to be, until it is known what became of it
    loose: list[dict] = field(default_factory=list)       # orders left behind before Angel's list said that they ended
    order_ids: list[str] = field(default_factory=list)    # every order id of ours today
    probes: list[dict] = field(default_factory=list)      # the orders of proved(), which only show how old Angel's list is
    changed_at: float = 0.0        # when the position last changed (epoch)


def backup_of(path: Path) -> Path:
    return path.with_suffix(path.suffix + ".bak")


def write_json_atomic(path: Path, data: dict, keep: bool = False) -> None:
    """A crash or a full disk at any point leaves the old file whole. ``keep`` also makes it survive a power cut and
    keeps the version before, for the state file."""
    tmp = path.with_suffix(path.suffix + ".tmp")
    with tmp.open("w", encoding="utf-8") as fh:
        json.dump(data, fh)
        if keep:
            fh.flush()
            os.fsync(fh.fileno())
    if keep and path.exists():
        os.replace(path, backup_of(path))
    os.replace(tmp, path)


def save_state(s: State) -> None:
    write_json_atomic(STATE_FILE, asdict(s), keep=True)


def load_state() -> State | None:
    """The state, from the copy before it if the file is damaged. None when neither can be read: starting from
    nothing would forget an open trade, the losing streak and the drawdown halt, so the caller must not trade."""
    copies = [p for p in (STATE_FILE, backup_of(STATE_FILE)) if p.exists()]
    if not copies:
        return State()
    for path in copies:
        try:
            raw = json.loads(path.read_text(encoding="utf-8"))
            s = State(**{k: v for k, v in raw.items() if k in State.__dataclass_fields__})
        except (OSError, ValueError, TypeError, AttributeError):
            continue
        if path != STATE_FILE:
            log("WARNING: the state file is missing or damaged; using the copy before it")
        return s
    return None


def new_day(s: State, today: datetime) -> None:
    d, w = today.date().isoformat(), f"{today.isocalendar()[0]}-W{today.isocalendar()[1]:02d}"
    if s.day != d:
        s.day, s.trades_today, s.buy_refusals, s.realised_today, s.day_start_equity = d, 0, 0, 0.0, 0.0
        s.sit_out_day, s.sit_out_next = (d if s.sit_out_next else ""), False
        s.intent, s.loose, s.order_ids, s.probes = None, [], [], []      # yesterday's orders ended with yesterday
        if s.position:
            s.position["stop"] = None
    if s.week != w:
        s.week, s.realised_week = w, 0.0


def control_state(seen_ids: list[str], now_epoch: float | None = None) -> dict:
    """The desk's control file: {'halt': bool, 'exit_now_id': str | None}. Missing/bad file = allow."""
    now_epoch = time.time() if now_epoch is None else now_epoch
    try:
        data = json.loads(CONTROL_FILE.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        data = {}
    if not isinstance(data, dict):
        data = {}
    out = {"halt": data.get("entries") == "halt", "exit_now_id": None}
    ex = data.get("exit_now")
    if isinstance(ex, dict) and ex.get("id") and str(ex["id"]) not in seen_ids:
        try:
            fresh = now_epoch - float(ex.get("ts")) <= CONTROL_MAX_AGE_SEC
        except (TypeError, ValueError):
            fresh = False
        if fresh:
            out["exit_now_id"] = str(ex["id"])
    return out


def entry_blocked(s: State, halted_by_desk: bool, now: datetime) -> str:
    """Why no new entry is allowed now ('' = allowed). Checked before every entry."""
    t = hhmm(now)
    if halted_by_desk:
        return "entries halted from the desk"
    if not (ENTRY_START <= t < ENTRY_CUTOFF):
        return "outside the entry window"
    if s.position:
        return "already in a position"
    if s.intent:
        return "it is not known yet what became of an order"
    if s.equity <= 0:
        return "the balance has not been read yet"
    if s.trades_today >= MAX_TRADES_DAY:
        return "max trades for the day"
    if s.buy_refusals >= MAX_BUY_REFUSALS:
        return f"{MAX_BUY_REFUSALS} buys refused today"
    if s.realised_today <= -DAILY_LOSS_LIMIT:
        return "DAILY KILL: daily loss limit reached"
    if s.realised_week <= -WEEKLY_LOSS_LIMIT:
        return "WEEKLY KILL: weekly loss limit reached"
    if s.sit_out_day == s.day:
        return f"{CONSEC_LOSS_HALT} losses in a row, pausing new entries today"
    if s.peak_equity and s.equity < s.peak_equity * (1 - MAX_DRAWDOWN_STOP):
        return "MAX DRAWDOWN halt breached"
    return ""


def phase(s: State, now: datetime, halted: bool) -> str:
    t = hhmm(now)
    if not market_open(now):
        return "MARKET CLOSED"
    if s.position:
        return "IN POSITION"
    if halted:
        return "HALTED"
    if t < ENTRY_START:
        return "PRE-ENTRY WINDOW"
    if t >= ENTRY_CUTOFF:
        return "ENTRY WINDOW CLOSED"
    return "SCANNING"


SHOWN = ("right", "strike", "expiry", "tsym", "lots", "qty", "entry", "stop_price", "peak_pct", "spot", "opened_ts")


def write_status(s: State, *, spot=None, view="", halted=False, live_premium=None, state="RUNNING",
                 reason="", equity=None, live=False) -> None:
    """What the desk shows. A last status with the position still in it means "not sold": the desk then says so."""
    now = now_ist()
    if state == "STOPPED" and not s.position:
        write_json_atomic(STATUS_FILE, {"ts": now.isoformat(timespec="seconds"), "pid": os.getpid(),
                                        "state": "STOPPED", "reason": reason, "version": VERSION})
        return
    pos, equity = None, equity or s.equity
    if s.position:
        pos = {k: s.position.get(k) for k in SHOWN} | {"live_premium": live_premium}
        if live:
            st = s.position.get("stop")
            pos["exchange_orders"] = {"sl": {k: st[k] for k in ("oid", "qty", "trig", "px", "status")}} if st else {}
    write_json_atomic(STATUS_FILE, {
        "ts": now.isoformat(timespec="seconds"), "pid": os.getpid(), "version": VERSION,
        "state": state, "reason": reason, "phase": phase(s, now, halted), "market_open": market_open(now),
        "entry_window": {"start": ENTRY_START, "cutoff": ENTRY_CUTOFF, "force_close": FORCE_CLOSE},
        "equity": round(equity, 2) if equity else None,       # never 0 for "not read yet": it feeds the fund's NAV
        "day_pnl": round(equity - s.day_start_equity, 2) if equity and s.day_start_equity else 0.0,
        "peak_equity": round(s.peak_equity, 2),
        "drawdown_pct": round(100 * (equity / s.peak_equity - 1), 2) if equity and s.peak_equity else 0.0,
        "realised_today": round(s.realised_today, 2), "realised_week": round(s.realised_week, 2),
        "spot": spot, "signal": view, "halted": halted, "trades_today": s.trades_today,
        "max_trades": MAX_TRADES_DAY, "consec_losses": s.consec_losses,
        "guards": {"daily_kill": DAILY_LOSS_LIMIT, "weekly_kill": WEEKLY_LOSS_LIMIT,
                   "streak_halt": CONSEC_LOSS_HALT, "dd_halt_pct": MAX_DRAWDOWN_STOP * 100,
                   "per_trade_risk": risk_cap_rs(ladder_lots(s.equity)), "max_lots": MAX_LOTS},
        "position": pos,
    })


def append_trade(mode: str, row: dict) -> bool:
    """One row, whole or not at all: half a row would be booked as a wrong trade. False when it could not be. A program
    killed just after writing it finds it there on its next run, and does not write it again."""
    text = io.StringIO()
    w = csv.DictWriter(text, fieldnames=TRADE_FIELDS)
    w.writerow({k: row.get(k, "") for k in TRADE_FIELDS})
    data, head = text.getvalue().encode("utf-8"), (",".join(TRADE_FIELDS) + "\r\n").encode("utf-8")
    try:
        with open(trades_file(mode), "a+b", buffering=0) as fh:
            size = fh.seek(0, os.SEEK_END)
            fh.seek(max(0, size - len(data)))
            if size and fh.read() == data:
                return True
            data = data if size else head + data
            if fh.write(data) == len(data):
                return True
            fh.truncate(size)
    except OSError:
        pass
    return False


# ═══════════════════════════════════════════════════════════════════════════
# Angel One. Paper uses the same prices and never sends an order.
# ═══════════════════════════════════════════════════════════════════════════
DEAD_LOGIN = {"AG8001", "AG8002", "AG8003", "AB8050", "AB8051", "AB1010", "AB1011"}
VAGUE = {"", "AB1004", "AB2000", "AB2001"}      # "something went wrong": the order may have been placed all the same
FINAL = {"complete", "rejected", "cancelled"}   # an order in any other state can still fill


def _num(v) -> float | None:
    try:
        f = float(v)
    except (TypeError, ValueError):
        return None
    return f if f == f and abs(f) != float("inf") else None


def _why(r) -> str:
    return f"{r.get('errorcode') or ''} {r.get('message') or 'no reason given'}".strip()[:160] if isinstance(r, dict) else "?"


def tick(price: float) -> float:
    """To the exchange's price step of 5 paise."""
    return max(0.05, round(round(price / 0.05) * 0.05, 2))


def order_terms(side: str, price: float, refusals: int) -> tuple[str, float]:
    """('LIMIT', price) or ('MARKET', 0.0) for the next try: after a refusal, the other kind."""
    kind = ORDER_KINDS[refusals % len(ORDER_KINDS)]
    through = 1 + PRICE_THROUGH if side == "BUY" else 1 - PRICE_THROUGH
    return (kind, tick(price * through)) if kind == "LIMIT" else (kind, 0.0)


def is_probe(o: dict) -> bool:
    """One of the orders that only show whether Angel's list is up to date (Trader.proved)."""
    return str(o.get("transactiontype")).upper() == "BUY" and _num(o.get("price")) == PROBE_PRICE


def told_to_sell(p: dict) -> bool:
    """May the owner have sold this trade in the app? They were told to, long enough ago, or somebody has cancelled its stop."""
    return bool(p.get("off_by")) or time.time() - p.get("told_at", time.time()) >= HAND_SEC


def bar_start(t) -> datetime | None:
    """When one of Angel's candles began ("2026-12-18T14:54:00+05:30", Indian time). None: it cannot be read."""
    try:
        return datetime.fromisoformat(str(t)[:19])
    except ValueError:
        return None


def same_order(o: dict, it: dict) -> bool:
    return bool(it["oid"]) and str(o.get("orderid")) == it["oid"] or str(o.get("ordertag") or "") == it["tag"]


def new_tag(side: str) -> str:
    """An order's own name, at most 20 letters and digits (Angel's limit)."""
    return f"M{side[0]}{now_ist():%d%H%M%S}{secrets.token_hex(3)}"


def angel_login():
    """A new session: (connection, Angel's answer). Angel's library prints and files every failed request with the login
    token in it, so its log is switched off."""
    import logzero
    import pyotp
    from SmartApi import SmartConnect

    api = SmartConnect(api_key=os.environ["ANGEL_API_KEY"])
    logzero.logfile(None)
    logzero.loglevel(logging.CRITICAL)
    if os.environ.get("ANGEL_PUBLIC_IP"):
        api.clientPublicIp = os.environ["ANGEL_PUBLIC_IP"]
    return api, api.generateSession(os.environ["ANGEL_CLIENT_ID"], os.environ["ANGEL_PASSWORD"],
                                    pyotp.TOTP(os.environ["ANGEL_TOTP_SECRET"]).now())


class Broker:
    """Every read gives None when it could not be read. None never means "nothing there"."""

    def __init__(self):
        self.api, self.alive, self.tried_at, self.failed = None, False, 0.0, {}
        self.bars: list[float] = []                 # the index's closes today
        self.bar_at: datetime | None = None         # when the newest of those candles began
        self.next_bars = 0.0
        self.listed: list[dict] | None = None       # Angel's order list as last read, old or not; None: it could not be

    def login(self) -> bool:
        """Logged in, or trying again every LOGIN_GAP_SEC. Never prints a credential or Angel's whole answer."""
        if self.alive or time.time() - self.tried_at < LOGIN_GAP_SEC:
            return self.alive
        self.tried_at = time.time()
        try:
            api, r = angel_login()
        except Exception as e:
            api, r = None, {"message": type(e).__name__}
        if isinstance(r, dict) and r.get("status"):
            self.api, self.alive = api, True
            log("logged in to Angel")
        else:
            log(f"login failed: {_why(r)}; trying again in {LOGIN_GAP_SEC:.0f} s")
        return self.alive

    def ask(self, what: str, *args, timeout: float = READ_TIMEOUT, api=None):
        """One call: (answer, ''), or (None, why) when nothing readable came back. Never raises."""
        api = api or self.api
        if not self.alive or api is None:
            return None, "not logged in"
        api.timeout = timeout
        try:
            r = getattr(api, what)(*args)
            why = "" if isinstance(r, dict) else "an answer that cannot be read"
        except Exception as e:
            r, why = None, type(e).__name__
        if why:
            if time.time() - self.failed.get(what, -99.0) > 60:      # said once a minute
                self.failed[what] = time.time()
                log(f"WARNING: Angel did not answer {what}: {why}")
            return None, why
        if str(r.get("errorcode") or r.get("errorCode") or "") in DEAD_LOGIN and self.alive:
            if getattr(api, "access_token", None) == getattr(self.api, "access_token", None):
                self.alive = False
                log(f"ERROR: login lost: {_why(r)}")
        return r, ""

    def rows(self, what: str) -> list[dict] | None:
        r, _ = self.ask(what)
        if r is None or not r.get("status"):
            return None
        return [x for x in r.get("data") or [] if isinstance(x, dict)]

    # ── prices and money ──
    def price(self, c: dict) -> float | None:
        """The option's last price, from a second source if the first has none."""
        r, _ = self.ask("ltpData", "NFO", c["tsym"], c["token"])
        got = _num(((r or {}).get("data") or {}).get("ltp"))
        if not got:
            r, _ = self.ask("getMarketData", "LTP", {"NFO": [str(c["token"])]})
            fetched = ((r or {}).get("data") or {}).get("fetched") or [{}]
            got = _num(fetched[0].get("ltp"))
        return got if got and got > 0 else None

    def index_price(self, api) -> float | None:
        r, _ = self.ask("ltpData", "NSE", "Nifty 50", "99926000", api=api)
        return _num(((r or {}).get("data") or {}).get("ltp")) or None

    def closes(self) -> list[float]:
        """Today's 1-minute closes of the index. Closed candles only: the one still forming can turn back before its
        minute ends, and a backtest never sees it. Read once a minute, and again until the minute just past is there.
        After a failed read the old ones stay; old_bars() says when they are too old to trade on."""
        now = now_ist()
        newest = now.replace(second=0, microsecond=0) - timedelta(minutes=1)
        if self.bar_at != newest and time.time() >= self.next_bars:
            self.next_bars = time.time() + BAR_RETRY_SEC
            r, _ = self.ask("getCandleData", {
                "exchange": "NSE", "symboltoken": "99926000", "interval": "ONE_MINUTE",
                "fromdate": now.strftime("%Y-%m-%d 09:15"), "todate": now.strftime("%Y-%m-%d %H:%M")})
            got = [(bar_start(b[0]), _num(b[4])) for b in (r or {}).get("data") or [] if len(b) > 4]
            got = [(at, c) for at, c in got if at and c and at <= newest]
            if got:
                self.bars, self.bar_at = [c for _, c in got], got[-1][0]
        return self.bars

    def old_bars(self, spot: float, now: datetime) -> str:
        """Why the candles must not be traded on, or ''. Angel's candles can stand still while its prices move."""
        if not self.bars or self.bar_at is None:
            return "there are none"
        age = (now - self.bar_at).total_seconds()
        if age > MAX_BAR_AGE_SEC:
            return f"the newest began {age:.0f} s ago, the limit is {MAX_BAR_AGE_SEC:.0f} s"
        gap = abs(self.bars[-1] - spot)
        if gap > MAX_BAR_GAP_PTS:
            return f"the last close {self.bars[-1]:.1f} is {gap:.1f} points from NIFTY now, the limit is {MAX_BAR_GAP_PTS:.0f}"
        return ""

    def balance(self, api) -> float | None:
        """Angel's balance, used only while nothing is held (Trader.equity). It feeds the fund's NAV: compare it with
        the Angel One app on the first live day."""
        r, _ = self.ask("rmsLimit", api=api)
        return _num(((r or {}).get("data") or {}).get("net")) or None

    # ── what Angel says we hold ──
    def positions(self) -> dict[str, dict] | None:
        """{tsym: {'qty', 'buy', 'buy_qty', 'sell', 'sell_qty'}} for every contract traded, those now at zero too."""
        rows = self.rows("position")
        if rows is None or any(_num(p.get("netqty")) is None for p in rows):
            return None                     # a quantity left blank is not "none held"
        return {str(p.get("tradingsymbol")): {
            "qty": int(_num(p.get("netqty")) or 0), "buy": _num(p.get("buyavgprice")), "sell": _num(p.get("sellavgprice")),
            "buy_qty": int(_num(p.get("buyqty")) or 0), "sell_qty": int(_num(p.get("sellqty")) or 0)} for p in rows}

    # ── orders ──
    def place(self, it: dict, kind: str, limit: float = 0.0, trigger: float = 0.0) -> tuple[str, str]:
        """('sent', order id), ('refused', why) or ('unknown', why): then it may have been placed. Look for its tag."""
        r, why = self.ask("placeOrderFullResponse", {
            "variety": "STOPLOSS" if trigger else "NORMAL", "tradingsymbol": it["tsym"], "symboltoken": str(it["token"]),
            "transactiontype": it["side"], "exchange": "NFO", "ordertype": kind, "producttype": PRODUCT, "duration": "DAY",
            "quantity": str(it["qty"]), "price": str(limit), "triggerprice": str(trigger), "squareoff": "0",
            "stoploss": "0", "ordertag": it["tag"]}, timeout=ORDER_TIMEOUT)
        if r is None:
            return ("refused" if why == "not logged in" else "unknown"), why
        data = r.get("data") if isinstance(r.get("data"), dict) else {}
        if r.get("status") and data.get("orderid"):
            return "sent", str(data["orderid"])
        return ("unknown" if r.get("status") or str(r.get("errorcode") or "") in VAGUE else "refused"), _why(r)

    def find(self, it: dict, ours: list[str]) -> tuple[str, dict | None]:
        """('found', order), ('absent', None) or ('unreadable', None), by order id or tag. A day's list only grows: one that
        lacks an order Angel has given us a number for is an old or an empty copy, and says nothing about any other."""
        self.listed = rows = self.rows("orderBook")
        if rows is None or {it["oid"], *ours} - {""} - {str(o.get("orderid")) for o in rows}:
            return "unreadable", None
        return self.read(rows, it, ours)

    def read(self, rows: list[dict], it: dict, ours: list[str]) -> tuple[str, dict | None]:
        """What this list says of the order."""
        hit = next((o for o in rows if same_order(o, it)), None)
        if hit is None and not it["oid"] and not any(o.get("ordertag") for o in rows):
            # A list that leaves the tags out: ours is the new one for the same contract, side and quantity.
            hit = next((o for o in rows if str(o.get("orderid")) not in ours and o.get("tradingsymbol") == it["tsym"]
                        and str(o.get("transactiontype")).upper() == it["side"] and _num(o.get("quantity")) == it["qty"]
                        and not is_probe(o)
                        and (str(o.get("variety")).upper() == "STOPLOSS") == bool(it.get("trig"))), None)
        if hit is None:
            return "absent", None
        status, filled = str(hit.get("status") or "").lower(), _num(hit.get("filledshares"))
        if status == "complete":
            filled = filled or _num(hit.get("quantity"))     # "complete" is all of it, whatever the count says
        elif status in FINAL and filled is None:
            return "unreadable", None                        # ended, and not a word on how much was done
        return "found", {"oid": str(hit.get("orderid")), "status": status,
                         "filled": int(filled or 0), "avg": _num(hit.get("averageprice")) or None,
                         "trig": _num(hit.get("triggerprice")) or 0.0, "text": str(hit.get("text") or "")[:160]}

    def cancel(self, oid: str, stop: bool = False) -> bool | None:
        """True: Angel took the request, so the order was still waiting. False: refused, so it was not. None: not known.
        An answer without a status comes from the gateway in front of Angel ("Too Many Requests"): it is no answer (F32)."""
        if not oid:
            return None
        r, _ = self.ask("cancelOrder", oid, "STOPLOSS" if stop else "NORMAL", timeout=ORDER_TIMEOUT)
        if r is None or not r.get("status") and str(r.get("errorcode") or "") in DEAD_LOGIN | VAGUE:
            return None
        return bool(r.get("status"))

    def move_stop(self, st: dict, trig: float, px: float) -> bool:
        st["high"] = max(trig, st.get("high", 0.0))          # without an answer it may have been moved all the same
        r, _ = self.ask("modifyOrder", {
            "variety": "STOPLOSS", "orderid": st["oid"], "ordertype": "STOPLOSS_LIMIT", "producttype": PRODUCT,
            "duration": "DAY", "price": str(px), "triggerprice": str(trig), "quantity": str(st["qty"]),
            "tradingsymbol": st["tsym"], "symboltoken": str(st["token"]), "exchange": "NFO"}, timeout=ORDER_TIMEOUT)
        return bool(r and r.get("status"))


class PaperBroker(Broker):
    """Real prices, simulated fills: an order "fills" at the price it was decided on, and nothing leaves this machine."""

    def positions(self):
        return None

    def place(self, it, kind, limit=0.0, trigger=0.0):
        return "sent", f"paper-{it['tag']}"

    def find(self, it, ours):
        return "found", {"oid": it["oid"], "status": "complete", "filled": it["qty"], "avg": it["ref"], "trig": 0.0, "text": ""}

    def cancel(self, oid, stop=False):
        return True


class Reader(threading.Thread):
    """Reads the index and the balance beside the main loop, over its own copy of the connection, so that a slow answer
    to either never holds up a stop."""

    def __init__(self, broker: Broker, live: bool):
        super().__init__(daemon=True, name="reader")
        self.b, self.live = broker, live
        self.cash = self.spot = None
        self.cash_at = self.next_cash = 0.0

    def run(self) -> None:
        while True:
            try:
                self.read_once()
            except Exception as e:
                log(f"WARNING: reading the index or the balance failed: {type(e).__name__}")
            time.sleep(LOOP_SEC)

    def read_once(self) -> None:
        if not self.b.alive:
            self.spot = None
            return
        api, began = copy.copy(self.b.api), time.time()
        self.spot = self.b.index_price(api)
        if self.live and began >= self.next_cash:
            self.next_cash = began + BALANCE_SEC
            began, got = time.time(), self.b.balance(api)
            if got is not None:
                self.cash, self.cash_at = got, began


STOP_REQUESTED = False         # sell, then end
SERVER_STOPPING = False        # end; an open trade stays under its stop at the exchange


def _on_stop(signum, frame) -> None:
    """SIGINT is the desk's Stop, sent once per stop. SIGTERM on its own is the server shutting down. Only a flag: an
    exception raised here could land inside an order and leave it unknown whether it was placed."""
    global STOP_REQUESTED, SERVER_STOPPING
    if signum == signal.SIGINT:
        STOP_REQUESTED = True
    else:
        SERVER_STOPPING = True


def slippage_line(kind: str, why: str, tsym: str, ref_name: str, ref: float, fill: float, qty: int,
                  age: float | None = None) -> str:
    """A real fill against the price it was decided on, in the form the desk's Reports read."""
    worse = round((fill - ref) if kind == "entry" else (ref - fill), 2)
    said = "same" if not worse else (f"{'worse' if worse > 0 else 'better'} by Rs {abs(worse):.2f} a unit "
                                     f"(Rs {abs(worse) * qty:.2f} on {qty} qty)")
    return (f"SLIPPAGE {kind} {why + ' ' if why else ''}{tsym}: {ref_name} {ref:.2f}, fill {fill:.2f}, {said}"
            + (f", {max(0.0, age):.1f}s after that price was read" if age is not None else ""))


class Trader:
    """The program, one pass at a time. order() writes an order down and sends it, settle() finds out what became of
    it, and nothing else is sent until that is known."""

    def __init__(self, broker: Broker, s: State, mode: str):
        self.b, self.s, self.mode, self.live = broker, s, mode, mode == "live"
        self.reader = Reader(broker, self.live)
        self.halted, self.view = False, ""
        self.price = None            # the option's price, read in this pass; None when it could not be
        self.last = self.odd = None  # the last good price, and one so far from it that it must be read twice
        self.price_at = 0.0
        self.next_sale = self.next_stop = self.next_look = self.next_compare = self.next_loose = self.next_tidy = 0.0
        self.refusals, self.fewer_since = 0, None
        for x in s.loose:            # nobody watched the price while the program was down
            if x.get("open"):
                x.setdefault("hit", time.time())
        self.said: dict[str, float] = {}

    # ── one pass ──
    def step(self, now: datetime) -> None:
        self.part(self.b.login)
        self.part(self.day_and_money, now)
        self.part(self.desk)
        self.part(self.settle)
        self.price = None
        if self.s.position:
            self.part(self.manage, now)
        self.part(self.loose_ends)
        self.part(self.tidy)
        self.part(self.compare)
        if self.s.unrecorded:
            self.part(self.record)
        self.view = ""
        if not (self.s.position or self.s.intent or self.s.loose or STOP_REQUESTED or SERVER_STOPPING):
            self.part(self.enter, now)
        self.part(self.status)

    def part(self, fn, *args) -> None:
        """One failure never stops the rest of the pass: the 15:10 sale does not depend on the signal's code."""
        try:
            fn(*args)
        except Exception as e:
            self.trouble(fn.__name__, e)

    def trouble(self, where: str, e: Exception) -> None:
        tb = e.__traceback__
        while tb and tb.tb_next:
            tb = tb.tb_next
        self.say(where, f"ERROR: {where}: {type(e).__name__}: {str(e)[:120]} (line {tb.tb_lineno if tb else '?'})")

    def say(self, key: str, msg: str, every: float = 60.0) -> None:
        if time.time() - self.said.get(key, -1e12) >= every:
            self.said[key] = time.time()
            log(msg)

    def save(self) -> bool:
        try:
            save_state(self.s)
            return True
        except OSError as e:
            self.say("disk", f"STATE FILE COULD NOT BE SAVED ({e.strerror}): no new trade until it can be")
            return False

    def equity(self) -> float:
        """The account now: with nothing held it is Angel's balance; the open trade's result so far is added to it."""
        p = self.s.position
        return self.s.equity + (((self.last or p["entry"]) - p["entry"]) * p["qty"] if p else 0.0)

    def day_and_money(self, now: datetime) -> None:
        s, r = self.s, self.reader
        if self.live and not s.position and not s.intent and r.cash and r.cash_at - s.changed_at >= LIST_LATE_SEC:
            s.equity = r.cash
        before = s.day
        new_day(s, now)
        if not s.day_start_equity and (r.cash or not self.live):
            s.day_start_equity = s.equity          # today's first balance: money added overnight is not today's profit
        if s.day != before:
            self.save()
        s.peak_equity = max(s.peak_equity, self.equity())

    def desk(self) -> None:
        ctl = control_state(self.s.handled_exit_ids)
        self.halted = ctl["halt"]
        if ctl["exit_now_id"]:
            self.s.handled_exit_ids = (self.s.handled_exit_ids + [ctl["exit_now_id"]])[-20:]
            if self.s.position:       # remembered until it is sold, however many tries that takes
                self.s.position["leaving"] = self.s.position.get("leaving") or "MANUAL"
            self.save()

    # ── entry ──
    def enter(self, now: datetime) -> None:
        s = self.s
        if entry_blocked(s, self.halted, now) or not self.reader.spot:
            return
        closes = self.b.closes()
        old = self.b.old_bars(self.reader.spot, now)
        if old:
            return self.say("bars", f"WARNING: NO TRADE on Angel's index candles: {old}")
        self.view = signal_view(closes, now)
        if not self.view:
            return
        if self.live:
            if time.time() - self.reader.cash_at > BALANCE_OLD_SEC:
                return self.say("cash", "WARNING: today's balance cannot be read, so no new trade yet")
            held = self.b.positions()
            if held is None:
                return self.say("list", "WARNING: Angel's positions cannot be read, so no new trade yet")
            there = {k: v["qty"] for k, v in held.items() if v["qty"]}
            if there:
                return self.say("there", f"WARNING: Angel shows {there}, which this program did not buy: no new trade", 900)
        c = choose_contract(self.reader.spot, self.view, now)
        price = self.b.price(c) if c else None
        lots = size_position(s.equity, price or 0.0)
        if price and lots:
            self.price_at = time.time()
            self.order("BUY", c, lots * LOT_SIZE, price, why="", contract=dict(c), view=self.view, spot=self.reader.spot)

    # ── one order at a time ──
    def order(self, side: str, c: dict, qty: int, price: float, **more) -> None:
        s = self.s
        s.intent = it = {"side": side, "tag": new_tag(side), "oid": "", "had": 0, "tsym": c["tsym"], "token": c["token"], "qty": qty,
                         "ref": price, "sent": time.time(), "at": now_ist().isoformat(timespec="seconds"),
                         "reply": "unknown", "text": "", **more}
        if not self.save() and side == "BUY":
            s.intent = None
            return
        kind, limit = order_terms(side, price, self.refusals if side == "SELL" else s.buy_refusals)
        it["reply"], it["text"] = self.b.place(it, kind, limit)
        if it["reply"] == "sent":
            it["oid"] = it["text"]
            s.order_ids.append(it["oid"])
            log(f"{side} {qty} {it['tsym']} {kind}: order placed, order id {it['oid']}")
        elif it["reply"] == "unknown":
            log(f"WARNING: {side} {qty} {it['tsym']} NOT CONFIRMED ({it['text']}): looking for it before anything else is sent")
        self.save()
        self.settle()

    def settle(self) -> None:
        """What became of the order last sent? Looks for a few seconds, then again on every pass."""
        s, until = self.s, time.time() + CONFIRM_SEC
        while s.intent:
            it = s.intent
            age = time.time() - it["sent"]
            if it.get("given_up") and time.time() < self.next_look:
                return
            if it["reply"] == "refused":
                return self.done(it, 0, None, it["text"])
            where, o = self.look(it)
            if where == "found":
                if o["status"] in FINAL:
                    return self.done(it, o["filled"], o["avg"], o["text"] or o["status"])
                if age >= UNFILLED_SEC:
                    self.b.cancel(o["oid"])          # the next look says how much of it had filled
            elif self.settled_by_positions(it, age):
                return
            elif where == "absent" and it["reply"] != "sent" and age >= LOST_ORDER_SEC and self.proved(it) is not False:
                if it["side"] == "SELL":
                    return self.done(it, 0, None, "it never reached Angel")
                # A buy is not sent again. Looking goes on all day: if it turns up after all, it is ours to manage.
                it["given_up"], self.next_look = True, time.time() + 30
                return self.say("lost buy", "WARNING: the buy did not reach Angel. No other buy today", 1e9)
            if time.time() >= until:
                return
            pause(1.0)

    def proved(self, it: dict, since: float | None = None) -> bool | None:
        """Does the order list just read hold every order sent up to this one, or up to `since`? False: not yet, look again.
        None: there is no way to tell.

        No list says how old it is. When Angel's lists stand still they go on showing a trade that has been sold, and to sell
        it again leaves the account short. So before anything that sells goes out a second time, an order goes out that can do
        no harm: a BUY of one lot at 0.05, cancelled at once. A list that shows it has every order Angel took before it. Angel's
        answer to a cancel proves nothing: it has said "Success" for orders that had long ended. Nor do its positions while
        the order list gives errors: they may stand still (F35)."""
        rows, now, since = self.b.listed, time.time(), since or it["sent"]
        mine = [x for x in self.s.probes if x["sent"] >= since]
        if any(same_order(o, x) for x in mine for o in rows or []):
            return True
        def never() -> bool:
            return [x["reply"] for x in self.s.probes[-3:]] == ["refused"] * 3
        gap = 30 if len(mine) < 3 else 300 if mine[-1]["oid"] else 60        # one without a number may not be known again
        if mine and mine[-1]["reply"] == "refused":
            gap = 5 if not never() else 20 if len(mine) < 9 else 60
        if not mine or now - mine[-1]["sent"] >= gap:
            x = {"side": "BUY", "tag": new_tag("BUY"), "oid": "", "tsym": it["tsym"], "token": it["token"], "qty": LOT_SIZE,
                 "sent": now, "reply": "unknown"}
            self.s.probes.append(x)
            self.save()
            x["reply"], text = self.b.place(x, "LIMIT", PROBE_PRICE)
            if x["reply"] == "sent":
                x["oid"] = text
                self.b.cancel(text)
            log(f"is Angel's order list up to date? One lot of {it['tsym']} bid at {PROBE_PRICE} to see: it cannot fill and is "
                f"cancelled at once ({text})")
            mine.append(x)
        if never() and now - mine[-1]["sent"] <= 5:
            return None                      # Angel takes no such order: its other lists decide. That it refused one a while
        if now - since >= 60:                # ago says nothing: it may have refused everything, and take a second sale now
            if self.s.position:
                self.s.position.setdefault("told_at", now)
            self.say("still", f"WARNING: cannot confirm what is held of {it['tsym']}: Angel's order list "
                              f"{'cannot be read' if rows is None else 'stands still'}. Nothing more is bought or sold until it is "
                              "back. Look in the Angel One app")
        return False

    def tidy(self) -> None:
        """Take the bids of proved() off again. They can do no harm, and a list that moves shows them sooner or later."""
        x, now = next((x for x in self.s.probes if not x.get("ended")), None), time.time()
        if x is None or now < self.next_tidy:
            return
        x["asked"] = x.get("asked", 0) + 1
        self.next_tidy = now + (5 if x["asked"] < 12 else 60)
        rows = self.b.rows("orderBook")
        bids = [o for o in rows or [] if is_probe(o) and o.get("tradingsymbol") == x["tsym"]]
        working = [str(o.get("orderid")) for o in bids if str(o.get("status") or "").lower() not in FINAL]
        for oid in working or ([x["oid"]] if x["oid"] and not bids and x["asked"] < 4 else []):
            self.b.cancel(oid)
        if rows is not None and not working and (now - x["sent"] >= 300 or any(same_order(o, x) for o in bids)):
            x["ended"] = True

    def look(self, it: dict) -> tuple[str, dict | None]:
        """This order in Angel's list, and its id kept as one of ours."""
        where, o = self.b.find(it, self.s.order_ids)
        if o:
            it["oid"] = o["oid"]
            if o["oid"] not in self.s.order_ids:
                self.s.order_ids.append(o["oid"])
        return where, o

    def held(self, c: dict) -> int | None:
        """What Angel shows of this contract. None when that is not known: the list cannot be read, or it was bought
        today and the list does not have it yet. On a later day, not in the list means not held."""
        rows = self.b.positions()
        if rows is None:
            return None
        today = str(c.get("opened_ts") or c.get("at") or "")[:10] == now_ist().date().isoformat()
        return rows[c["tsym"]]["qty"] if c["tsym"] in rows else None if today else 0

    def average(self, c: dict, n: int, side: str) -> float | None:
        """The price of these n units: the list has the day's average, so what is already booked comes off it."""
        row, p = (self.b.positions() or {}).get(c["tsym"]) or {}, self.s.position
        avg, total = row.get(side), row.get(f"{side}_qty") or 0
        done, value = (p["sold"], p["sold_value"]) if p and side == "sell" else (0, 0.0)
        return round((avg * total - value) / n, 2) if avg and n and total - done == n else avg or None

    def settled_by_positions(self, it: dict, age: float) -> bool:
        """The order list says nothing, so go by the position list. What it shows as bought or sold has happened: a late
        list does not show the future. What it does not show is believed only for a sale, once the list has had time to
        catch up and the order list has proved to be up to date: the rest is sold again, and this order stays in `loose`
        until its end is known. A buy is never taken as failed on this evidence, so it is never sent twice."""
        if it["oid"] and age >= UNFILLED_SEC and not it.get("ended") and self.b.cancel(it["oid"]) is not None:
            it["ended"] = time.time()
        held, buy = self.held(it), it["side"] == "BUY"
        did = None if held is None else held if buy else it["had"] - held
        if did is None or buy and did <= 0:
            return False
        ended = it.get("ended") or (0 if it["oid"] else it["sent"] + LOST_ORDER_SEC)
        if did < it["qty"]:
            sure = None if buy else self.proved(it, it.get("ended")) if ended and time.time() - ended >= LIST_LATE_SEC else False
            if not ended or time.time() - ended < LIST_LATE_SEC or sure is False:
                return False
            where, o = self.b.read(self.b.listed, it, self.s.order_ids) if sure else ("", None)
            if where == "found":                     # up to date, though a number of ours is missing in it: it counts
                if o["status"] in FINAL:
                    self.done(it, o["filled"], o["avg"], o["text"] or o["status"])
                    return True
                it["ended"] = 0
                return False
        did = max(0, min(did, it["qty"]))
        price = self.average(it, did, "buy" if buy else "sell")
        if did < it["qty"]:
            self.let_go(it, did)
        self.done(it, did, price, "Angel shows no trace of it")
        return True

    def done(self, it: dict, filled: int, avg: float | None, why: str) -> None:
        """An order has ended: book what it did."""
        s = self.s
        s.intent = None
        price = avg or it["ref"]
        if filled:
            log(f"{it['side']} {it['tsym']} FILLED {filled} @ {price:.2f}" + ("" if avg else " (Angel gave no price: an estimate)"))
            if self.live and avg:
                buy = it["side"] == "BUY"
                log(slippage_line("entry" if buy else "exit", it["why"], it["tsym"], "LTP before the order" if buy else
                                  "decision LTP", it["ref"], avg, filled, it["sent"] - self.price_at if self.price_at else None))
        else:
            log(f"{it['side']} {it['qty']} {it['tsym']} REJECTED by Angel or not filled: {why}")
        if it["side"] == "BUY":
            if filled:
                self.bought(it, filled, price)
            else:
                s.buy_refusals += 1
            self.save()
            return
        self.refusals = 0 if filled else self.refusals + 1
        if filled and s.position:
            self.sold(filled, price, it["why"])
        self.next_sale = time.time() + (RETRY_SEC if self.refusals < 20 else RETRY_SLOW_SEC)
        self.save()
        self.rest_stop()              # whatever is left has its stop back while the next try waits

    def bought(self, it: dict, qty: int, price: float) -> None:
        s, p = self.s, self.s.position
        if p and p["tsym"] == it["tsym"]:       # the rest of an order booked in part: `price` is the whole order's average
            p["qty"], p["entry"], s.changed_at = p["qty"] + qty, price, time.time()
            p["lots"] = p["qty"] // LOT_SIZE
            self.save()
            return log(f"WARNING: {qty} more {p['tsym']} bought by the same order: {p['qty']} held @ {price:.2f}")
        s.position = {**it["contract"], "lots": qty // LOT_SIZE, "qty": qty, "entry": price, "peak": price, "peak_pct": 0.0,
                      "stop_price": stop_level(price, price, 0), "spot": it["spot"], "opened_ts": it["at"],
                      "view": it["view"], "leaving": "", "stop": None, "sold": 0, "sold_value": 0.0}
        self.last, self.odd, s.changed_at = price, None, time.time()
        s.trades_today += 1
        self.save()
        log(f"ENTER {it['contract']['right']} {it['contract']['strike']} x{qty // LOT_SIZE} lots @ {price:.2f}")
        self.rest_stop()              # in the same pass as the fill

    # ── the open trade ──
    def manage(self, now: datetime) -> None:
        p = self.s.position
        self.read_price(p)
        if not p["leaving"]:          # once decided, it is sold, whatever the price does meanwhile
            p["leaving"] = "STOPPED" if STOP_REQUESTED else "EOD" if hhmm(now) >= FORCE_CLOSE else ""
        if self.price and not p["leaving"]:
            mins = (now - datetime.fromisoformat(p["opened_ts"])).total_seconds() / 60
            p["peak"] = max(p["peak"], self.price)
            p["peak_pct"] = round(100 * (p["peak"] / p["entry"] - 1), 2)
            try:
                p["stop_price"] = max(p["stop_price"], stop_level(p["entry"], p["peak"], mins))
                p["leaving"] = exit_reason(p["entry"], p["peak"], self.price, mins, now)
            except Exception as e:
                self.trouble("the exit rules", e)
                p["leaving"] = "STOP" if self.price <= p["stop_price"] else ""       # the last stop worked out still holds
        if p["leaving"]:
            self.sell()
            waited, said = time.time() - p.setdefault("leaving_at", time.time()), max(self.said.get(k, 0) for k in ("still", "in doubt"))
            if self.s.position and min(waited, time.time() - said) >= UNSOLD_SEC:        # whatever holds it up, when nothing has been said
                p.setdefault("told_at", time.time())
                self.say("unsold", f"ERROR: {p['leaving']}: no sale of {p['tsym']} is confirmed after {waited:.0f} s. {p['tsym']} IS STILL "
                                   "OPEN — square it off in the Angel One app: cancel its open orders there first, then sell")
        else:
            self.rest_stop()

    def read_price(self, p: dict) -> None:
        got, self.price = self.b.price(p), None
        for x in self.s.loose if got else ():
            if x.get("open") and got <= max(x["trig"], x.get("high", 0.0)):
                x.setdefault("hit", time.time())       # if it still waits at the exchange, it has sold by now
        if got is None:
            return self.say("blind", f"WARNING: no price for {p['tsym']}. The stop at the exchange and the {FORCE_CLOSE} "
                                     "sale do not need one", 300)
        if self.last and abs(got / self.last - 1) > JUMP and not (self.odd and abs(got / self.odd - 1) <= JUMP):
            self.odd = got
            return log(f"WARNING: {p['tsym']} read at {got:.2f} after {self.last:.2f}: waiting for a second reading")
        self.price = self.last = got
        self.odd, self.price_at = None, time.time()

    def sell(self) -> None:
        """Sell all of it. Called on every pass until it is done."""
        s, p = self.s, self.s.position
        if s.intent or time.time() < self.next_sale or not market_open(now_ist()):
            return
        qty = p["qty"]
        if self.live:
            had = p["stop"]
            if not self.lift_stop() or not s.position:
                return
            if self.may_have_sold():
                return self.say("in doubt", "WARNING: the stop that Angel said was cancelled may have sold it: not selling again "
                                            "until its order list is up to date")
            gone = self.clear_theirs(p, self.b.listed if had else self.b.rows("orderBook"))
            if gone is None:
                return                       # not beside it; manage() tells the owner when that goes on
            held, qty = self.held(p), p["qty"]
            if told_to_sell(p) and (held is None or held > 0):
                gone = self.sold_by_hand(p)
                if gone is None:
                    return self.say("in doubt", "WARNING: it may have been sold by hand: not selling again until Angel's order list is "
                                                "up to date")
            if held is None and self.in_doubt():
                return self.say("in doubt", "WARNING: an earlier sale was never answered, and Angel's positions cannot be "
                                            "read: not selling again until one of its lists says what is left")
            if gone > 0:                     # sold in the app, by the order list: only the rest is there to sell
                qty = min(qty if held is None else held, qty - gone)
                if qty <= 0:
                    self.fewer(0)            # booked once the position list has it as well
                    return
            elif held is not None and held < qty:
                if s.loose:
                    qty = max(0, held)       # our own stop may have sold the rest: its order will say
                elif self.fewer(held):
                    return
        if qty > 0:
            self.order("SELL", p, qty, self.price or self.last or p["entry"], why=p["leaving"], had=qty)

    def may_have_sold(self) -> bool:
        """A stop has ended by Angel's word alone, no list has shown its end, and the price has been at it since. Angel's word
        has been wrong, so only a list that is up to date can tell (F41)."""
        x = next((x for x in self.s.loose if x.get("open") and x.get("hit")), None)
        if x is None:
            return False
        where, o = self.look(x)
        sure = self.proved(x, x["hit"])
        if where == "found" and (sure or o["status"] in FINAL):
            self.next_loose = 0.0                # loose_ends() books what it sold, or cancels it once more
            return True
        return sure is False

    def sold_by_hand(self, p: dict) -> int | None:
        """The owner was told to sell in the app. How much of it has been? None: no list of this moment says so yet. An old one
        would not show it, and to sell the trade again leaves the account short (F43)."""
        now, n = time.time(), p.get("asks", 0)
        if now - p.get("off_by", 0) < OFF_SELL_SEC:
            return None                      # somebody cancelled its stop just now, and may be selling it this moment
        if now - p.get("ask_at", 0) >= HAND_SEC + (5 if n < 15 else 45):         # each one counts as an order request
            p["ask_at"], p["asks"] = now, n + 1
        elif now - p["ask_at"] > FRESH_SEC:
            return None
        self.b.listed = rows = self.b.rows("orderBook")
        if self.proved(p, p["ask_at"]) is False:
            return None
        del p["ask_at"]                      # good for one try at selling: the next one asks again
        return self.by_others(p, rows)[1]

    def by_others(self, p: dict, rows: list[dict] | None) -> tuple[list[dict], int]:
        """What this list has of the contract that is not this program's: the orders to sell it that still wait at the exchange,
        and how much of the trade was sold in the app, beyond what is booked already. An order for lots that were bought in the
        app as well is none of ours."""
        own, sign = [x for x in (p["stop"], *self.s.loose) if x], {"BUY": -1, "SELL": 1}
        rows = [o for o in rows or [] if o.get("tradingsymbol") == p["tsym"] and str(o.get("orderid")) not in self.s.order_ids
                and not is_probe(o) and not any(same_order(o, x) for x in own)]
        waiting = [o for o in rows if str(o.get("transactiontype")).upper() == "SELL" and str(o.get("status") or "").lower() not in FINAL]
        n = sum(sign.get(str(o.get("transactiontype")).upper(), 0) * int(_num(o.get("filledshares")) or 0) for o in rows)
        if any(not x["oid"] for x in own) or sum(int(_num(o.get("quantity")) or 0) for o in waiting) <= -n:
            waiting = []                     # one of ours has no number yet, so it could be that one; or they are for lots bought by hand
        return waiting, n - p.get("outside", 0)

    def clear_theirs(self, p: dict, rows: list[dict] | None) -> int | None:
        """Before a sale, take off what somebody else placed to sell this contract: hit later, it would sell once more (F45).
        How much was sold in the app? None: one of those orders still waits."""
        for look in range(3):
            waiting, sold = self.by_others(p, rows)
            if not waiting:
                p.pop("theirs", None)
                return max(0, sold)
            n = p.get("theirs_n", 0)
            if time.time() - p.get("theirs_at", 0) >= (5 if n < 12 else 60):         # each one counts as an order request
                p["theirs_at"], p["theirs_n"] = time.time(), n + 1
                for o in waiting:
                    self.b.cancel(str(o.get("orderid")), stop=bool(_num(o.get("triggerprice"))))
            if look < 2:
                pause(1.0)
                self.b.listed = rows = self.b.rows("orderBook")
        return None

    def theirs(self, p: dict, rows: list[dict] | None, want: float) -> bool:
        """Does a stop that was placed by hand wait at the exchange for this trade? Then none of ours may: hit, both would sell (F45)."""
        o = next((o for o in self.by_others(p, rows)[0] if _num(o.get("triggerprice"))), None)
        if o:
            p["theirs"] = str(o.get("orderid"))
            self.say("theirs", f"WARNING: a stop placed by hand rests for {p['tsym']} ({o.get('quantity')} at {o.get('triggerprice')}). Both "
                               f"would sell, so this program rests none beside it, and watches {want:.2f} itself", 300)
        elif p.get("theirs"):
            o = next((o for o in rows or [] if str(o.get("orderid")) == p["theirs"]), None)
            if o:
                del p["theirs"]
                if str(o.get("status")).lower() == "cancelled":
                    self.taken_off(p)
        return bool(p.get("theirs"))

    def fewer(self, held: int) -> bool:
        """Angel shows less than this program holds: sold in the app, or squared off by Angel. Taken as so on a second
        look, and not just after a trade of ours, when the list may be late. False: not taken as so, carry on."""
        s, p, now = self.s, self.s.position, time.time()
        if now - s.changed_at < LIST_LATE_SEC:
            return False
        if self.fewer_since is None or now - self.fewer_since > 60:
            self.fewer_since = now
        elif now - self.fewer_since >= 4 and self.lift_stop() and not s.loose:
            self.fewer_since, held = None, self.held(p)       # again: our stop may have been what sold it
            n = 0 if held is None else p["qty"] - max(0, held)
            if n > 0:
                log(f"WARNING: Angel shows {held} of the {p['qty']} {p['tsym']} held here: {n} were sold outside this program")
                p["outside"] = p.get("outside", 0) + n
                self.sold(n, self.average(p, n, "sell") or self.last or p["entry"], "OUTSIDE")
        return True

    def sold(self, qty: int, price: float, why: str) -> None:
        """Book a sale. A trade sold in parts is one row, at its average price."""
        s, p = self.s, self.s.position
        p["sold"], p["sold_value"], p["qty"] = p["sold"] + qty, p["sold_value"] + qty * price, p["qty"] - qty
        s.changed_at = time.time()
        if p["qty"] > 0:
            p["lots"] = p["qty"] // LOT_SIZE
            log(f"WARNING: {qty} sold, {p['qty']} {p['tsym']} still held")
            self.save()
            return
        now, qty, price = now_ist(), p["sold"], round(p["sold_value"] / p["sold"], 2)
        gross = round((price - p["entry"]) * qty, 2)
        charges = charges_estimate(p["entry"], price, qty)
        net = round(gross - charges, 2)
        s.equity = round(s.equity + net, 2)
        s.realised_today, s.realised_week = s.realised_today + net, s.realised_week + net
        s.consec_losses = s.consec_losses + 1 if net < 0 else 0
        s.sit_out_next = s.sit_out_next or s.consec_losses >= CONSEC_LOSS_HALT
        opened = datetime.fromisoformat(p["opened_ts"])
        s.unrecorded.append({
            "entry_ts": opened.strftime("%Y-%m-%d %H:%M:%S"), "exit_ts": now.strftime("%Y-%m-%d %H:%M:%S"),
            "view": p.get("view", ""), "right": p["right"], "strike": p["strike"], "expiry": p["expiry"],
            "tsym": p["tsym"], "lots": qty // LOT_SIZE, "qty": qty, "entry_prem": p["entry"], "exit_prem": price,
            "spot_entry": p.get("spot"), "spot_exit": self.reader.spot, "peak_pct": p["peak_pct"], "gross": gross,
            "charges": charges, "net": net, "reason": why,
            "hold_min": round((now - opened).total_seconds() / 60, 1), "equity": s.equity,
        })
        s.position, self.refusals = None, 0
        self.save()                   # killed from here on, the next run writes this very row, if it is not there yet
        self.record()                 # before its EXIT line: the desk reads the trade list when that line arrives
        log(f"EXIT {why} {p['right']} {p['strike']} @ {price:.2f} net {net:+,.2f}")

    def record(self) -> None:
        """Write the closed trades that the trades file does not have yet; kept in the state until they are there."""
        while self.s.unrecorded and append_trade(self.mode, self.s.unrecorded[0]):
            del self.s.unrecorded[0]
        if self.s.unrecorded:
            self.say("no row", "ERROR: the closed trade could not be written to the trades file: trying again", 300)
        self.save()

    # ── our stop at the exchange ──
    def rest_stop(self) -> None:
        """Keep one stop order at the exchange, at the stop's present level."""
        s, p = self.s, self.s.position
        if not self.live or not p or s.intent or self.in_doubt() or not market_open(now_ist()):
            return
        st, want = p["stop"], tick(p["stop_price"])
        if st and (st["qty"] != p["qty"] or st.get("ended")):
            if not self.lift_stop():
                return
            st = None
        if st:
            where, o = self.look(st)
            if where == "found":
                st["status"], st["seen"] = o["status"], time.time()
                if o["status"] not in FINAL and self.theirs(p, self.b.listed, want):
                    self.lift_stop()
                    return
                if o["status"] not in FINAL:
                    if (want >= st["trig"] * (1 + STOP_STEP) and o["status"] == "trigger pending"
                            and time.time() >= self.next_stop):
                        self.next_stop = time.time() + RETRY_SEC
                        if self.b.move_stop(st, want, tick(want * (1 - STOP_LIMIT_BAND))):
                            st["trig"], st["px"] = want, tick(want * (1 - STOP_LIMIT_BAND))
                            self.save()
                    return
                if not o["filled"] and o["status"] == "cancelled" and not st.get("ours"):
                    self.taken_off(p)
                elif not o["filled"]:
                    self.say("no stop", f"ERROR: the stop order is {o['status']} ({o['text']}): placing another", 120)
                self.stop_ended(st, o)
                if not s.position:
                    return
            elif where == "absent" and st["reply"] != "sent" and time.time() - st["sent"] >= LOST_ORDER_SEC:
                if self.proved(st) is False:
                    return                   # it may rest there all the same: two of them would sell twice
                p["stop"] = None
            elif st["reply"] == "sent" and time.time() - st.get("seen", st["sent"]) >= UNSEEN_SEC:
                # Angel gave it a number, and its list does not have it. An order that is there takes a change of nothing.
                st["seen"] = time.time()
                if self.b.move_stop(st, st["trig"], st["px"]) or self.proved(st) is False:
                    return
                self.say("no stop", f"ERROR: Angel does not show the stop order {st['oid']} and will not change it: placing "
                                    f"another; this program is watching {want:.2f} itself", 120)
                if not self.lift_stop() or not s.position:
                    return
                st["open"] = False           # there is no such order
            else:
                return
        if p["leaving"] and told_to_sell(p):
            return                           # from now on the owner may sell it, and a new stop would sell it once more (F43)
        if p.get("off_by"):                  # nor beside a sale by hand after its stop was cancelled in the app (F44)
            sold = self.sold_by_hand(p) if time.time() - p["off_by"] >= OFF_HOLD_SEC else None
            if sold is None:
                return self.say("no stop", f"ERROR: no stop rests at the exchange: it was cancelled in the app, or by Angel. A new one is "
                                           f"placed after {OFF_HOLD_SEC:.0f} s, once Angel's order list shows what is held; this program is "
                                           f"watching {want:.2f} itself", 120)
            if sold > 0:
                self.fewer(max(0, p["qty"] - sold))
                return
            del p["off_by"]
        if any(x.get("open") for x in s.loose):      # two of them would sell twice
            return self.say("no stop", "ERROR: no stop is placed at the exchange while the one before it may still wait there; this "
                                       f"program is watching {want:.2f} itself", 120)
        if time.time() < self.next_stop or (self.price or self.last or want + 1) <= want:
            return
        self.next_stop = time.time() + RETRY_SEC
        rows = self.b.rows("orderBook")
        if self.theirs(p, rows, want) or p.get("off_by"):
            return
        if self.by_others(p, rows)[1] > 0:           # sold in the app, and not booked yet: no stop for what is gone
            self.fewer(max(0, p["qty"] - self.by_others(p, rows)[1]))
            return
        px = tick(want * (1 - STOP_LIMIT_BAND))
        p["stop"] = st = {"side": "SELL", "tag": new_tag("SELL"), "oid": "", "tsym": p["tsym"], "token": p["token"],
                          "qty": p["qty"], "trig": want, "px": px, "sent": time.time(), "reply": "unknown", "status": "sent"}
        self.save()
        st["reply"], text = self.b.place(st, "STOPLOSS_LIMIT", px, trigger=want)
        if st["reply"] == "sent":
            st["oid"] = text
            s.order_ids.append(text)
            self.said.pop("no stop", None)
            log(f"stop at the exchange: {p['qty']} {p['tsym']} at {want:.2f}, order id {text}")
        elif st["reply"] == "refused":
            p["stop"] = None
            self.say("no stop", f"ERROR: Angel refused the stop order ({text}); trying again, and this program is watching "
                                f"{want:.2f} itself", 120)
        self.save()

    def taken_off(self, p: dict) -> None:
        """Somebody else has cancelled the stop: the owner, who cancels first and then sells, or Angel (F44)."""
        if not p.get("off_by"):
            p["off_by"] = time.time()
            log(f"WARNING: the stop of {p['tsym']} was cancelled, and not by this program: it may be being sold in the app")

    def stop_ended(self, st: dict, o: dict) -> None:
        """Our stop order is no longer waiting: it sold, or it was cancelled or refused."""
        p, why = self.s.position, st.get("sells") or "SL@EXCH"
        p["stop"] = None
        if o["filled"]:
            price = o["avg"] or st["px"]
            log(f"SELL {st['tsym']} FILLED {o['filled']} @ {price:.2f}")
            log(slippage_line("exit", why, st["tsym"], "stop trigger", st["trig"], price, o["filled"]))
            self.sold(o["filled"], price, why)
        self.save()

    def lift_stop(self) -> bool:
        """Take our stop off the exchange and book what it sold. True once it can sell no more: only then may the
        program, or the two together would leave the account short."""
        s, p, st = self.s, self.s.position, self.s.position["stop"]
        if not st:
            return True
        # With the price well above it, a stop that Angel agrees to cancel has sold nothing. Near it, a part may be gone.
        untouched = (bool(self.price and self.price > max(st["trig"], st.get("high", 0.0)) * 1.1)
                     and st["status"] in ("sent", "trigger pending"))
        until, asked = time.time() + CONFIRM_SEC, st.setdefault("asked", time.time())
        while True:
            if not st.get("ended") and time.time() >= st.get("ask_at", 0.0):
                first = not st.get("ours")
                if first:
                    st["ours"] = True                # on file first: found cancelled after a restart, it was our own doing
                    self.save()
                took = self.b.cancel(st["oid"], stop=True)
                if first and took is False:
                    st["ours"] = False               # refused: somebody else was there first, or it has sold
                if took is not None:                 # taken, or refused because it is no longer waiting
                    st["ended"], st["took"] = time.time(), took
                elif time.time() - asked >= NO_ANSWER_SEC:
                    st["ask_at"] = time.time() + RETRY_SLOW_SEC      # each one counts as an order request
            where, o = self.look(st)
            if where == "found":
                st["status"] = o["status"]
                if o["status"] in FINAL:
                    if o["status"] == "cancelled" and not o["filled"] and not st.get("ours"):
                        self.taken_off(p)
                    self.stop_ended(st, o)
                    return s.position is not None
                if st.get("ended") and time.time() - st["ended"] >= CONFIRM_SEC:
                    if self.proved(st, st["ended"]):
                        st["ended"], st["ours"] = 0, True              # it is still waiting after all: ask again
                    else:
                        where = "unreadable"         # an old list
            elif where == "absent" and st["reply"] != "sent" and time.time() - st["sent"] >= LOST_ORDER_SEC:
                if self.proved(st) is not False:
                    p["stop"] = None                 # it never got there
                    return True
            if where == "unreadable" and st.get("took") and untouched:
                self.let_go(st, 0)
                self.save()
                return True
            if time.time() >= until:
                break
            pause(1.0)
        held = self.held(p) if where == "unreadable" and (st.get("ended") or st.get("sells")) else None
        late = held is not None and held > 0 and st.get("ended") and time.time() - st["ended"] >= LIST_LATE_SEC
        sure = self.proved(st, st["ended"]) if late else False       # since that cancel: until then the stop could still be hit
        if sure:                                     # up to date, though a number of ours is missing in it: it counts
            where, o = self.b.read(self.b.listed, st, s.order_ids)
            if where == "found" and o["status"] in FINAL:
                self.stop_ended(st, o)
                return s.position is not None
            if where == "found":
                st["ended"] = 0
                return False
        if held is not None and (held <= 0 or late and sure is not False):
            n = p["qty"] - max(0, held)              # the order list stays silent; the position list shows what it sold
            price = self.average(p, n, "sell") if n > 0 else None
            self.let_go(st, n, known=sure is True)
            if n > 0:
                self.sold(n, price or st["trig"], st.get("sells") or "SL@EXCH")
            self.save()
            return s.position is not None
        if p["leaving"] and not st.get("ended") and time.time() - asked >= NO_ANSWER_SEC:
            self.sell_through(st)
        return False

    def sell_through(self, st: dict) -> None:
        """Angel answers no cancel, and a sale beside its stop could sell twice. So the stop does the selling: it is moved up
        to just under the price, again and again until it is hit (F33). When the price has fallen through its limit, it is moved
        down to where it can sell, once a list that is up to date shows that nothing of it has sold (F40)."""
        px = self.price or self.last
        trig = tick(px * 0.998) if px else 0.0
        if px and px < st["px"] and time.time() >= self.next_stop and self.proved(st, st["asked"]):
            where, o = self.b.read(self.b.listed, st, self.s.order_ids)
            if where == "found" and o["status"] not in FINAL and not o["filled"]:
                self.next_stop = time.time() + RETRY_SEC
                if self.b.move_stop(st, st["trig"], tick(px * 0.95)):
                    st["px"], st["sells"] = tick(px * 0.95), self.s.position["leaving"]
                    self.save()
                    self.say("through", f"WARNING: Angel does not answer a cancel, and {px:.2f} is under the limit of its stop: that stop "
                                        f"can sell at {st['px']:.2f} or better now")
            return
        if time.time() < self.next_stop or trig <= st["trig"]:
            return
        self.next_stop = time.time() + (RETRY_SEC if time.time() - st["asked"] < 300 else RETRY_SLOW_SEC)
        st["high"] = trig
        self.save()                                  # on file first: a restart must know how far up it may be
        if self.b.move_stop(st, trig, tick(trig * (1 - STOP_LIMIT_BAND))):
            st["trig"], st["px"], st["sells"] = trig, tick(trig * (1 - STOP_LIMIT_BAND)), self.s.position["leaving"]
            self.save()
            self.say("through", f"WARNING: Angel does not answer a cancel: its own stop does the selling, moved up to {trig:.2f}")

    def let_go(self, it: dict, booked: int, known: bool = False) -> None:
        """Carry on without Angel's order list saying that this order has ended, and keep looking until it does. A stop whose end
        is not `known` stays `open`: it may still wait at the exchange, whatever Angel said."""
        p = self.s.position
        if p and p["stop"] is it:
            p["stop"] = None
        it["booked"], it["open"] = booked, bool(it.get("trig")) and not known
        self.s.loose.append(it)

    def in_doubt(self) -> bool:
        """A sale of ours may still be waiting at the exchange, where the program can neither see nor cancel it."""
        return any(x["side"] == "SELL" and not x.get("ended") for x in self.s.loose)

    def loose_ends(self) -> None:
        s, p = self.s, self.s.position
        if not s.loose or time.time() < self.next_loose:
            return
        it = s.loose.pop(0)
        it["looks"] = it.get("looks", 0) + 1
        self.next_loose = time.time() + (5 if it["looks"] < 12 else 60)     # each cancel counts as an order request
        (where, o), sure = self.look(it), None
        if where == "absent" and it["reply"] != "sent" or where != "found" and it.get("open"):
            sure = self.proved(it, it.get("ended"))
            if sure:                         # up to date, though a number of ours is missing in it: what it says counts
                where, o = self.b.read(self.b.listed, it, s.order_ids)
                it["open"] = where == "found"
                if where == "absent" and it["oid"] in s.order_ids:
                    s.order_ids.remove(it["oid"])                # a number with no order behind it: a list is whole without it
        if where == "found" and o["status"] in FINAL:
            more, price = o["filled"] - it["booked"], o["avg"] or it.get("px") or it["ref"]
            if more > 0 and it["side"] == "BUY":
                self.bought(it, more, price)
            elif more > 0 and p and p["tsym"] == it["tsym"]:
                self.sold(min(more, p["qty"]), price, "SL@EXCH" if it.get("trig") else it["why"])
            elif more > 0:
                log(f"MISMATCH: the earlier order {it['oid']} sold {more} {it['tsym']} as well: the account may be SHORT. "
                    "Check the Angel One app now")
        elif where != "absent" or it["reply"] == "sent" or sure is False:
            self.b.cancel(it["oid"], stop=bool(it.get("trig")))
            s.loose.append(it)
        self.save()

    def compare(self) -> None:
        """This program's record against Angel's list, when nothing is on its way."""
        s, p = self.s, self.s.position
        if not self.live or s.intent or time.time() < self.next_compare or time.time() - s.changed_at < LIST_LATE_SEC:
            return
        self.next_compare = time.time() + 15
        rows = self.b.positions()
        if rows is None:
            return
        wrong = {k: v["qty"] for k, v in rows.items() if v["qty"] < 0 or (p and k == p["tsym"] and v["qty"] > p["qty"])}
        if wrong:
            self.say("mismatch", f"MISMATCH: Angel shows {wrong}, this program holds {p['qty'] if p else 0}: check the Angel "
                                 "One app now", 900)
        held = self.held(p) if p and not s.loose else None
        if held is not None and 0 <= held < p["qty"]:
            self.next_compare = time.time() + 5
            self.fewer(held)
        else:
            self.fewer_since = None

    # ── the desk's view, and the end ──
    def status(self, state: str = "RUNNING", reason: str = "") -> None:
        write_status(self.s, spot=self.reader.spot, view=self.view, halted=self.halted, live_premium=self.price,
                     state=state, reason=reason, equity=self.equity(), live=self.live)

    def finished(self) -> bool:
        s = self.s
        return not s.position and not s.loose and (not s.intent or bool(s.intent.get("given_up")))

    def protected(self) -> bool:
        """Whether an open trade can be left alone: our stop for all of it waits at the exchange. A paper one always can."""
        p, st = self.s.position, (self.s.position or {}).get("stop") or {}
        if not p or p["leaving"] or self.s.intent or self.in_doubt():
            return False
        return not self.live or st.get("reply") == "sent" and st["qty"] == p["qty"] and not st.get("ended") \
            and st["status"] not in FINAL

    def ending(self, since: float) -> int | None:
        """After each pass since the program was told to end: its exit code, or None to go on.

        On Stop it sells. When the server goes down the network may go before a sale is answered, and selling first takes
        the stop off the exchange: a trade with its stop there is left to it, and the next run takes it up (F15)."""
        global STOP_REQUESTED
        if not STOP_REQUESTED and self.protected():
            return self.leave()
        if self.finished() or time.time() - since >= STOP_SELL_SEC:
            return self.goodbye()
        if not self.s.intent:
            STOP_REQUESTED = True         # the server is going down and nothing at the exchange protects the trade: sell
        return None

    def leave(self) -> int:
        p = self.s.position
        self.save()
        self.part(self.status, "STOPPED", "the server is shutting down")
        if self.live:
            log(f"SERVER STOPPING with {p['qty']} {p['tsym']} open: left under its stop order {p['stop']['oid']} at the exchange. "
                "The next run takes it up. If the server does not come back, sell it in the Angel One app")
        else:
            log("the server is shutting down: the paper trade is kept for the next run")
        return 3

    def goodbye(self) -> int:
        """The last words. Exit code 3 and the position still in the status: the desk says the trade is open."""
        s, open_ = self.s, self.s.position
        for _ in range(5):            # with the disk full, a moment longer for the record of a sale
            self.record()
            if not s.unrecorded:
                break
            pause(1.0)
        for row in s.unrecorded:      # its figures at least reach the log
            log(f"ERROR: TRADE NOT IN THE TRADES FILE (it could not be written): {json.dumps(row)}")
        if open_:
            self.part(self.status, "STOPPED", "stopped with the trade still open")
            stop = open_["stop"]
            rests = stop["oid"] if stop else open_.get("theirs")
            log(f"ERROR: stopped, and {open_['qty']} {open_['tsym']} could NOT be sold: it IS STILL OPEN — square it off in the "
                "Angel One app now" + (f": cancel its stop order {rests} there first, then sell" if rests else
                                       ". It has no stop at the exchange" if self.live else ""))
        else:
            self.part(lambda: write_status(s, state="STOPPED", reason="stopped on request"))
        if s.intent:
            log(f"ERROR: stopped without knowing what became of the order {s.intent['side']} {s.intent['qty']} "
                f"{s.intent['tsym']}: cannot confirm what is held. Check the Angel One app now")
        for x in s.loose:
            log(f"ERROR: AN ORDER MAY STILL BE RESTING at the exchange: {x['side']} {x['qty']} {x['tsym']}, order id {x['oid']}. "
                "Cancel it in the Angel One app")
        log("stopped")
        return 0 if not (open_ or s.intent or s.loose) else 3


def startup_block(mode: str) -> None:
    for line in (f"version    : {VERSION}", f"mode       : {mode}",
                 f"entries {ENTRY_START}–{ENTRY_CUTOFF}, flat by {FORCE_CLOSE}",
                 f"stop       : -{STOP_FRAC:.0%} of premium",
                 f"lot ladder : 1 lot per Rs {RS_PER_LOT:,.0f}",
                 f"rupee cap  : Rs {PER_LOT_RISK_RS:,.0f} per ladder lot, never below Rs {PER_TRADE_RISK_RS:,.0f}",
                 f"daily kill : Rs {DAILY_LOSS_LIMIT:,.0f} · weekly kill : Rs {WEEKLY_LOSS_LIMIT:,.0f}",
                 f"drawdown halt -{MAX_DRAWDOWN_STOP:.0%}",
                 f"max trades : {MAX_TRADES_DAY} a day",
                 f"orders     : {' then '.join(ORDER_KINDS)}, {PRODUCT}, stop limit {STOP_LIMIT_BAND:.0%} below its trigger"):
        log(f"  {line}")        # indented: that is what files "daily kill : ..." as a setting, not as a kill switch


def pause(seconds: float) -> None:
    time.sleep(seconds)


def begin(mode: str) -> Trader | None:
    """The program as its last run left it, or None when that cannot be known."""
    s = load_state()
    if s is None:
        log("Refusing to start: the state file and the copy before it are both damaged, so an open trade could be "
            "forgotten. Check the Angel One app, then move them away")
        return None
    if mode == "paper" and s.equity <= 0:
        s.equity = s.peak_equity = PAPER_START_EQUITY
    t = Trader(Broker() if mode == "live" else PaperBroker(), s, mode)
    if s.position:
        t.last = s.position["entry"]
        log(f"carrying on with an open trade: {s.position['qty']} {s.position['tsym']} from {s.position['entry']:.2f}")
        if s.position["leaving"]:            # its sale was not done, and the last words asked the owner to sell it: they may have (F43)
            s.position.setdefault("told_at", 0.0)
    if s.intent:
        log(f"a {s.intent['side']} order was on its way when the last run ended: looking for it")
    return t


def run(mode: str) -> int:
    global STATE_FILE
    STATE_FILE = HERE / f"{ALGO_ID}_state_{mode}.json"
    signal.signal(signal.SIGINT, _on_stop)
    signal.signal(signal.SIGTERM, _on_stop)
    startup_block(mode)
    missing = [k for k in ("ANGEL_API_KEY", "ANGEL_CLIENT_ID", "ANGEL_PASSWORD", "ANGEL_TOTP_SECRET") if not os.environ.get(k)]
    if missing and mode == "live":
        log(f"Refusing to start: {', '.join(missing)} missing from the server's settings")
        return 2
    if missing:
        log("WARNING: no Angel credentials, so paper mode has no market data")
    if mode != "live":
        log("paper mode: no orders will be sent to Angel")
    t = begin(mode)
    if t is None:
        return 2
    if missing:
        t.b.login = lambda: False
    t.reader.start()
    asked = 0.0
    while True:
        t.step(now_ist())
        if STOP_REQUESTED or SERVER_STOPPING:
            asked = asked or time.time()
            code = t.ending(asked)
            if code is not None:
                for signum in (signal.SIGINT, signal.SIGTERM):       # a late one must not turn this exit into a crash
                    signal.signal(signum, signal.SIG_IGN)
                return code
        pause(0.5 if asked else LOOP_SEC)


# ═══════════════════════════════════════════════════════════════════════════
# self-test: offline, no network, no credentials
# ═══════════════════════════════════════════════════════════════════════════
class Killed(BaseException):
    """The program is killed at this point."""


class SimClock:
    """A clock that moves only when the program waits."""

    def __init__(self, at: str):
        self.t = datetime.fromisoformat(at)

    def now(self) -> datetime:
        return self.t

    def time(self) -> float:
        return (self.t - datetime(1970, 1, 1)).total_seconds()

    def sleep(self, seconds: float) -> None:
        self.t += timedelta(seconds=seconds)


class SimAngel:
    """Angel for testing the order handling: an exchange that keeps the truth, and lists that are late, missing or wrong.
    It says nothing about a strategy: backtests use real prices only."""

    TSYM = "SIMCE"

    def __init__(self, clock: SimClock):
        self.clock, self.px, self.cash, self.access_token = clock, 200.0, 200_000.0, "sim"
        self.book: list[dict] = []
        self.deals: list[tuple[float, int, float]] = []     # (when, quantity bought or sold (-), price)
        self.late = 0.0                             # the position list shows what was true this long ago
        self.down: set[str] = set()                 # calls that time out
        self.gate: set[str] = set()                 # calls answered by the gateway in front of Angel: words without a status
        self.drift = 0.0                            # the option's price moves by this much with every reading
        self.faults: list[str] = []                 # one for each order to come: lost, vanished, refused, stuck, partial, killed
        self.kill_in = -1                           # the program is killed at this many calls from now
        self.misread: list[float | None] = []       # the next readings of the option's price
        self.tags, self.dead, self.logins = True, False, 0
        self.asked: list[float] = []                # when each order request came: placed, changed or cancelled
        self.blank: set[str] = set()                # fields its lists leave empty
        self.hollow = False                         # its order list answers, with nothing in it
        self.hit_too = False                        # a stop that has been hit can still be changed
        self.still: dict[str, dict] = {}            # its lists stand still: what they said last, and until when
        self.still_for, self.still_until = 40.0, 0.0
        self.index, self.bars_end = 24_500.0, None  # NIFTY, and the last minute its candles know (None: they are up to date)

    held = property(lambda self: sum(q for _, q, _ in self.deals))

    @property
    def lowest(self) -> int:
        """The least ever held: below 0 the account was short."""
        return min(sum(q for _, q, _ in self.deals[:i]) for i in range(len(self.deals) + 1))

    def fills(self, side: str) -> list[float]:
        return [float(o["averageprice"]) for o in self.book if o["transactiontype"] == side and o["filledshares"] != "0"]

    def move(self, price: float) -> None:
        self.px = price
        for o in self.book:
            self._match(o)

    def trade(self, qty: int) -> None:
        """Someone trades the same contract in the app."""
        self.deals.append((self.clock.time(), qty, self.px))

    def by_hand(self, n: int | None = None) -> None:
        """The owner sells in the app: n, or all of it."""
        n = min(self.held, n or self.held)
        self.book.append({"orderid": f"77{len(self.book)}", "ordertag": "", "transactiontype": "SELL", "ordertype": "MARKET",
                          "tradingsymbol": self.TSYM, "quantity": str(n), "filledshares": str(n), "status": "complete",
                          "averageprice": str(self.px), "price": "0.0", "triggerprice": "0.0", "variety": "NORMAL", "text": "", "stuck": False})
        self.trade(-n)

    def buy_by_hand(self, n: int) -> None:
        self.by_hand(n)
        self.book[-1]["transactiontype"] = "BUY"
        self.trade(2 * n)

    def stop_by_hand(self, trig: float, n: int | None = None) -> dict:
        """The owner places another stop in the app."""
        self.book.append({"orderid": f"88{len(self.book)}", "ordertag": "", "transactiontype": "SELL", "ordertype": "STOPLOSS_LIMIT",
                          "tradingsymbol": self.TSYM, "quantity": str(n or self.held), "filledshares": "0", "status": "trigger pending",
                          "averageprice": "0", "price": str(trig * 0.95), "triggerprice": str(trig), "variety": "STOPLOSS", "text": "", "stuck": False})
        return self.book[-1]

    def stand_still(self) -> None:
        self.still, self.still_until = {"orderBook": self._orders(), "position": self._positions()}, self.clock.time() + self.still_for

    def _old(self, name: str) -> dict | None:
        return self.still.get(name) if self.clock.time() < self.still_until else None

    def _fill(self, o: dict, qty: int) -> None:
        o.update(filledshares=str(qty), averageprice=str(self.px))
        signed = qty if o["transactiontype"] == "BUY" else -qty
        self.trade(signed)
        self.cash -= self.px * signed

    def _match(self, o: dict) -> None:
        if o["status"] in FINAL or o["stuck"]:
            return
        buy, trig, limit = o["transactiontype"] == "BUY", float(o["triggerprice"]), float(o["price"])
        if trig and o["status"] != "open":
            o["status"] = "trigger pending" if self.px > trig else "open"
        if o["status"] == "trigger pending" or o["ordertype"] != "MARKET" and (self.px > limit if buy else self.px < limit):
            return                                  # a price that cannot be had
        o["status"] = "complete"
        self._fill(o, int(o["quantity"]))

    def _down(self, name: str) -> dict | None:
        if name in ("placeOrderFullResponse", "modifyOrder", "cancelOrder"):
            self.asked.append(self.clock.time())
        self.kill_in -= 1
        if self.kill_in == 0:
            raise Killed
        if name in self.down:
            raise TimeoutError(name)
        if name in self.gate:
            return {"message": "Too Many Requests"}
        return {"status": False, "errorcode": "AG8001", "message": "Invalid Token"} if self.dead else None

    # what the program calls, by the names of Angel's own library
    def generateSession(self, *_):
        self.logins += 1
        if "generateSession" in self.down:
            return {"status": False, "errorcode": "AB1050", "message": "login refused"}
        self.dead = False
        return {"status": True}

    def placeOrderFullResponse(self, o):
        bad, fault = self._down("placeOrderFullResponse"), self.faults.pop(0) if self.faults else ""
        if bad or fault == "refused":
            return bad or {"status": False, "errorcode": "AB4001", "message": "refused"}
        if fault == "vanished":
            raise TimeoutError
        if fault == "phantom":
            return {"status": True, "data": {"orderid": f"99{len(self.asked)}"}}     # a number, with no order behind it
        if fault.startswith("still"):               # its lists stop moving just before this order
            self.stand_still()
        row = {**o, "orderid": str(1001 + len(self.book)), "status": "", "filledshares": "0", "averageprice": "0",
               "text": "", "stuck": fault in ("stuck", "partial")}
        self.book.append(row)
        if fault in ("stuck", "partial"):
            row["status"] = "open"
        if fault == "partial" and not is_probe(o):
            self._fill(row, int(o["quantity"]) // 2)
        self._match(row)
        if fault in ("lost", "killed", "still lost"):
            raise Killed if fault == "killed" else TimeoutError
        return {"status": True, "data": {"orderid": row["orderid"]}}

    def cancelOrder(self, oid, variety):
        bad = self._down("cancelOrder")
        o = next((o for o in self.book if o["orderid"] == oid), None)
        if bad or o is None or o["status"] in FINAL:
            return bad or {"status": False, "errorcode": "AB2019", "message": "not a waiting order"}
        o["status"] = "cancelled"
        return {"status": True}

    def modifyOrder(self, o):
        bad = self._down("modifyOrder")
        row = next((r for r in self.book if r["orderid"] == o["orderid"]), None)
        if bad or row is None or row["status"] not in ("trigger pending", "open" if self.hit_too else ""):
            return bad or {"status": False, "errorcode": "AB2020", "message": "not a waiting order"}
        row.update(triggerprice=o["triggerprice"], price=o["price"])
        if row["status"] == "open":
            self._match(row)
        return {"status": True}

    def orderBook(self):
        return self._down("orderBook") or self._old("orderBook") or self._orders()

    def position(self):
        return self._down("position") or self._old("position") or self._positions()

    def _orders(self) -> dict:
        rows = [{k: "" if k in self.blank else v for k, v in o.items() if k != "stuck" and (self.tags or k != "ordertag")}
                for o in self.book if not self.hollow]
        return {"status": True, "data": rows or None}

    def _positions(self) -> dict:
        seen, row = [(q, px) for t, q, px in self.deals if t <= self.clock.time() - self.late], {"tradingsymbol": self.TSYM}
        for side, sign in (("buy", 1), ("sell", -1)):
            qty = sum(q * sign for q, _ in seen if q * sign > 0)
            row[f"{side}qty"], row[f"{side}avgprice"] = str(qty), str(sum(q * sign * px for q, px in seen if q * sign > 0) / (qty or 1))
        row["netqty"] = "" if "netqty" in self.blank else str(sum(q for q, _ in seen))
        return {"status": True, "data": [row] if seen else None}

    def ltpData(self, exchange, tsym, token):
        if self.drift and exchange != "NSE":
            self.move(tick(self.px + self.drift))
        got = self.index if exchange == "NSE" else self.misread.pop(0) if self.misread else self.px
        return self._down("ltpData") or {"status": True, "data": {"ltp": got}}

    def getMarketData(self, mode, tokens):
        return self._down("getMarketData") or {"status": True, "data": {"fetched": []}}

    def getCandleData(self, _):
        this = now_ist().replace(second=0, microsecond=0)              # still forming: its close is not one yet
        bars = [(this - timedelta(minutes=k), 24_500.0 if k else 1.0) for k in range(9, -1, -1)]
        return self._down("getCandleData") or {"status": True, "data": [
            [f"{at:%Y-%m-%dT%H:%M}:00+05:30", c, c, c, c, 1] for at, c in bars if not self.bars_end or at <= self.bars_end]}

    def rmsLimit(self):
        return self._down("rmsLimit") or {"status": True, "data": {"net": str(self.cash)}}


@contextlib.contextmanager
def simulation(folder, at: str = "2026-12-18T14:55:00", live: bool = True):
    """This program's own order handling against SimAngel: a buy at once, a stop 30% below, flat by 15:10."""
    clock, here, lines = SimClock(at), Path(folder), []
    angel = SimAngel(clock)
    mode = "live" if live else "paper"
    names = dict(
        time=clock, now_ist=clock.now, log=lines.append, angel_login=lambda: (angel, angel.generateSession()), HERE=here,
        STATE_FILE=here / f"sim_state_{mode}.json", STATUS_FILE=here / "sim_status.json", CONTROL_FILE=here / "gk50k_control.json",
        STOP_REQUESTED=False, SERVER_STOPPING=False, ENTRY_START="09:15", ENTRY_CUTOFF="15:00", FORCE_CLOSE="15:10", MAX_TRADES_DAY=1, LOT_SIZE=65,
        signal_view=lambda closes, now: "CE", size_position=lambda equity, premium: 2,
        choose_contract=lambda spot, right, now: {"tsym": angel.TSYM, "token": "1", "right": right, "strike": 24400,
                                                  "expiry": "2026-12-22"},
        stop_level=lambda entry, peak, mins: round(entry * 0.7, 2),
        exit_reason=lambda entry, peak, price, mins, now: "STOP" if price <= entry * 0.7 else "")
    g = globals()
    old = {k: g[k] for k in names}

    def start() -> None:
        sim.t = begin(mode)

    def run_for(seconds: float) -> None:
        """Passes of the program for this long. Killed mid-order, it is started again from its files."""
        until = clock.time() + seconds
        while clock.time() < until:
            try:
                sim.t.reader.read_once()
                sim.t.step(clock.now())
            except Killed:
                start()
            clock.sleep(LOOP_SEC)

    def stop(told: str = "STOP_REQUESTED") -> int:
        """The desk's Stop (or, with SERVER_STOPPING, the server going down), to the exit code."""
        g[told], asked = True, clock.time()
        while True:
            sim.t.step(clock.now())
            code = sim.t.ending(asked)
            if code is not None:
                return code
            clock.sleep(0.5)

    def trades() -> list[dict]:
        path = trades_file(mode)
        return list(csv.DictReader(path.open(encoding="utf-8"))) if path.exists() else []

    def status() -> dict:
        return json.loads(g["STATUS_FILE"].read_text(encoding="utf-8"))

    sim = SimpleNamespace(clock=clock, angel=angel, lines=lines, start=start, run=run_for, stop=stop, trades=trades,
                          status=status, t=None)
    g.update(names)
    try:
        start()
        yield sim
    finally:
        g.update(old)


def bar_checks(ck) -> None:
    """The candles the signal is worked out on: closed ones, and none that stand still."""
    import tempfile

    def quiet(sim, word: str) -> bool:
        return not sim.angel.book and any("NO TRADE" in m and word in m for m in sim.lines)

    with tempfile.TemporaryDirectory() as d, simulation(d) as sim:
        sim.angel.bars_end = datetime(2026, 12, 18, 14, 51)
        sim.run(90)
        ck("candles: none bought on while they stand still", quiet(sim, "began"))
        sim.angel.bars_end = None
        sim.run(30)
        ck("candles: and bought on once they move again", len(sim.angel.fills("BUY")) == 1)
    with tempfile.TemporaryDirectory() as d, simulation(d) as sim:
        sim.angel.index = 24_530.0
        sim.run(90)
        ck("candles: none bought on while NIFTY is far from them", quiet(sim, "points from NIFTY"))
    with tempfile.TemporaryDirectory() as d, simulation(d) as sim:
        sim.angel.down = {"getCandleData"}
        sim.run(90)
        ck("candles: none bought on when they cannot be read", quiet(sim, "there are none"))
    with tempfile.TemporaryDirectory() as d, simulation(d, at="2026-12-18T14:55:02") as sim:
        sim.t.b.login()
        sim.angel.bars_end = datetime(2026, 12, 18, 14, 53)
        ck("candles: the one still forming is not a close", sim.t.b.closes() == [24_500.0] * 8 and sim.t.b.bar_at.minute == 53)
        sim.angel.bars_end = None
        early = len(sim.t.b.closes())
        sim.clock.sleep(BAR_RETRY_SEC)
        ck("candles: one that comes late is asked for again within its minute", early == 8 and len(sim.t.b.closes()) == 9
           and sim.t.b.bar_at.minute == 54)
    ck("candles: a time that cannot be read is no candle", bar_start("t") is None and bar_start("2026-12-18T14:54:00+05:30")
       == datetime(2026, 12, 18, 14, 54))


def order_checks(ck) -> None:
    """The faults of docs/RISK_REGISTER.md, put in one by one. Whatever Angel does: bought once, sold once, never short."""
    import tempfile

    def case(name: str, before=None, after=None, *, reason: str = "EOD", by: str = "15:10:10", parts: int = 1,
             check=None) -> None:
        with tempfile.TemporaryDirectory() as d, simulation(d) as sim:
            if before:
                before(sim)
            sim.run(60)
            bought = len(sim.angel.fills("BUY"))
            stop = next((o for o in sim.angel.book if o["ordertype"] == "STOPLOSS_LIMIT"), {})
            if after:
                after(sim)
            sim.run((datetime(2026, 12, 18, 15, 11) - sim.clock.now()).total_seconds())
            sim.angel.move(136.0)            # a stop order left at the exchange would sell again here
            rows = sim.trades()
            ok = (bought == 1 and len(sim.angel.fills("SELL")) == parts and sim.angel.held == 0 and not sim.t.s.position
                  and len(rows) == 1 and rows[0]["reason"] == reason and rows[0]["exit_ts"][11:] <= by
                  and stop.get("ordertype") == "STOPLOSS_LIMIT" and sim.angel.lowest >= 0
                  and (check is None or check(sim)))
            ck(f"orders: {name}", ok)

    def fault(*names: str, late: float = 0.0):
        def put(sim) -> None:
            sim.angel.faults, sim.angel.late = list(names), late
        return put

    def down(*names: str):
        return lambda sim: sim.angel.down.update(names)

    def drop(sim) -> None:
        sim.angel.move(120.0)            # past the stop (140) and below its limit (133): the resting stop cannot fill

    case("an ordinary day")
    case("the reply to a buy is lost, the position list is late (F1)", fault("lost", late=12.0))
    case("the reply to a sale is lost, the position list is late (F2)", None, fault("lost", late=12.0))
    case("a sale never reaches Angel", None, fault("vanished"), by="15:10:40")
    case("the balance never answers (F3)", None, down("rmsLimit"))
    case("killed just after the buy (F7)", fault("killed"))
    case("killed just after the sale", None, fault("killed"))
    case("the order list cannot be read (F8)", None, down("orderBook"))
    case("a sale does not fill (F9)", None, fault("stuck"), by="15:10:25")
    case("a sale fills in two parts", None, fault("partial"), by="15:10:25", parts=2)
    case("a sale is refused three times (F11)", None, fault("refused", "", "refused", "", "refused"), by="15:10:25")
    case("one wrong price (F10)", None, lambda sim: sim.angel.misread.extend([20.0]))
    case("the price jumps past the stop's limit (F13)", None, drop, reason="STOP")
    case("the stop at the exchange sells", None, lambda sim: sim.angel.move(138.0), reason="SL@EXCH")
    case("no price at 15:10 (F14)", None, down("ltpData", "getMarketData"))
    case("the login ends (F6)", None, lambda sim: setattr(sim.angel, "dead", True), check=lambda sim: sim.angel.logins == 2)
    case("its orders come without the quantity done (F24)", lambda sim: sim.angel.blank.add("filledshares"))
    case("the held quantity is left blank (F24)", None, lambda sim: sim.angel.blank.add("netqty"))
    case("the order list comes back empty (F23)", None, lambda sim: setattr(sim.angel, "hollow", True))
    case("a sale's number has no order behind it (F26)", None, fault("phantom"), by="15:10:50")
    case("Angel leaves the tags out of its list", lambda sim: (setattr(sim.angel, "tags", False), fault("lost")(sim)))

    def hit(sim) -> None:
        sim.angel.still_for = 300.0
        sim.angel.stand_still()
        sim.angel.move(138.0)

    for what, how in (("", "still"), (" and it is not answered", "still lost")):
        case(f"Angel's lists stand still from the sale on{what} (F35)", None, fault(how), by="15:10:50")
        case(f"they do from the stop's placing on{what} (F35)", fault("", how))
    case("they do while the stop at the exchange sells (F35)", None, hit, reason="SL@EXCH", by="15:02:00")

    def proved_then_hit(sim) -> None:
        sim.t.proved(sim.t.s.position["stop"])       # its list has just proved to be up to date ...
        hit(sim)
    case("an earlier proof says nothing of what came after it (F35)", None, proved_then_hit, reason="SL@EXCH", by="15:02:00")
    with tempfile.TemporaryDirectory() as d, simulation(d) as sim:
        sim.run(60)
        sim.angel.faults, sim.angel.still_for = ["still lost"], 1e9
        sim.run(1500)
        ck("orders: with its lists standing still to the end of the day a sale goes out once, and it says so (F35)",
           sim.angel.held == 0 and sim.angel.lowest == 0 and any("cannot confirm what is held" in x for x in sim.lines))
    with tempfile.TemporaryDirectory() as d, simulation(d) as sim:
        sim.run(60)
        g = globals()
        whole = g["STATE_FILE"].read_text(encoding="utf-8")
        g["STATE_FILE"].write_text(whole[:len(whole) // 2], encoding="utf-8")
        sim.start()
        sim.run(60)
        ck("orders: a state file cut in half (F4)", len(sim.angel.fills("BUY")) == 1 and bool(sim.t.s.position))
        for path in (g["STATE_FILE"], backup_of(g["STATE_FILE"])):
            path.write_text("{", encoding="utf-8")
        ck("orders: refuses to start on a state it cannot read", begin("live") is None)
    with tempfile.TemporaryDirectory() as d, simulation(d) as sim:
        sim.angel.faults = ["", "phantom"]
        sim.run(180)
        ck("orders: a stop whose number has no order behind it is placed again (F26)", sim.angel.held == 130 and
           [o["status"] for o in sim.angel.book if o["ordertype"] == "STOPLOSS_LIMIT"] == ["trigger pending"])
        sim.angel.faults, asked = ["phantom"], len(sim.angel.asked)
        drop(sim)
        sim.run(1200)
        ck("orders: and a sale like that is not asked after all day (F22, F26)", sim.angel.held == 0 and sim.angel.lowest == 0
           and len(sim.trades()) == 1 and len(sim.angel.asked) - asked < 60)
    g, rule = globals(), stop_level
    for name, faults, step in (("the exchange is shut for 20 minutes (F22)", ["refused"] * 2000, -80.0),
                               ("the stop follows a new high every 3 seconds (F22)", [], 0.15)):
        with tempfile.TemporaryDirectory() as d, simulation(d, at="2026-12-18T13:00:00") as sim:
            sim.run(60)
            sim.angel.faults, price = faults, sim.angel.px
            g["stop_level"] = lambda entry, peak, minutes: max(entry * 0.7, peak * 0.9)
            try:
                for i in range(400):                 # 20 minutes, 3 seconds at a time
                    price = price + step if step > 0 or not i else price
                    sim.angel.move(price)
                    sim.run(3)
            finally:
                g["stop_level"] = rule
            sim.angel.faults = []
            sim.run(30 if step < 0 else 0)
            ck(f"orders: {name}, within Angel's 1,000 requests an hour", len(sim.angel.asked) < 240
               and sim.angel.held == (0 if step < 0 else 130) and sim.angel.lowest >= 0)
    with tempfile.TemporaryDirectory() as d, simulation(d) as sim:
        sim.run(60)
        ck("orders: Stop sells and exits 0", sim.stop() == 0 and sim.angel.held == 0 and sim.trades()[0]["reason"] == "STOPPED")
    for what, how in (("nothing", "down"), ("only the gateway", "gate")):
        for lists, bad in (("its lists are well", set()), ("its order list is down", {"orderBook"})):
            with tempfile.TemporaryDirectory() as d, simulation(d) as sim:
                sim.run(60)
                getattr(sim.angel, how).update({"cancelOrder"} | bad)
                sim.angel.drift = -0.5
                code, rows = sim.stop(), sim.trades()
                ck(f"orders: {what} answers a cancel and {lists}: the stop at the exchange sells, once (F32, F33)",
                   sim.angel.held == 0 and sim.angel.lowest == 0 and len(sim.angel.fills("SELL")) == 1
                   and [r["reason"] for r in rows] == ["STOPPED"] and sim.angel.fills("SELL")[0] > 185
                   and (code == 3 and any("MAY STILL BE RESTING" in x for x in sim.lines) if bad else code == 0))
    with tempfile.TemporaryDirectory() as d, simulation(d) as sim:
        sim.run(60)
        st, real = sim.t.s.position["stop"], sim.angel.modifyOrder

        def unanswered(o):                           # the change is made, and its answer is lost
            real(o)
            raise TimeoutError
        sim.angel.modifyOrder, sim.angel.gate, sim.t.s.position["leaving"] = unanswered, {"cancelOrder"}, "EOD"
        sim.run(20)
        sim.angel.still_for = 900.0
        sim.angel.stand_still()
        sim.angel.move(199.0)                        # it sells at its new level, and no list shows it
        sim.angel.move(200.0)
        sim.angel.gate, sim.angel.cancelOrder = set(), lambda oid, variety: {"status": True}
        sim.run(300)
        ck("orders: a stop that may have been moved up is not taken for one far below the price (F33)", st["trig"] == 140.0
           and sim.angel.held == 0 and sim.angel.lowest == 0)
    def false_cancel(sim, *faults: str, still: float = 900.0) -> None:
        """Angel says that the stop is cancelled, and it rests on; its lists stand still. Then the program sells."""
        sim.run(60)
        sim.angel.still_for, sim.angel.faults, sim.t.s.position["leaving"] = still, ["", *faults], "EOD"
        sim.angel.stand_still()
        sim.real, sim.angel.cancelOrder = sim.angel.cancelOrder, lambda oid, variety: {"status": True}

    def waiting(sim) -> int:
        return sum(o["status"] == "trigger pending" for o in sim.angel.book)

    with tempfile.TemporaryDirectory() as d, simulation(d) as sim:
        false_cancel(sim, "refused")                 # that sale is refused; a stop would be taken
        sim.run(9)
        ck("orders: beside a stop that Angel only says is cancelled no second one is placed (F41)", waiting(sim) == 1)
    got = []
    for how in ("seen", "seen once", "killed", "position list late"):
        with tempfile.TemporaryDirectory() as d, simulation(d) as sim:
            false_cancel(sim, *["refused"] * (2 if how == "position list late" else 4))
            sim.run(9)
            sim.angel.kill_in = 1 if how == "killed" else -1
            sim.angel.move(138.0)                    # the old one sells; the next try would sell the same lots again
            sim.run({"seen once": 2, "killed": 0}.get(how, 5))
            sim.angel.move(150.0)
            if how == "position list late":
                del sim.angel.still["orderBook"]
            sim.run(300)
            told = any("may have sold" in x for x in sim.lines)
            told = told and not any("IS STILL OPEN" in x for x in sim.lines)       # it may be sold: one thing or the other is said
            sim.angel.still_until = 0.0
            sim.run(60)
            got.append((sim.angel.held, sim.angel.lowest, told or how == "position list late", [r["reason"] for r in sim.trades()], sim.t.s.loose))
    ck("orders: nor is it sold beside it once the price has been there, and what that stop sold is booked when a list shows it (F41)",
       got == [(0, 0, True, ["SL@EXCH"], [])] * 4)
    with tempfile.TemporaryDirectory() as d, simulation(d) as sim:
        sim.run(60)
        sim.angel.stand_still()
        sim.angel.cancelOrder, sim.t.s.position["stop"]["ended"] = lambda oid, variety: {"status": True}, 0
        sim.t.s.position["stop"]["qty"] = 65         # it no longer fits: another one is wanted, and Angel only says that it is cancelled
        sim.run(20)
        ck("orders: nor is one put in its place while the trade is held", waiting(sim) == 1 and len(sim.t.s.loose) == 1)
    got = []
    for sale in ("", "EOD"):
        with tempfile.TemporaryDirectory() as d, simulation(d) as sim:
            sim.angel.faults, cancel = ["", "phantom"], sim.angel.cancelOrder
            sim.angel.cancelOrder = lambda oid, variety, sim=sim, cancel=cancel: {"status": True} if oid.startswith("99") else cancel(oid, variety)
            sim.run(20 if sale else 240)
            if sale:                                 # and every sale is refused
                sim.t.s.position["leaving"], place = sale, sim.angel.placeOrderFullResponse
                sim.angel.placeOrderFullResponse = lambda o: ({"status": False, "errorcode": "AB4001", "message": "refused"}
                                                             if o["transactiontype"] == "SELL" and not float(o["triggerprice"]) else place(o))
                sim.run(80)
            stops = sum(o["ordertype"] == "STOPLOSS_LIMIT" for o in sim.angel.book)
            got.append((sim.angel.held, stops > 0, sim.t.s.loose[0]["oid"] in sim.t.s.order_ids))
    ck("orders: a stop with a number and no order behind it gets another one, though Angel says it was cancelled (F26)", got[0][:2] == got[1][:2] == (130, True))
    ck("orders: and Angel's list is read without that number from then on (F26)", not got[1][2])
    with tempfile.TemporaryDirectory() as d, simulation(d) as sim:
        sim.angel.faults, cancel, place = ["", "phantom"], sim.angel.cancelOrder, sim.angel.placeOrderFullResponse
        sim.angel.cancelOrder = lambda oid, variety: {"status": True} if oid.startswith("99") else cancel(oid, variety)
        sim.angel.placeOrderFullResponse = lambda o: {"status": False, "errorcode": "AB4001", "message": "refused"} if is_probe(o) else place(o)
        sim.run(240)
        ck("orders: it gets one, too, from an Angel that takes no bid at 0.05 (F26)", waiting(sim) == 1 and sim.angel.held == 130)
    with tempfile.TemporaryDirectory() as d, simulation(d) as sim:
        false_cancel(sim, still=20.0)
        sim.run(15)
        sim.angel.cancelOrder = sim.real
        sim.run(20)
        ck("orders: after the sale it is looked for until a list shows its end (F41)", sim.angel.held == 0 and len(sim.trades()) == 1
           and not [o for o in sim.angel.book if o["status"] == "trigger pending"] and not sim.t.s.loose)
    with tempfile.TemporaryDirectory() as d, simulation(d) as sim:
        g, write = globals(), append_trade

        def killed(mode, row):
            g["append_trade"] = write
            write(mode, row)
            raise Killed
        g["append_trade"] = killed
        try:
            sim.run(1200)
        finally:
            g["append_trade"] = write
        ck("orders: killed just after a trade was written to its file, it is not written again (F42)", len(sim.trades()) == 1 and not sim.t.s.unrecorded)
    got = []
    for hand, still in (("sold", "both"), ("sold", "positions"), ("sold", ""), ("", "both"), ("", ""), ("half", "")):
        with tempfile.TemporaryDirectory() as d, simulation(d) as sim:       # Angel refuses every order, and the owner is told to sell by hand
            sim.run(60)
            sim.angel.faults, sim.t.s.position["leaving"] = ["refused"] * 999, "EOD"
            sim.run(100)
            if still:
                sim.angel.still_for = 200.0
                sim.angel.stand_still()
                if still == "positions":
                    del sim.angel.still["orderBook"]
            if hand:
                sim.angel.by_hand(65 if hand == "half" else None)
            sim.run(20)
            sim.angel.faults, t0 = [], sim.clock.time()                      # it takes orders again, and its lists may still stand still
            while sim.angel.held > 0 and sim.clock.time() < t0 + 400:
                sim.run(2)
            waited = sim.clock.time() - t0
            sim.run(300)
            got.append((sim.angel.held, sim.angel.lowest, [r["reason"] for r in sim.trades()], waited))
    ck("orders: told to sell by hand, the owner did: it is not sold again by an old list (F43)", [x[:3] for x in got[:3]] == [(0, 0, ["OUTSIDE"])] * 3)
    ck("orders: not sold by hand, it is sold as soon as a list shows that it is still held (F43)",
       [x[:3] for x in got[3:5]] == [(0, 0, ["EOD"])] * 2 and 150 < got[3][3] < 215 and got[4][3] <= 30)
    ck("orders: half of it sold by hand: the program sells the other half, and no more (F43)", got[5][:3] == (0, 0, ["EOD"]) and got[5][3] <= 60)
    with tempfile.TemporaryDirectory() as d, simulation(d) as sim:
        sim.run(60)
        sim.angel.still_for, sim.angel.faults, sim.t.s.position["leaving"] = 500.0, ["vanished"], "EOD"
        sim.run(3)                                   # a sale that never reached Angel, and was never answered
        sim.angel.stand_still()
        sim.run(100)                                 # by now it has asked the owner to look
        sim.angel.stand_still()                      # a newer list, which stands still as well: it shows the bids up to now ...
        sim.angel.by_hand()                          # ... and not this
        sim.run(120)
        ck("orders: so it is when the owner was asked to look because the lists stand still (F43)", sim.angel.lowest == 0 and any("cannot confirm" in x for x in sim.lines))
    got = []
    for blind in (True, False):
        with tempfile.TemporaryDirectory() as d, simulation(d) as sim:
            sim.run(60)
            place, sim.t.s.position["leaving"] = sim.angel.placeOrderFullResponse, "EOD"
            sim.angel.placeOrderFullResponse = lambda o, place=place, blind=blind: (       # it takes a stop, and refuses every sale and perhaps the bids
                place(o) if float(o["triggerprice"]) or is_probe(o) and not blind else {"status": False, "errorcode": "AB4001", "message": "refused"})
            sim.run(150)
            for o in sim.angel.book:                 # told to sell by hand, the owner cancels its stop first ...
                o["status"] = "cancelled" if o["status"] == "trigger pending" else o["status"]
            sim.angel.still_for = 900.0              # ... and Angel's lists show no more than that
            sim.angel.stand_still()
            sim.angel.by_hand()
            n = len(sim.angel.book)
            sim.run(60)
            got.append(sum(float(o["triggerprice"] or 0) > 0 for o in sim.angel.book[n:]))
            sim.angel.move(100.0)
            sim.run(60)
            got.append(sim.angel.lowest)
    ck("orders: nor is a new stop placed for it (F43)", got == [0, 0, 0, 0])
    with tempfile.TemporaryDirectory() as d, simulation(d) as sim:
        sim.run(60)
        place, sim.t.s.position["leaving"], got = sim.angel.placeOrderFullResponse, "EOD", []
        sim.angel.placeOrderFullResponse = lambda o: (place(o) if float(o["triggerprice"]) or is_probe(o) else
                                                      {"status": False, "errorcode": "AB4001", "message": "refused"})
        for secs in (60, 60, 60):                    # told after 90 s: a refused sale has its stop back until then, and not later
            n = len(sim.angel.book)
            sim.run(secs)
            got.append(sum(float(o["triggerprice"] or 0) > 0 for o in sim.angel.book[n:]))
        sim.t.goodbye()
        ck("orders: once the owner is told to sell, no new stop is placed at all, and the last words say so (F43)",
           got[0] > 0 and got[2] == 0 and waiting(sim) == 0 and any("It has no stop at the exchange" in x for x in sim.lines))

    def cancelled(secs: float, sale: float | None = None, n: int = 130, still: str = "", leaving: str = "", crash: bool = False, fails: bool = False, to: str = "cancelled"):
        """Somebody cancels the stop in the app, and sells n there after `sale` seconds. -> stops placed after how many seconds, what Angel
        holds at the end and held at the least, the reasons booked, what was said"""
        with tempfile.TemporaryDirectory() as d, simulation(d) as sim:
            sim.run(60)
            for o in sim.angel.book:
                if o["status"] == "trigger pending":
                    o["status"] = to
            began, first = sim.clock.time(), len(sim.angel.book)
            sim.t.s.position["leaving"] = leaving
            if still:
                sim.angel.still_for = 9999.0
                sim.angel.stand_still()
                if still == "positions":
                    del sim.angel.still["orderBook"]
            if fails:                                # its order list shows the sale once, and gives an error on the next look
                look = sim.t.sold_by_hand
                sim.t.sold_by_hand = lambda p: setattr(sim.angel, "down", {"orderBook"} if (n_ := look(p)) else set()) or n_
            if sale is not None:
                sim.run(sale)
                sim.angel.by_hand(n)
            if crash:
                sim.angel.move(100.0)
            stops, seen = [], first
            while sim.clock.time() - began < secs:
                sim.run(2)
                stops += [round(sim.clock.time() - began) for o in sim.angel.book[seen:] if float(o["triggerprice"] or 0) > 0]
                seen = len(sim.angel.book)
            return stops, sim.angel.held, sim.angel.lowest, [r["reason"] for r in sim.trades()], sim.lines, sim.t.s.position
    a, b = cancelled(100), cancelled(100, to="rejected")
    ck("orders: a stop that somebody else cancelled is put back after a minute, one that Angel refused at once (F44)",
       len(a[0]) == 1 and 58 <= a[0][0] <= 75 and any("no stop rests at the exchange" in x for x in a[4]) and b[0][0] <= 15)
    got = [cancelled(100, 4.0), cancelled(100, 50.0), cancelled(100, 4.0, crash=True), cancelled(100, 20.0, leaving="STOP")]
    ck("orders: the trade was sold by hand as well: no new stop, no second sale, and it is booked as that (F44)", [x[:4] for x in got] == [([], 0, 0, ["OUTSIDE"])] * 4)
    a = cancelled(200, 4.0, n=65)
    ck("orders: half of it was sold by hand: the new stop is for the other half (F44)", len(a[0]) == 1 and a[1] == 65 and a[2] == 0 and a[5]["qty"] == 65 and a[5]["stop"]["qty"] == 65)
    a = cancelled(50, leaving="EOD")
    ck("orders: when the program has to sell just then it waits half a minute, looks, and sells what is still held (F44)", a[1] == 0 and a[2] == 0 and a[3] == ["EOD"])
    got = [cancelled(400, still="both"), cancelled(400, 4.0, still="both"), cancelled(400, 4.0, still="positions"), cancelled(400, 4.0, still="positions", fails=True)]
    ck("orders: while Angel's lists stand still no stop is placed for it, nor when only the order list shows the sale by hand (F44)",
       [x[0] for x in got] == [[]] * 4 and all(x[2] == 0 for x in got))
    def two_stops(then, trig: float = 150.0):
        """A stop placed by hand beside the program's. `then` goes on from there. -> what Angel holds and held at the least, the reasons, ..."""
        with tempfile.TemporaryDirectory() as d, simulation(d) as sim:
            sim.run(60)
            hand_stop = sim.angel.stop_by_hand(trig)
            got = then(sim, hand_stop)
            return sim.angel.held, sim.angel.lowest, [r["reason"] for r in sim.trades()], got

    def falls(sim, hand_stop):
        sim.run(20)
        alone = waiting(sim)
        for px in (145.0, 137.0):
            sim.angel.move(px)
            sim.run(20)
        return alone, hand_stop["status"]
    ck("orders: beside a stop that was placed by hand its own comes off: hit, both would sell (F45)",
       [two_stops(falls, trig) for trig in (150.0, 140.0)] == [(0, 0, ["OUTSIDE"], (1, "complete"))] * 2)

    def sells(sim, hand_stop):
        sim.run(20)
        sim.t.s.position["leaving"] = "EOD"
        sim.run(20)
        return hand_stop["status"], waiting(sim)
    ck("orders: before it sells it takes a stop off that was placed by hand (F45)", two_stops(sells) == (0, 0, ["EOD"], ("cancelled", 0)))

    def sells_at_once(sim, hand_stop):                                         # placed by hand just before the sale, seen first by the sale itself
        sim.t.s.position["leaving"] = "EOD"
        sim.run(20)
        return hand_stop["status"], waiting(sim)
    ck("orders: also one placed just before the sale (F45)", two_stops(sells_at_once) == (0, 0, ["EOD"], ("cancelled", 0)))

    with tempfile.TemporaryDirectory() as d, simulation(d) as sim:       # a stop for as many lots as were bought there by hand
        sim.run(60)
        sim.angel.buy_by_hand(65)
        hand_stop = sim.angel.stop_by_hand(150.0, 65)
        sim.run(40)
        both = waiting(sim)
        sim.t.s.position["leaving"] = "EOD"
        sim.run(30)
        ck("orders: a stop for lots bought by hand is left alone (F45)", both == 2 and (sim.angel.held, hand_stop["status"], [r["reason"] for r in sim.trades()]) == (65, "trigger pending", ["EOD"]))

    def hand_stop_goes(sim, hand_stop):
        sim.run(20)
        hand_stop["status"], began, first = "cancelled", sim.clock.time(), len(sim.angel.book)
        while len([o for o in sim.angel.book[first:] if float(o["triggerprice"] or 0) > 0]) < 1 and sim.clock.time() < began + 200:
            sim.run(2)
        return 58 <= sim.clock.time() - began <= 90, waiting(sim)
    ck("orders: cancelled by hand again: its own rests after a minute (F45)", two_stops(hand_stop_goes)[3] == (True, 1))

    def stays(sim, hand_stop):
        cancel, asked = sim.angel.cancelOrder, []
        sim.angel.cancelOrder = lambda oid, variety: asked.append(oid) or {"status": False, "message": "not now"} if oid == hand_stop["orderid"] else cancel(oid, variety)
        sim.run(20)
        sim.t.s.position["leaving"] = "EOD"
        sim.run(600)
        told = sum("IS STILL OPEN — square it off" in x for x in sim.lines)
        return sim.angel.held, len(asked) <= 24, 8 <= told <= 10, sim.stop() == 3 and any(f"cancel its stop order {hand_stop['orderid']} there first" in x for x in sim.lines)
    ck("orders: when Angel does not cancel it nothing is sold beside it, that is told, and the last words name it (F45)", two_stops(stays)[3] == (130, True, True, True))
    with tempfile.TemporaryDirectory() as d, simulation(d) as sim:       # half sold by hand and booked; the other half by hand too, just before the program sells
        sim.run(60)
        for o in sim.angel.book:
            o["status"] = "cancelled" if o["status"] == "trigger pending" else o["status"]
        sim.angel.by_hand(65)
        while sim.t.s.position["qty"] == 130:
            sim.run(2)
        sim.angel.by_hand(65)
        sim.angel.still_for = 60.0
        sim.angel.stand_still()
        del sim.angel.still["orderBook"]
        sim.t.s.position["leaving"] = "EOD"
        sim.run(200)
        ck("orders: what the order list shows as sold in the app is not sold again, just after another sale either (F45)",
           (sim.angel.held, sim.angel.lowest, [r["reason"] for r in sim.trades()]) == (0, 0, ["OUTSIDE"]))
    for sells in (False, True):          # a Stop that ends with the trade open, by lists 100 s late. The owner sells it by hand, and starts the program again
        with tempfile.TemporaryDirectory() as d, simulation(d) as sim:
            sim.run(60)
            book, past = sim.angel.orderBook, []

            def late(name, now):
                past.append((sim.clock.time(), name, json.loads(json.dumps(now()))))
                return [r for t, n, r in past if n == name and (t <= sim.clock.time() - 100 or r is next(x for _, m, x in past if m == name))][-1]
            sim.angel.orderBook, sim.angel.late = lambda: late("orderBook", book), 100.0
            sim.angel.faults = ["refused"] * 60
            code = sim.stop()
            sim.run(10)
            if sells:
                sim.angel.by_hand()
            sim.angel.faults = []
            sim.start()
            sim.run(200)
            held, sim.angel.orderBook, sim.angel.late = sim.angel.held, book, 0.0        # its lists are right again
            sim.run(60)
            ck(f"orders: started again after a Stop that could not sell{', and the owner did by hand: it is not sold once more' if sells else ', it sells once a list of now shows it held'} (F43)",
               code == 3 and held == (0 if sells else 130) and sim.angel.lowest == 0 and (sim.angel.held, [r["reason"] for r in sim.trades()]) == (0, ["OUTSIDE" if sells else "STOPPED"]))
    with tempfile.TemporaryDirectory() as d, simulation(d) as sim:       # Angel refuses the stop, the owner sells by hand, and it takes orders again
        sim.angel.faults = ["", *["refused"] * 9]
        sim.run(20)
        sim.angel.by_hand()
        sim.angel.still_for = 60.0
        sim.angel.stand_still()
        del sim.angel.still["orderBook"]
        sim.angel.faults = []
        sim.run(200)
        ck("orders: no stop is placed for what the order list shows as sold in the app (F45)", (sim.angel.held, sim.angel.lowest, [r["reason"] for r in sim.trades()])
           == (0, 0, ["OUTSIDE"]) and not any(float(o["triggerprice"] or 0) > 0 for o in sim.angel.book))
    for how, words in ((TimeoutError, "has no answer"), (Killed, "is the last thing before the program is killed")):
        with tempfile.TemporaryDirectory() as d, simulation(d) as sim:
            sim.run(60)
            cancel, first = sim.angel.cancelOrder, []

            def once(oid, variety):
                got = cancel(oid, variety)
                if not first:
                    first.append(oid)
                    raise how
                return got
            sim.angel.cancelOrder, sim.t.s.position["leaving"] = once, "EOD"
            sim.run(14)
            ck(f"orders: its own cancel, which {words}, is not taken for somebody else's (F44)", first and sim.angel.held == 0
               and not any("not by this program" in x for x in sim.lines))
    with tempfile.TemporaryDirectory() as d, simulation(d) as sim:
        sim.run(60)
        got = []
        for late in (0, 8, 12):
            sim.clock.sleep(60)
            sim.angel.still_for = late
            if late:
                sim.angel.stand_still()
            got.append(sim.t.sold_by_hand(sim.t.s.position))
            sim.clock.sleep(late + 1)
            got.append(sim.t.sold_by_hand(sim.t.s.position))
        ck("orders: a list more than 10 s behind does not show that (F43)", got == [None, 0, None, 0, None, None])
    with tempfile.TemporaryDirectory() as d, simulation(d) as sim:
        sim.run(60)
        sim.angel.faults, ask, got = ["refused"] * 4, dict(sim.t.s.position["stop"], sent=sim.clock.time()), []
        while sim.t.proved(ask) is not None and sim.clock.time() - ask["sent"] < 100:
            sim.clock.sleep(1)
        took = sim.clock.time() - ask["sent"]
        sim.angel.still_for = 200.0
        sim.angel.stand_still()
        for wait in (6, 15, 6, 15):                  # a new bid every 20 s: refused, then taken by an Angel whose lists stand still
            sim.clock.sleep(wait)
            got.append(sim.t.proved(ask))
        ck("orders: that Angel takes no such bid holds only for the moment after it refused one (F35)", took <= 15 and got == [False, None, False, False])
    got = []
    for change in (True, False):                     # the price falls through the stop's limit, and Angel answers no cancel
        with tempfile.TemporaryDirectory() as d, simulation(d) as sim:
            sim.run(60)
            sim.angel.gate, sim.angel.hit_too = {"cancelOrder"}, change
            sim.angel.move(100.0)
            sim.run(300)
            got.append((sim.angel.held, sim.angel.lowest, [r["reason"] for r in sim.trades()], sum("IS STILL OPEN — square it off" in x for x in sim.lines)))
    ck("orders: a stop the price fell through is moved down to where it sells, when Angel answers no cancel (F40)", got[0] == (0, 0, ["STOP"], 0))
    ck("orders: and when Angel does not change it either, an unsold trade is told every minute (F40)", got[1][:3] == (130, 0, []) and got[1][3] in (3, 4))
    with tempfile.TemporaryDirectory() as d, simulation(d) as sim:
        sim.run(60)
        change, moved, began, sim.angel.still_for = sim.angel.modifyOrder, [], sim.clock.time(), 120.0
        sim.angel.stand_still()
        sim.angel.gate, sim.angel.hit_too, sim.angel.modifyOrder = {"cancelOrder"}, True, lambda o: moved.append(sim.clock.time() - began) or change(o)
        sim.angel.move(100.0)
        sim.run(300)
        ck("orders: it is moved down only once a list that is up to date shows it unsold (F40)", 120 <= min(moved, default=0) <= 160 and sim.angel.held == 0)
    with tempfile.TemporaryDirectory() as d, simulation(d) as sim:
        sim.run(60)
        change, moved, row = sim.angel.modifyOrder, [], next(o for o in sim.angel.book if o["status"] == "trigger pending")
        sim.angel.gate, sim.angel.hit_too, sim.angel.modifyOrder = {"cancelOrder"}, True, lambda o: moved.append(o) or change(o)
        row.update(status="open", filledshares="65", averageprice="139.0", stuck=True)
        sim.angel.trade(-65)
        sim.angel.px = 100.0
        sim.run(300)
        ck("orders: and never one that has sold a part (F40)", moved == [] and sim.angel.held == 65 and any("IS STILL OPEN — square it off" in x for x in sim.lines))
    with tempfile.TemporaryDirectory() as d, simulation(d) as sim:
        sim.run(60)
        sim.angel.gate, sim.angel.drift, asked = {"cancelOrder"}, 0.05, len(sim.angel.asked)
        sim.run(840 + 1200)                          # a price that only rises: the stop follows it for twenty minutes
        ck("orders: and asks for no more than a few changes a minute (F22, F33)", len(sim.angel.asked) - asked < 300
           and sim.angel.lowest >= 0 and len(sim.trades()) <= 1)
    with tempfile.TemporaryDirectory() as d, simulation(d) as sim:
        sim.run(60)
        sim.angel.down.add("placeOrderFullResponse")
        code = sim.stop()
        ck("orders: a Stop that could not sell says so", code == 3 and sim.status()["position"]["qty"] == 130)
    with tempfile.TemporaryDirectory() as d, simulation(d) as sim:
        sim.run(60)
        code, waiting = sim.stop("SERVER_STOPPING"), [o for o in sim.angel.book if o["status"] == "trigger pending"]
        ck("orders: the server going down leaves the trade under its stop (F15)", code == 3 and sim.angel.held == 130
           and len(waiting) == 1 and sim.status()["position"]["qty"] == 130)
        g["SERVER_STOPPING"] = False
        sim.start()
        sim.run(60)
        ck("orders: and the next run takes it up", bool(sim.t.s.position) and len(sim.angel.fills("BUY")) == 1
           and sim.stop() == 0 and sim.angel.held == 0 and len(sim.trades()) == 1)
    with tempfile.TemporaryDirectory() as d, simulation(d) as sim:
        sim.angel.faults = ["", "refused", "refused", "refused", "refused"]      # the buy fills; every stop is refused
        sim.run(4)
        ck("orders: with no stop at the exchange it sells (F15)", sim.stop("SERVER_STOPPING") == 0 and sim.angel.held == 0)


def selftest() -> int:
    import tempfile

    passed = failed = 0

    def ck(name: str, cond: bool) -> None:
        nonlocal passed, failed
        if cond:
            passed += 1
        else:
            failed += 1
            print(f"FAIL  {name}")

    # sizing
    ck("ladder 1 lot below 2L", ladder_lots(199_999) == 1)
    ck("ladder 2 lots at 2L", ladder_lots(200_000) == 2)
    ck("cap floor", risk_cap_rs(1) == PER_TRADE_RISK_RS)
    ck("cap per lot", risk_cap_rs(3) == 3 * PER_LOT_RISK_RS)
    ck("declines above max premium", size_position(200_000, MAX_PREMIUM + 1) == 0)
    ck("2 lots at 2L, cheap premium", size_position(200_000, 200) == 2)
    ck("risk cap cuts to 1 lot", size_position(200_000, 400) == 1)
    ck("risk cap declines at 1 lot", size_position(100_000, 500) == 0)
    # exits
    t = datetime(2026, 12, 18, 11, 0)
    ck("stop level", stop_level(100, 100, 0) == 70.0)
    ck("stop fires", exit_reason(100, 100, 69.9, 5, t) == "STOP")
    ck("holds above stop", exit_reason(100, 120, 110, 5, t) == "")
    ck("EOD at force close", exit_reason(100, 100, 100, 5, t.replace(hour=15, minute=10)) == "EOD")
    # guards
    s = State(day="2026-12-18", equity=100_000, peak_equity=100_000)
    ck("entry allowed in window", entry_blocked(s, False, t) == "")
    ck("desk halt blocks", entry_blocked(s, True, t) != "")
    ck("outside window blocks", entry_blocked(s, False, t.replace(hour=9, minute=30)) != "")
    s.realised_today = -DAILY_LOSS_LIMIT
    ck("daily kill blocks", "DAILY KILL" in entry_blocked(s, False, t))
    s.realised_today, s.equity = 0, 100_000 * (1 - MAX_DRAWDOWN_STOP) - 1
    ck("drawdown halt blocks", "DRAWDOWN" in entry_blocked(s, False, t))
    s = State(day="2026-12-18", equity=100_000, sit_out_next=True)      # a Friday
    new_day(s, datetime(2026, 12, 21, 9, 5))
    ck("a losing streak sits out the next session", "in a row" in entry_blocked(s, False, t))
    new_day(s, datetime(2026, 12, 22, 9, 5))
    ck("and only that one", entry_blocked(s, False, t) == "")
    ck("an unknown order blocks", entry_blocked(State(day="x", equity=1, intent={"side": "BUY"}), False, t) != "")
    # orders: terms and costs
    ck("a refusal tries the other kind of order", order_terms("SELL", 100, 0)[0] != order_terms("SELL", 100, 1)[0])
    ck("a priced sale is below the market", order_terms("SELL", 100, ORDER_KINDS.index("LIMIT")) == ("LIMIT", 97.0))
    ck("order tags fit Angel's 20 characters", len(new_tag("BUY")) <= 20 and new_tag("BUY").isalnum())
    ck("charges", charges_estimate(150, 166, 65) == 72.19)
    ck("slippage line", slippage_line("exit", "EOD", "X", "decision LTP", 228.9, 228.7, 65, 2.4).endswith(
        "decision LTP 228.90, fill 228.70, worse by Rs 0.20 a unit (Rs 13.00 on 65 qty), 2.4s after that price was read"))
    # files and control
    global STATUS_FILE, CONTROL_FILE, HERE
    old = (STATUS_FILE, CONTROL_FILE, HERE)
    with tempfile.TemporaryDirectory() as d:
        HERE, STATUS_FILE, CONTROL_FILE = Path(d), Path(d) / "x_status.json", Path(d) / "gk50k_control.json"
        write_status(State(equity=1000, peak_equity=1000))
        st = json.loads(STATUS_FILE.read_text())
        ck("status has ts, pid, equity", {"ts", "pid", "equity"} <= set(st) and st["pid"] == os.getpid())
        write_status(State())
        ck("a balance not read yet is not 0", json.loads(STATUS_FILE.read_text())["equity"] is None)
        ck("no control file = allow", control_state([]) == {"halt": False, "exit_now_id": None})
        CONTROL_FILE.write_text(json.dumps({"entries": "halt", "exit_now": {"id": "a1", "ts": time.time()}}))
        c = control_state([])
        ck("control halt + exit", c["halt"] and c["exit_now_id"] == "a1")
        ck("exit id honoured once", control_state(["a1"])["exit_now_id"] is None)
        CONTROL_FILE.write_text(json.dumps({"exit_now": {"id": "b2", "ts": time.time() - 500}}))
        ck("stale exit ignored", control_state([])["exit_now_id"] is None)
        append_trade("paper", {"entry_ts": "2026-12-18 10:41:00", "right": "CE", "strike": 24400, "net": 10})
        rows = list(csv.DictReader((Path(d) / f"{ALGO_ID}_trades_paper.csv").open()))
        ck("paper trades csv", rows and rows[0]["entry_ts"] == "2026-12-18 10:41:00" and "net" in rows[0])
    STATUS_FILE, CONTROL_FILE, HERE = old
    bar_checks(ck)
    order_checks(ck)
    print(f"SELFTEST: {passed} passed, {failed} failed")
    return 0 if failed == 0 else 1


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=NAME)
    g = ap.add_mutually_exclusive_group()
    g.add_argument("--paper", action="store_true", help="real market data, simulated fills")
    g.add_argument("--live", action="store_true", help="REAL MONEY")
    g.add_argument("--selftest", action="store_true")
    a = ap.parse_args()
    if a.selftest:
        sys.exit(selftest())
    env_mode = os.environ.get("MERIDIAN_TRADING_MODE", "paper")
    mode = "live" if a.live else "paper" if a.paper else ("live" if env_mode == "live" else "paper")
    sys.exit(run(mode))
