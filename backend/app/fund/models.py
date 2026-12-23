"""The fund books' tables, created idempotently on first use, and the plain reads and writes on them.

Money is stored as decimal strings ("12345.67"), never floats, and read back as
``Decimal``. Dates are ISO ``YYYY-MM-DD`` (IST calendar days). An investor's
contact details are sealed with MERIDIAN_DATA_KEY (app/crypto_store.py) like the
other secrets in the database, and never logged.
"""

from __future__ import annotations

import json
import re
import threading
from datetime import date
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation
from typing import Any

from app import crypto_store
from engine.clock import now_ist

PAISA = Decimal("0.01")
ZERO = Decimal("0.00")

FUND_STATUSES = ("active", "closed")
INVESTOR_TYPES = ("individual", "HUF", "company", "trust", "LLP")
INVESTOR_STATUSES = ("prospect", "onboarding", "active", "redeemed")
TX_TYPES = ("call", "contribution", "redemption", "distribution", "fee_payment")
# Cash that moves the fund's balance: + into the fund, - out of it. A call is only a request.
CASH_SIGN = {"contribution": 1, "redemption": -1, "distribution": -1, "fee_payment": -1}
CHECKLIST_STATUSES = ("pending", "done", "na")

ONBOARDING_ITEMS = (
    ("eligibility", "Eligibility and ticket size confirmed"),
    ("pan", "PAN"),
    ("identity", "Identity proof"),
    ("address", "Address proof"),
    ("bank", "Bank account proof"),
    ("photo", "Photograph"),
    ("fatca_crs", "FATCA/CRS self-certification"),
    ("pep_sanctions", "PEP and sanctions screening"),
    ("risk_profile", "Risk profile"),
    ("nominee", "Nominee"),
    ("fee_schedule", "Fee schedule acknowledged"),
    ("offering_document", "Offering document acknowledged"),
    ("subscription_agreement", "Subscription / contribution agreement signed"),
    ("side_letter", "Side letter (if any)"),
)
ONBOARDING_KEYS = tuple(k for k, _ in ONBOARDING_ITEMS)

DEFAULT_TERMS: dict[str, Any] = {
    "mgmt_fee_pct": 2.0,          # per year
    "mgmt_fee_basis": "nav",      # "nav" | "committed"
    "perf_fee_pct": 20.0,
    "hurdle_pct": 0.0,            # per crystallization period, on the HWM
    "hwm": True,
    "crystallization": "annual",  # "annual" | "quarterly"
    "year_end_month": 3,          # annual periods end with this month (3: the Indian financial year)
}

_SCHEMA = """
CREATE TABLE IF NOT EXISTS fund_funds (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    name        TEXT NOT NULL,
    status      TEXT NOT NULL DEFAULT 'active',
    inception   TEXT NOT NULL,
    notes       TEXT NOT NULL DEFAULT '',
    created_ts  TEXT NOT NULL,
    created_by  TEXT NOT NULL
);
-- Fee terms with the day they take effect: a change never rewrites the books before it.
CREATE TABLE IF NOT EXISTS fund_terms (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    fund_id     INTEGER NOT NULL,
    effective   TEXT NOT NULL,
    terms       TEXT NOT NULL,
    created_ts  TEXT NOT NULL,
    created_by  TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_fund_terms ON fund_terms(fund_id, effective, id);
-- An algorithm belongs to at most one fund; its equity counts from ``since``.
CREATE TABLE IF NOT EXISTS fund_algos (
    algo_id     TEXT PRIMARY KEY,
    fund_id     INTEGER NOT NULL,
    since       TEXT NOT NULL,
    added_ts    TEXT NOT NULL,
    added_by    TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS fund_investors (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    name        TEXT NOT NULL,
    type        TEXT NOT NULL DEFAULT 'individual',
    contact     TEXT NOT NULL DEFAULT '',
    status      TEXT NOT NULL DEFAULT 'prospect',
    fee_exempt  INTEGER NOT NULL DEFAULT 0,
    onboarding  TEXT NOT NULL DEFAULT '{}',
    notes       TEXT NOT NULL DEFAULT '',
    created_ts  TEXT NOT NULL,
    created_by  TEXT NOT NULL,
    updated_ts  TEXT
);
CREATE TABLE IF NOT EXISTS fund_commitments (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    investor_id INTEGER NOT NULL,
    fund_id     INTEGER NOT NULL,
    amount      TEXT NOT NULL,
    date        TEXT NOT NULL,
    created_ts  TEXT NOT NULL,
    created_by  TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS fund_transactions (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    investor_id INTEGER,
    fund_id     INTEGER NOT NULL,
    type        TEXT NOT NULL,
    amount      TEXT NOT NULL,
    date        TEXT NOT NULL,
    note        TEXT NOT NULL DEFAULT '',
    algo_id     TEXT,
    created_ts  TEXT NOT NULL,
    created_by  TEXT NOT NULL,
    voided_ts   TEXT,
    voided_by   TEXT
);
CREATE INDEX IF NOT EXISTS idx_fund_tx ON fund_transactions(fund_id, date, id);
CREATE TABLE IF NOT EXISTS fund_crystallizations (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    fund_id     INTEGER NOT NULL,
    period_end  TEXT NOT NULL,
    created_ts  TEXT NOT NULL,
    created_by  TEXT NOT NULL,
    UNIQUE(fund_id, period_end)
);
CREATE TABLE IF NOT EXISTS fund_updates (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    title       TEXT NOT NULL,
    body        TEXT NOT NULL,
    fund_id     INTEGER,
    date        TEXT NOT NULL,
    created_ts  TEXT NOT NULL,
    created_by  TEXT NOT NULL
);
-- One-time invite codes: only their SHA-256 is kept. The activation in progress
-- (username, password hash, TOTP seed sealed) waits on the row until the first code is confirmed.
CREATE TABLE IF NOT EXISTS fund_invites (
    id               INTEGER PRIMARY KEY AUTOINCREMENT,
    investor_id      INTEGER NOT NULL,
    code_hash        TEXT NOT NULL UNIQUE,
    created_ms       INTEGER NOT NULL,
    expires_ms       INTEGER NOT NULL,
    used_ms          INTEGER,
    revoked          INTEGER NOT NULL DEFAULT 0,
    created_by       TEXT NOT NULL,
    pending_username TEXT,
    pending_hash     TEXT,
    pending_totp     TEXT
);
CREATE TABLE IF NOT EXISTS fund_logins (
    investor_id   INTEGER PRIMARY KEY,
    username      TEXT NOT NULL UNIQUE COLLATE NOCASE,
    password_hash TEXT NOT NULL,
    totp_secret   TEXT NOT NULL,
    session_id    TEXT NOT NULL,
    last_step     INTEGER NOT NULL DEFAULT 0,
    disabled      INTEGER NOT NULL DEFAULT 0,
    created_ms    INTEGER NOT NULL,
    last_login_ms INTEGER
);
-- Management roles for the control center (app/fund/governance.py). The PIN owner is always
-- "owner" and is not stored; an operator with no row reads (read_only). Investors never appear.
CREATE TABLE IF NOT EXISTS fund_roles (
    subject     TEXT PRIMARY KEY COLLATE NOCASE,
    role        TEXT NOT NULL,
    granted_by  TEXT NOT NULL,
    granted_ts  TEXT NOT NULL
);
-- A KYC override: lets an investor go active / make a first contribution before every
-- checklist item is complete. Requested with a reason, approved by a different account.
CREATE TABLE IF NOT EXISTS fund_kyc_overrides (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    investor_id   INTEGER NOT NULL,
    reason        TEXT NOT NULL,
    requested_by  TEXT NOT NULL,
    requested_ts  TEXT NOT NULL,
    approved_by   TEXT,
    approved_ts   TEXT,
    revoked_by    TEXT,
    revoked_ts    TEXT
);
-- Partner sign-ins (and failed attempts on a known username), for the partner's own history.
CREATE TABLE IF NOT EXISTS fund_login_events (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    investor_id INTEGER NOT NULL,
    ts_ms       INTEGER NOT NULL,
    kind        TEXT NOT NULL,
    ok          INTEGER NOT NULL,
    ip          TEXT NOT NULL DEFAULT '',
    agent       TEXT NOT NULL DEFAULT '',
    new_device  INTEGER NOT NULL DEFAULT 0
);
CREATE INDEX IF NOT EXISTS idx_fund_login_events ON fund_login_events(investor_id, id);
-- One-time recovery codes: only their SHA-256 is kept; each is used once.
CREATE TABLE IF NOT EXISTS fund_recovery_codes (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    investor_id INTEGER NOT NULL,
    code_hash   TEXT NOT NULL UNIQUE,
    created_ms  INTEGER NOT NULL,
    used_ms     INTEGER
);
-- A partner's request to reset the authenticator, approved (or declined) by the owner.
CREATE TABLE IF NOT EXISTS fund_security_requests (
    id           INTEGER PRIMARY KEY AUTOINCREMENT,
    investor_id  INTEGER NOT NULL,
    kind         TEXT NOT NULL,
    created_ms   INTEGER NOT NULL,
    status       TEXT NOT NULL DEFAULT 'pending',
    decided_by   TEXT,
    decided_ms   INTEGER
);
"""

