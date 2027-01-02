"""The journal's event taxonomy: every line gets a structured type, and its severity comes from the type.

Before this, a program's printed line was graded by keywords anywhere in it: the startup line
``failed brk : v19: sell when NIFTY closes back past the channel's far edge`` was filed as an
*error* because it contains "failed", every morning. Now a line is first recognised for what it
is (a setting printed at startup, an order, a fill, a kill switch, a stale feed, ...), and the
severity is a property of that type (``SEVERITY``), never of a word that happens to be in it.

Types are dotted: ``<area>.<what>``. ``system.<level>`` is the fallback for a line that is not
recognised, carrying the level its writer gave it (desk housekeeping, the supervisor's notes).

``fingerprint`` is the key the Journal collapses repeats by: the same type and the same message
with its numbers and clock times taken out, within one algorithm's IST day. Trades, orders,
kill switches and settings are never collapsed: each of those lines matters on its own.

Pure module, no ``app`` imports: ``Database.add_event`` calls it for every line written.
"""

from __future__ import annotations

import hashlib
import re

# type -> severity (the journal's ``level`` column: debug < info < ok < warn < error < critical)
SEVERITY: dict[str, str] = {
    # trades
    "trade.entry": "ok",
    "trade.exit": "ok",
    "trade.recorded": "info",
    # orders at the broker
    "order.placed": "info",
    "order.filled": "ok",
    "order.cancelled": "info",
    "order.unconfirmed": "warn",
    "order.rejected": "error",
    "order.failed": "error",
    # risk controls
    "risk.kill_switch": "critical",
    "risk.halt": "warn",
    "risk.profit_lock": "ok",
    "risk.mismatch": "error",
    # an open trade the program cannot watch, cannot sell, or that has no stop at the exchange
    "risk.unprotected": "critical",
    # strategy decisions
    "signal.skipped": "info",
    "signal.waiting": "info",
    # market data
    "feed.stale": "warn",
    "feed.divergence": "info",
    "feed.connected": "ok",
    # the broker connection
    "broker.connected": "ok",
    "broker.rate_limited": "warn",
    "broker.candles_refused": "info",
    "broker.retry": "warn",
    "broker.timeout": "warn",
    "broker.error": "error",
    "broker.session": "error",      # the broker ended or refused the login: nothing can be sold until it is back
    # what the program is running with
    "config.loaded": "info",
    # the session
    "session.eod": "info",
    # the process
    "program.started": "info",
    "program.stopped": "info",
    "program.crashed": "critical",
    "program.refused": "error",
    "program.output": "info",
    # anything else, at the level its writer gave
    "system.debug": "debug",
    "system.info": "info",
    "system.ok": "ok",
    "system.warn": "warn",
    "system.error": "error",
    "system.critical": "critical",
}

LEVELS = ("debug", "info", "ok", "warn", "error", "critical")

# Never folded into a "×N" group: each line is its own fact.
_NEVER_COLLAPSE = ("trade.", "order.", "risk.", "config.", "session.", "program.started", "program.stopped",
                   "program.crashed", "program.refused")

# "[09:06:41] " — the clock prefix a program puts on its lines.
_PREFIX = re.compile(r"^\[\d{2}:\d{2}(?::\d{2})?\](\s*)")

# ── settings printed at startup (checked first: a setting is never an event) ──
# An indented "label : value" line inside a startup block ("   failed brk : v19: sell when ...").
_CONFIG_KV = re.compile(r"^[A-Za-z][\w /&().+-]{1,24}?\s*:\s")
# An all-capitals block header ending in a colon ("PROFIT LADDER (per trade):", "DAY / WEEK KILL SWITCHES (money terms):").
_CONFIG_HEADER = re.compile(r"^[A-Z][A-Z0-9 /&+-]{3,}(?:\([^)]*\))?\s*:\s*$")
# "CONSTANT = value" / "CONSTANT: value"
_CONFIG_CONST = re.compile(r"^[A-Z][A-Z0-9_]{2,}\s*[:=]\s*\S+\s*$")
_CONFIG_LINES = (
    re.compile(r"^entries \d{2}:\d{2}\s*[–-]\s*\d{2}:\d{2}, flat by \d{2}:\d{2}"),
    re.compile(r"^drawdown halt -?\d"),
    re.compile(r"^EXIT SETTINGS\b"),               # which exit settings are in use, not an exit
    # "daily kill : 6% of the book · weekly kill : 10%", without the indent: the limits, not a limit that was hit.
    re.compile(r"^(?:[Dd]aily|[Ww]eekly) kill\s*[:=]\s*(?:Rs\.?\s*|₹\s*)?\d"
               r"(?!.*\b(?:lost|hit|reached|breached|tripped|triggered|halted|stopped|done|today|realised|realized)\b)"),
    re.compile(r"^(?:config|settings|parameters)\b.*\b(?:loaded|read)\b", re.I),
)

