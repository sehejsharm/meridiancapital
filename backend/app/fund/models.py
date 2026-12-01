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
"""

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
    row["terms"] = terms_on(hist, today())
    row["terms_history"] = hist
    row["algos"] = fund_algo_rows(db, fund_id)
    return row


def require_fund(db, fund_id: int) -> dict:
    f = get_fund(db, fund_id)
    if f is None:
        raise LookupError("no such fund")
    return f


def list_funds(db) -> list[dict]:
    ensure(db)
    with db.conn() as c:
        ids = [r["id"] for r in c.execute("SELECT id FROM fund_funds ORDER BY id")]
    return [get_fund(db, i) for i in ids]


def create_fund(db, name: str, inception: str, terms: dict | None, by: str, notes: str = "",
                status: str = "active") -> dict:
    ensure(db)
    name = (name or "").strip()
    if not name or len(name) > 80:
        raise FundError("name is required (80 characters at most)")
    if status not in FUND_STATUSES:
        raise FundError("status must be active or closed")
    inception = parse_date(inception)
    t = clean_terms(terms)
    with db.conn() as c:
        cur = c.execute("INSERT INTO fund_funds(name, status, inception, notes, created_ts, created_by) "
                        "VALUES(?,?,?,?,?,?)", (name, status, inception, notes or "", _now(), by))
        fid = int(cur.lastrowid)
        c.execute("INSERT INTO fund_terms(fund_id, effective, terms, created_ts, created_by) VALUES(?,?,?,?,?)",
                  (fid, inception, json.dumps(t), _now(), by))
    return require_fund(db, fid)


def update_fund(db, fund_id: int, by: str, name: str | None = None, status: str | None = None,
                inception: str | None = None, notes: str | None = None, terms: dict | None = None,
                terms_effective: str | None = None) -> tuple[dict, list[str]]:
    """Returns the fund and the names of the fields that changed."""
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
    with db.conn() as c:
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
        eff = parse_date(terms_effective, today())
        new = clean_terms(terms, terms_on(terms_history(db, fund_id), eff))
        with db.conn() as c:
            c.execute("INSERT INTO fund_terms(fund_id, effective, terms, created_ts, created_by) VALUES(?,?,?,?,?)",
                      (fund_id, max(eff, f["inception"]), json.dumps(new), _now(), by))
        changed.append(f"terms from {eff}")
    return require_fund(db, fund_id), changed


def add_algo(db, fund_id: int, algo_id: str, by: str, since: str | None = None) -> dict:
    f = require_fund(db, fund_id)
    if not db.algo(algo_id):
        raise LookupError("no such algorithm")
    since = parse_date(since, f["inception"])
    with db.conn() as c:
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
    onboarding = json.loads(row["onboarding"] or "{}")
    out["onboarding"] = onboarding_view(onboarding)
    out["onboarding_done"] = sum(1 for i in out["onboarding"] if i["status"] in ("done", "na"))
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


def list_investors(db, with_contact: bool = False) -> list[dict]:
    ensure(db)
    with db.conn() as c:
        rows = [dict(r) for r in c.execute("SELECT * FROM fund_investors ORDER BY id")]
    return [_investor_view(r, with_contact) for r in rows]


def create_investor(db, by: str, name: str, type: str = "individual", contact: dict | None = None,
                    status: str = "prospect", fee_exempt: bool = False, onboarding: dict | None = None,
                    notes: str = "") -> dict:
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
    with db.conn() as c:
        cur = c.execute("INSERT INTO fund_investors(name, type, status, fee_exempt, onboarding, notes, created_ts, "
                        "created_by) VALUES(?,?,?,?,?,?,?,?)",
                        (name, type, status, int(bool(fee_exempt)), json.dumps(ob), (notes or "")[:4000], _now(), by))
        iid = int(cur.lastrowid)
        if ct:
            c.execute("UPDATE fund_investors SET contact = ? WHERE id = ?", (_seal_contact(iid, ct), iid))
    return get_investor(db, iid, with_contact=True)


def update_investor(db, investor_id: int, by: str, fields: dict) -> tuple[dict, list[str]]:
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
        with db.conn() as c:
            c.execute(f"UPDATE fund_investors SET {', '.join(sets)} WHERE id = ?", (*args, investor_id))
    return get_investor(db, investor_id, with_contact=True), changed


def require_investor(db, investor_id: int) -> dict:
    row = investor_row(db, investor_id)
    if row is None:
        raise LookupError("no such investor")
    return row


# ── commitments and transactions ─────────────────────────────────────────────
def add_commitment(db, investor_id: int, fund_id: int, amount, day: str | None, by: str) -> dict:
    require_investor(db, investor_id)
    require_fund(db, fund_id)
    amt = parse_amount(amount)
    d = parse_date(day, today())
    with db.conn() as c:
        cur = c.execute("INSERT INTO fund_commitments(investor_id, fund_id, amount, date, created_ts, created_by) "
                        "VALUES(?,?,?,?,?,?)", (investor_id, fund_id, str(amt), d, _now(), by))
        cid = int(cur.lastrowid)
    return {"id": cid, "investor_id": investor_id, "fund_id": fund_id, "amount": float(amt), "date": d}


def commitments(db, fund_id: int | None = None, investor_id: int | None = None) -> list[dict]:
    ensure(db)
    where, args = [], []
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
                 include_voided: bool = False) -> list[dict]:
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


def void_transaction(db, tx_id: int, by: str) -> dict:
    ensure(db)
    with db.conn() as c:
        r = c.execute("SELECT * FROM fund_transactions WHERE id = ?", (tx_id,)).fetchone()
        if r is None:
            raise LookupError("no such transaction")
        if r["voided_ts"]:
            raise FundError("this transaction is already voided")
        c.execute("UPDATE fund_transactions SET voided_ts = ?, voided_by = ? WHERE id = ?", (_now(), by, tx_id))
    return dict(r)


def tx_view(r: dict) -> dict:
    return {"id": r["id"], "investor_id": r["investor_id"], "fund_id": r["fund_id"], "type": r["type"],
            "amount": float(r["amount"]), "date": r["date"], "note": r["note"], "algo_id": r["algo_id"],
            "created_ts": r["created_ts"], "created_by": r["created_by"], "voided": bool(r.get("voided_ts"))}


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
def add_update(db, title: str, body: str, fund_id: int | None, day: str | None, by: str) -> dict:
    ensure(db)
    title = (title or "").strip()
    if not title or len(title) > 200:
        raise FundError("title is required (200 characters at most)")
    if not (body or "").strip() or len(body) > 20000:
        raise FundError("body is required (20,000 characters at most)")
    if fund_id is not None:
        require_fund(db, fund_id)
    d = parse_date(day, today())
    with db.conn() as c:
        cur = c.execute("INSERT INTO fund_updates(title, body, fund_id, date, created_ts, created_by) "
                        "VALUES(?,?,?,?,?,?)", (title, body, fund_id, d, _now(), by))
        uid = int(cur.lastrowid)
    return {"id": uid, "title": title, "body": body, "fund_id": fund_id, "date": d}


def updates(db, fund_ids: set[int] | None = None) -> list[dict]:
    """Newest first; with ``fund_ids``, only letters to those funds and to everyone (no fund)."""
    ensure(db)
    with db.conn() as c:
        rows = [dict(r) for r in c.execute("SELECT id, title, body, fund_id, date, created_ts, created_by "
                                           "FROM fund_updates ORDER BY date DESC, id DESC")]
    if fund_ids is not None:
        rows = [r for r in rows if r["fund_id"] is None or r["fund_id"] in fund_ids]
    return rows