# Columns added after the first release: (table, column, declaration). Added on first use.
_COLUMNS = (
    ("fund_funds", "is_test", "INTEGER NOT NULL DEFAULT 0"),
    ("fund_funds", "deleted_at", "TEXT"),
    ("fund_funds", "deleted_by", "TEXT"),
    ("fund_funds", "delete_reason", "TEXT"),
    ("fund_investors", "is_test", "INTEGER NOT NULL DEFAULT 0"),
    ("fund_investors", "deleted_at", "TEXT"),
    ("fund_investors", "deleted_by", "TEXT"),
    ("fund_investors", "delete_reason", "TEXT"),
    ("fund_funds", "close_reason", "TEXT"),
    ("fund_transactions", "void_reason", "TEXT"),
    ("fund_transactions", "deleted_at", "TEXT"),
    ("fund_transactions", "deleted_by", "TEXT"),
    ("fund_transactions", "delete_reason", "TEXT"),
    ("fund_commitments", "voided_at", "TEXT"),
    ("fund_commitments", "voided_by", "TEXT"),
    ("fund_commitments", "void_reason", "TEXT"),
    ("fund_commitments", "updated_at", "TEXT"),
    ("fund_commitments", "updated_by", "TEXT"),
    ("fund_updates", "deleted_at", "TEXT"),
    ("fund_updates", "deleted_by", "TEXT"),
    ("fund_updates", "delete_reason", "TEXT"),
    ("fund_updates", "investor_id", "INTEGER"),
    # Letters written before the approval step were published when written.
    ("fund_updates", "status", "TEXT NOT NULL DEFAULT 'published'"),
    ("fund_updates", "updated_ts", "TEXT"),
    ("fund_updates", "updated_by", "TEXT"),
    ("fund_updates", "submitted_by", "TEXT"),
    ("fund_updates", "submitted_ts", "TEXT"),
    ("fund_updates", "approved_by", "TEXT"),
    ("fund_updates", "approved_ts", "TEXT"),
    ("fund_updates", "unpublished_by", "TEXT"),
    ("fund_updates", "unpublished_ts", "TEXT"),
    ("fund_logins", "password_changed_ms", "INTEGER"),
)

_ready: set[str] = set()
_ready_lock = threading.Lock()


class FundError(ValueError):
    """A request the owner can fix: a bad amount, an unknown fund, a date out of range."""


def ensure(db) -> None:
    key = str(db.path)
    if key in _ready:
        return
    with _ready_lock:
        if key in _ready:
            return
        with db.conn() as c:
            c.executescript(_SCHEMA)
            have: dict[str, set[str]] = {}
            for table, col, decl in _COLUMNS:
                if table not in have:
                    have[table] = {r["name"] for r in c.execute(f"PRAGMA table_info({table})")}
                if col not in have[table]:
                    c.execute(f"ALTER TABLE {table} ADD COLUMN {col} {decl}")
                    have[table].add(col)
        _ready.add(key)


def _now() -> str:
    return now_ist().isoformat(timespec="seconds")


def today() -> str:
    return now_ist().date().isoformat()


# ── values ───────────────────────────────────────────────────────────────────
def money(v) -> Decimal:
    """A stored or computed amount, rounded half-up to the paisa."""
    if isinstance(v, Decimal):
        return v.quantize(PAISA, rounding=ROUND_HALF_UP)
    return Decimal(str(v if v is not None else 0)).quantize(PAISA, rounding=ROUND_HALF_UP)


def parse_amount(v, allow_zero: bool = False) -> Decimal:
    """An amount from a request: positive, at most two decimals (no silent rounding)."""
    try:
        d = Decimal(str(v).strip())
    except (InvalidOperation, ValueError, AttributeError):
        raise FundError("amount must be a number")
    if not d.is_finite():
        raise FundError("amount must be a number")
    if d != d.quantize(PAISA):
        raise FundError("amount has more than two decimals (paisa)")
    if d < 0 or (d == 0 and not allow_zero):
        raise FundError("amount must be positive")
    if d > Decimal("1e13"):
        raise FundError("amount is too large")
    return d.quantize(PAISA)


_DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")


def parse_date(v: str | None, default: str | None = None) -> str:
    s = (v or default or "").strip()
    if not _DATE_RE.match(s):
        raise FundError("date must be YYYY-MM-DD")
    try:
        date.fromisoformat(s)
    except ValueError:
        raise FundError("date is not a calendar day")
    return s


def clean_terms(given: dict | None, base: dict | None = None) -> dict:
    """Fee terms merged over ``base`` (or the defaults), each value checked."""
    out = dict(base or DEFAULT_TERMS)
    for k, v in (given or {}).items():
        if k not in DEFAULT_TERMS:
            raise FundError(f"unknown term {k!r}")
        out[k] = v
    for k in ("mgmt_fee_pct", "perf_fee_pct", "hurdle_pct"):
        try:
            f = float(out[k])
        except (TypeError, ValueError):
            raise FundError(f"{k} must be a number")
        if not 0 <= f <= 100:
            raise FundError(f"{k} must be between 0 and 100")
        out[k] = f
    if out["mgmt_fee_basis"] not in ("nav", "committed"):
        raise FundError("mgmt_fee_basis must be nav or committed")
    if out["crystallization"] not in ("annual", "quarterly"):
        raise FundError("crystallization must be annual or quarterly")
    out["hwm"] = bool(out["hwm"])
    try:
        m = int(out["year_end_month"])
    except (TypeError, ValueError):
        raise FundError("year_end_month must be 1-12")
    if not 1 <= m <= 12:
        raise FundError("year_end_month must be 1-12")
    out["year_end_month"] = m
    return out


# ── funds ────────────────────────────────────────────────────────────────────
def _fund_row(c, fund_id: int) -> dict | None:
    r = c.execute("SELECT * FROM fund_funds WHERE id = ?", (fund_id,)).fetchone()
    return dict(r) if r else None


def terms_history(db, fund_id: int) -> list[dict]:
    ensure(db)
    with db.conn() as c:
        rows = c.execute("SELECT effective, terms FROM fund_terms WHERE fund_id = ? ORDER BY effective, id",
                         (fund_id,)).fetchall()
    return [{"effective": r["effective"], "terms": json.loads(r["terms"])} for r in rows]


def terms_on(history: list[dict], day: str) -> dict:
    """The terms in effect on ``day``: the latest change effective on or before it (else the first)."""
    current = history[0]["terms"] if history else dict(DEFAULT_TERMS)
    for h in history:
        if h["effective"] <= day:
            current = h["terms"]
        else:
            break
    return current


def fund_algo_rows(db, fund_id: int | None = None) -> list[dict]:
    ensure(db)
    with db.conn() as c:
        if fund_id is None:
            rows = c.execute("SELECT * FROM fund_algos ORDER BY fund_id, since, algo_id").fetchall()
        else:
            rows = c.execute("SELECT * FROM fund_algos WHERE fund_id = ? ORDER BY since, algo_id",
                             (fund_id,)).fetchall()
    return [dict(r) for r in rows]


def get_fund(db, fund_id: int) -> dict | None:
    ensure(db)
    with db.conn() as c:
        row = _fund_row(c, fund_id)
    if row is None:
        return None
    hist = terms_history(db, fund_id)
    row["is_test"] = bool(row.get("is_test"))
    row["terms"] = terms_on(hist, today())
    row["terms_history"] = hist
    row["algos"] = fund_algo_rows(db, fund_id)
    return row


def require_fund(db, fund_id: int) -> dict:
    f = get_fund(db, fund_id)
    if f is None:
        raise LookupError("no such fund")
    return f


def list_funds(db, include_deleted: bool = False, include_test: bool = True) -> list[dict]:
    """Funds by id. A deleted fund is left out unless asked for; ``include_test=False``
    leaves out test funds too (firm totals, reports)."""
    ensure(db)
    where = []
    if not include_deleted:
        where.append("deleted_at IS NULL")
    if not include_test:
        where.append("is_test = 0")
    sql = "SELECT id FROM fund_funds" + (" WHERE " + " AND ".join(where) if where else "") + " ORDER BY id"
    with db.conn() as c:
        ids = [r["id"] for r in c.execute(sql)]
    return [get_fund(db, i) for i in ids]


def _live_flows(c, column: str, value: int) -> int:
    """Live (not voided) commitments and transactions that name this fund or investor."""
    n = c.execute(f"SELECT COUNT(*) n FROM fund_transactions WHERE {column} = ? AND voided_ts IS NULL",
                  (value,)).fetchone()["n"]
    return n + c.execute(f"SELECT COUNT(*) n FROM fund_commitments WHERE {column} = ? AND voided_at IS NULL",
                         (value,)).fetchone()["n"]


def _set_test(c, kind: str, ident: int, is_test: bool) -> None:
    """Marks a fund or investor as test data (kept out of AUM, NAV totals and reports).
    Refused once real books name it: test and real money never share a fund."""
    table, column = ("fund_funds", "fund_id") if kind == "fund" else ("fund_investors", "investor_id")
    row = c.execute(f"SELECT is_test FROM {table} WHERE id = ?", (ident,)).fetchone()
    if row is None:
        raise LookupError(f"no such {kind}")
    if bool(row["is_test"]) == bool(is_test):
        return
    if _live_flows(c, column, ident):
        raise FundError(f"this {kind} has commitments or capital flows booked: void them before changing "
                        "whether it is test data")
    c.execute(f"UPDATE {table} SET is_test = ? WHERE id = ?", (int(bool(is_test)), ident))


def soft_delete(db, kind: str, ident: int, by: str, reason: str) -> dict:
    """Hides a fund or investor (the row stays, with who, when and why). Refused while live
    capital flows or commitments name it, unless it is test data: void them first."""
    table, column = ("fund_funds", "fund_id") if kind == "fund" else ("fund_investors", "investor_id")
    reason = (reason or "").strip()
    if len(reason) < 3:
        raise FundError("give a reason for the deletion (kept in the audit trail)")
    ensure(db)
    with db.tx() as c:
        row = c.execute(f"SELECT * FROM {table} WHERE id = ?", (ident,)).fetchone()
        if row is None:
            raise LookupError(f"no such {kind}")
        if row["deleted_at"]:
            raise FundError(f"this {kind} is already deleted")
        if not row["is_test"] and c.execute(f"SELECT COUNT(*) n FROM fund_transactions WHERE {column} = ? "
                                            "AND voided_ts IS NULL", (ident,)).fetchone()["n"]:
            raise FundError(f"this {kind} has live capital flows: void them (with a reason) before deleting it")
        c.execute(f"UPDATE {table} SET deleted_at = ?, deleted_by = ?, delete_reason = ? WHERE id = ?",
                  (_now(), by, reason[:500], ident))
        if kind == "fund":
            # Its algorithms are free to join another fund.
            c.execute("DELETE FROM fund_algos WHERE fund_id = ?", (ident,))
    return dict(row)


