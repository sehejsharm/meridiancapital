"""Is an open trade being looked after? What the desk can see for itself, said while it can still be acted on.

The program holds the trade. The desk cannot sell for it, and does not ask Angel while one runs (a second
login would end the program's). What it can do is notice, from what the program writes, that a trade has lost
something it depends on, and send someone to the Angel One app (docs/RISK_REGISTER.md, F2 to F17):

* ``unmanaged``   the program has stopped, for whatever reason, and no sale is on record;
* ``resumed``     a program is starting again with its last run's trade still open;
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

import re
import time
from datetime import datetime

from app import escalation, special_sessions
from engine.clock import now_ist
from shared.db import snapshot_key
from shared.market_calendar import in_special_session, is_trading_day

UNMANAGED_SEC = 20.0      # the scheduler restarts a crash within 15 s, and a sale is booked within 2 or 3
NO_PRICE_SEC = 30.0
FROZEN_SEC = 180.0        # the same price to the paisa for this long is a dead feed, not a quiet option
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

TITLES = {
    "unmanaged": "TRADE LEFT OPEN", "resumed": "Started again with a trade open", "no_price": "NO PRICE for the open trade",
    "no_stop": "NO STOP AT THE EXCHANGE", "login": "ANGEL LOGIN LOST", "api_errors": "Angel is not answering",
    "mismatch": "POSITION MISMATCH", "wrong_ip": "WRONG SERVER ADDRESS", "balance": "Balance moved with no trade",
    "over": "Back to normal",
}
APP = "Open the Angel One app"
# Not the word "connected" alone: that is also said of the price stream.
_LOGGED_IN = re.compile(r"\blogged (?:back )?in\b|\b(?:re-?)?login (?:ok|successful|succeeded)\b|\bsession (?:ok|ready|renewed)\b",
                        re.I)


def is_watch_line(message: str) -> bool:
    """A journal line this module wrote (the alert centre lists the alert itself instead)."""
    return str(message or "").startswith(tuple(f"{t} · " for t in TITLES.values()))


def _seconds_old(ts, now: datetime) -> float | None:
    try:
        return (now - datetime.fromisoformat(str(ts)[:19])).total_seconds()
    except (TypeError, ValueError):
        return None


def _sale_booked(db, algo_id: str, pos: dict) -> bool:
    """Whether the trade log has the sale of this very trade: same contract, entered in the same minute."""
    opened = str(pos.get("opened_ts") or "").replace(" ", "T")[:16]
    return any(t.get("exit_ts") and t.get("strike") == pos.get("strike") and (t.get("side") or "") == (pos.get("side") or "")
               and str(t.get("entry_ts") or "").replace(" ", "T")[:16] == opened
               for t in db.trades(limit=10, algo_id=algo_id))


def open_on_record(db, algo_id: str, now: datetime | None = None) -> dict | None:
    """The trade a stopped algorithm's last status of today still shows, when no sale of it was booked."""
    now = (now or now_ist()).replace(tzinfo=None)
    snap = db.kv_get(snapshot_key(algo_id), None)
    if not isinstance(snap, dict) or str(snap.get("ts") or "")[:10] != now.date().isoformat():
        return None
    pos = snap.get("position")
    return pos if isinstance(pos, dict) and not _sale_booked(db, algo_id, pos) else None


def wait_for_sale(db, algo_id: str) -> dict | None:
    """After a stop: None once the sale is booked (or there was no trade), else the trade still on record."""
    deadline = time.monotonic() + SALE_WAIT_SEC
    while True:
        pos = open_on_record(db, algo_id)
        if pos is None or time.monotonic() >= deadline:
            return pos
        time.sleep(0.25)


def left_open_text(pos: dict) -> str:
    """What to do about a trade whose program has gone, in the words every screen and alert uses."""
    return (f"No sale of {pos.get('tsym') or 'the trade'} ({pos.get('qty') or '?'} qty) is on record, so it may still "
            f"be open with nothing managing it. {APP} now: if the position is there, square it off, and cancel any "
            f"stop order left for it.")


