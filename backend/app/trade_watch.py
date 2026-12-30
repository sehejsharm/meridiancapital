"""Is an open trade being looked after? What the desk can see for itself, said while it can still be acted on.

The program holds the trade. The desk cannot sell for it, and does not ask Angel while one runs (a second
login would end the program's). What it can do is notice, from what the program writes, that a trade has lost
something it depends on, and send someone to the Angel One app (docs/RISK_REGISTER.md, F2 to F17):

* ``unmanaged``   the program has stopped, for whatever reason, and no sale is on record;
* ``resumed``     a program is starting again with its last run's trade still open;
* ``forgotten``   it has started again and does not show that trade, and no sale of it is on record: its state was
                  lost in the crash, so it leaves the position alone and can buy again;
* ``no_price``    the option's price cannot be read, or has not moved for minutes: the program's own exits,
                  the 15:10 one included, wait for a price;
* ``no_stop``     no stop order is resting at the exchange;
* ``login``       Angel has ended or refused the login, so the program cannot sell;
* ``api_errors``  Angel keeps failing to answer while a trade is open;
* ``mismatch``    the program says Angel's position and its own differ: bought or sold twice, or short;
* ``wrong_ip``    the program says Angel will refuse its orders from this server's address;
* ``balance``     the balance moved while the program held nothing: money in or out, or a trade made by hand,
                  which the program's limits and lot size then count as its own.

Each is said once per trade: in the journal, so the alert centre has it with no phone set up, and to whatever
channels are configured. It closes itself when what it warned of has ended. This only reads: it never starts,
stops or changes a program, an order or a limit.
"""

from __future__ import annotations

import contextlib
import logging
import re
import time
from datetime import date, datetime

from app import escalation, late, special_sessions
from engine.clock import now_ist
from shared.db import snapshot_key
from shared.market_calendar import in_special_session, is_trading_day

log = logging.getLogger("meridian.trade_watch")

UNMANAGED_SEC = 20.0      # a sale is booked within 2 or 3 s. A crash the scheduler is about to restart waits for that
NO_PRICE_SEC = 30.0
FROZEN_SEC = 180.0        # the same price to the paisa for this long is a dead feed, not a quiet option
FROZEN_BOOK_SEC = 1800.0  # a book of shares is priced every few minutes, not every few seconds
NO_STOP_SEC = 30.0        # placing a stop after a buy takes seconds; a sale cancels it first
STEADY_SEC = 30.0         # back for this long before "back to normal": one that comes and goes is one alert
LOGIN_SEC = 15.0          # a program that logs straight back in is no emergency
FRESH_SEC = 30.0          # a status older than this is "no data" (app/notify.py), which speaks for it
ERRORS = 3                # this many failed requests ...
ERRORS_WITHIN_SEC = 300.0
SETTLE_SEC = 600.0        # Angel books a sale's money and charges over some minutes
MOVED_SEC = 180.0         # a balance misread once is not a balance that moved
MOVED_RS, MOVED_SHARE = 100.0, 0.001
SALE_WAIT_SEC = 6.0       # after a stop, for the program's trade log to be read (every 2 s)
K_OPEN = "trade_watch:open"
K_TRADES = "trade_watch:trades"     # {algo: {"held": the trade its last status showed, "lost": one no run accounts for}}

TITLES = {
    "unmanaged": "TRADE LEFT OPEN", "resumed": "Started again with a trade open", "forgotten": "TRADE FORGOTTEN",
    "no_price": "NO PRICE for the open trade",
    "no_stop": "NO STOP AT THE EXCHANGE", "login": "ANGEL LOGIN LOST", "api_errors": "Angel is not answering",
    "balance": "Balance moved with no trade",
    "over": "Back to normal",
}
# The same trouble in the words of a program that notices it itself (app/notify.py, RULES): told once, not twice.
LINE_KIND = {"no_price": "no_price", "login": "login_lost", "no_stop": "unprotected"}
APP = "Open the Angel One app"
# A paper program's shadow takes the live program's own contract: "sell it there" would sell the live trade.
ON_PAPER = "It is a paper trade: nothing of it is at Angel, so sell nothing there."
# Not the word "connected" alone: that is also said of the price stream.
_LOGGED_IN = re.compile(r"\blogged (?:back )?in\b|\b(?:re-?)?login (?:ok|successful|succeeded)\b|\bsession (?:ok|ready|renewed)\b",
                        re.I)


