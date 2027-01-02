"""Alerts to the operator's phone: entries, exits, kill switches, crashes, automation, holidays.

Everything here was already in the journal; nothing reached the operator unless
the desk was open in front of them. The notifier follows the journal (as the
live feed does), recognises the moments worth interrupting someone for, and
sends each once through whichever channels are configured:

* **Telegram** — ``MERIDIAN_TELEGRAM_BOT_TOKEN`` and ``MERIDIAN_TELEGRAM_CHAT_ID``
  (a bot from @BotFather; push notifications on the phone, free).
* **Webhook** — ``MERIDIAN_ALERT_WEBHOOK``: a JSON POST ``{"title", "text",
  "kind", "level", "ts"}`` for anything else — a WhatsApp or email bridge
  (Make, Zapier, n8n, a Twilio function) takes it from there.

A critical alert stays open until it is acknowledged: it is repeated, then escalated
to a second channel if one is set (app/escalation.py).

With neither set it does nothing: no message leaves the server unless the
operator configured where it goes. Secrets are read from the environment only
and never logged. A channel that does not take an alert is tried again until it
does (app/outbox.py); it never holds up the desk, let alone an engine.
"""

from __future__ import annotations

import asyncio
import contextlib
import json
import os
import re
import threading
import time
import urllib.request
from datetime import datetime, timedelta
from pathlib import Path

from app import escalation, late, outbox, trade_watch, webpush
from app.config import settings
from engine.clock import now_ist
from shared.event_types import normalise
from shared.market_calendar import year_without_list

POLL_SECONDS = 5.0
LINES_PER_PASS = 5000       # journal lines read in one pass
NO_DATA_SEC = 30.0          # a program writes its status every 5 s
NO_DATA_GRACE_SEC = 90.0    # a program just started is still logging in
SENT_KEY = "notify:sent"
CURSOR_KEY = "notify:last_event_id"
TIMEOUT_SEC = 8.0

