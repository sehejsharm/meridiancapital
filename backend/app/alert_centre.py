"""The alert centre: every alert the desk raises, in one list, with acknowledgement.

Sources (all read-only; nothing is computed here that the desk did not already know):

* ``reliability`` — crash loops (critical) and single crashes (warn) from the run history
  (app/reliability.py). Acknowledging a crash loop here also takes it off the desk's banner,
  exactly as the banner's own button (``/reliability/ack``) does.
* ``upkeep`` — the machine's disk, memory and load warnings (app/health.py) and the backup
  watch's problems (app/backups.py), as they stand now; a new day raises them again.
* ``journal`` — journal lines at level error or critical, collapsed per algorithm, day,
  type and fingerprint (the Journal's own grouping). A group acknowledged and then repeated
  opens again. The upkeep's daily copies of its own warnings ("machine: …", "backups: …")
  are left to the upkeep source rather than listed twice, and the open-trade watch's
  (app/trade_watch.py) to the reminders, which close by themselves when the trouble ends.
* ``reconciliation`` — the after-close check's findings (app/close_check.py): an open
  trade, a fill Angel has that the desk does not, a quantity or price that differs.

An acknowledgement records who, when and an optional note, in ``alert_acks``. It is a
note for the people on the desk and nothing else: it never halts, resumes, flattens or
configures anything, never silences a kill switch, and no program or the scheduler reads it.
"""

from __future__ import annotations

import hashlib
import threading
import time
from datetime import timedelta

from app import desk_tables, trade_watch
from engine.clock import now_ist

SOURCES = ("reliability", "upkeep", "journal", "reconciliation", "reminders")
LEVELS = ("critical", "warn")
DEFAULT_DAYS = 7
MAX_DAYS = 30
JOURNAL_GROUPS = 300
MAX_NOTE = 500
_UPKEEP_PREFIXES = ("machine: ", "backups: ")
_REMINDED_PREFIXES = ("address: ",)       # kept open, with its text, by the reminders

_SCHEMA = """
CREATE TABLE IF NOT EXISTS alert_acks (
    key       TEXT PRIMARY KEY,
    source    TEXT NOT NULL,
    rev       INTEGER NOT NULL DEFAULT 0,
    acked_by  TEXT NOT NULL,
    acked_ts  REAL NOT NULL,
    note      TEXT NOT NULL DEFAULT ''
);
"""


def _ensure(db) -> None:
    desk_tables.ensure(db, "alert_acks", _SCHEMA)


def _h(text: str) -> str:
    return hashlib.sha1(text.encode("utf-8", "replace")).hexdigest()[:10]


def _level(v: str | None) -> str:
    return "critical" if str(v or "").lower() == "critical" else "warn"


# ── sources ──────────────────────────────────────────────────────────────────

def _reliability(db, since_day: str) -> list[dict]:
    from app import reliability

    runs = reliability.runs_since(db, since_day)
    episodes = reliability.crash_episodes(runs)
    names = {a["id"]: a.get("name") or a["id"] for a in db.algos(include_retired=True)}
    out = []
    for kind, items in (("crash_loop", episodes["loops"]), ("crash", episodes["crashes"])):
        for e in items:
            name = names.get(e["algo_id"], e["algo_id"])
            out.append({
                "key": f"reliability:{e['key']}", "source": "reliability", "kind": kind,
                "level": "critical" if kind == "crash_loop" else "warn",
                "title": (f"{name} exited {e['exits']} times in a row" if kind == "crash_loop"
                          else f"{name} exited on its own (code {e['codes'][-1]})"),
                "detail": f"exit codes {', '.join(str(c) for c in e['codes'])}; mode {e.get('mode') or 'unknown'}",
                "ts": str(e["last_exit"]), "algo_id": e["algo_id"], "rev": 0, "link": "/reliability",
                "banner_key": e["key"] if kind == "crash_loop" else None,
            })
    return out


def _upkeep(db, today: str) -> list[dict]:
    from app import backups, health

    out = []
    for w in health.machine_warnings(db):
        out.append({"key": f"machine:{w['kind']}:{today}", "source": "upkeep", "kind": f"machine.{w['kind']}",
                    "level": _level(w.get("level")), "title": "Server: " + w["text"], "detail": "",
                    "ts": f"{today}T00:00:00", "algo_id": None, "rev": 0, "link": "/reliability"})
    for p in backups.alerts(db):
        out.append({"key": f"backup:{p['kind']}:{today}", "source": "upkeep", "kind": f"backup.{p['kind']}",
                    "level": _level(p.get("level")), "title": "Backups: " + p["text"], "detail": "",
                    "ts": f"{today}T00:00:00", "algo_id": None, "rev": 0, "link": "/reliability"})
    return out