class TradeWatch:
    """One pass every few seconds, from the notifier's loop."""

    def __init__(self, db, fleet, sender, clock=time.monotonic):
        self.db = db
        self.fleet = fleet
        self.sender = sender           # (title, text, kind, level)
        self.clock = clock
        self._since: dict[tuple[str, str], float] = {}            # (algo, condition) -> when it was first seen
        self._price: dict[str, tuple[object, float]] = {}         # algo -> (last price, when it last changed)
        self._errors: dict[str, list[float]] = {}                 # algo -> when requests failed during this trade
        self._logged_out: dict[str, tuple[float, str]] = {}       # algo -> (when its login was lost, what it said)
        self._flat: dict[str, dict] = {}                          # algo -> its balance while it holds nothing
        self._cursor: int | None = None
        self._sent = 0

    # ── saying it, once ──────────────────────────────────────────────────────
    def _open(self) -> dict:
        return dict(self.db.kv_get(K_OPEN, None) or {})

    def _raise(self, algo: dict, kind: str, about: str, text: str, level: str) -> None:
        """Say something once per ``about`` (a trade, a run or a day), and remember it over an API restart."""
        key, known = f"{algo['id']}|{kind}", self._open()
        if (known.get(key) or {}).get("about") == about:
            return
        known[key] = {"about": about, "ts": now_ist().isoformat(timespec="seconds"), "level": level}
        self.db.kv_set(K_OPEN, known)
        text = f"{algo['name']}{' (real money)' if algo['live'] else ''}: {text}"
        self.db.add_event(level, f"{TITLES[kind]} · {text}", source="api", algo_id=algo["id"])
        self.sender(TITLES[kind], text, kind, level)
        self._sent += 1

    def _clear(self, algo: dict, kind: str, text: str | None = None) -> None:
        """What was said no longer holds. ``text``: worth telling the phone too, not only the reminders."""
        key, known = f"{algo['id']}|{kind}", self._open()
        if key not in known:
            return
        del known[key]
        self.db.kv_set(K_OPEN, known)
        escalation.resolve(self.db, kind, algo["name"])
        if text:
            text = f"{algo['name']}{' (real money)' if algo['live'] else ''}: {text}"
            self.db.add_event("ok", text, source="api", algo_id=algo["id"])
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
        lines = self._new_lines()
        names = {a["id"]: a.get("name") or a["id"] for a in self.db.algos()}
        trading = self._market_open(now)
        for algo_id, sup in self.fleet.all().items():
            snap = self.db.kv_get(snapshot_key(algo_id), None)
            snap = snap if isinstance(snap, dict) else {}
            today = str(snap.get("ts") or "")[:10] == now.date().isoformat()
            last = snap.get("position") if isinstance(snap.get("position"), dict) else None
            pos = last if today else None
            st = sup.state
            algo = {"id": algo_id, "name": names.get(algo_id, algo_id), "pid": getattr(st, "pid", None),
                    "live": (st.mode if st.running else (snap.get("engine") or {}).get("mode")) == "live"}
            about = f"{pos.get('opened_ts')}|{pos.get('tsym')}" if pos else ""
            if not st.running:
                if last is not None and _sale_booked(self.db, algo_id, last):
                    last = pos = None
                self._stopped(algo, snap, pos, about, sold=last is None)
                # A program that refuses to start says why and is gone before this pass.
                self._mismatches({**algo, "live": st.mode == "live"}, about, lines.get(algo_id, []), now)
                continue
            age = _seconds_old(snap.get("ts"), now)
            mine = (snap.get("engine") or {}).get("pid") == algo["pid"]
            fresh = mine and age is not None and age <= FRESH_SEC
            self._running(algo, snap, pos, about, mine, fresh, now, trading)
            self._said(algo, pos if mine else None, about, lines.get(algo_id, []), now)
            self._mismatches(algo, about, lines.get(algo_id, []), now)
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

    # ── a program that has stopped ───────────────────────────────────────────
    def _stopped(self, algo: dict, snap: dict, pos: dict | None, about: str, sold: bool) -> None:
        """``pos``: a trade of today with no sale on record. ``sold``: its last trade, of any day, has one."""
        for kept in (self._price, self._errors, self._flat, self._logged_out):
            kept.pop(algo["id"], None)
        for kind in ("no_price", "no_stop", "login", "api_errors"):       # said of a program that ran
            self._since.pop((algo["id"], kind), None)
            self._clear(algo, kind)
        if self._lasting(algo["id"], "unmanaged", pos is not None, UNMANAGED_SEC):
            seen = str(snap.get("ts") or "")[11:19]
            self._raise(algo, "unmanaged", about, f"the program is not running (last heard from at {seen}). "
                                                  f"{left_open_text(pos)}", "critical" if algo["live"] else "warn")
        elif sold:
            self._clear(algo, "unmanaged", "the sale of the trade that was left open is on record now.")

    # ── a program that is running ────────────────────────────────────────────
    def _running(self, algo: dict, snap: dict, pos: dict | None, about: str, mine: bool, fresh: bool,
                 now: datetime, trading: bool) -> None:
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
        self._clear(algo, "unmanaged", f"it is running again and its status shows {pos.get('tsym')} held." if pos
                    else "it is running again and its status shows no position.")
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
        if pos is not None and price != seen:
            since = self.clock()
            self._price[aid] = (price, since)
        missing = self._lasting(aid, "no_price", trading and pos is not None and price is None, NO_PRICE_SEC)
        frozen = bool(trading and pos is not None and price is not None and self.clock() - since >= FROZEN_SEC)
        if missing or frozen:
            what = (f"no price for {tsym} for {NO_PRICE_SEC:.0f} seconds" if missing
                    else f"the price of {tsym} has not moved from {price} for {FROZEN_SEC / 60:.0f} minutes")
            self._raise(algo, "no_price", about, f"{what}. The program's own exits, the 15:10 one included, wait for a "
                                                 f"price. {APP} and watch the trade there; sell it there if you must.", level)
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

    def _mismatches(self, algo: dict, about: str, lines: list[dict], now: datetime) -> None:
        """What a real-money program says does not match: this server's address, or Angel's position."""
        for e in lines if algo["live"] else ():
            said = str(e.get("message") or "")[:200]
            if e.get("type") != "risk.mismatch":
                continue
            if "IP MISMATCH" in said:
                self._raise(algo, "wrong_ip", now.date().isoformat(),
                            f"it says Angel will refuse its orders, because this server's address is not the one "
                            f"registered with Angel. What to do: docs/RUNBOOK.md, section 18.\n{said}", "critical")
            else:
                self._raise(algo, "mismatch", f"{about}|{now:%Y-%m-%dT%H}",
                            f"it reports that Angel's position and its own record differ. It may have bought or sold "
                            f"twice. {APP}: the position there is the true one.\n{said}", "critical")