def is_watch_line(message: str) -> bool:
    """A journal line this module wrote (the alert centre lists the alert itself instead)."""
    return str(message or "").startswith(tuple(f"{t} · " for t in TITLES.values()))


_BOOK = re.compile(r"^\d+ holdings?$")


def _is_book(pos: dict | None) -> bool:
    """Shares kept for days (docs/PROGRAM_FORMAT.md, ``overnight``), not a trade that must be sold the same day. A
    program written before the field existed is known by its "10 holdings" in place of a contract."""
    return bool(pos) and (pos.get("overnight") is True or bool(_BOOK.match(str(pos.get("tsym") or ""))))


def _seconds_old(ts, now: datetime) -> float | None:
    try:
        return (now - datetime.fromisoformat(str(ts)[:19])).total_seconds()
    except (TypeError, ValueError):
        return None


def _about(pos: dict | None) -> str:
    """The key a trade's alerts are kept under."""
    return f"{pos.get('opened_ts')}|{pos.get('tsym')}" if pos else ""


def _same_trade(a: dict, b: dict) -> bool:
    """The same contract, opened in the same minute."""
    return ((a.get("strike"), a.get("side")) == (b.get("strike"), b.get("side"))
            and str(a.get("opened_ts"))[:16].replace(" ", "T") == str(b.get("opened_ts"))[:16].replace(" ", "T"))


def _sale_booked(db, algo_id: str, pos: dict) -> bool:
    """Whether the trade log has the sale of this very trade: same contract, entered in the same minute."""
    opened = str(pos.get("opened_ts") or "").replace(" ", "T")[:16]
    return any(t.get("exit_ts") and t.get("strike") == pos.get("strike") and (t.get("side") or "") == (pos.get("side") or "")
               and str(t.get("entry_ts") or "").replace(" ", "T")[:16] == opened
               for t in db.trades(limit=10, algo_id=algo_id))


def open_on_record(db, algo_id: str, now: datetime | None = None) -> dict | None:
    """The trade a stopped algorithm's last status of today still shows, when no sale of it was booked. ``real``:
    whether it was made with real money (a run that does not say counts as real)."""
    now = (now or now_ist()).replace(tzinfo=None)
    snap = db.kv_get(snapshot_key(algo_id), None)
    if not isinstance(snap, dict) or str(snap.get("ts") or "")[:10] != now.date().isoformat():
        return None
    pos = snap.get("position")
    if not isinstance(pos, dict) or _sale_booked(db, algo_id, pos):
        return None
    return {**pos, "real": (snap.get("engine") or {}).get("mode") != "paper"}


def _expired(pos: dict, today: date) -> bool:
    """Its contract no longer trades, so nothing of it is open. One whose date cannot be read may be."""
    named = re.match(r"[A-Z&-]+?(\d{2}[A-Z]{3}\d{2})", str(pos.get("tsym") or "").upper())
    for text, form in ((str(pos.get("expiry") or "")[:10], "%Y-%m-%d"), (named.group(1) if named else "", "%d%b%y")):
        with contextlib.suppress(ValueError):
            return datetime.strptime(text, form).date() < today
    return False


def may_be_open(db, algo_id: str, now: datetime | None = None) -> dict | None:
    """A real-money trade of a stopped algorithm that may still be at Angel, whatever day it is from: the one its last
    status showed, or one an earlier run held that no later run knew of. Not once its sale is on record or its
    contract has expired. For what cannot be taken back (removing the algorithm); open_on_record is today's."""
    today = (now or now_ist()).date()
    snap = db.kv_get(snapshot_key(algo_id), None)
    snap = snap if isinstance(snap, dict) else {}
    pos = snap.get("position")
    kept = (db.kv_get(K_TRADES, None) or {}).get(algo_id) or {}
    for trade, mode in ((pos, (snap.get("engine") or {}).get("mode")),
                        *((t, t.get("mode")) for t in (kept.get("held"), kept.get("lost")) if isinstance(t, dict))):
        if isinstance(trade, dict) and mode != "paper" and not _sale_booked(db, algo_id, trade) and not _expired(trade, today):
            return trade
    return None