# (kind, level, pattern) over journal lines. Lines from the desk itself are
# matched separately (crashes, automation) so a program cannot fake them.
RULES: list[tuple[str, str, re.Pattern]] = [
    # An exit by a stop (the program's own or the resting order at the exchange) before any other exit.
    ("stop_hit", "warn", re.compile(r"\bEXIT (STOP|SL|SL@EXCH)\s+(CE|PE)\b")),
    ("entry", "info", re.compile(r"\bENTER BUY\b|\bENTER\b.*\b(CE|PE)\b")),
    ("added", "info", re.compile(r"\bADDED \d+ lots?\b.*\bto \S+")),      # more lots of the open trade (v25)
    ("exit", "info", re.compile(r"\bEXIT (?!ORDER|ORDERS|COULD)\S+\s+(CE|PE)\b")),
    ("kill_daily", "critical", re.compile(r"\bDAILY KILL\b")),
    ("kill_weekly", "critical", re.compile(r"\bWEEKLY KILL\b")),
    ("kill_streak", "warn", re.compile(r"losses in a row — (pausing|sitting out)")),
    ("kill_drawdown", "critical", re.compile(r"\bMAX DRAWDOWN\b.*breached")),
    ("profit_lock", "info", re.compile(r"\bPROFIT LOCK\b")),
    ("exit_failed", "critical", re.compile(r"EXIT COULD NOT BE PLACED|IS STILL OPEN — square it off|"
                                           r"\bSTOP EXIT (?:FAILED|ERROR)\b")),
    # Trouble with an open trade. Each of these used to be a line in the journal that nobody was told about.
    ("no_price", "critical", re.compile(r"\bNO PRICE from\b")),
    ("price_back", "info", re.compile(r"\bthe price of \S+ is readable again\b")),
    ("login_lost", "critical", re.compile(r"\bLOGIN LOST\b|\bCANNOT LOG IN TO ANGEL\b")),
    ("login_back", "info", re.compile(r"\blogged in to Angel again\b")),
    ("unprotected", "critical", re.compile(r"\bNO STOP IS RESTING AT\b|\bno stop could be left\b|^\S*\s*SERVER STOPPING with\b")),
    ("holding", "critical", re.compile(r"\bSTILL SHOWS -?\d+ of\b|\bBUY IT BACK\b|\b(?:ENTRY|P&L) UNVERIFIED\b|"
                                       r"\bcannot confirm what is held\b|\bNOT A MULTIPLE OF LOT\b|"
                                       r"\bORDERS? MAY STILL BE RESTING\b|\bMISMATCH: Angel\b|\bMISMATCH: the earlier order\b")),
    ("untracked", "warn", re.compile(r"\bUNTRACKED\b.*\bthe bot does NOT manage it|\bCLOSED OUTSIDE THE BOT\b")),
    ("state_file", "critical", re.compile(r"\bSTATE FILE COULD NOT BE\b")),
    ("ip_changed", "critical", re.compile(r"\bIP MISMATCH\b")),
]
# What a program says again and again while it lasts: sent once, then left to the reminders (app/escalation.py)
# until it ends or this long has passed.
REPEATED = frozenset({"unprotected", "no_price", "login_lost", "holding", "untracked", "state_file", "ip_changed"})
REPEAT_SEC = 1800.0
# The line that ends one of them: sent only when its alert went out.
ENDS = {"price_back": "no_price", "login_back": "login_lost"}
CRASH = re.compile(r"^engine stopped \(pid \d+, exit (-?\d+|unknown)\)")
AUTOMATION = re.compile(r"^auto start/stop (ARMED|DISARMED) by")
TITLES = {
    "entry": "Trade entered", "added": "More lots bought", "exit": "Trade exited", "kill_daily": "Daily kill switch",
    "kill_weekly": "Weekly kill switch", "kill_streak": "Losing-streak halt",
    "kill_drawdown": "Drawdown halt", "profit_lock": "Profit lock", "exit_failed": "EXIT FAILED", "stop_hit": "Stop hit",
    "unprotected": "OPEN TRADE WITHOUT A WATCH", "no_price": "NO PRICE for the open trade", "price_back": "Price back",
    "login_lost": "ANGEL LOGIN LOST", "login_back": "Logged in to Angel again",
    "holding": "CHECK THE POSITION IN ANGEL", "untracked": "A trade the program did not make",
    "state_file": "STATE FILE PROBLEM", "ip_changed": "SERVER ADDRESS CHANGED",
    "no_data": "NO DATA from the program", "data_back": "Data back",
    "cut_off": "CUT OFF WHILE STOPPING", "crash": "Engine crashed", "crash_loop": "CRASH LOOP", "automation": "Automation",
    "not_running": "NOT RUNNING", "ended": "Engine ended, reason unknown",
    "holiday": "NSE holiday ahead", "test": "Test alert",
    "cannot_save": "THE SERVER CANNOT SAVE ANYTHING", "can_save": "The server can save again",
    "db_damaged": "THE DATABASE IS DAMAGED",
    "disk_full": "THE SERVER'S DISK IS FULL", "disk_ok": "The server's disk has room again",
    # Sent by the desk's housekeeping (app/upkeep.py), not read from the journal.
    "close_check": "After-close check", "weekly": "Week in review", "machine": "Server needs attention",
    "backups": "Backups need attention", "restore_test": "Restore test",
    "restarted": "The desk's service restarted",
}


def channels() -> dict:
    token = os.environ.get("MERIDIAN_TELEGRAM_BOT_TOKEN", "").strip()
    chat = os.environ.get("MERIDIAN_TELEGRAM_CHAT_ID", "").strip()
    hook = os.environ.get("MERIDIAN_ALERT_WEBHOOK", "").strip()
    return {"telegram": bool(token and chat), "webhook": bool(hook)}