def _journal(db, since_day: str) -> list[dict]:
    from app.log_redact import redact_events

    groups = redact_events(db.event_groups(limit=JOURNAL_GROUPS, levels=["error", "critical"], date_from=since_day))
    out = []
    for g in groups:
        msg = str(g.get("message") or "")
        if g.get("source") == "api" and (msg.startswith(_UPKEEP_PREFIXES + _REMINDED_PREFIXES)
                                         or trade_watch.is_watch_line(msg)):
            continue
        day = str(g.get("ts") or "")[:10]
        ident = g.get("fp") or f"id:{g.get('first_id') or g.get('id')}"
        n = int(g.get("count") or 1)
        out.append({
            "key": f"journal:{g.get('algo_id')}:{day}:{g.get('type') or ''}:{ident}", "source": "journal",
            "kind": g.get("type") or "journal", "level": _level(g.get("level")), "title": msg[:200],
            "detail": f"{n} line{'s' if n != 1 else ''} on {day}" + (f", {str(g.get('first_ts'))[11:19]}–"
                                                                    f"{str(g.get('last_ts'))[11:19]}" if n > 1 else ""),
            "ts": str(g.get("last_ts") or g.get("ts")), "algo_id": g.get("algo_id"), "rev": int(g.get("id") or 0),
            "link": f"/journal?from={day}&to={day}&severity=error&severity=critical",
        })
    return out


def _reconciliation(db, days: list[str]) -> list[dict]:
    from app import close_check

    out = []
    for day in days:
        res = db.kv_get(close_check.key(day), None)
        if not isinstance(res, dict):
            continue
        for f in res.get("findings") or []:
            text = str(f.get("text") or f.get("kind") or "")
            out.append({"key": f"recon:{day}:{f.get('kind')}:{_h(text)}", "source": "reconciliation",
                        "kind": f"close_check.{f.get('kind')}", "level": _level(f.get("level")),
                        "title": f"After-close check {day}: {text}"[:240], "detail": "",
                        "ts": str(res.get("ran_at") or f"{day}T15:35:00"), "algo_id": None, "rev": 0,
                        "link": "/reliability"})
    return out


def _reminders(db) -> list[dict]:
    """Critical notifications still being re-sent until someone acknowledges them (app/escalation.py)."""
    from app import escalation

    out = []
    for a in escalation.open_alerts(db):
        if a.get("kind") == "crash_loop":
            continue  # listed under Crashes already; acknowledging it there stops these reminders too
        n = int(a.get("renotified") or 0)
        sent = f"re-sent {n} time{'s' if n != 1 else ''}" + ("; escalated to the second channel" if a.get("escalated") else "")
        detail = " ".join(f"{str(a.get('text') or '')[:400]} ({sent})".split())
        out.append({"key": f"reminder:{a['id']}", "source": "reminders", "kind": f"reminder.{a.get('kind')}",
                    "level": "critical", "title": str(a.get("title") or "")[:240], "detail": detail,
                    "ts": str(a.get("first_ts") or ""), "algo_id": None, "rev": 0, "link": "/reliability",
                    "escalation_id": a["id"]})
    return out


# ── the list ─────────────────────────────────────────────────────────────────

def acks(db) -> dict[str, dict]:
    _ensure(db)
    with db.conn() as c:
        return {r["key"]: dict(r) for r in c.execute("SELECT * FROM alert_acks")}


