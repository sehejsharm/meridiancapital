"""MERIDIAN PROGRAM TEMPLATE (format spec v1, see docs/PROGRAM_FORMAT.md)

Copy this file, rename it, and fill in the parts marked  >>> STRATEGY  and  >>> BROKER.
Everything else (modes, credentials, SIGINT, status file, trades CSV, control file,
guards, self-test) is the plumbing the Meridian dashboard expects: keep it.

Run:
    python my_algo.py --selftest      offline checks, no network, no credentials
    python my_algo.py --paper         real market data, simulated fills
    python my_algo.py --live          REAL MONEY (only one live algorithm at a time)

No credentials in this file. They come from the environment (ANGEL_*).
"""

from __future__ import annotations

import argparse
import csv
import io
import json
import os
import signal
import sys
import time
from dataclasses import asdict, dataclass, field
from datetime import datetime, timedelta, timezone
from pathlib import Path

# ── identity ────────────────────────────────────────────────────────────────
NAME = "My Algo"
VERSION = "MyAlgo v1"

# ── windows (IST) ───────────────────────────────────────────────────────────
ENTRY_START = "10:15"
ENTRY_CUTOFF = "14:00"
FORCE_CLOSE = "15:10"          # must be flat by this; the server stops the program at 15:25
LOOP_SEC = 2.0                 # main loop and status cadence
STOP_SEC = 60.0                # asked to stop: this long to get the open trade sold (the server allows 150)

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
PAPER_START_EQUITY = 200_000.0   # paper account size when no paper state exists yet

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
    except OSError:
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
    """Brokerage + STT + exchange + GST + stamp. Replace with Angel's figures when available."""
    turnover = (entry + exit_) * qty
    return round(40.0 + 0.0015 * exit_ * qty + 0.0005 * turnover, 2)      # STT on the sale: 0.15% since 1 Apr 2026


# ═══════════════════════════════════════════════════════════════════════════
# >>> BROKER: paper simulates fills at real prices; live talks to Angel
# ═══════════════════════════════════════════════════════════════════════════
class Broker:
    def __init__(self, mode: str):
        self.mode = mode
        self.api = None

    def login(self) -> None:
        if self.mode != "live":
            log("paper mode: no orders will be sent to Angel")
        need = ["ANGEL_API_KEY", "ANGEL_CLIENT_ID", "ANGEL_PASSWORD", "ANGEL_TOTP_SECRET"]
        missing = [k for k in need if not os.environ.get(k)]
        if missing:
            if self.mode == "live":
                log(f"Refusing to start: {', '.join(missing)} missing from the server's settings")
                sys.exit(2)
            log("WARNING: no Angel credentials, so paper mode has no market data")
            return
        # >>> BROKER: SmartConnect login (market data is needed on paper too). Never print the values.
        # from SmartApi import SmartConnect; import pyotp
        # self.api = SmartConnect(api_key=os.environ["ANGEL_API_KEY"])
        # self.api.generateSession(os.environ["ANGEL_CLIENT_ID"], os.environ["ANGEL_PASSWORD"],
        #                          pyotp.TOTP(os.environ["ANGEL_TOTP_SECRET"]).now())
        log("logged in to Angel")

    def spot(self) -> float | None:
        return None  # >>> BROKER: underlying index LTP

    def closes(self) -> list[float]:
        return []    # >>> BROKER: today's 1-minute closes of the underlying

    def option_price(self, tsym: str) -> float | None:
        return None  # >>> BROKER: option LTP

    def equity(self, fallback: float) -> float:
        """Live: Angel's account value (cash + open MTM). This feeds the fund's NAV."""
        return fallback  # >>> BROKER: read Angel RMS/funds in live mode

    def buy(self, tsym: str, qty: int, price: float) -> float | None:
        """Average fill, or None. Paper: simulated at the quoted price."""
        if self.mode != "live":
            return price
        return None  # >>> BROKER: place, confirm, return the average fill

    def sell(self, tsym: str, qty: int, price: float) -> float | None:
        if self.mode != "live":
            return price
        return None  # >>> BROKER: cancel resting stop, sell, confirm, return the average fill

    def open_qty(self, tsym: str) -> int:
        """Live: what Angel says we hold (checked before every sell and on restart)."""
        return 0     # >>> BROKER


# ═══════════════════════════════════════════════════════════════════════════
# plumbing the desk expects: keep as is
# ═══════════════════════════════════════════════════════════════════════════
@dataclass
class State:
    day: str = ""
    week: str = ""
    equity: float = 0.0
    peak_equity: float = 0.0
    day_start_equity: float = 0.0
    realised_today: float = 0.0
    realised_week: float = 0.0
    trades_today: int = 0
    consec_losses: int = 0
    sit_out_day: str = ""
    handled_exit_ids: list[str] = field(default_factory=list)
    unrecorded: list[dict] = field(default_factory=list)    # closed trades not in the trades file yet
    position: dict | None = None