def classify(event: dict) -> tuple[str, str] | None:
    """(kind, level) when a journal line is worth an alert, else None."""
    msg = event.get("message") or ""
    src = event.get("source") or ""
    if src == "supervisor":
        m = CRASH.match(msg)
        if m and m.group(1) != "0" and "stopped on request" not in msg:
            return ("ended" if m.group(1) == "unknown" else "crash"), "critical"
        if "WAS CUT OFF before it finished stopping" in msg:       # said only with real money (app/supervisor.py)
            return "cut_off", "critical"
        return None
    if src == "api":
        if AUTOMATION.match(msg):
            return "automation", "warn"
        return None
    if src == "scheduler":
        return ("not_running", "critical") if event.get("level") == "critical" else None
    for kind, level, rx in RULES:
        if rx.search(msg):
            return kind, level
    return None


def _what_next(kind: str) -> str:
    """After a program ended by itself: what the scheduler does (app/scheduler.py), and what the operator should."""
    if kind == "ended":
        return "\nDuring the session an armed program is started again at once. Look in Angel for an open trade."
    if kind != "crash":
        return ""
    if settings.restart_after_crash:
        return (f"\nIt is started again by itself after {settings.restart_backoff_sec} s, "
                f"{settings.max_restarts_per_session} times a day at most.")
    return "\nIt is NOT started again by itself. Look in Angel for an open trade, then press Start."


def _post(url: str, payload: dict, headers: dict | None = None) -> None:
    req = urllib.request.Request(url, data=json.dumps(payload).encode(), method="POST",
                                 headers={"Content-Type": "application/json", **(headers or {})})
    with urllib.request.urlopen(req, timeout=TIMEOUT_SEC) as resp:  # noqa: S310 (operator-configured URL)
        resp.read(256)


def _telegram(title: str, text: str, kind: str, level: str) -> None:
    token = os.environ.get("MERIDIAN_TELEGRAM_BOT_TOKEN", "").strip()
    chat = os.environ.get("MERIDIAN_TELEGRAM_CHAT_ID", "").strip()
    icon = {"critical": "🔴", "warn": "🟠"}.get(level, "🟢" if kind in ("entry", "added", "exit", "profit_lock") else "ℹ️")
    _post(f"https://api.telegram.org/bot{token}/sendMessage",
          {"chat_id": chat, "text": f"{icon} {title}\n{text}"[:4000], "disable_web_page_preview": True})


def _webhook(title: str, text: str, kind: str, level: str) -> None:
    _post(os.environ.get("MERIDIAN_ALERT_WEBHOOK", "").strip(),
          {"title": title, "text": text, "kind": kind, "level": level, "ts": now_ist().isoformat(timespec="seconds")})


def _phones(title: str, text: str, kind: str, level: str) -> None:
    """The phones that asked for notifications."""
    pushed = webpush.send_all(title, text, kind, level)
    if pushed["failed"] and not pushed["sent"]:
        raise ConnectionError("no phone could be reached")


def deliver(title: str, text: str, kind: str = "info", level: str = "info", keep: bool = True) -> dict:
    """Send to every configured primary channel. Returns which took it; never raises. What a channel did not take is
    sent again until it does (app/outbox.py), unless ``keep`` is False.

    Records nothing: escalation reminders (app/escalation.py) go out through this."""
    out = {}
    posts = {"telegram": _telegram, "webhook": _webhook}
    for name, on in channels().items():
        if on:
            error = outbox.send(name, posts[name], title, text, kind, level, keep)
            out[name] = error is None
            if error:
                out[f"{name}_error"] = error
    if webpush.subscribed():
        out["push"] = outbox.send("push", _phones, title, text, kind, level, keep) is None
    return out


def _remind(title: str, text: str, kind: str, level: str) -> dict:
    """A reminder comes again by itself: one that was not taken does not wait beside the alert it is about."""
    return deliver(title, text, kind, level, keep=False)