def restore(db, kind: str, ident: int) -> None:
    table = "fund_funds" if kind == "fund" else "fund_investors"
    ensure(db)
    with db.conn() as c:
        row = c.execute(f"SELECT deleted_at FROM {table} WHERE id = ?", (ident,)).fetchone()
        if row is None:
            raise LookupError(f"no such {kind}")
        if not row["deleted_at"]:
            raise FundError(f"this {kind} is not deleted")
        c.execute(f"UPDATE {table} SET deleted_at = NULL, deleted_by = NULL, delete_reason = NULL WHERE id = ?",
                  (ident,))


def create_fund(db, name: str, inception: str, terms: dict | None, by: str, notes: str = "",
                status: str = "active", is_test: bool = False) -> dict:
    ensure(db)
    name = (name or "").strip()
    if not name or len(name) > 80:
        raise FundError("name is required (80 characters at most)")
    if status not in FUND_STATUSES:
        raise FundError("status must be active or closed")
    inception = parse_date(inception)
    t = clean_terms(terms)
    with db.tx() as c:
        cur = c.execute("INSERT INTO fund_funds(name, status, inception, notes, created_ts, created_by, is_test) "
                        "VALUES(?,?,?,?,?,?,?)", (name, status, inception, notes or "", _now(), by, int(bool(is_test))))
        fid = int(cur.lastrowid)
        c.execute("INSERT INTO fund_terms(fund_id, effective, terms, created_ts, created_by) VALUES(?,?,?,?,?)",
                  (fid, inception, json.dumps(t), _now(), by))
    return require_fund(db, fid)


def update_fund(db, fund_id: int, by: str, name: str | None = None, status: str | None = None,
                inception: str | None = None, notes: str | None = None, terms: dict | None = None,
                terms_effective: str | None = None, is_test: bool | None = None,
                close_reason: str | None = None) -> tuple[dict, list[str]]:
    """Returns the fund and the names of the fields that changed. All of them, or none when one is refused."""
    f = require_fund(db, fund_id)
    changed = []
    sets, args = [], []
    if name is not None:
        n = name.strip()
        if not n or len(n) > 80:
            raise FundError("name is required (80 characters at most)")
        sets.append("name = ?")
        args.append(n)
        changed.append("name")
    if status is not None:
        if status not in FUND_STATUSES:
            raise FundError("status must be active or closed")
        sets.append("status = ?")
        args.append(status)
        changed.append("status")
    if inception is not None:
        inc = parse_date(inception)
        with db.conn() as c:
            first = c.execute("SELECT MIN(date) d FROM fund_transactions WHERE fund_id = ? AND voided_ts IS NULL "
                              "AND type != 'call'", (fund_id,)).fetchone()["d"]
        if first and first < inc:
            raise FundError("inception cannot be after the fund's first booked cash flow")
        sets.append("inception = ?")
        args.append(inc)
        changed.append("inception")
    if notes is not None:
        sets.append("notes = ?")
        args.append(notes[:4000])
        changed.append("notes")
    if close_reason:
        sets.append("close_reason = ?")
        args.append(close_reason)
        changed.append(f"closed with override: {close_reason[:200]}")
    if terms is not None:
        eff = parse_date(terms_effective, today())
        new = clean_terms(terms, terms_on(terms_history(db, fund_id), eff))
    with db.tx() as c:
        if is_test is not None:
            _set_test(c, "fund", fund_id, is_test)
            changed.append(f"is_test={is_test}")
        if sets:
            c.execute(f"UPDATE fund_funds SET {', '.join(sets)} WHERE id = ?", (*args, fund_id))
        if inception is not None:
            # The first terms row follows the inception date.
            first = c.execute("SELECT id FROM fund_terms WHERE fund_id = ? ORDER BY effective, id LIMIT 1",
                              (fund_id,)).fetchone()
            if first:
                c.execute("UPDATE fund_terms SET effective = ? WHERE id = ? AND effective > ?",
                          (parse_date(inception), first["id"], parse_date(inception)))
        if terms is not None:
            c.execute("INSERT INTO fund_terms(fund_id, effective, terms, created_ts, created_by) VALUES(?,?,?,?,?)",
                      (fund_id, max(eff, f["inception"]), json.dumps(new), _now(), by))
            changed.append(f"terms from {eff}")
    return require_fund(db, fund_id), changed


def add_algo(db, fund_id: int, algo_id: str, by: str, since: str | None = None) -> dict:
    f = require_fund(db, fund_id)
    if not db.algo(algo_id):
        raise LookupError("no such algorithm")
    since = parse_date(since, f["inception"])
    with db.tx() as c:
        row = c.execute("SELECT fund_id FROM fund_algos WHERE algo_id = ?", (algo_id,)).fetchone()
        if row:
            raise FundError("this algorithm already belongs to a fund" if row["fund_id"] != fund_id
                            else "this algorithm is already in this fund")
        current = [r["algo_id"] for r in c.execute("SELECT algo_id FROM fund_algos WHERE fund_id = ?", (fund_id,))]
        if len(current) == 1:
            # Cash flows booked without an account went to the only algorithm; name it on them
            # before a second account makes them ambiguous.
            c.execute("UPDATE fund_transactions SET algo_id = ? WHERE fund_id = ? AND algo_id IS NULL",
                      (current[0], fund_id))
        c.execute("INSERT INTO fund_algos(algo_id, fund_id, since, added_ts, added_by) VALUES(?,?,?,?,?)",
                  (algo_id, fund_id, since, _now(), by))
    return require_fund(db, fund_id)


def remove_algo(db, fund_id: int, algo_id: str) -> dict:
    require_fund(db, fund_id)
    with db.conn() as c:
        row = c.execute("SELECT 1 FROM fund_algos WHERE fund_id = ? AND algo_id = ?", (fund_id, algo_id)).fetchone()
        if not row:
            raise LookupError("this algorithm is not in this fund")
        used = c.execute("SELECT COUNT(*) n FROM fund_transactions WHERE fund_id = ? AND algo_id = ? "
                         "AND voided_ts IS NULL", (fund_id, algo_id)).fetchone()["n"]
        if used:
            raise FundError("cash flows are booked to this algorithm's account: it cannot leave the fund "
                            "without rewriting the books")
        c.execute("DELETE FROM fund_algos WHERE fund_id = ? AND algo_id = ?", (fund_id, algo_id))
    return require_fund(db, fund_id)