def wait_for_sale(db, algo_id: str) -> dict | None:
    """After a stop: None once the sale is booked (or there was no trade), else the trade still on record."""
    deadline = time.monotonic() + SALE_WAIT_SEC
    while True:
        pos = open_on_record(db, algo_id)
        if pos is None or time.monotonic() >= deadline:
            return pos
        time.sleep(0.25)


def left_open_text(pos: dict, real: bool) -> str:
    """What to do about a trade whose program has gone, in the words every screen and alert uses."""
    what = f"No sale of {pos.get('tsym') or 'the trade'} ({pos.get('qty') or '?'} qty) is on record"
    if not real:
        return f"{what}. {ON_PAPER} With real money it might still be open with nothing managing it: find out why first."
    return (f"{what}, so it may still be open with nothing managing it. {APP} now: if the position is there, square it "
            f"off, and cancel any stop order left for it.")


def after_stop(db, algo_id: str, res: dict) -> dict:
    """The answer to a stop, with what the program left behind: stopped is not sold. ``open_trade`` is the contract it
    held with no sale on record, and ``detail`` then says what to do about it."""
    if not res.get("ok"):
        return res
    try:
        left = wait_for_sale(db, algo_id)
    except Exception as e:      # it is down whatever the records say
        log.warning("whether %s sold before it stopped could not be read: %s", algo_id, e)
        return {**res, "open_trade": None}
    if left is None:
        return {**res, "open_trade": None}
    how = "It did not finish stopping in time and was cut off." if res.get("cut_off") else "Stopped."
    return {**res, "open_trade": left.get("tsym") or "a trade", "detail": f"{how} {left_open_text(left, left['real'])}"}


def forgotten_text(lost: dict, shown: dict | None, now: datetime, paper_run: bool = False) -> str:
    """``lost``: the last run's trade. ``shown``: the one the program shows now, if any, on paper or not."""
    opened = str(lost.get("opened_ts") or "")
    when = "" if opened[:10] == now.date().isoformat() else f" on {datetime.fromisoformat(opened[:10]):%-d %b}"
    what = f"{lost.get('tsym')} ({lost.get('qty')} qty)"
    qty = (shown or {}).get("qty")
    said = (f"it started again and says it holds nothing, but its last run held {what}{when} and no sale of that is on record."
            if shown is None else
            f"it started again and now shows {shown.get('tsym')} ({qty} qty) opened at {str(shown.get('opened_ts'))[11:16]}, "
            f"but no sale of its last run's trade, {what}{when}, is on record.")
    if lost.get("mode") == "paper":
        return (f"{said} {ON_PAPER} With real money that would be an open trade with nothing managing it, and it could buy "
                f"again: find out why first.")
    if paper_run:
        return (f"{said} That was real money and this run is on paper, so it does not look after it. {APP} now: if the "
                f"position is there, square it off, and cancel any stop order left for it.")
    if shown is None:
        return (f"{said} It may have forgotten an open trade, and it can buy again. {APP} now: if the position is there, "
                f"press Stop here first so that it buys nothing, then sell the position there and cancel any stop order "
                f"left for it.")
    return (f"{said} {APP} now: if there is more than {qty} qty there, it has bought twice and looks after only one. Then "
            f"press Stop, sell what is left there and cancel any stop order left for it.")


def _who(algo: dict) -> str:
    return f"{algo['name']}{' (real money)' if algo['live'] else ' (paper)' if algo.get('paper') else ''}"


