"""Acknowledgement and escalation for critical alerts.

A critical alert (a kill switch, an exit that could not be placed, a crash loop, a
program gone silent with real money, a failed restore test) used to be sent once. A
phone on silent, a missed Telegram notification, and nobody knew. Now every critical
alert the desk sends is kept open until someone acknowledges it on the Reliability page
(or its condition clears itself, such as "data back" after "no data"):

* every ``MERIDIAN_ALERT_RENOTIFY_MIN`` minutes (default 15) it is sent again, marked
  as a reminder, through the same channels;
* at the ``MERIDIAN_ALERT_ESCALATE_AFTER``-th reminder (default 2, so 30 minutes after
  the first message) it is escalated: sent to the second channel too, when one is
  configured (``MERIDIAN_ESCALATION_TELEGRAM_CHAT_ID``: another chat for the same bot,
  e.g. a second person; ``MERIDIAN_ALERT_ESCALATION_WEBHOOK``: a JSON POST like the
  primary webhook), and every later reminder goes to both;
* reminders stop on acknowledgement, after ``MERIDIAN_ALERT_MAX_RENOTIFY`` (default 8),
  or when the alert is ``MERIDIAN_ALERT_EXPIRE_HOURS`` old (default 12) — an alert that
  nobody acknowledged by then is marked expired, never silently dropped.

``MERIDIAN_ALERT_RENOTIFY_MIN=0`` turns reminders and escalation off (alerts are still
listed as open and can be acknowledged). Nothing here can start, stop or change an
algorithm; it only decides whether to send a message again. Info and warning alerts are
never repeated. State lives in one ``kv`` key (no schema change).
"""

from __future__ import annotations

import os
import secrets
import threading
from collections.abc import Callable
from datetime import datetime, timedelta

from engine.clock import now_ist

K_ALERTS = "alerts:escalation"
KEEP = 100                       # alerts kept (open and closed), newest last
NOT_REPEATED = frozenset({"test"})
# A later alert that clears an earlier one by itself: kind -> the kind it resolves.
RESOLVES = {"data_back": "no_data", "price_back": "no_price", "login_back": "login_lost", "can_save": "cannot_save",
            "disk_ok": "disk_full"}

_lock = threading.Lock()
_db = None


def attach(db) -> None:
    """Called once by the API at start-up: ``notify.send`` then records its critical alerts here."""
    global _db
    _db = db


def _int_env(name: str, default: int, lo: int, hi: int) -> int:
    try:
        value = int(str(os.environ.get(name, "")).strip() or default)
    except ValueError:
        return default
    return max(lo, min(hi, value))


def second_channel() -> dict:
    token = os.environ.get("MERIDIAN_TELEGRAM_BOT_TOKEN", "").strip()
    chat = os.environ.get("MERIDIAN_ESCALATION_TELEGRAM_CHAT_ID", "").strip()
    hook = os.environ.get("MERIDIAN_ALERT_ESCALATION_WEBHOOK", "").strip()
    return {"telegram": bool(token and chat), "webhook": bool(hook)}


def policy() -> dict:
    """The escalation policy as configured (never a secret: only whether a second channel is set)."""
    return {
        "renotify_min": _int_env("MERIDIAN_ALERT_RENOTIFY_MIN", 15, 0, 24 * 60),
        "escalate_after": _int_env("MERIDIAN_ALERT_ESCALATE_AFTER", 2, 1, 50),
        "max_renotify": _int_env("MERIDIAN_ALERT_MAX_RENOTIFY", 8, 1, 100),
        "expire_hours": _int_env("MERIDIAN_ALERT_EXPIRE_HOURS", 12, 1, 72),
        "second_channel": second_channel(),
    }


def _now() -> datetime:
    return now_ist().replace(tzinfo=None)


def _ts(s: str | None) -> datetime | None:
    try:
        return datetime.fromisoformat(str(s)[:19])
    except (TypeError, ValueError):
        return None


def _stamp(t: datetime) -> str:
    return t.replace(tzinfo=None).isoformat(timespec="seconds")


def _load(db) -> list[dict]:
    rows = db.kv_get(K_ALERTS, None) or []
    return [r for r in rows if isinstance(r, dict) and r.get("id")]


def _save(db, rows: list[dict]) -> None:
    db.kv_set(K_ALERTS, rows[-KEEP:])


# ── recording ────────────────────────────────────────────────────────────────

def record(kind: str, level: str, title: str, text: str, db=None, now: datetime | None = None) -> str | None:
    """Keep a critical alert open for acknowledgement. Returns its id (None when not kept). Never raises."""
    db = db or _db
    if db is None:
        return None
    try:
        now = now or _now()
        with _lock:
            rows = _load(db)
            if kind in RESOLVES:
                _resolve(rows, RESOLVES[kind], text, now)
            alert_id = None
            if level == "critical" and kind not in NOT_REPEATED:
                alert_id = "al-" + secrets.token_hex(6)
                rows.append({"id": alert_id, "kind": kind, "level": level, "title": str(title)[:200],
                             "text": str(text)[:1000], "state": "open", "first_ts": _stamp(now),
                             "last_ts": _stamp(now), "renotified": 0, "escalated": False, "escalated_ts": None,
                             "acked_ts": None, "acked_by": None, "closed_ts": None})
            _save(db, rows)
        return alert_id
    except Exception:
        return None


def _subject_of(text: str) -> str:
    """The algorithm an alert is about: the text up to its first ' · ' ("name · 11:04:11 IST"), ':' or ' is '."""
    head = str(text).split("\n", 1)[0]
    for sep in (" · ", " is writing", ":", " ("):
        head = head.split(sep, 1)[0]
    return head.strip()


