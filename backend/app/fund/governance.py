"""Who may do what in the control center, the KYC gate, and the investor lifecycle.

Management roles (separate from the desk's owner/operator login):

* ``owner``       everything, including granting roles. The PIN owner always has it.
* ``fund_admin``  keeps the books: funds, investors, commitments, capital flows, fees,
                  invites, partner security requests, letters (drafts).
* ``compliance``  the onboarding checklist, KYC overrides, letters (drafts and approval),
                  the audit trail. No capital flows.
* ``read_only``   reads the control center (the default for a desk operator with no grant).
* ``auditor``     reads the control center and its audit trail.
* ``none``        no access to the control center at all.

Investors never hold a role: their tokens carry scope ``investor`` and are refused by
``require_auth`` before any of this runs.

KYC gate: an investor becomes ``active``, and makes a first contribution, only once every
onboarding item is done (or not applicable) — or under an override that names a reason and
was approved by a second signed-in account, different from the one that asked for it.

Lifecycle: prospect → onboarding (first checklist item recorded, or an invite issued) →
active (KYC clear and a first contribution) → redeemed (fully redeemed: no capital left in
any fund). Each automatic move is written to the audit log with its trigger.
"""

from __future__ import annotations

from decimal import Decimal

from fastapi import Depends, HTTPException, Request, status

from app.fund import models
from app.security import Principal, client_ip, require_auth, step_up

ROLES = ("owner", "fund_admin", "compliance", "read_only", "auditor", "none")
ROLE_LABEL = {"owner": "Owner", "fund_admin": "Fund admin", "compliance": "Compliance", "read_only": "Read-only",
              "auditor": "Auditor", "none": "No access"}
DEFAULT_ROLE = "read_only"

_ALL_READERS = frozenset({"owner", "fund_admin", "compliance", "read_only", "auditor"})
PERMS: dict[str, frozenset[str]] = {
    "read": _ALL_READERS,
    "contact": frozenset({"owner", "fund_admin", "compliance"}),
    "books": frozenset({"owner", "fund_admin"}),
    "kyc": frozenset({"owner", "fund_admin", "compliance"}),
    "kyc_approve": frozenset({"owner", "fund_admin", "compliance"}),
    "letters": frozenset({"owner", "fund_admin", "compliance"}),
    "letters_approve": frozenset({"owner", "compliance"}),
    "partner_security": frozenset({"owner", "fund_admin"}),
    "audit": frozenset({"owner", "compliance", "auditor"}),
    "roles": frozenset({"owner"}),
}


# ── roles ────────────────────────────────────────────────────────────────────
def role_of(db, principal: Principal) -> str:
    """The management role of a signed-in desk account."""
    if principal.has_owner_powers:
        return "owner"
    models.ensure(db)
    with db.conn() as c:
        r = c.execute("SELECT role FROM fund_roles WHERE subject = ?", (principal.subject,)).fetchone()
    return r["role"] if r and r["role"] in ROLES else DEFAULT_ROLE


def can(db, principal: Principal, perm: str) -> bool:
    return role_of(db, principal) in PERMS[perm]


def list_roles(db) -> list[dict]:
    from app import operators

    models.ensure(db)
    with db.conn() as c:
        grants = {r["subject"].lower(): dict(r) for r in c.execute("SELECT * FROM fund_roles")}
    from app.config import settings

    out = [{"subject": settings.operator, "display_name": operators.owner_display(db), "role": "owner", "fixed": True,
            "granted_by": None, "granted_ts": None, "disabled": False}]
    for op in operators.listing(db)[1:]:
        g = grants.get(op["name"].lower())
        out.append({"subject": op["name"], "display_name": op["display_name"], "role": g["role"] if g else DEFAULT_ROLE, "fixed": False,
                    "granted_by": g["granted_by"] if g else None, "granted_ts": g["granted_ts"] if g else None,
                    "disabled": bool(op.get("disabled"))})
    return out