def fund_of_algo(db, algo_id: str) -> int | None:
    ensure(db)
    with db.conn() as c:
        r = c.execute("SELECT fund_id FROM fund_algos WHERE algo_id = ?", (algo_id,)).fetchone()
    return int(r["fund_id"]) if r else None


# ── investors ────────────────────────────────────────────────────────────────
def _contact_aad(investor_id: int) -> str:
    return f"fund_investors:{int(investor_id)}:contact"


def _seal_contact(investor_id: int, contact: dict | None) -> str:
    if not contact:
        return ""
    return crypto_store.seal_text(json.dumps(contact, sort_keys=True), _contact_aad(investor_id))


def _open_contact(investor_id: int, stored: str) -> dict | None:
    if not stored:
        return None
    try:
        return json.loads(crypto_store.open_text(stored, _contact_aad(investor_id)))
    except (crypto_store.Unreadable, ValueError):
        return {"unreadable": True}


def clean_contact(contact: dict | None) -> dict:
    if contact is None:
        return {}
    if not isinstance(contact, dict):
        raise FundError("contact must be an object")
    out = {}
    for k, v in contact.items():
        if not isinstance(k, str) or len(k) > 40:
            raise FundError("contact field names are short text")
        if v is None:
            continue
        s = str(v).strip()
        if len(s) > 500:
            raise FundError("contact fields are 500 characters at most")
        if s:
            out[k] = s
    return out


def clean_onboarding(given: dict | None, existing: dict, by: str) -> dict:
    out = {k: dict(v) for k, v in (existing or {}).items()}
    for k, v in (given or {}).items():
        if k not in ONBOARDING_KEYS:
            raise FundError(f"unknown onboarding item {k!r}")
        if not isinstance(v, dict):
            raise FundError("each onboarding item is an object: status, date, expires")
        st = v.get("status", out.get(k, {}).get("status", "pending"))
        if st not in CHECKLIST_STATUSES:
            raise FundError("onboarding status must be pending, done or na")
        item = {"status": st, "date": parse_date(v["date"]) if v.get("date") else (today() if st != "pending" else None),
                "by": by}
        if v.get("expires"):
            item["expires"] = parse_date(v["expires"])
        out[k] = item
    return out


def onboarding_view(stored: dict) -> list[dict]:
    return [{"key": k, "label": label, **({"status": "pending", "date": None, "by": None} | (stored.get(k) or {}))}
            for k, label in ONBOARDING_ITEMS]


def _investor_view(row: dict, with_contact: bool) -> dict:
    out = {k: row[k] for k in ("id", "name", "type", "status", "notes", "created_ts", "updated_ts")}
    out["fee_exempt"] = bool(row["fee_exempt"])
    out["is_test"] = bool(row.get("is_test"))
    out["deleted"] = {"at": row["deleted_at"], "by": row.get("deleted_by"), "reason": row.get("delete_reason")} \
        if row.get("deleted_at") else None
    onboarding = json.loads(row["onboarding"] or "{}")
    out["onboarding"] = onboarding_view(onboarding)
    out["onboarding_done"] = sum(1 for i in out["onboarding"] if i["status"] in ("done", "na"))
    out["onboarding_total"] = len(out["onboarding"])
    out["onboarding_complete"] = out["onboarding_done"] == out["onboarding_total"]
    out["contact"] = _open_contact(row["id"], row["contact"]) if with_contact else None
    return out


def investor_row(db, investor_id: int) -> dict | None:
    ensure(db)
    with db.conn() as c:
        r = c.execute("SELECT * FROM fund_investors WHERE id = ?", (investor_id,)).fetchone()
    return dict(r) if r else None


def get_investor(db, investor_id: int, with_contact: bool = False) -> dict | None:
    row = investor_row(db, investor_id)
    return _investor_view(row, with_contact) if row else None


def list_investors(db, with_contact: bool = False, include_deleted: bool = False,
                   include_test: bool = True) -> list[dict]:
    ensure(db)
    where = []
    if not include_deleted:
        where.append("deleted_at IS NULL")
    if not include_test:
        where.append("is_test = 0")
    sql = "SELECT * FROM fund_investors" + (" WHERE " + " AND ".join(where) if where else "") + " ORDER BY id"
    with db.conn() as c:
        rows = [dict(r) for r in c.execute(sql)]
    return [_investor_view(r, with_contact) for r in rows]


def create_investor(db, by: str, name: str, type: str = "individual", contact: dict | None = None,
                    status: str = "prospect", fee_exempt: bool = False, onboarding: dict | None = None,
                    notes: str = "", is_test: bool = False) -> dict:
    ensure(db)
    name = (name or "").strip()
    if not name or len(name) > 120:
        raise FundError("name is required (120 characters at most)")
    if type not in INVESTOR_TYPES:
        raise FundError("type must be one of " + ", ".join(INVESTOR_TYPES))
    if status not in INVESTOR_STATUSES:
        raise FundError("status must be one of " + ", ".join(INVESTOR_STATUSES))
    ob = clean_onboarding(onboarding, {}, by)
    ct = clean_contact(contact)
    with db.tx() as c:
        cur = c.execute("INSERT INTO fund_investors(name, type, status, fee_exempt, onboarding, notes, created_ts, "
                        "created_by, is_test) VALUES(?,?,?,?,?,?,?,?,?)",
                        (name, type, status, int(bool(fee_exempt)), json.dumps(ob), (notes or "")[:4000], _now(), by,
                         int(bool(is_test))))
        iid = int(cur.lastrowid)
        if ct:
            c.execute("UPDATE fund_investors SET contact = ? WHERE id = ?", (_seal_contact(iid, ct), iid))
    return get_investor(db, iid, with_contact=True)


