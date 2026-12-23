"""The pre-market checklist and the week-ahead planner.

The checklist is what the operator ticks before the open (09:15 IST): the server is
healthy, the program is uploaded at the version they expect, the feed is fresh, the
calendar (holidays, special sessions) and expiry day are noted, the margin is noted. It is
kept per day, per item, with who ticked it and when. Beside each item the desk shows what
it already knows (a hint), read from the same places the rest of the desk reads.

The planner is the coming week: weekends, NSE holidays and special sessions (already in
the calendar), weekly expiries, and a note per day.

Read-only with respect to trading. Nothing here imports the fleet, the supervisor, the
scheduler or a program's control file; it never starts, stops or configures anything, and
no program or the scheduler reads these tables (``tests/test_premarket.py`` checks it).
"""

from __future__ import annotations

import time
from datetime import date, datetime, timedelta, timezone

from app import desk_tables
from engine.clock import now_ist
from shared.market_calendar import year_without_list

OPEN_AT = (9, 15)
MAX_NOTE = 500
MAX_AHEAD_DAYS = 14
FEED_FRESH_SEC = 300

ITEMS: tuple[tuple[str, str, str], ...] = (
    ("vm_healthy", "Server healthy", "No disk, memory or load warning; last night's backup is in."),
    ("program", "Program uploaded, version checked", "The algorithm you mean to run has the version you expect active."),
    ("feed", "Market feed fresh", "Prices are arriving: the chain or the program's status updated in the last few minutes."),
    ("calendar", "Holidays and special sessions checked", "Today is a normal session, a holiday or a special session, and you know which."),
    ("expiry", "Expiry day noted", "Whether today is a weekly expiry, and which contract the program is likely to pick."),
    ("margin", "Margin noted", "The margin available at Angel One, written in the note."),
)
ITEM_IDS = tuple(i[0] for i in ITEMS)

_SCHEMA = """
CREATE TABLE IF NOT EXISTS premarket_checks (
    day      TEXT NOT NULL,
    item     TEXT NOT NULL,
    checked  INTEGER NOT NULL,
    ticked_by TEXT NOT NULL,
    ts       REAL NOT NULL,
    note     TEXT NOT NULL DEFAULT '',
    PRIMARY KEY (day, item)
);
CREATE TABLE IF NOT EXISTS planner_notes (
    day      TEXT PRIMARY KEY,
    note     TEXT NOT NULL,
    written_by TEXT NOT NULL,
    ts       REAL NOT NULL
);
"""


class PlanError(ValueError):
    """A request the caller can fix."""


def _ensure(db) -> None:
    desk_tables.ensure(db, "premarket", _SCHEMA)


def _day(s: str | None, today: date) -> date:
    if not s:
        return today
    try:
        return date.fromisoformat(s)
    except ValueError:
        raise PlanError("a day is YYYY-MM-DD") from None


def _tickable(d: date, today: date) -> None:
    """Today or a day within the next two weeks: a past day's checklist is the record."""
    if d < today:
        raise PlanError("a past day's checklist cannot be changed")
    if (d - today).days > MAX_AHEAD_DAYS:
        raise PlanError(f"at most {MAX_AHEAD_DAYS} days ahead")


# ── what the desk already knows (hints; never a tick) ────────────────────────

def _calendar(db) -> tuple[dict[str, str], dict[str, dict]]:
    from app import special_sessions

    return ({h["day"]: h.get("label") or "Exchange holiday" for h in db.holidays()}, special_sessions.load(db))


def _expiries(start: date, end: date, holidays: set[str]) -> set[str]:
    from app.market import weekly_expiries

    weeks = (end - start).days // 7 + 2
    return {e.isoformat() for e in weekly_expiries(start, holidays, weeks) if e <= end}


def _age_sec(ts: str | None, now: datetime) -> float | None:
    if not ts:
        return None
    try:
        t = datetime.fromisoformat(str(ts).replace(" ", "T")[:19])
    except ValueError:
        return None
    return (now - t).total_seconds()