class TradeWatch:
    """One pass every few seconds, from the notifier's loop."""

    def __init__(self, db, fleet, sender, clock=time.monotonic, line_said=None):
        self.db = db
        self.fleet = fleet
        self.sender = sender           # (title, text, kind, level)
        self.line_said = line_said     # (algo, kinds of app/notify.py) -> whether the program's own line went out
        self.clock = clock
        self._since: dict[tuple[str, str], float] = {}            # (algo, condition) -> when it was first seen
        self._price: dict[str, tuple[object, float]] = {}         # algo -> (last price, when it last changed)
        self._errors: dict[str, list[float]] = {}                 # algo -> when requests failed during this trade
        self._logged_out: dict[str, tuple[float, str]] = {}       # algo -> (when its login was lost, what it said)
        self._flat: dict[str, dict] = {}                          # algo -> its balance while it holds nothing
        self._missing: dict[str, str] = {}                        # algo -> the lost trade its timer runs for
        self._kept: dict | None = None                            # what is open, while it cannot be saved
        self._cursor: int | None = None
        self._sent = 0

    # ── saying it, once ──────────────────────────────────────────────────────
    def _open(self) -> dict:
        return dict(self.db.kv_get(K_OPEN, None) or {}) if self._kept is None else dict(self._kept)

    def _keep(self, known: dict) -> None:
        """An alert goes out, once, even when that it did cannot be saved (a full disk): it is remembered until it can."""
        self._kept = known
        with contextlib.suppress(*late.FAILED), late.trying(self.db):
            self.db.kv_set(K_OPEN, known)
            self._kept = None

    def _said_of(self, algo_id: str, kind: str) -> str | None:
        """What the open alert of this kind is about, if there is one."""
        return (self._open().get(f"{algo_id}|{kind}") or {}).get("about")

    def _raise(self, algo: dict, kind: str, about: str, text: str, level: str) -> None:
        """Say something once per ``about`` (a trade, a run or a day), and remember it over an API restart."""
        key, known = f"{algo['id']}|{kind}", self._open()
        if (known.get(key) or {}).get("about") == about:
            return
        if kind in LINE_KIND and self.line_said is not None and self.line_said(algo["id"], LINE_KIND[kind]):
            return                                  # the program said it itself, and that went out
        known[key] = {"about": about, "ts": now_ist().isoformat(timespec="seconds"), "level": level}
        self._keep(known)
        text = f"{_who(algo)}: {text}"
        late.event(self.db, level, f"{TITLES[kind]} · {text}", source="api", algo_id=algo["id"])
        self.sender(TITLES[kind], text, kind, level)
        self._sent += 1

    def has_said(self, algo_id: str, line_kind: str) -> bool:
        """Whether an alert of this watch already tells what a program's line of that kind (app/notify.py) says."""
        return any(self._said_of(algo_id, kind) is not None for kind, line in LINE_KIND.items() if line == line_kind)

    def _clear(self, algo: dict, kind: str, text: str | None = None) -> None:
        """What was said no longer holds. ``text``: worth telling the phone too, not only the reminders."""
        key, known = f"{algo['id']}|{kind}", self._open()
        if key not in known:
            return
        del known[key]
        self._keep(known)
        with contextlib.suppress(*late.FAILED), late.trying(self.db):
            escalation.resolve(self.db, kind, algo["name"])
        if text:
            text = f"{_who(algo)}: {text}"
            late.event(self.db, "ok", text, source="api", algo_id=algo["id"])
            self.sender(TITLES["over"], text, f"{kind}_over", "info")
            self._sent += 1

    def _lasting(self, algo_id: str, condition: str, holds: bool, after: float) -> bool:
        """Whether a condition has held for ``after`` seconds without a break."""
        key = (algo_id, condition)
        if not holds:
            self._since.pop(key, None)
            return False
        return self.clock() - self._since.setdefault(key, self.clock()) >= after

    # ── one pass ─────────────────────────────────────────────────────────────
    def tick(self, now: datetime | None = None) -> int:
        """Returns how many alerts were sent."""
        now = (now or now_ist()).replace(tzinfo=None)
        self._sent = 0
        if self._kept is not None:
            self._keep(self._kept)
        lines = self._new_lines()
        algos = self.db.algos()
        names = {a["id"]: a.get("name") or a["id"] for a in algos}
        armed = {a["id"] for a in algos if a.get("enabled")}
        trading = self._market_open(now)
        for algo_id, sup in self.fleet.all().items():
            snap = self.db.kv_get(snapshot_key(algo_id), None)
            snap = snap if isinstance(snap, dict) else {}
            today = str(snap.get("ts") or "")[:10] == now.date().isoformat()
            last = snap.get("position") if isinstance(snap.get("position"), dict) else None
            pos = last if today else None
            st = sup.state
            mode = st.mode if st.running else (snap.get("engine") or {}).get("mode")
            algo = {"id": algo_id, "name": names.get(algo_id, algo_id), "pid": getattr(st, "pid", None),
                    "live": mode == "live", "paper": mode == "paper"}
            lost = self._follow_trade(algo, snap)
            if not st.running and lost is not None and last is None:
                # The last status is that of a run which did not know of this trade: no word on it.
                unsaid = lost["opened_ts"][:10] == now.date().isoformat() and self._said_of(algo_id, "forgotten") != _about(lost)
                last, pos = lost, lost if unsaid else None
            about = _about(pos)
            if not st.running:
                if last is not None and _sale_booked(self.db, algo_id, last):
                    last = pos = None
                self._stopped(algo, snap, pos, about, sold=last is None, lost=lost,
                              coming_back=algo_id in armed and sup.restart_due())
                continue
            age = _seconds_old(snap.get("ts"), now)
            mine = (snap.get("engine") or {}).get("pid") == algo["pid"]
            fresh = mine and age is not None and age <= FRESH_SEC
            self._running(algo, snap, pos, about, mine, fresh, now, trading, lost)
            self._said(algo, pos if mine else None, about, lines.get(algo_id, []), now)
        return self._sent

    def _market_open(self, now: datetime) -> bool:
        if in_special_session(now, special_sessions.load(self.db)):
            return True
        return (is_trading_day(now.date(), {h["day"] for h in self.db.holidays()})
                and (9, 15) <= (now.hour, now.minute) < (15, 30))

    def _new_lines(self) -> dict[str, list[dict]]:
        """What programs have printed since the last pass, oldest first. Nothing from before the first one."""
        if self._cursor is None:
            self._cursor = max((e["id"] for e in self.db.events(limit=1)), default=0)
            return {}
        rows = self.db.events(limit=500, after_id=self._cursor)
        if rows:
            self._cursor = max(e["id"] for e in rows)
        out: dict[str, list[dict]] = {}
        for e in reversed(rows):
            if e.get("source") == "program":
                out.setdefault(e.get("algo_id") or "", []).append(e)
        return out

    def _follow_trade(self, algo: dict, snap: dict) -> dict | None:
        """The trade an earlier run held that no later one has shown, while no sale of it is on record (F4, F7).

        Kept in the database, because the program and the desk go down together when the server does. A run that says
        it is flat about its own trade is believed: it sold it."""
        aid, pid, mode = algo["id"], (snap.get("engine") or {}).get("pid"), (snap.get("engine") or {}).get("mode")
        shown = snap.get("position") if isinstance(snap.get("position"), dict) else None
        every = dict(self.db.kv_get(K_TRADES, None) or {})
        was = every.get(aid) or {}
        held, lost = was.get("held"), was.get("lost")
        if (held and held["pid"] != pid and not (shown and _same_trade(held, shown)) and not _sale_booked(self.db, aid, held)
                and (held["mode"] == "live" or mode != "live")):    # a paper trade is no position of a real-money run
            lost = held
        if shown:
            held = {"pid": pid, "mode": mode, "opened_ts": str(shown.get("opened_ts") or ""),
                    **{k: shown.get(k) for k in ("tsym", "qty", "strike", "side")}}
        elif snap:
            held = None
        if lost:
            back = bool(shown) and _same_trade(lost, shown)
            if back or _sale_booked(self.db, aid, lost):
                if self._said_of(aid, "forgotten") == _about(lost):
                    self._clear(algo, "forgotten", f"its status shows {lost['tsym']} again." if back
                                else f"the sale of {lost['tsym']} is on record now.")
                lost = None
        if (held, lost) != (was.get("held"), was.get("lost")):
            with contextlib.suppress(*late.FAILED), late.trying(self.db):       # tried again at every pass
                self.db.kv_set(K_TRADES, {**every, aid: {"held": held, "lost": lost}})
        if self._missing.get(aid) != _about(lost):
            self._missing[aid] = _about(lost)
            self._since.pop((aid, "forgotten"), None)
        return lost

    # ── a program that has stopped ───────────────────────────────────────────
    def _stopped(self, algo: dict, snap: dict, pos: dict | None, about: str, sold: bool, lost: dict | None = None,
                 coming_back: bool = False) -> None:
        """``pos``: a trade of today with no sale on record. ``sold``: its last trade, of any day, has one. ``lost``:
        an earlier run's trade that its last run did not know of. ``coming_back``: it crashed, that alert has gone
        out, and the scheduler starts it again within the minute. "Square it off in the app" would then reach the
        operator just as the program takes the trade up again."""
        for kept in (self._price, self._errors, self._flat, self._logged_out):
            kept.pop(algo["id"], None)
        for kind in ("no_price", "no_stop", "login", "api_errors"):       # said of a program that ran
            self._since.pop((algo["id"], kind), None)
            self._clear(algo, kind)
        # A paper book of shares stays open when its program is stopped: that is how it works, and nothing is at Angel.
        kept_on_paper = _is_book(pos) and pos.get("mode") != "live" and algo["paper"] and lost is None
        if self._lasting(algo["id"], "unmanaged", pos is not None and not kept_on_paper, UNMANAGED_SEC):
            if coming_back:
                return
            seen = str(snap.get("ts") or "")[11:19]
            # A trade an earlier run left behind keeps that run's mode: a paper run can follow a real-money one.
            real = (pos.get("mode") or ("paper" if algo["paper"] else "live")) != "paper"
            said, money = left_open_text(pos, real), real
            if lost and lost is not pos:
                money = lost["mode"] != "paper"
                said += (f" The same goes for {lost['tsym']} ({lost['qty']} qty), opened before it." if money == real
                         else f" Before that it held a trade with real money. {left_open_text(lost, money)}")
            self._raise({**algo, "live": real or money, "paper": not (real or money)}, "unmanaged", about,
                        f"the program is not running (last heard from at {seen}). {said}",
                        "critical" if real or money else "warn")
        elif sold:
            self._clear(algo, "unmanaged", "the sale of the trade that was left open is on record now.")

    # ── a program that is running ────────────────────────────────────────────
    def _running(self, algo: dict, snap: dict, pos: dict | None, about: str, mine: bool, fresh: bool,
                 now: datetime, trading: bool, lost: dict | None) -> None:
        aid = algo["id"]
        self._since.pop((aid, "unmanaged"), None)
        if not mine:
            # Started, and no status from this run yet: what is on file is the last run's.
            if pos is not None and algo["live"] and (snap.get("engine") or {}).get("mode") == "live":
                self._raise(algo, "resumed", f"{about}|{algo['pid']}",
                            f"it is starting again with {pos.get('tsym')} ({pos.get('qty')} qty) open; its last status was "
                            f"at {str(snap.get('ts'))[11:19]}. Check in the Angel One app that the position and its stop "
                            f"order are there, and that this card shows the trade again.", "warn")
            return
        if not fresh:
            return                                  # gone quiet: "no data" speaks for it
        self._clear(algo, "resumed")
        if lost is None:
            self._clear(algo, "unmanaged", f"it is running again and its status shows {pos.get('tsym')} held." if pos
                        else "it is running again, and no trade is missing from its record.")
        elif self._lasting(aid, "forgotten", True, UNMANAGED_SEC):
            real, today = lost["mode"] == "live", lost["opened_ts"][:10] == now.date().isoformat()
            self._raise({**algo, "live": real, "paper": lost["mode"] == "paper"}, "forgotten", _about(lost),
                        forgotten_text(lost, pos, now, algo["paper"]), "critical" if real and today else "warn")
            self._clear(algo, "unmanaged")          # of the same trade: this says more
        self._balance(algo, snap, pos, now, trading)
        if pos is None:
            for kind in ("no_price", "no_stop", "api_errors"):
                self._clear(algo, kind)
            # The trade it could not sell is gone. The login may still be: said again as a warning, once.
            if (self._open().get(f"{aid}|login") or {}).get("level") == "critical":
                self._clear(algo, "login")
            self._price.pop(aid, None)
            self._errors.pop(aid, None)
        level = "critical" if algo["live"] else "warn"
        tsym = (pos or {}).get("tsym") or "the open trade"

        price = (pos or {}).get("live_premium")
        seen, since = self._price.get(aid, (None, self.clock()))
        if pos is not None and (price != seen or not trading):      # before the open every price stands still
            since = self.clock()
            self._price[aid] = (price, since)
        missing = self._lasting(aid, "no_price", trading and pos is not None and price is None, NO_PRICE_SEC)
        still = FROZEN_BOOK_SEC if _is_book(pos) else FROZEN_SEC
        frozen = bool(trading and pos is not None and price is not None and self.clock() - since >= still)
        if missing or frozen:
            what = (f"no price for {tsym} for {NO_PRICE_SEC:.0f} seconds" if missing
                    else f"the price of {tsym} has not moved from {price} for {still / 60:.0f} minutes")
            do = ON_PAPER if algo["paper"] else f"{APP} and watch the trade there; sell it there if you must."
            self._raise(algo, "no_price", about, f"{what}. The program's own exits, the 15:10 one included, wait for a "
                                                 f"price. {do}", level)
        if self._lasting(aid, "price_back", pos is not None and price is not None and not frozen, STEADY_SEC):
            self._clear(algo, "no_price", f"the price of {tsym} is being read again.")

        bare = pos is not None and algo["live"] and pos.get("exchange_stop") is False
        if self._lasting(aid, "no_stop", trading and bare, NO_STOP_SEC):
            self._raise(algo, "no_stop", about, f"{tsym} has had no stop order at the exchange for {NO_STOP_SEC:.0f} seconds. "
                                                f"If the program or this server stops now, nothing sells it. {APP} and "
                                                f"check its order book.", level)
        if self._lasting(aid, "stop_back", pos is not None and bool(pos.get("exchange_stop")), STEADY_SEC):
            self._clear(algo, "no_stop", f"a stop order for {tsym} is resting at the exchange again.")

    def _balance(self, algo: dict, snap: dict, pos: dict | None, now: datetime, trading: bool) -> None:
        """A balance that moves while the program holds nothing: money in or out, or a trade made by hand (F17)."""
        acct = snap.get("account") or {}
        money = acct.get("money") or {}
        value, source = money.get("balance"), money.get("source")
        if value is None:
            value, source = acct.get("equity"), "equity"
        rec = self._flat.get(algo["id"])
        if pos is not None or not algo["live"] or not trading or not value:
            self._flat.pop(algo["id"], None)
            return
        if rec is None or rec["pid"] != algo["pid"] or rec["source"] != source:
            self._flat[algo["id"]] = {"pid": algo["pid"], "source": source, "since": self.clock(), "base": None}
            return
        if self.clock() - rec["since"] < SETTLE_SEC:
            return
        if rec["base"] is None:
            rec["base"] = value
            return
        moved = value - rec["base"]
        far = abs(moved) >= max(MOVED_RS, MOVED_SHARE * abs(rec["base"]))
        if self._lasting(algo["id"], "balance", far, MOVED_SEC):
            rec["base"] = value
            self._since.pop((algo["id"], "balance"), None)
            self._raise(algo, "balance", now.date().isoformat(),
                        f"the balance moved by Rs {moved:+,.2f} while the program says it holds nothing. If you did not pay "
                        f"money in or out or trade by hand, look in the Angel One app for a position the program does not "
                        f"know of. Its loss limits, drawdown halt and lot size count the change as its own.", "warn")

    # ── what it said ─────────────────────────────────────────────────────────
    def _said(self, algo: dict, pos: dict | None, about: str, lines: list[dict], now: datetime) -> None:
        """Its own journal lines: a dead login, failing requests."""
        if not algo["live"]:
            return
        aid, holding = algo["id"], pos is not None
        for e in lines:
            kind, said = str(e.get("type") or ""), str(e.get("message") or "")[:200]
            if kind == "broker.session":
                self._logged_out.setdefault(aid, (self.clock(), said))
            elif kind == "broker.connected" and _LOGGED_IN.search(said):
                self._logged_out.pop(aid, None)
                self._clear(algo, "login", "it is logged in to Angel again.")
            elif kind in ("broker.timeout", "broker.error") and holding:
                recent = [t for t in self._errors.get(aid, []) if self.clock() - t < ERRORS_WITHIN_SEC] + [self.clock()]
                self._errors[aid] = recent
                if len(recent) >= ERRORS:
                    self._raise(algo, "api_errors", about, f"{len(recent)} requests to Angel failed in {ERRORS_WITHIN_SEC / 60:.0f} "
                                                           f"minutes while it holds {pos.get('tsym')}. Its stop is checked late "
                                                           f"while it waits. Watch the trade in the Angel One app.\n{said}", "warn")
        lost = self._logged_out.get(aid)
        if lost and self.clock() - lost[0] >= LOGIN_SEC:
            if holding:
                self._raise(algo, "login", about, f"Angel has ended or refused its login while it holds {pos.get('tsym')}. It "
                                                  f"cannot sell until it is logged in again. {APP} and be ready to sell "
                                                  f"there.\n{lost[1]}", "critical")
            else:
                self._raise(algo, "login", now.date().isoformat(),
                            f"Angel has ended or refused its login. It holds nothing; it cannot trade until it is "
                            f"logged in again.\n{lost[1]}", "warn")