# ── ordered rules: the first that matches names the line ──
_RULES: tuple[tuple[str, re.Pattern], ...] = (
    ("program.crashed", re.compile(r"^Traceback \(most recent call last\)")),
    ("program.refused", re.compile(r"^(?:Refusing|REFUSING)\b")),
    ("risk.kill_switch", re.compile(r"^(?:DAILY KILL|WEEKLY KILL|KILL SWITCH)\b|^MAX DRAWDOWN\b.*\bbreached|"
                                    r"\bkill switch (?:hit|tripped|triggered|engaged)\b", re.I)),
    ("risk.profit_lock", re.compile(r"^PROFIT LOCK\b")),
    ("risk.halt", re.compile(r"\bin a row\b.*\bpausing\b|\bhalting\b|\bpausing new entries\b", re.I)),
    ("risk.unprotected", re.compile(r"\bNO STOP IS RESTING\b|\bno stop could be left\b|\bNO PRICE from\b|\bLOGIN LOST\b|"
                                    r"\bCANNOT LOG IN\b|\bIS STILL OPEN\b|\bSTOP EXIT (?:FAILED|ERROR)\b|"
                                    r"^SERVER STOPPING with\b|\bSTATE FILE COULD NOT BE\b|\bWAS CUT OFF\b")),
    # What the broker holds is not what the program thinks it holds, or is not known.
    ("risk.mismatch", re.compile(r"\bMISMATCH\b|^UNTRACKED\b|\bSTILL SHOWS -?\d+ of\b|\bBUY IT BACK\b|\bUNVERIFIED\b|"
                                 r"\bcannot confirm what is held\b|\bNOT A MULTIPLE OF LOT\b|\bLOT SIZE CONFLICT\b|"
                                 r"\bCLOSED OUTSIDE THE BOT\b|\bNOT in Angel's position book\b|"
                                 r"\bEXIT ORDERS MAY STILL BE RESTING\b")),
    ("order.failed", re.compile(r"\bORDER FAILED\b|\bCOULD NOT BE PLACED\b|\border (?:placement )?failed\b", re.I)),
    ("order.rejected", re.compile(r"\bREJECTED\b|\border rejected\b|\brejected by Angel\b", re.I)),
    ("order.unconfirmed", re.compile(r"\bNOT CONFIRMED\b|\bunconfirmed\b", re.I)),
    # "not filled after 10s" and "cancelled: filled 0 of 130" are cancellations, not fills.
    ("order.filled", re.compile(r"(?<!\bnot )\bFILLED\b(?! 0 of\b)|\bcomplete(?:d)? @", re.I)),
    ("order.cancelled", re.compile(r"\bcancell?ed\b|\bcancell?ing\b", re.I)),
    ("order.placed", re.compile(r"\border placed\b|\bplacing (?:a |an )?(?:buy|sell|order)\b|\border id\b", re.I)),
    ("trade.entry", re.compile(r"^ENTER\b|^ADDED \d+ lots?\b")),      # more lots of the open trade (v25)
    ("trade.exit", re.compile(r"^EXIT\b")),
    ("trade.recorded", re.compile(r"\btrades? recorded from\b")),
    ("session.eod", re.compile(r"\bEND OF DAY\b|\bend-of-day report filed\b")),
    # Angel's codes for a dead login (AG8001-3: token invalid, expired, missing; AB8050-1: refresh token; AB1010-1:
    # session expired, client not logged in), and the words for it.
    ("broker.session", re.compile(r"\bAG800[123]\b|\bAB805[01]\b|\bAB101[01]\b|\binvalid (?:refresh )?token\b|"
                                  r"\btoken (?:has )?expired\b|\bsession (?:has )?expired\b|\bnot logged ?in\b|"
                                  r"\blogin failed\b|\blogged out by\b", re.I)),
    # Ganesh Kavach v24 and v25 print this for each price-history request Angel is too busy for. Most are an optional
    # cross-check; when candles are needed and missing they say so in a line of their own ("RATE-LIMITED").
    ("broker.candles_refused", re.compile(r"^Error occurred while making a POST request to Angel \(candle\.data\).*"
                                          r"exceed\w* access rate", re.I)),
    ("broker.rate_limited", re.compile(r"exceed\w* access rate|too many requests|\b429\b|rate[ -]?limit|throttl",
                                       re.I)),
    ("broker.timeout", re.compile(r"timed?[ -]?out\b|ReadTimeout|ConnectTimeout", re.I)),
    ("broker.error", re.compile(r"HTTPSConnectionPool|Max retries exceeded|Connection (?:aborted|reset|refused)|"
                                r"RemoteDisconnected|NameResolutionError|Error occurred while making a \w+ request|"
                                r"invalid response from upstream|bad gateway|service unavailable", re.I)),
    ("broker.retry", re.compile(r"\bretry(?:ing)?\b|\bbacking off\b", re.I)),
    ("feed.divergence", re.compile(r"price stream vs Angel'?s candles", re.I)),
    ("feed.stale", re.compile(r"\bstale\b|\bNO DATA\b|\bno ticks?\b|\bfeed (?:lost|down|dropped)\b", re.I)),
    ("broker.connected", re.compile(r"\blogged in\b|\blogin (?:ok|successful)\b|\bsession (?:ok|ready)\b|"
                                    r"\bconnected\b", re.I)),
    ("signal.skipped", re.compile(r"^signal\b.*\b(?:but|skip)|\bskip(?:ped|ping)?\b.*\b(?:trade|signal|entry)|^NO MORE LOTS of\b|"
                                  r"\bno (?:ITM |OTM |ATM )?contract\b|\bno entry\b", re.I)),
    ("signal.waiting", re.compile(r"^waiting\b|\bwaiting for\b", re.I)),
    # A line that says it is an error, structurally: a level marker, or a Python exception line.
    ("system.critical", re.compile(r"^(?:\[?CRITICAL\]?|FATAL)\b")),
    ("system.error", re.compile(r"^(?:\[?ERROR\]?|\[E \d{6})\b|^[A-Za-z_.]*(?:Error|Exception)(?::|$)|"
                                r"\b(?:ERROR|CRITICAL|FATAL)\s*[:\-—]")),
    ("system.warn", re.compile(r"^(?:\[?WARN(?:ING)?\]?|\[W \d{6})\b|\bWARN(?:ING)?\s*[:\-—]")),
)