def collect(db, days: int = DEFAULT_DAYS, now=None) -> list[dict]:
    """Every alert from the last ``days`` days, newest first, each with its acknowledgement (or None)."""
    from app import reliability

    days = max(1, min(MAX_DAYS, int(days)))
    now = now or now_ist()
    today = now.date()
    since = today - timedelta(days=days - 1)
    day_list = [(since + timedelta(days=i)).isoformat() for i in range(days)]
    items: list[dict] = []
    for name, job in (("reliability", lambda: _reliability(db, since.isoformat())),
                      ("upkeep", lambda: _upkeep(db, today.isoformat())),
                      ("journal", lambda: _journal(db, since.isoformat())),
                      ("reconciliation", lambda: _reconciliation(db, day_list)),
                      ("reminders", lambda: _reminders(db))):
        try:
            items += job()
        except Exception as e:  # one bad source must not hide the others
            items.append({"key": f"source:{name}:{today}", "source": name, "kind": "unreadable", "level": "warn",
                          "title": f"The {name} alerts could not be read ({type(e).__name__})", "detail": "",
                          "ts": now.isoformat(timespec="seconds"), "algo_id": None, "rev": 0, "link": None})
    seen = acks(db)
    banner_acked = reliability.acks(db)
    for it in items:
        a = seen.get(it["key"])
        if a and int(a["rev"]) >= int(it["rev"]):
            it["ack"] = {"by": a["acked_by"], "ts": a["acked_ts"], "note": a["note"]}
        elif it.get("banner_key") and it["banner_key"] in banner_acked:
            # Taken off the banner before the alert centre existed (or by its own button): who is not recorded.
            it["ack"] = {"by": None, "ts": None, "note": "acknowledged on the banner"}
        else:
            it["ack"] = None
            if a:
                it["reopened"] = True
    items.sort(key=lambda x: str(x["ts"]).replace(" ", "T"), reverse=True)
    return items


def view(items: list[dict], source: str | None = None, level: str | None = None, state: str = "open") -> dict:
    """The list as the page asks for it, with the counts the filters need."""
    counts = {"open": sum(1 for i in items if not i["ack"]), "acked": sum(1 for i in items if i["ack"]),
              "by_source": {s: sum(1 for i in items if i["source"] == s and not i["ack"]) for s in SOURCES}}
    rows = [i for i in items
            if (not source or i["source"] == source) and (not level or i["level"] == level)
            and (state == "all" or (state == "acked") == bool(i["ack"]))]
    for r in rows:
        r.pop("banner_key", None)
        r.pop("escalation_id", None)
    return {"alerts": rows, "counts": counts}


def acknowledge(db, key: str, actor: str, note: str = "", days: int = MAX_DAYS) -> dict:
    """Record that ``actor`` has seen the alert. Raises KeyError if no current alert has this key."""
    from app import reliability

    note = " ".join(str(note or "").split())[:MAX_NOTE]
    found = next((i for i in collect(db, days) if i["key"] == key), None)
    if found is None:
        raise KeyError(key)
    _ensure(db)
    with db.conn() as c:
        c.execute("INSERT INTO alert_acks(key, source, rev, acked_by, acked_ts, note) VALUES(?,?,?,?,?,?) "
                  "ON CONFLICT(key) DO UPDATE SET rev=excluded.rev, acked_by=excluded.acked_by, "
                  "acked_ts=excluded.acked_ts, note=excluded.note",
                  (key, found["source"], int(found["rev"]), actor, time.time(), note))
    if found.get("banner_key"):
        reliability.acknowledge(db, found["banner_key"])
        reliability.clear_cache()
    # Seen here means seen: stop the reminders and the escalation for the same alert (app/escalation.py).
    from app import escalation

    if found.get("escalation_id"):
        escalation.acknowledge(db, found["escalation_id"], actor)
    elif found.get("banner_key"):
        escalation.acknowledge(db, found["banner_key"], actor)
    clear_cache()
    return found


def record_banner_ack(db, banner_key: str, actor: str) -> None:
    """The banner's own button (``/reliability/ack``): the alert centre shows who and when too."""
    _ensure(db)
    with db.conn() as c:
        c.execute("INSERT OR REPLACE INTO alert_acks(key, source, rev, acked_by, acked_ts, note) "
                  "VALUES(?,?,0,?,?,?)", (f"reliability:{banner_key}", "reliability", actor, time.time(),
                                          "acknowledged on the banner"))
    clear_cache()


# The header badge asks every minute from every open desk: one count per database every 20 s.
_cache: dict[str, tuple[float, dict]] = {}
_lock = threading.Lock()
COUNT_TTL = 20.0


def open_count(db) -> dict:
    key = str(db.path)
    with _lock:
        hit = _cache.get(key)
        if hit and time.time() - hit[0] < COUNT_TTL:
            return hit[1]
    items = collect(db, DEFAULT_DAYS)
    out = {"open": sum(1 for i in items if not i["ack"]),
           "critical": sum(1 for i in items if not i["ack"] and i["level"] == "critical"), "days": DEFAULT_DAYS}
    with _lock:
        _cache[key] = (time.time(), out)
    return out


def clear_cache() -> None:
    with _lock:
        _cache.clear()