def deliver_escalation(title: str, text: str, kind: str = "info", level: str = "critical") -> dict:
    """The second channel an unacknowledged critical alert escalates to (app/escalation.py); never raises.

    ``MERIDIAN_ESCALATION_TELEGRAM_CHAT_ID`` (another chat for the same bot) and/or
    ``MERIDIAN_ALERT_ESCALATION_WEBHOOK`` (the same JSON as the primary webhook, with ``"escalated": true``)."""
    out = {}
    token = os.environ.get("MERIDIAN_TELEGRAM_BOT_TOKEN", "").strip()
    chat = os.environ.get("MERIDIAN_ESCALATION_TELEGRAM_CHAT_ID", "").strip()
    if token and chat:
        try:
            _post(f"https://api.telegram.org/bot{token}/sendMessage",
                  {"chat_id": chat, "text": f"🔴 {title}\n{text}"[:4000], "disable_web_page_preview": True})
            out["telegram"] = True
        except Exception as e:
            out["telegram"] = False
            out["telegram_error"] = type(e).__name__
    hook = os.environ.get("MERIDIAN_ALERT_ESCALATION_WEBHOOK", "").strip()
    if hook:
        try:
            _post(hook, {"title": title, "text": text, "kind": kind, "level": level, "escalated": True,
                         "ts": now_ist().isoformat(timespec="seconds")})
            out["webhook"] = True
        except Exception as e:
            out["webhook"] = False
            out["webhook_error"] = type(e).__name__
    return out


def send(title: str, text: str, kind: str = "info", level: str = "info") -> dict:
    """Send to every configured channel, and keep a critical alert open until it is acknowledged
    (app/escalation.py: reminders, then the second channel). Returns which went through; never raises."""
    out = deliver(title, text, kind, level)
    escalation.record(kind, level, title, text)      # no-op until the API attaches its database
    return out


# What to do about it, wherever it is said (docs/RUNBOOK.md, section 5).
RESTORE = "Put a backup back: docs/RUNBOOK.md, section 5, one command"
DAMAGE_AGAIN_SEC = 3600.0
_damage_said = [float("-inf")]
_damage_lock = threading.Lock()


def database_damaged(what: str) -> None:
    """The database file is damaged (shared/db.py Damaged): said on the phone at once, then hourly while it is met.
    On a thread of its own: whatever met it may be answering a request."""
    with _damage_lock:
        if time.monotonic() - _damage_said[0] < DAMAGE_AGAIN_SEC:
            return
        _damage_said[0] = time.monotonic()
    text = (f"SQLite says: {what}. Part of the desk cannot work, and the figures it shows may be old. {RESTORE}. A program "
            f"that is running goes on trading: watch its trade in the Angel One app. If Stop does not answer, section 1 "
            f"says how to stop it on the server.")
    threading.Thread(target=send, args=(TITLES["db_damaged"], text, "db_damaged", "critical"), name="meridian-damage",
                     daemon=True).start()


# Remembers across processes that it was said, and forgets with the machine: in memory, not on a disk that may be
# what is broken.
_CANNOT_START_SAID = Path("/dev/shm/meridian-cannot-start")


def cannot_start(what: str) -> None:
    """The API cannot start on its database, so there is no dashboard to say so: after a power cut, say. Waits for
    the message to go, because the process ends next. systemd starts it again every few seconds: said once an hour."""
    with contextlib.suppress(OSError):
        if time.time() - _CANNOT_START_SAID.stat().st_mtime < DAMAGE_AGAIN_SEC:
            return
    went = send(TITLES["db_damaged"],
                f"The desk cannot start: SQLite says {what}. {RESTORE}. A program that is running goes on trading, but "
                f"nothing on the dashboard reaches it: watch its trade in the Angel One app (section 1 says how to stop it "
                f"on the server).", "db_damaged", "critical")
    if any(v is True for v in went.values()):       # not when the network was not up yet: the next start says it
        with contextlib.suppress(OSError):
            _CANNOT_START_SAID.touch()


def database_trouble(began: bool, what: str) -> dict:
    """The server cannot write to its database, or can again (app/late.py). Every other alert is read from the
    journal, which is what stands still then, so this one is sent without it."""
    if began:
        why = (RESTORE if "malformed" in what or "not a database" in what
               else "Something else on the server is holding it" if "locked" in what
               else "Most likely the server's disk is full")
        return send(TITLES["cannot_save"],
                    f"Database: {what}\nThe journal, the trades and the figures on the desk stand still until it can be "
                    f"written. The program keeps running: watch its trade in the Angel One app. Stop and Emergency "
                    f"stop still work. {why}.", "cannot_save", "critical")
    return send(TITLES["can_save"], f"Database: it can be written again. {what}", "can_save", "info")