def hints(db, d: date, now: datetime | None = None) -> dict[str, dict]:
    """Per item, what the desk can see for itself: ``{"tone": ok|warn|info, "text": ...}``."""
    from app import backups, health

    now = now or now_ist()
    out: dict[str, dict] = {}

    def safe(item: str, job) -> None:
        try:
            out[item] = job()
        except Exception as e:  # a hint is a convenience; a failure says so and nothing else
            out[item] = {"tone": "warn", "text": f"could not be read ({type(e).__name__})"}

    def vm() -> dict:
        problems = [w["text"] for w in health.machine_warnings(db)] + [p["text"] for p in backups.alerts(db)]
        return ({"tone": "warn", "text": "; ".join(problems)} if problems
                else {"tone": "ok", "text": "no machine or backup warning"})

    def program() -> dict:
        algos = [a for a in db.algos() if a.get("kind") != "builtin"]
        if not algos:
            return {"tone": "warn", "text": "no uploaded program"}
        parts = [f"{a.get('name') or a['id']}: v{a['active_version']}" if a.get("active_version")
                 else f"{a.get('name') or a['id']}: no active version" for a in algos]
        tone = "ok" if all(a.get("active_version") for a in algos) else "warn"
        return {"tone": tone, "text": "; ".join(parts)}

    def feed() -> dict:
        from app import market

        chain = db.kv_get(market.K_CHAIN, None) or {}
        age = _age_sec(chain.get("ts") if isinstance(chain, dict) else None, now)
        if age is None:
            return {"tone": "info", "text": "no chain reading yet today (it starts with the program)"}
        mins = age / 60
        return ({"tone": "ok", "text": f"chain updated {mins:.0f} min ago"} if age <= FEED_FRESH_SEC
                else {"tone": "warn", "text": f"chain last updated {mins:.0f} min ago"})

    def calendar() -> dict:
        holidays, specials = _calendar(db)
        key = d.isoformat()
        if key in specials:      # first: Muhurat trading falls on a weekend or on the holiday itself
            s = specials[key]
            return {"tone": "warn", "text": f"special session: {s.get('label')} {s.get('open')}–{s.get('close')} IST"}
        if d.weekday() >= 5:
            return {"tone": "info", "text": "a weekend: no session"}
        if key in holidays:
            return {"tone": "warn", "text": f"NSE holiday: {holidays[key]}"}
        if year_without_list(d, set(holidays)) == d.year:
            return {"tone": "warn", "text": f"no NSE holiday list for {d.year}: check that the market is open today"}
        return {"tone": "ok", "text": "a normal session, 09:15–15:30 IST"}

    def expiry() -> dict:
        holidays, _ = _calendar(db)
        if d.isoformat() in _expiries(d, d, set(holidays)):
            return {"tone": "warn", "text": "weekly expiry today"}
        return {"tone": "info", "text": "not an expiry day"}

    for item, job in (("vm_healthy", vm), ("program", program), ("feed", feed), ("calendar", calendar),
                      ("expiry", expiry)):
        safe(item, job)
    out["margin"] = {"tone": "info", "text": "write the available margin in the note"}
    return out


# ── the checklist ────────────────────────────────────────────────────────────

def checklist(db, day: str | None = None, now: datetime | None = None) -> dict:
    _ensure(db)
    now = now or now_ist()
    d = _day(day, now.date())
    with db.conn() as c:
        rows = {r["item"]: dict(r) for r in c.execute("SELECT * FROM premarket_checks WHERE day = ?", (d.isoformat(),))}
    hint = hints(db, d, now) if d >= now.date() else {}
    opens = datetime.combine(d, datetime.min.time()).replace(hour=OPEN_AT[0], minute=OPEN_AT[1])
    items = []
    for item, label, help_text in ITEMS:
        r = rows.get(item)
        ticked_at = None
        if r:
            ticked_at = datetime.fromtimestamp(r["ts"], timezone.utc).replace(tzinfo=None) + timedelta(hours=5, minutes=30)
        items.append({
            "id": item, "label": label, "help": help_text, "hint": hint.get(item),
            "checked": bool(r and r["checked"]), "by": r["ticked_by"] if r else None, "ts": r["ts"] if r else None,
            "note": r["note"] if r else "",
            # Ticked after the open: kept, and shown as late.
            "late": bool(r and r["checked"] and ticked_at and ticked_at > opens),
        })
    done = sum(1 for i in items if i["checked"])
    holidays, specials = _calendar(db)
    trading = (d.weekday() < 5 and d.isoformat() not in holidays) or d.isoformat() in specials
    return {"day": d.isoformat(), "items": items, "done": done, "total": len(items), "trading_day": trading,
            "before_open": now < opens, "editable": d >= now.date() and (d - now.date()).days <= MAX_AHEAD_DAYS}