def update_investor(db, investor_id: int, by: str, fields: dict, is_test: bool | None = None) -> tuple[dict, list[str]]:
    row = investor_row(db, investor_id)
    if row is None:
        raise LookupError("no such investor")
    sets, args, changed = [], [], []
    if "name" in fields and fields["name"] is not None:
        n = fields["name"].strip()
        if not n or len(n) > 120:
            raise FundError("name is required (120 characters at most)")
        sets.append("name = ?")
        args.append(n)
        changed.append("name")
    if fields.get("type") is not None:
        if fields["type"] not in INVESTOR_TYPES:
            raise FundError("type must be one of " + ", ".join(INVESTOR_TYPES))
        sets.append("type = ?")
        args.append(fields["type"])
        changed.append("type")
    if fields.get("status") is not None:
        if fields["status"] not in INVESTOR_STATUSES:
            raise FundError("status must be one of " + ", ".join(INVESTOR_STATUSES))
        sets.append("status = ?")
        args.append(fields["status"])
        changed.append("status")
    if fields.get("fee_exempt") is not None:
        sets.append("fee_exempt = ?")
        args.append(int(bool(fields["fee_exempt"])))
        changed.append("fee_exempt")
    if fields.get("notes") is not None:
        sets.append("notes = ?")
        args.append(fields["notes"][:4000])
        changed.append("notes")
    if fields.get("contact") is not None:
        sets.append("contact = ?")
        args.append(_seal_contact(investor_id, clean_contact(fields["contact"])))
        changed.append("contact")       # which field, never its value
    if fields.get("onboarding") is not None:
        ob = clean_onboarding(fields["onboarding"], json.loads(row["onboarding"] or "{}"), by)
        sets.append("onboarding = ?")
        args.append(json.dumps(ob))
        changed.append("onboarding " + ",".join(sorted(fields["onboarding"])))
    if sets:
        sets.append("updated_ts = ?")
        args.append(_now())
    with db.tx() as c:
        if is_test is not None:
            _set_test(c, "investor", investor_id, is_test)
            changed.append(f"is_test={is_test}")
        if sets:
            c.execute(f"UPDATE fund_investors SET {', '.join(sets)} WHERE id = ?", (*args, investor_id))
    return get_investor(db, investor_id, with_contact=True), changed


def require_investor(db, investor_id: int) -> dict:
    row = investor_row(db, investor_id)
    if row is None:
        raise LookupError("no such investor")
    return row


# ── commitments and transactions ─────────────────────────────────────────────
def check_pairing(inv_row: dict, fund: dict) -> None:
    """Test data and real books never mix, and nothing new is booked against a deleted record."""
    if inv_row.get("deleted_at"):
        raise FundError("this investor is deleted: restore it first")
    if fund.get("deleted_at"):
        raise FundError("this fund is deleted: restore it first")
    if bool(inv_row.get("is_test")) != bool(fund.get("is_test")):
        raise FundError("a test investor can only be booked in a test fund, and a real investor "
                        "only in a real fund")


ZERO_COMMITMENT = "A commitment must be more than zero; to reduce one, amend or void it"


def commitment_amount(amount) -> Decimal:
    amt = parse_amount(amount, allow_zero=True)
    if amt <= 0:
        raise FundError(ZERO_COMMITMENT)
    return amt


def add_commitment(db, investor_id: int, fund_id: int, amount, day: str | None, by: str) -> dict:
    check_pairing(require_investor(db, investor_id), require_fund(db, fund_id))
    amt = commitment_amount(amount)
    d = parse_date(day, today())
    with db.conn() as c:
        cur = c.execute("INSERT INTO fund_commitments(investor_id, fund_id, amount, date, created_ts, created_by) "
                        "VALUES(?,?,?,?,?,?)", (investor_id, fund_id, str(amt), d, _now(), by))
        cid = int(cur.lastrowid)
    return {"id": cid, "investor_id": investor_id, "fund_id": fund_id, "amount": float(amt), "date": d}


def commitment_row(db, commitment_id: int) -> dict:
    ensure(db)
    with db.conn() as c:
        r = c.execute("SELECT * FROM fund_commitments WHERE id = ?", (commitment_id,)).fetchone()
    if r is None:
        raise LookupError("no such commitment")
    out = dict(r)
    out["amount"] = Decimal(out["amount"])
    return out


def amend_commitment(db, commitment_id: int, amount, day: str | None, by: str) -> tuple[dict, dict]:
    """A new amount (and optionally date) for a live commitment; returns (before, after)."""
    before = commitment_row(db, commitment_id)
    if before["voided_at"]:
        raise FundError("this commitment is voided")
    amt = commitment_amount(amount)
    d = parse_date(day, before["date"])
    with db.conn() as c:
        c.execute("UPDATE fund_commitments SET amount = ?, date = ?, updated_at = ?, updated_by = ? WHERE id = ?",
                  (str(amt), d, _now(), by, commitment_id))
    return before, commitment_row(db, commitment_id)


def void_commitment(db, commitment_id: int, by: str, reason: str) -> dict:
    row = commitment_row(db, commitment_id)
    if row["voided_at"]:
        raise FundError("this commitment is already voided")
    reason = (reason or "").strip()
    if len(reason) < 3:
        raise FundError("give a reason for voiding the commitment")
    with db.conn() as c:
        c.execute("UPDATE fund_commitments SET voided_at = ?, voided_by = ?, void_reason = ? WHERE id = ?",
                  (_now(), by, reason[:500], commitment_id))
    return row


def commitment_view(c: dict) -> dict:
    return {"id": c["id"], "investor_id": c["investor_id"], "fund_id": c["fund_id"], "amount": float(c["amount"]),
            "date": c["date"], "voided": bool(c.get("voided_at")), "voided_at": c.get("voided_at"),
            "voided_by": c.get("voided_by"), "void_reason": c.get("void_reason"), "updated_at": c.get("updated_at"),
            "updated_by": c.get("updated_by"), "created_by": c.get("created_by")}


def commitments(db, fund_id: int | None = None, investor_id: int | None = None,
                include_voided: bool = False) -> list[dict]:
    ensure(db)
    where, args = [], []
    if not include_voided:
        where.append("voided_at IS NULL")
    if fund_id is not None:
        where.append("fund_id = ?")
        args.append(fund_id)
    if investor_id is not None:
        where.append("investor_id = ?")
        args.append(investor_id)
    sql = "SELECT * FROM fund_commitments" + (" WHERE " + " AND ".join(where) if where else "") + " ORDER BY date, id"
    with db.conn() as c:
        rows = [dict(r) for r in c.execute(sql, args)]
    for r in rows:
        r["amount"] = Decimal(r["amount"])
    return rows


def transactions(db, fund_id: int | None = None, investor_id: int | None = None,
                 include_voided: bool = False, include_deleted: bool = False) -> list[dict]:
    ensure(db)
    where, args = [], []
    if fund_id is not None:
        where.append("fund_id = ?")
        args.append(fund_id)
    if investor_id is not None:
        where.append("investor_id = ?")
        args.append(investor_id)
    if not include_voided:
        where.append("voided_ts IS NULL")
    if not include_deleted:
        where.append("deleted_at IS NULL")
    sql = "SELECT * FROM fund_transactions" + (" WHERE " + " AND ".join(where) if where else "") + " ORDER BY date, id"
    with db.conn() as c:
        rows = [dict(r) for r in c.execute(sql, args)]
    for r in rows:
        r["amount"] = Decimal(r["amount"])
    return rows