def _resolve(rows: list[dict], kind: str, text: str, now: datetime) -> None:
    subject = _subject_of(text)
    for r in rows:
        if r.get("state") == "open" and r.get("kind") == kind and _subject_of(r.get("text", "")) == subject:
            r.update(state="resolved", closed_ts=_stamp(now))


def resolve(db, kind: str, name: str, now: datetime | None = None) -> list[str]:
    """Close the open alerts of one kind about one algorithm, by its whole name: what they warned of has ended,
    so the reminders stop. Returns the ids closed; never raises."""
    now = now or _now()
    heads = (f"{name}:", f"{name} (real money):", f"{name} (paper):")
    try:
        with _lock:
            rows = _load(db)
            done = [r for r in rows if r.get("state") == "open" and r.get("kind") == kind
                    and str(r.get("text") or "").startswith(heads)]
            for r in done:
                r.update(state="resolved", closed_ts=_stamp(now))
            if done:
                _save(db, rows)
        return [r["id"] for r in done]
    except Exception:
        return []


# ── reading and acknowledging ────────────────────────────────────────────────

def alerts(db, limit: int = 50) -> list[dict]:
    """Newest first: open ones and the recently closed."""
    return list(reversed(_load(db)))[:limit]


def open_alerts(db) -> list[dict]:
    return [a for a in alerts(db, KEEP) if a.get("state") == "open"]


def next_due(alert: dict, pol: dict) -> str | None:
    """When the next reminder for an open alert goes out (None if none will)."""
    first = _ts(alert.get("first_ts"))
    if alert.get("state") != "open" or not first or not pol["renotify_min"] or \
            alert.get("renotified", 0) >= pol["max_renotify"]:
        return None
    return _stamp(first + timedelta(minutes=pol["renotify_min"] * (alert.get("renotified", 0) + 1)))


def state(db) -> dict:
    """What the Reliability page (and the alert centre) shows: the policy, open alerts, recent closed ones."""
    pol = policy()
    rows = alerts(db, 30)
    for a in rows:
        a["next_reminder_ts"] = next_due(a, pol)
    return {"policy": pol, "open": [a for a in rows if a["state"] == "open"],
            "recent": [a for a in rows if a["state"] != "open"][:15]}


def acknowledge(db, key: str, by: str, now: datetime | None = None) -> list[str]:
    """Acknowledge by alert id, by a crash-loop banner key (acknowledges the open crash-loop alerts),
    or ``"all"``. Returns the ids acknowledged."""
    now = now or _now()
    done: list[str] = []
    with _lock:
        rows = _load(db)
        for r in rows:
            if r.get("state") != "open":
                continue
            hit = (key == "all" or r["id"] == key
                   or (r.get("kind") == "crash_loop" and not key.startswith("al-")))
            if hit:
                r.update(state="acknowledged", acked_ts=_stamp(now), acked_by=str(by)[:80], closed_ts=_stamp(now))
                done.append(r["id"])
        if done:
            _save(db, rows)
    return done


# ── the clock ────────────────────────────────────────────────────────────────

Deliver = Callable[[str, str, str, str], dict]


def tick(db, primary: Deliver, secondary: Deliver | None = None, now: datetime | None = None) -> list[dict]:
    """One pass: send the reminders and escalations that are due, expire the old. Returns what was done.

    ``primary`` and ``secondary`` are the senders for the normal channels and the escalation channel;
    neither records anything here again (a reminder is not a new alert)."""
    now = now or _now()
    pol = policy()
    actions: list[dict] = []
    with _lock:
        rows = _load(db)
        changed = False
        for r in rows:
            if r.get("state") != "open":
                continue
            first = _ts(r.get("first_ts")) or now
            if now - first >= timedelta(hours=pol["expire_hours"]):
                r.update(state="expired", closed_ts=_stamp(now))
                actions.append({"id": r["id"], "action": "expire"})
                changed = True
                continue
            due = next_due(r, pol)
            if due is None or now < (_ts(due) or now):
                continue
            n = int(r.get("renotified", 0)) + 1
            escalate_now = not r.get("escalated") and n >= pol["escalate_after"]
            r.update(renotified=n, last_ts=_stamp(now))
            if escalate_now:
                r.update(escalated=True, escalated_ts=_stamp(now))
            changed = True
            actions.append({"id": r["id"], "action": "escalate" if escalate_now else "renotify", "n": n,
                            "both": bool(r.get("escalated"))})
        if changed:
            _save(db, rows)
    by_id = {r["id"]: r for r in rows}
    for act in actions:
        if act["action"] == "expire":
            continue
        _deliver(by_id[act["id"]], act, pol, now, primary, secondary)
    return actions


def _deliver(alert: dict, act: dict, pol: dict, now: datetime, primary: Deliver, secondary: Deliver | None) -> None:
    age = int((now - (_ts(alert.get("first_ts")) or now)).total_seconds() // 60)
    has_second = any(pol["second_channel"].values())
    if act["action"] == "escalate":
        title = f"ESCALATED: {alert['title']}"
        note = (f"Not acknowledged for {age} min — escalated"
                + ("" if has_second else " (no second channel is configured: set MERIDIAN_ESCALATION_TELEGRAM_CHAT_ID "
                                         "or MERIDIAN_ALERT_ESCALATION_WEBHOOK)") + ".")
    else:
        title = f"REMINDER {act['n']}: {alert['title']}"
        note = f"Not acknowledged for {age} min."
    text = f"{alert['text']}\n{note} Acknowledge it on the Reliability page to stop the reminders."
    try:
        primary(title, text, alert.get("kind", "alert"), "critical")
    except Exception:
        pass
    if act["both"] and secondary is not None and has_second:
        try:
            secondary(title, text, alert.get("kind", "alert"), "critical")
        except Exception:
            pass