def load_state() -> State:
    try:
        raw = json.loads(STATE_FILE.read_text(encoding="utf-8"))
        return State(**{k: v for k, v in raw.items() if k in State.__dataclass_fields__})
    except (OSError, ValueError, TypeError):
        return State()


def write_json_atomic(path: Path, data: dict) -> bool:
    """False when it could not be written (the disk is full): the file then stays as it was."""
    tmp = path.with_suffix(path.suffix + ".tmp")
    try:
        tmp.write_text(json.dumps(data), encoding="utf-8")
        os.replace(tmp, path)
        return True
    except OSError:
        return False


STATE_SAVED = True


def save_state(s: State) -> bool:
    """False when it could not be saved: the main loop tries again, and takes no new trade until it can be. A
    trade that is written down nowhere is one that a restart knows nothing about."""
    global STATE_SAVED
    was, STATE_SAVED = STATE_SAVED, write_json_atomic(STATE_FILE, asdict(s))
    if was and not STATE_SAVED:
        log("STATE FILE COULD NOT BE SAVED (is the server's disk full?): no new trade until it can be")
    elif STATE_SAVED and not was:
        log("state file saved again")
    return STATE_SAVED


def new_day(s: State, today: datetime) -> None:
    d, w = today.date().isoformat(), f"{today.isocalendar()[0]}-W{today.isocalendar()[1]:02d}"
    if s.day != d:
        s.day, s.trades_today, s.realised_today, s.day_start_equity = d, 0, 0.0, s.equity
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
    if s.trades_today >= MAX_TRADES_DAY:
        return "max trades for the day"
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
    if t < "09:15" or t >= "15:30":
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


def write_status(s: State, *, spot=None, view="", halted=False, live_premium=None, state="RUNNING",
                 reason="") -> None:
    now = now_ist()
    if state == "STOPPED":
        write_json_atomic(STATUS_FILE, {"ts": now.isoformat(timespec="seconds"), "pid": os.getpid(),
                                        "state": "STOPPED", "reason": reason, "version": VERSION})
        return
    pos = None
    if s.position:
        pos = {**s.position, "live_premium": live_premium}
    write_json_atomic(STATUS_FILE, {
        "ts": now.isoformat(timespec="seconds"), "pid": os.getpid(), "version": VERSION,
        "state": "RUNNING", "phase": phase(s, now, halted), "market_open": "09:15" <= hhmm(now) < "15:30",
        "entry_window": {"start": ENTRY_START, "cutoff": ENTRY_CUTOFF, "force_close": FORCE_CLOSE},
        "equity": round(s.equity, 2), "day_pnl": round(s.equity - s.day_start_equity, 2),
        "peak_equity": round(s.peak_equity, 2),
        "drawdown_pct": round(100 * (s.equity / s.peak_equity - 1), 2) if s.peak_equity else 0.0,
        "realised_today": round(s.realised_today, 2), "realised_week": round(s.realised_week, 2),
        "spot": spot, "signal": view, "halted": halted, "trades_today": s.trades_today,
        "max_trades": MAX_TRADES_DAY, "consec_losses": s.consec_losses,
        "guards": {"daily_kill": DAILY_LOSS_LIMIT, "weekly_kill": WEEKLY_LOSS_LIMIT,
                   "streak_halt": CONSEC_LOSS_HALT, "dd_halt_pct": MAX_DRAWDOWN_STOP * 100,
                   "per_trade_risk": risk_cap_rs(ladder_lots(s.equity)), "max_lots": MAX_LOTS},
        "position": pos,
    })


def append_trade(mode: str, row: dict) -> bool:
    """One row, whole or not at all: half a row would be booked as a wrong trade. False when it could not be."""
    text = io.StringIO()
    w = csv.DictWriter(text, fieldnames=TRADE_FIELDS)
    try:
        with open(trades_file(mode), "ab", buffering=0) as fh:
            size = fh.tell()
            if size == 0:
                w.writeheader()
            w.writerow({k: row.get(k, "") for k in TRADE_FIELDS})
            data = text.getvalue().encode("utf-8")
            if fh.write(data) == len(data):
                return True
            fh.truncate(size)
    except OSError:
        pass
    return False


def record_trades(s: State, mode: str) -> bool:
    """Write the closed trades still missing from the trades file. True when none is."""
    while s.unrecorded and append_trade(mode, s.unrecorded[0]):
        del s.unrecorded[0]
    return not s.unrecorded