_SUPERVISOR = (
    ("program.crashed", re.compile(r"exited with code -?[1-9]|\bcrash", re.I)),
    ("program.stopped", re.compile(r"\bstopped\b|exited with code 0\b|\bexited\b", re.I)),
    ("program.started", re.compile(r"\bstarted\b|\bstarting\b|\badopted\b", re.I)),
)


def _body(message: str) -> tuple[str, str]:
    """(indent after the clock prefix, the message without it)."""
    text = str(message or "")
    m = _PREFIX.match(text)
    if m:
        return m.group(1), text[m.end():]
    return "", text.lstrip()


def classify_line(message: str) -> str:
    """The type of one line a program printed."""
    indent, body = _body(message)
    body = body.rstrip()
    if not body:
        return "program.output"
    # A setting, before anything else: "failed brk : ..." and "daily kill : stop the day at Rs 12,000" are
    # what the program is configured with, not a failure or a kill switch.
    if (len(indent) >= 2 and _CONFIG_KV.match(body)) or _CONFIG_HEADER.match(body) or _CONFIG_CONST.match(body) \
            or any(rx.search(body) for rx in _CONFIG_LINES) or body.startswith("PROFIT LADDER"):
        return "config.loaded"
    for t, rx in _RULES:
        if rx.search(body):
            return t
    return "program.output"


def system_type(level: str) -> str:
    lvl = str(level or "info").lower()
    if lvl == "warning":
        lvl = "warn"
    return f"system.{lvl}" if f"system.{lvl}" in SEVERITY else "system.info"


def infer_type(level: str, source: str, message: str) -> str:
    """The type of a line whose writer gave its level (desk housekeeping, the supervisor, the built-in engine).

    A line's given level stands: the type is a specific one only when that type's severity agrees with it,
    otherwise ``system.<level>``."""
    lvl = str(level or "info").lower()
    if source == "program":
        return classify_line(message)
    if source == "supervisor":
        for t, rx in _SUPERVISOR:
            if rx.search(message or "") and SEVERITY[t] == lvl:
                return t
        return system_type(lvl)
    t = classify_line(message)
    return t if SEVERITY.get(t) == lvl and not t.startswith("program.") else system_type(lvl)


def severity(event_type: str | None, default: str = "info") -> str:
    return SEVERITY.get(str(event_type or ""), default)


_NUM = re.compile(r"[-+]?\d[\d,]*(?:\.\d+)?")
_SPACE = re.compile(r"\s+")


def normalise(message: str) -> str:
    """The message without its clock prefix, numbers and spacing: what repeats of one line share."""
    _, body = _body(message)
    return _SPACE.sub(" ", _NUM.sub("#", body)).strip().lower()


def fingerprint(event_type: str, message: str) -> str | None:
    """The key repeats of a line are collapsed by, or None for a line that is never collapsed."""
    t = str(event_type or "")
    if t.startswith(_NEVER_COLLAPSE):
        return None
    return hashlib.sha1(f"{t}\x00{normalise(message)}".encode("utf-8")).hexdigest()[:16]


def matches(event_type: str | None, wanted: list[str] | tuple[str, ...]) -> bool:
    """Whether a type is one of ``wanted``, where an entry may be an area ("order" or "order.*")."""
    t = str(event_type or "")
    for w in wanted:
        w = w.rstrip("*").rstrip(".")
        if t == w or t.startswith(w + "."):
            return True
    return False