def disk_full(db, given_up: bool, free: int, held: int) -> dict:
    """The room kept for a full disk has been given up, or is held again (app/room.py)."""
    mb = 1024 * 1024
    if not given_up:
        late.event(db, "info", f"the server's disk has room again: {free // mb:,} MB free", source="api")
        return send(TITLES["disk_ok"], f"{free // mb:,} MB are free, besides the {held // mb:,} MB held for the next time.",
                    "disk_ok", "info")
    from app import health

    used = {k.removesuffix("_mb"): v for k, v in health.host(db)["storage"].items() if v}
    most = ", ".join(f"{k} {v:,.0f} MB" for k, v in sorted(used.items(), key=lambda x: -x[1]))
    text = (f"The {held // mb:,} MB kept back for this are released, so everything still works: {free // mb:,} MB are free. "
            f"Make room now. When that is gone nothing can be saved, and a trading program may stop with its trade open. "
            f"The desk's own files: {most or 'unknown'}.")
    late.event(db, "critical", f"the server's disk is full. {text}", source="api")
    return send(TITLES["disk_full"], text, "disk_full", "critical")


class Notifier:
    """Follows the journal and the run history; sends each alert once."""

    def __init__(self, db, sender=send, fleet=None):
        self.db = db
        self.sender = sender
        self.fleet = fleet
        self._task: asyncio.Task | None = None
        self._silent: dict[str, bool] = {}
        self._said: dict[tuple, float] = {}      # (algorithm, kind, line without its numbers) -> when it was sent
        self._unsaved: list[str] = []            # alerts sent, and not saved as sent yet (_mark)
        self._cursor: int | None = None          # the journal line looked through to, while it cannot be saved
        # Whether an open trade is being looked after, from what the desk sees itself (app/trade_watch.py).
        self.watch = trade_watch.TradeWatch(db, fleet, sender, line_said=self._line_said) if fleet is not None else None

    def _sent(self) -> list[str]:
        return list(self.db.kv_get(SENT_KEY, None) or [])

    def _mark(self, key: str) -> bool:
        """Record an alert as sent; False if it already was."""
        sent = self._sent()
        if key in sent or key in self._unsaved:
            return False
        # An alert goes out even when that it did cannot be saved. It used not to: the failed save came first,
        # and by the next pass the alert counted as said.
        self._unsaved.append(key)
        with contextlib.suppress(*late.FAILED), late.trying(self.db):
            self.db.kv_set(SENT_KEY, (sent + self._unsaved)[-500:])
            self._unsaved.clear()
        return True

    def _read_to(self, event_id: int) -> None:
        """The journal has been looked through up to this line. In memory until it can be saved."""
        self._cursor = event_id
        with contextlib.suppress(*late.FAILED), late.trying(self.db):
            if self.db.kv_get(CURSOR_KEY, None) != event_id:
                self.db.kv_set(CURSOR_KEY, event_id)
            self._cursor = None

    def _names(self) -> dict:
        return {a["id"]: a.get("name") or a["id"] for a in self.db.algos()}

    def tick(self) -> int:
        """One pass. Returns alerts sent."""
        outbox.flush()          # first: it needs no database
        if self.sender is send:
            # Reminders and escalation for unacknowledged critical alerts (app/escalation.py).
            try:
                escalation.tick(self.db, _remind, deliver_escalation)
            except Exception:
                pass
        # Before the check below: these go in the journal, and so the alert centre, with no phone set up.
        sent = self._watch()
        if not any(channels().values()) and not webpush.subscriptions(self.db) and self.sender is send:
            # Nothing configured: keep the cursor at the head so turning a channel on
            # later does not replay a backlog of old trades.
            self._read_to(max((e["id"] for e in self.db.events(limit=1)), default=0))
            return sent
        cursor = self._cursor if self._cursor is not None else self.db.kv_get(CURSOR_KEY, None)
        if cursor is None:
            cursor = max((e["id"] for e in self.db.events(limit=1)), default=0)
            self._read_to(cursor)
        # Oldest first, so that of more new lines than one pass takes, the next pass begins where this one
        # ended. It took the newest 200, and a failed exit printed before 200 other lines was never sent.
        events = self.db.events_after(int(cursor), LINES_PER_PASS)
        names = self._names()
        for e in events:
            hit = classify(e)
            if hit and self._worth_saying(hit[0], e):
                kind, level = hit
                algo = names.get(e.get("algo_id"), e.get("algo_id") or "desk")
                if self._mark(f"event:{e['id']}"):
                    self.sender(TITLES.get(kind, kind), f"{algo}{self._on_paper(e)} · {str(e.get('ts'))[11:19]} IST\n"
                                f"{e['message']}" + _what_next(kind), kind, level)
                    sent += 1
        if events:
            self._read_to(events[-1]["id"])
        sent += self._crash_loops(names)
        sent += self._holidays()
        sent += self._no_data(names)
        return sent

    def _on_paper(self, e: dict) -> str:
        """" (paper)" when the run that printed the line was on paper. A program's line says what it bought and what it
        made, not that none of it was money: a practice trade read on the phone like a real one."""
        with contextlib.suppress(Exception):    # never a reason not to send
            if e.get("algo_id") and self.db.run_mode_at(e["algo_id"], str(e.get("ts") or "")) == "paper":
                return " (paper)"
        return ""

    def _worth_saying(self, kind: str, e: dict) -> bool:
        """False for a repeat of what was just sent, and for the end of something nobody was told about."""
        algo_id = e.get("algo_id")
        if kind in ENDS:
            open_ = [k for k in self._said if k[:2] == (algo_id, ENDS[kind])]
            for k in open_:
                del self._said[k]
            return bool(open_)
        if kind in REPEATED:
            said = str(e.get("message") or "")
            if (self.watch is not None and self.watch.has_said(algo_id, kind)
                    and (kind != "unprotected" or "NO STOP IS RESTING" in said)):
                return False
            key, now = (algo_id, kind, normalise(said)), time.monotonic()
            if key in self._said and now - self._said[key] < REPEAT_SEC:
                return False
            self._said[key] = now
        return True

    def _line_said(self, algo_id: str, kind: str) -> bool:
        """Whether the program's own line of this kind was sent lately."""
        now = time.monotonic()
        return any(k[:2] == (algo_id, kind) and now - at < REPEAT_SEC for k, at in self._said.items())

    def _watch(self) -> int:
        if self.watch is None:
            return 0
        try:
            return self.watch.tick()
        except Exception as e:  # said once: a watch that fails quietly is worse than none
            if self._mark(f"watch:{type(e).__name__}:{now_ist().date()}"):
                late.event(self.db, "error", f"the open-trade watch failed: {type(e).__name__}: {str(e)[:160]}", source="api")
            return 0

    def _no_data(self, names: dict, now=None) -> int:
        """A running program that has written no status for NO_DATA_SEC in market hours, and when it is back.

        A program writes its status every five seconds. Silence while it runs means it is
        stuck (a hung Angel call, a frozen feed) and is not managing its trade.
        """
        from shared.db import snapshot_key
        from shared.market_calendar import is_trading_day

        if self.fleet is None:
            return 0
        now = now or now_ist()
        open_now = (is_trading_day(now.date(), {h["day"] for h in self.db.holidays()})
                    and (9, 15) <= (now.hour, now.minute) < (15, 30))
        n = 0
        try:
            sups = self.fleet.all()
        except Exception:
            return 0
        for algo_id, sup in sups.items():
            st = sup.state
            age = None
            if open_now and st.running and st.started_ts and time.time() - st.started_ts > NO_DATA_GRACE_SEC:
                snap = self.db.kv_get(snapshot_key(algo_id), None) or {}
                try:
                    seen = datetime.fromisoformat(str(snap.get("ts"))[:19])
                    age = (now.replace(tzinfo=None) - seen).total_seconds()
                except (TypeError, ValueError):
                    age = float(time.time() - st.started_ts)
            silent = age is not None and age > NO_DATA_SEC
            was = self._silent.get(algo_id, False)
            name = names.get(algo_id, algo_id)
            if silent and not was:
                money = " (real money)" if st.mode == "live" else " (paper)" if st.mode == "paper" else ""
                self.sender(TITLES["no_data"], f"{name}{money}: no status for "
                                               f"{int(age)} s. It may not be managing its trade. Check the Angel One app.",
                            "no_data", "critical" if st.mode == "live" else "warn")
                n += 1
            elif was and not silent and st.running:
                self.sender(TITLES["data_back"], f"{name} is writing its status again.", "data_back", "info")
                n += 1
            self._silent[algo_id] = silent
        return n

    def _crash_loops(self, names: dict) -> int:
        from app import reliability

        n = 0
        for a in reliability.banner_alerts(self.db):
            if self._mark(f"loop:{a['key']}"):
                self.sender(TITLES["crash_loop"],
                            f"{names.get(a['algo_id'], a['algo_id'])} exited abnormally {a['exits']} times "
                            f"({a['first_exit'][11:16]}–{a['last_exit'][11:16]} IST, exit {sorted(set(a['codes']))})"
                            + (" while on real money" if a.get("mode") == "live" else ""),
                            "crash_loop", "critical")
                n += 1
        return n

    def _holidays(self) -> int:
        """The evening before a closure the scheduler will respect (and its morning), and once a month that a
        year has no list: on its holidays everything armed would start on a closed market."""
        now = now_ist()
        if now.hour < 15:
            return 0
        tomorrow = (now.date() + timedelta(days=1)).isoformat()
        horizon = (now.date() + timedelta(days=4)).isoformat()
        n = 0
        listed = self.db.holidays()
        year = year_without_list(now.date(), {str(h.get("day")) for h in listed})
        if year and self._mark(f"no-holiday-list:{year}:{now:%Y-%m}"):
            self.sender("NSE'S HOLIDAYS ARE MISSING",
                        f"The desk has no NSE holiday list for {year}. On those days everything armed would start on "
                        f"a closed market. Update the server, or add the days on Controls, NSE holiday calendar.",
                        "holiday", "warn")
            n += 1
        for h in listed:
            day = str(h.get("day"))
            if tomorrow <= day <= horizon and self._mark(f"holiday:{day}"):
                self.sender(TITLES["holiday"],
                            f"NSE is closed on {day} ({h.get('label') or 'exchange holiday'}). "
                            f"No algorithm will start that day.", "holiday", "info")
                n += 1
        return n

    async def start(self) -> None:
        self._task = asyncio.create_task(self._loop(), name="meridian-notifier")

    async def stop(self) -> None:
        if self._task:
            self._task.cancel()
            try:
                await self._task
            except asyncio.CancelledError:
                pass

    async def _loop(self) -> None:
        while True:
            try:
                await asyncio.to_thread(self.tick)
            except Exception:  # an alert must never take the API down
                pass
            await asyncio.sleep(POLL_SECONDS)


def test_message(db) -> dict:
    """What the Reliability page's "Send a test alert" does."""
    if not any(channels().values()):
        return {"ok": False, "detail": "no alert channel is configured — set MERIDIAN_TELEGRAM_BOT_TOKEN and "
                                       "MERIDIAN_TELEGRAM_CHAT_ID (or MERIDIAN_ALERT_WEBHOOK) in meridian.env"}
    outbox.flush(now=True)      # what waits goes first, and the answer is about now
    result = send(TITLES["test"], f"Meridian Capital alerts are working ({time.strftime('%H:%M:%S')}).", "test")
    return {"ok": all(v is True for k, v in result.items() if not k.endswith("_error")), "result": result}