def close_position(s: State, broker: Broker, mode: str, price: float, reason: str, spot: float | None) -> bool:
    """Sell, and write it down. False while the sale is not confirmed: the trade is then still open."""
    p = s.position
    if not p:
        return True
    fill = broker.sell(p["tsym"], p["qty"], price)
    if fill is None:
        log(f"ERROR: sell of {p['tsym']} NOT CONFIRMED; will retry")
        return False
    now = now_ist()
    gross = round((fill - p["entry"]) * p["qty"], 2)
    charges = charges_estimate(p["entry"], fill, p["qty"])
    net = round(gross - charges, 2)
    s.equity = round(s.equity + net, 2)
    s.peak_equity = max(s.peak_equity, s.equity)
    s.realised_today += net
    s.realised_week += net
    s.consec_losses = s.consec_losses + 1 if net < 0 else 0
    if s.consec_losses >= CONSEC_LOSS_HALT:
        s.sit_out_day = (now + timedelta(days=1)).date().isoformat()  # >>> next trading day, from the calendar
    opened = datetime.fromisoformat(p["opened_ts"])
    s.unrecorded.append({
        "entry_ts": opened.strftime("%Y-%m-%d %H:%M:%S"), "exit_ts": now.strftime("%Y-%m-%d %H:%M:%S"),
        "view": p.get("view", ""), "right": p["right"], "strike": p["strike"], "expiry": p["expiry"],
        "tsym": p["tsym"], "lots": p["lots"], "qty": p["qty"], "entry_prem": p["entry"], "exit_prem": fill,
        "spot_entry": p.get("spot"), "spot_exit": spot, "peak_pct": p.get("peak_pct", 0.0), "gross": gross,
        "charges": charges, "net": net, "reason": reason,
        "hold_min": round((now - opened).total_seconds() / 60, 1), "equity": s.equity,
    })
    s.position = None
    record_trades(s, mode)      # before its EXIT line: the desk reads the trade list when that line arrives
    save_state(s)
    log(f"EXIT {reason} {p['right']} {p['strike']} @ {fill:.2f} net {net:+,.2f}")
    return True


STOP_REQUESTED = False


def _on_sigint(signum, frame) -> None:
    """The desk's Stop, sent once per stop. Only a flag: an exception raised here could land inside an order
    and leave it unknown whether it was placed."""
    global STOP_REQUESTED
    STOP_REQUESTED = True


def startup_block(mode: str) -> None:
    for line in (f"version    : {VERSION}", f"mode       : {mode}",
                 f"entries {ENTRY_START}–{ENTRY_CUTOFF}, flat by {FORCE_CLOSE}",
                 f"stop       : -{STOP_FRAC:.0%} of premium",
                 f"lot ladder : 1 lot per Rs {RS_PER_LOT:,.0f}",
                 f"rupee cap  : Rs {PER_LOT_RISK_RS:,.0f} per ladder lot, never below Rs {PER_TRADE_RISK_RS:,.0f}",
                 f"daily kill : Rs {DAILY_LOSS_LIMIT:,.0f} · weekly kill : Rs {WEEKLY_LOSS_LIMIT:,.0f}",
                 f"drawdown halt -{MAX_DRAWDOWN_STOP:.0%}",
                 f"max trades : {MAX_TRADES_DAY} a day"):
        log(f"  {line}")        # indented: that is what files "daily kill : ..." as a setting, not as a kill switch


def stop(s: State, broker: Broker, mode: str) -> int:
    """The desk's Stop: sell what is open, write it down, end. The exit code."""
    until = time.monotonic() + STOP_SEC
    while s.position:
        price = broker.option_price(s.position["tsym"]) or s.position["entry"]
        if close_position(s, broker, mode, price, "STOPPED", broker.spot()):
            break
        if time.monotonic() >= until:
            log(f"{s.position['tsym']} IS STILL OPEN — square it off in the Angel app")
            break
        time.sleep(LOOP_SEC)
    for _ in range(5):                      # with the disk full, a moment longer for the record of it
        if record_trades(s, mode) and save_state(s):
            break
        time.sleep(LOOP_SEC)
    for row in s.unrecorded:                # its figures at least reach the log
        log(f"TRADE NOT IN THE TRADES FILE (it could not be written): {json.dumps(row)}")
    write_status(s, state="STOPPED", reason="SIGINT")
    log("stopped")
    return 1 if s.position else 0