def tick(db, day: str | None, item: str, checked: bool, actor: str, note: str = "",
         now: datetime | None = None) -> dict:
    _ensure(db)
    now = now or now_ist()
    d = _day(day, now.date())
    _tickable(d, now.date())
    if item not in ITEM_IDS:
        raise PlanError(f"unknown checklist item {item[:40]!r}")
    note = " ".join(str(note or "").split())
    if len(note) > MAX_NOTE:
        raise PlanError(f"a note is at most {MAX_NOTE} characters")
    with db.conn() as c:
        c.execute("INSERT INTO premarket_checks(day, item, checked, ticked_by, ts, note) VALUES(?,?,?,?,?,?) "
                  "ON CONFLICT(day, item) DO UPDATE SET checked=excluded.checked, ticked_by=excluded.ticked_by, ts=excluded.ts, "
                  "note=excluded.note", (d.isoformat(), item, int(bool(checked)), actor, time.time(), note))
    return checklist(db, d.isoformat(), now)


# ── the week ahead ───────────────────────────────────────────────────────────

def week(db, start: str | None = None, days: int = 7, now: datetime | None = None) -> dict:
    _ensure(db)
    now = now or now_ist()
    first = _day(start, now.date())
    days = max(1, min(14, int(days)))
    last = first + timedelta(days=days - 1)
    holidays, specials = _calendar(db)
    expiries = _expiries(first, last, set(holidays))
    with db.conn() as c:
        notes = {r["day"]: dict(r) for r in c.execute(
            "SELECT * FROM planner_notes WHERE day BETWEEN ? AND ?", (first.isoformat(), last.isoformat()))}
    rows = []
    for i in range(days):
        d = first + timedelta(days=i)
        key = d.isoformat()
        weekend = d.weekday() >= 5
        special = specials.get(key)
        holiday = holidays.get(key) if not weekend else None
        n = notes.get(key)
        rows.append({
            "day": key, "weekday": d.strftime("%A"), "weekend": weekend, "holiday": holiday,
            "special": {"label": special.get("label"), "open": special.get("open"), "close": special.get("close")}
            if special else None,
            "trading": (not weekend and holiday is None) or special is not None,
            "expiry": key in expiries, "today": d == now.date(),
            "note": {"text": n["note"], "by": n["written_by"], "ts": n["ts"]} if n else None,
        })
    return {"start": first.isoformat(), "end": last.isoformat(), "days": rows}


def set_note(db, day: str, note: str, actor: str, now: datetime | None = None) -> dict | None:
    """The day's planner note (empty removes it). Past days are the record and stay as they are."""
    _ensure(db)
    now = now or now_ist()
    d = _day(day, now.date())
    if d < now.date() - timedelta(days=1):
        raise PlanError("a past day's note cannot be changed")
    if (d - now.date()).days > 60:
        raise PlanError("at most 60 days ahead")
    note = str(note or "").strip()
    if len(note) > MAX_NOTE:
        raise PlanError(f"a note is at most {MAX_NOTE} characters")
    with db.conn() as c:
        if not note:
            c.execute("DELETE FROM planner_notes WHERE day = ?", (d.isoformat(),))
            return None
        c.execute("INSERT INTO planner_notes(day, note, written_by, ts) VALUES(?,?,?,?) ON CONFLICT(day) DO UPDATE SET "
                  "note=excluded.note, written_by=excluded.written_by, ts=excluded.ts", (d.isoformat(), note, actor, time.time()))
    return {"text": note, "by": actor, "day": d.isoformat()}