def grant(db, subject: str, role: str, by: str) -> None:
    from app import operators

    if role not in ROLES:
        raise models.FundError("role must be one of " + ", ".join(ROLES))
    names = {op["name"].lower(): op["name"] for op in operators.listing(db)[1:]}
    name = names.get((subject or "").strip().lower())
    if name is None:
        raise LookupError("no such operator account (partners never hold a management role)")
    models.ensure(db)
    with db.conn() as c:
        c.execute("INSERT INTO fund_roles(subject, role, granted_by, granted_ts) VALUES(?,?,?,?) "
                  "ON CONFLICT(subject) DO UPDATE SET role = excluded.role, granted_by = excluded.granted_by, "
                  "granted_ts = excluded.granted_ts", (name, role, by, models._now()))


def need(perm: str, verified: bool = False):
    """A route dependency: the signed-in desk account's management role allows ``perm``;
    with ``verified``, its password was also entered in the last five minutes (step-up)."""

    async def dep(principal: Principal = Depends(require_auth)) -> Principal:
        from app.deps import ctx

        db = ctx().db
        role = role_of(db, principal)
        if role not in PERMS[perm]:
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN,
                                detail=f"your management role ({ROLE_LABEL.get(role, role)}) cannot do this")
        if verified:
            step_up(principal)
        return principal

    dep.__name__ = f"need_{perm}{'_verified' if verified else ''}"
    return dep


# ── KYC gate and overrides ───────────────────────────────────────────────────
def checklist_complete(inv_row: dict) -> bool:
    import json

    stored = json.loads(inv_row.get("onboarding") or "{}")
    return all((stored.get(k) or {}).get("status") in ("done", "na") for k in models.ONBOARDING_KEYS)


def pending_items(inv_row: dict) -> list[str]:
    import json

    stored = json.loads(inv_row.get("onboarding") or "{}")
    return [label for k, label in models.ONBOARDING_ITEMS if (stored.get(k) or {}).get("status") not in ("done", "na")]


def overrides(db, investor_id: int) -> list[dict]:
    models.ensure(db)
    with db.conn() as c:
        return [dict(r) for r in c.execute("SELECT * FROM fund_kyc_overrides WHERE investor_id = ? ORDER BY id",
                                           (investor_id,))]


def active_override(db, investor_id: int) -> dict | None:
    for o in reversed(overrides(db, investor_id)):
        if o["approved_by"] and not o["revoked_ts"]:
            return o
    return None


def kyc_clear(db, inv_row: dict) -> bool:
    return checklist_complete(inv_row) or active_override(db, inv_row["id"]) is not None


def kyc_state(db, inv_row: dict) -> dict:
    ov = overrides(db, inv_row["id"])
    act = active_override(db, inv_row["id"])
    pend = next((o for o in reversed(ov) if not o["approved_by"] and not o["revoked_ts"]), None)
    return {"complete": checklist_complete(inv_row), "pending_items": pending_items(inv_row),
            "clear": checklist_complete(inv_row) or act is not None, "override": act, "override_requested": pend,
            "overrides": ov}


def require_kyc(db, inv_row: dict, what: str) -> None:
    if inv_row.get("is_test") or kyc_clear(db, inv_row):
        return
    missing = pending_items(inv_row)
    raise models.FundError(f"{what} needs every KYC item complete ({len(missing)} still pending: "
                           f"{', '.join(missing[:4])}{'…' if len(missing) > 4 else ''}) or an approved override")


def request_override(db, investor_id: int, reason: str, by: str) -> dict:
    models.require_investor(db, investor_id)
    reason = (reason or "").strip()
    if len(reason) < 10:
        raise models.FundError("give the reason for the override (10 characters at least)")
    with db.conn() as c:
        c.execute("UPDATE fund_kyc_overrides SET revoked_ts = ?, revoked_by = ? WHERE investor_id = ? "
                  "AND approved_by IS NULL AND revoked_ts IS NULL", (models._now(), by, investor_id))
        cur = c.execute("INSERT INTO fund_kyc_overrides(investor_id, reason, requested_by, requested_ts) "
                        "VALUES(?,?,?,?)", (investor_id, reason[:1000], by, models._now()))
        oid = int(cur.lastrowid)
    return next(o for o in overrides(db, investor_id) if o["id"] == oid)