def run(mode: str) -> int:
    global STATE_FILE
    STATE_FILE = HERE / f"{ALGO_ID}_state_{mode}.json"
    signal.signal(signal.SIGINT, _on_sigint)
    startup_block(mode)
    broker = Broker(mode)
    broker.login()
    s = load_state()
    if mode == "paper" and s.equity <= 0:
        s.equity = s.peak_equity = s.day_start_equity = PAPER_START_EQUITY
    if s.position and mode == "live" and broker.open_qty(s.position["tsym"]) == 0:
        log("WARNING: state shows a position Angel does not hold; clearing it")
        s.position = None
    halted = False
    while True:
        now = now_ist()
        s.equity = broker.equity(s.equity)
        s.peak_equity = max(s.peak_equity, s.equity)
        new_day(s, now)
        spot = broker.spot()
        ctl = control_state(s.handled_exit_ids)
        halted = ctl["halt"]
        price = broker.option_price(s.position["tsym"]) if s.position else None

        if STOP_REQUESTED:
            return stop(s, broker, mode)
        if s.unrecorded or not STATE_SAVED:     # what could not be written when it happened
            record_trades(s, mode)
            save_state(s)

        if s.position and price is not None:
            p = s.position
            mins = (now - datetime.fromisoformat(p["opened_ts"])).total_seconds() / 60
            p["peak"] = max(p.get("peak", p["entry"]), price)
            p["peak_pct"] = round(100 * (p["peak"] / p["entry"] - 1), 2)
            p["stop_price"] = stop_level(p["entry"], p["peak"], mins)
            reason = "MANUAL" if ctl["exit_now_id"] else exit_reason(p["entry"], p["peak"], price, mins, now)
            if ctl["exit_now_id"]:
                s.handled_exit_ids = (s.handled_exit_ids + [ctl["exit_now_id"]])[-20:]
            if reason:
                close_position(s, broker, mode, price, reason, spot)

        view = signal_view(broker.closes(), now) if spot else ""
        why_not = entry_blocked(s, halted, now)
        if view and not why_not and spot:
            strike = choose_strike(spot, view)
            expiry = ""   # >>> choose the contract's expiry
            tsym = ""     # >>> Angel trading symbol for (strike, view, expiry)
            prem = broker.option_price(tsym) if tsym else None
            lots = size_position(s.equity, prem or 0.0)
            if prem and lots and save_state(s):         # a trade that could not be written down is not taken
                qty = lots * LOT_SIZE
                fill = broker.buy(tsym, qty, prem)
                if fill:
                    s.position = {"right": view, "strike": strike, "expiry": expiry, "tsym": tsym, "lots": lots,
                                  "qty": qty, "entry": fill, "peak": fill, "peak_pct": 0.0,
                                  "stop_price": stop_level(fill, fill, 0), "spot": spot,
                                  "opened_ts": now.isoformat(timespec="seconds"), "view": view}
                    s.trades_today += 1
                    save_state(s)
                    log(f"ENTER {view} {strike} x{lots} lots @ {fill:.2f}")

        write_status(s, spot=spot, view=view, halted=halted, live_premium=price)
        time.sleep(LOOP_SEC)


# ═══════════════════════════════════════════════════════════════════════════
# self-test: offline, no network, no credentials
# ═══════════════════════════════════════════════════════════════════════════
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
    # files and control
    global STATUS_FILE, CONTROL_FILE, HERE
    old = (STATUS_FILE, CONTROL_FILE, HERE)
    with tempfile.TemporaryDirectory() as d:
        HERE, STATUS_FILE, CONTROL_FILE = Path(d), Path(d) / "x_status.json", Path(d) / "gk50k_control.json"
        write_status(State(equity=1000, peak_equity=1000))
        st = json.loads(STATUS_FILE.read_text())
        ck("status has ts, pid, equity", {"ts", "pid", "equity"} <= set(st) and st["pid"] == os.getpid())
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
    # a full disk: every write fails, and none of them may end the program
    global STATE_FILE, STATE_SAVED
    state_file, screen = STATE_FILE, sys.stdout

    class Full(io.StringIO):
        def write(self, _):
            raise OSError(28, "No space left on device")

    with tempfile.TemporaryDirectory() as d:
        HERE = Path(d) / "missing"
        STATE_FILE, STATUS_FILE = HERE / "x_state.json", HERE / "x_status.json"
        s = State(equity=1000, position={"tsym": "X", "right": "CE", "strike": 1, "expiry": "", "lots": 1, "qty": 10,
                                         "entry": 100.0, "opened_ts": "2026-12-18T10:41:00"})
        sys.stdout = Full()
        sold = close_position(s, Broker("paper"), "paper", 110.0, "STOP", None)
        write_status(s)
        sys.stdout = io.StringIO()
        HERE.mkdir()
        ck("sells with the disk full", sold and s.position is None and not STATE_SAVED and len(s.unrecorded) == 1)
        ck("writes it down later", save_state(s) and record_trades(s, "paper") and trades_file("paper").exists())
        printed, sys.stdout = sys.stdout.getvalue(), screen
        ck("says it later", "STATE FILE COULD NOT BE" in printed and "EXIT STOP CE 1 @ 110.00" in printed)
    STATE_FILE, STATE_SAVED = state_file, True
    STATUS_FILE, CONTROL_FILE, HERE = old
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