def insert_transaction(db, fund_id: int, investor_id: int | None, type_: str, amount: Decimal, day: str,
                       note: str, algo_id: str | None, by: str) -> int:
    with db.conn() as c:
        cur = c.execute("INSERT INTO fund_transactions(investor_id, fund_id, type, amount, date, note, algo_id, "
                        "created_ts, created_by) VALUES(?,?,?,?,?,?,?,?,?)",
                        (investor_id, fund_id, type_, str(amount), day, (note or "")[:500], algo_id, _now(), by))
        return int(cur.lastrowid)


def void_transaction(db, tx_id: int, by: str, reason: str = "") -> dict:
    ensure(db)
    with db.conn() as c:
        r = c.execute("SELECT * FROM fund_transactions WHERE id = ?", (tx_id,)).fetchone()
        if r is None or r["deleted_at"]:
            raise LookupError("no such transaction")
        if r["voided_ts"]:
            raise FundError("this transaction is already voided")
        c.execute("UPDATE fund_transactions SET voided_ts = ?, voided_by = ?, void_reason = ? WHERE id = ?",
                  (_now(), by, (reason or "").strip()[:500] or None, tx_id))
    return dict(r)


def delete_transaction(db, tx_id: int, by: str, reason: str) -> dict:
    """Hides a transaction from every list. Only a voided one (its money already out of the
    books), or one in a test fund, can be deleted; the row stays for the audit trail."""
    ensure(db)
    reason = (reason or "").strip()
    if len(reason) < 3:
        raise FundError("give a reason for the deletion (kept in the audit trail)")
    with db.conn() as c:
        r = c.execute("SELECT t.*, f.is_test FROM fund_transactions t JOIN fund_funds f ON f.id = t.fund_id "
                      "WHERE t.id = ?", (tx_id,)).fetchone()
        if r is None or r["deleted_at"]:
            raise LookupError("no such transaction")
        if not r["voided_ts"] and not r["is_test"]:
            raise FundError("void the transaction (with a reason) before deleting it")
        c.execute("UPDATE fund_transactions SET deleted_at = ?, deleted_by = ?, delete_reason = ? WHERE id = ?",
                  (_now(), by, reason[:500], tx_id))
    return dict(r)


def tx_view(r: dict) -> dict:
    return {"id": r["id"], "investor_id": r["investor_id"], "fund_id": r["fund_id"], "type": r["type"],
            "amount": float(r["amount"]), "date": r["date"], "note": r["note"], "algo_id": r["algo_id"],
            "created_ts": r["created_ts"], "created_by": r["created_by"], "voided": bool(r.get("voided_ts")),
            "voided_ts": r.get("voided_ts"), "voided_by": r.get("voided_by"), "void_reason": r.get("void_reason")}


def crystallization_dates(db, fund_id: int) -> set[str]:
    ensure(db)
    with db.conn() as c:
        return {r["period_end"] for r in c.execute("SELECT period_end FROM fund_crystallizations WHERE fund_id = ?",
                                                   (fund_id,))}


def add_crystallization(db, fund_id: int, period_end: str, by: str) -> None:
    with db.conn() as c:
        c.execute("INSERT OR IGNORE INTO fund_crystallizations(fund_id, period_end, created_ts, created_by) "
                  "VALUES(?,?,?,?)", (fund_id, period_end, _now(), by))


# ── letters to investors ─────────────────────────────────────────────────────
# A letter is written as a draft, sent for compliance approval, and published only when an
# account other than its author (and its last editor) approves it. A published letter can be
# withdrawn (unpublished) and edited again, which takes it back through approval.
LETTER_STATUSES = ("draft", "pending_approval", "published", "unpublished")


def _letter_target(db, fund_id: int | None, investor_id: int | None) -> None:
    if fund_id is not None and investor_id is not None:
        raise FundError("a letter goes to one fund, one investor, or everyone: not both")
    if fund_id is not None:
        require_fund(db, fund_id)
    if investor_id is not None:
        require_investor(db, investor_id)


def _clean_letter(title: str, body: str) -> tuple[str, str]:
    title = (title or "").strip()
    if not title or len(title) > 200:
        raise FundError("title is required (200 characters at most)")
    if not (body or "").strip() or len(body) > 20000:
        raise FundError("body is required (20,000 characters at most)")
    return title, body


def letter(db, letter_id: int) -> dict:
    ensure(db)
    with db.conn() as c:
        r = c.execute("SELECT * FROM fund_updates WHERE id = ?", (letter_id,)).fetchone()
    if r is None or r["deleted_at"]:
        raise LookupError("no such letter")
    return dict(r)


def add_update(db, title: str, body: str, fund_id: int | None, day: str | None, by: str,
               investor_id: int | None = None, status: str = "draft") -> dict:
    """A new letter: a draft unless ``status='published'`` (used only by seeding scripts)."""
    ensure(db)
    title, body = _clean_letter(title, body)
    _letter_target(db, fund_id, investor_id)
    if status not in LETTER_STATUSES:
        raise FundError("unknown letter status")
    d = parse_date(day, today())
    with db.conn() as c:
        cur = c.execute("INSERT INTO fund_updates(title, body, fund_id, investor_id, date, status, created_ts, created_by) "
                        "VALUES(?,?,?,?,?,?,?,?)", (title, body, fund_id, investor_id, d, status, _now(), by))
        uid = int(cur.lastrowid)
    return letter(db, uid)


def edit_update(db, letter_id: int, by: str, fields: dict) -> tuple[dict, list[str]]:
    """Edits a draft, a letter waiting for approval or a withdrawn one; it goes back to draft.
    A published letter must be unpublished first."""
    cur = letter(db, letter_id)
    if cur["status"] == "published":
        raise FundError("unpublish the letter before editing it")
    title, body = _clean_letter(fields.get("title", cur["title"]), fields.get("body", cur["body"]))
    fund_id = fields["fund_id"] if "fund_id" in fields else cur["fund_id"]
    investor_id = fields["investor_id"] if "investor_id" in fields else cur["investor_id"]
    _letter_target(db, fund_id, investor_id)
    d = parse_date(fields.get("date") or cur["date"])
    changed = [k for k, v in (("title", title), ("body", body), ("fund_id", fund_id), ("investor_id", investor_id),
                              ("date", d)) if v != cur[k]]
    with db.conn() as c:
        c.execute("UPDATE fund_updates SET title = ?, body = ?, fund_id = ?, investor_id = ?, date = ?, status = 'draft', "
                  "updated_ts = ?, updated_by = ?, submitted_by = NULL, submitted_ts = NULL, approved_by = NULL, "
                  "approved_ts = NULL WHERE id = ?", (title, body, fund_id, investor_id, d, _now(), by, letter_id))
    return letter(db, letter_id), changed