def approve_override(db, investor_id: int, override_id: int, by: str) -> dict:
    o = next((x for x in overrides(db, investor_id) if x["id"] == override_id), None)
    if o is None:
        raise LookupError("no such override request")
    if o["approved_by"] or o["revoked_ts"]:
        raise models.FundError("this override request is no longer open")
    if o["requested_by"].lower() == by.lower():
        raise models.FundError("a KYC override is approved by a different account from the one that asked for it")
    with db.conn() as c:
        c.execute("UPDATE fund_kyc_overrides SET approved_by = ?, approved_ts = ? WHERE id = ?",
                  (by, models._now(), override_id))
    return next(x for x in overrides(db, investor_id) if x["id"] == override_id)


def revoke_override(db, investor_id: int, override_id: int, by: str) -> dict:
    o = next((x for x in overrides(db, investor_id) if x["id"] == override_id), None)
    if o is None:
        raise LookupError("no such override request")
    if o["revoked_ts"]:
        raise models.FundError("this override is already withdrawn")
    with db.conn() as c:
        c.execute("UPDATE fund_kyc_overrides SET revoked_by = ?, revoked_ts = ? WHERE id = ?",
                  (by, models._now(), override_id))
    return next(x for x in overrides(db, investor_id) if x["id"] == override_id)


# ── lifecycle ────────────────────────────────────────────────────────────────
def _capital_left(db, investor_id: int) -> tuple[Decimal, Decimal]:
    """(capital across funds, total ever contributed) from the books as they stand."""
    from app.fund import accounting, views

    cap, contributed = models.ZERO, models.ZERO
    for fid in views.investor_fund_ids(db, investor_id):
        b = accounting.build(db, fid)
        a = b.totals.get(investor_id)
        if a is not None:
            cap += a.capital
            contributed += a.contributed
    return cap, contributed


def advance(db, investor_id: int, trigger: str, by: str, request: Request | None = None) -> str | None:
    """Moves the investor along prospect → onboarding → active → redeemed when the facts say so;
    returns the new status (audited) or None. Never moves backwards except redeemed → active
    on a new contribution."""
    row = models.investor_row(db, investor_id)
    if row is None or row.get("deleted_at"):
        return None
    cur = row["status"]
    import json

    stored = json.loads(row["onboarding"] or "{}")
    any_item = any((v or {}).get("status") in ("done", "na") for v in stored.values())
    with db.conn() as c:
        invited = c.execute("SELECT 1 FROM fund_invites WHERE investor_id = ? LIMIT 1", (investor_id,)).fetchone()
        contributions = c.execute("SELECT COUNT(*) n FROM fund_transactions WHERE investor_id = ? AND type = "
                                  "'contribution' AND voided_ts IS NULL", (investor_id,)).fetchone()["n"]
    new = None
    if cur == "prospect" and (any_item or invited or trigger.startswith("invite")):
        new = "onboarding"
        cur = new
    if cur in ("prospect", "onboarding") and contributions and (row.get("is_test") or kyc_clear(db, row)):
        new = "active"
        cur = new
    if cur in ("active", "redeemed") and contributions:
        capital, contributed = _capital_left(db, investor_id)
        if cur == "active" and contributed > 0 and capital <= 0 and trigger.startswith(("redemption", "distribution")):
            new = "redeemed"
        elif cur == "redeemed" and capital > 0 and trigger.startswith("contribution"):
            new = "active"
    if new is None or new == row["status"]:
        return None
    with db.conn() as c:
        c.execute("UPDATE fund_investors SET status = ?, updated_ts = ? WHERE id = ?", (new, models._now(), investor_id))
    db.audit(by, "fund.investor.lifecycle", f"investor {investor_id}: {row['status']} -> {new} ({trigger})",
             client_ip(request) if request is not None else "")
    return new