def submit_update(db, letter_id: int, by: str) -> dict:
    cur = letter(db, letter_id)
    if cur["status"] not in ("draft", "unpublished"):
        raise FundError(f"a {cur['status'].replace('_', ' ')} letter cannot be sent for approval")
    with db.conn() as c:
        c.execute("UPDATE fund_updates SET status = 'pending_approval', submitted_by = ?, submitted_ts = ? WHERE id = ?",
                  (by, _now(), letter_id))
    return letter(db, letter_id)


def approve_update(db, letter_id: int, by: str) -> dict:
    """Compliance approval publishes the letter. The approver is never its author or last editor."""
    cur = letter(db, letter_id)
    if cur["status"] != "pending_approval":
        raise FundError("only a letter sent for approval can be approved")
    authors = {(cur["created_by"] or "").lower(), (cur["updated_by"] or "").lower()} - {""}
    if by.lower() in authors:
        raise FundError("a letter is approved by someone other than the person who wrote or last edited it")
    with db.conn() as c:
        c.execute("UPDATE fund_updates SET status = 'published', approved_by = ?, approved_ts = ? WHERE id = ?",
                  (by, _now(), letter_id))
    return letter(db, letter_id)


def unpublish_update(db, letter_id: int, by: str) -> dict:
    cur = letter(db, letter_id)
    if cur["status"] not in ("published", "pending_approval"):
        raise FundError("only a published letter (or one waiting for approval) can be withdrawn")
    with db.conn() as c:
        c.execute("UPDATE fund_updates SET status = 'unpublished', unpublished_by = ?, unpublished_ts = ? WHERE id = ?",
                  (by, _now(), letter_id))
    return letter(db, letter_id)


def delete_update(db, letter_id: int, by: str, reason: str) -> dict:
    """Hides a letter (soft delete). A published one is withdrawn from the portal first."""
    cur = letter(db, letter_id)
    if cur["status"] in ("published", "pending_approval"):
        raise FundError("withdraw (unpublish) the letter before deleting it")
    reason = (reason or "").strip()
    if len(reason) < 3:
        raise FundError("give a reason for the deletion (kept in the audit trail)")
    with db.conn() as c:
        c.execute("UPDATE fund_updates SET deleted_at = ?, deleted_by = ?, delete_reason = ? WHERE id = ?",
                  (_now(), by, reason[:500], letter_id))
    return cur


_LETTER_FIELDS = ("id", "title", "body", "fund_id", "investor_id", "date", "status", "created_ts", "created_by",
                  "updated_ts", "updated_by", "submitted_by", "submitted_ts", "approved_by", "approved_ts",
                  "unpublished_by", "unpublished_ts")


def updates(db, fund_ids: set[int] | None = None, investor_id: int | None = None,
            published_only: bool = False) -> list[dict]:
    """Newest first. For an investor (``fund_ids`` given): only published letters to those funds,
    to that investor, or to everyone."""
    ensure(db)
    with db.conn() as c:
        rows = [dict(r) for r in c.execute(f"SELECT {', '.join(_LETTER_FIELDS)} FROM fund_updates "
                                           "WHERE deleted_at IS NULL ORDER BY date DESC, id DESC")]
    if published_only or fund_ids is not None:
        rows = [r for r in rows if r["status"] == "published"]
    if fund_ids is not None:
        rows = [r for r in rows if (r["investor_id"] is None and (r["fund_id"] is None or r["fund_id"] in fund_ids))
                or (r["investor_id"] is not None and r["investor_id"] == investor_id)]
    return rows


# ── hard purge (owner only) ──────────────────────────────────────────────────
# Every table that names a fund or an investor. backend/scripts/purge_test_records.py must
# stay consistent with these lists.
PURGE_TABLES_FUND = ("fund_terms", "fund_algos", "fund_commitments", "fund_transactions", "fund_crystallizations",
                     "fund_updates")
PURGE_TABLES_INVESTOR = ("fund_commitments", "fund_transactions", "fund_invites", "fund_logins",
                         "fund_kyc_overrides", "fund_login_events", "fund_recovery_codes", "fund_security_requests",
                         "fund_updates")
MONEY_TYPES = ("contribution", "redemption", "distribution", "fee_payment")


def money_moved(c, column: str, ident: int) -> int:
    q = ",".join("?" for _ in MONEY_TYPES)
    return c.execute(f"SELECT COUNT(*) n FROM fund_transactions WHERE {column} = ? AND voided_ts IS NULL "
                     f"AND type IN ({q})", (ident, *MONEY_TYPES)).fetchone()["n"]


def purge(db, kind: str, ident: int) -> dict:
    """Removes a fund or an investor and every row that names it, for good. Only for test
    records, or ones no money ever moved through (no live contribution, redemption,
    distribution or fee payment). Returns the rows removed per table."""
    ensure(db)
    table, column, others = (("fund_funds", "fund_id", PURGE_TABLES_FUND) if kind == "fund"
                             else ("fund_investors", "investor_id", PURGE_TABLES_INVESTOR))
    with db.tx() as c:
        row = c.execute(f"SELECT * FROM {table} WHERE id = ?", (ident,)).fetchone()
        if row is None:
            raise LookupError(f"no such {kind}")
        if not row["is_test"] and money_moved(c, column, ident):
            raise FundError(f"money has moved through this {kind}: it can be deleted (soft) but not purged")
        if kind == "fund":
            others_inv = c.execute("SELECT COUNT(*) n FROM fund_transactions WHERE fund_id = ? AND voided_ts IS NULL "
                                   "AND investor_id IN (SELECT id FROM fund_investors WHERE is_test = 0)",
                                   (ident,)).fetchone()["n"] if row["is_test"] else 0
            if others_inv:
                raise FundError("real investors have live flows in this fund: it cannot be purged")
        removed = {}
        for t in others:
            removed[t] = c.execute(f"DELETE FROM {t} WHERE {column} = ?", (ident,)).rowcount
        removed[table] = c.execute(f"DELETE FROM {table} WHERE id = ?", (ident,)).rowcount
    return {"row": dict(row), "removed": {k: v for k, v in removed.items() if v}}
