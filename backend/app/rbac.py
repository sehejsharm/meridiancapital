"""Desk roles, and what each one may do, enforced on every desk route.

Roles (the investor portal is separate: its tokens never pass ``require_auth``):

* ``owner``   the PIN account. Everything, always. Not stored: it is the account.
* ``founder`` an operator account with everything the owner can do (the owner's
              decision of 2 Dec 2026: both founders hold full powers). What stays the
              PIN account's alone is what is tied to that account itself: its PIN, and
              passkeys, which sign in as the owner.
* ``admin``   runs the desk like a trader, and also reads unredacted logs and
              verifies the audit chain. Cannot manage accounts or roles.
* ``trader``  exactly what every operator account could do before roles existed:
              the whole desk except the owner-only actions. Every operator that
              existed before this change reads as ``trader`` (their stored role is
              ``operator``), so nobody gains or loses anything on upgrade (D6).
* ``risk``    reads everything; may stop, halt, flatten and sell (never start);
              research notes; verifies the audit chain.
* ``ops``     reads everything; the trading calendar (not today's: that starts or
              stops programs) and the reliability page (acknowledging alerts, test
              alerts, the after-close check).
* ``auditor`` reads everything, exports the audit log and verifies its chain.

The map below names one permission for every route the API serves; a route that
is not in it is refused (fail closed), and tests/test_rbac.py walks every route
for every role. The owner-only gates (``require_owner``, the step-up) and the
fund's management roles (app/fund/governance.py) still run after this check:
a permission here is necessary, never sufficient.

Who holds which role is the owner's decision (D6); only the owner changes roles,
with the password re-entered (step-up), and every change is audited.
"""

from __future__ import annotations

import logging

from fastapi import HTTPException, Request, status

log = logging.getLogger("meridian.rbac")

OWNER, ADMIN, TRADER, RISK, OPS, AUDITOR = "owner", "admin", "trader", "risk", "ops", "auditor"
FOUNDER = "founder"
ROLES = (OWNER, FOUNDER, ADMIN, TRADER, RISK, OPS, AUDITOR)
# Roles that hold every owner power (require_owner, the algorithms' code, real money, accounts).
FULL_POWER = frozenset({OWNER, FOUNDER})
# Roles the owner may give an operator account (the owner role is the PIN account's alone).
ASSIGNABLE = (FOUNDER, ADMIN, TRADER, RISK, OPS, AUDITOR)
ROLE_LABEL = {OWNER: "Owner", FOUNDER: "Founder", ADMIN: "Admin", TRADER: "Trader", RISK: "Risk", OPS: "Ops", AUDITOR: "Auditor"}
ROLE_SUMMARY = {
    OWNER: "Everything, including accounts, roles, code and real money.",
    FOUNDER: "Everything the owner can do: accounts, roles, code and real money.",
    ADMIN: "The whole desk like a trader, plus unredacted logs and audit verification.",
    TRADER: "The whole desk except the owner-only actions (what every operator could do before roles).",
    RISK: "Reads everything; may stop, halt, flatten and sell, never start.",
    OPS: "Reads everything; the trading calendar of the days to come and the reliability page.",
    AUDITOR: "Reads everything; exports and verifies the audit log.",
}
# What an operator account's stored role reads as. "operator" is every account from before roles.
LEGACY = {"operator": TRADER}
DEFAULT_NEW_OPERATOR = TRADER

_ALL = frozenset(ROLES)
PERMS: dict[str, frozenset[str]] = {
    # Signing in and out, one's own account, password, authenticator and notifications.
    "enroll": _ALL,
    "self": _ALL,
    "desk.read": _ALL,
    "devices.read": _ALL,
    "audit.read": _ALL,
    # The control center: every desk role reaches it; its management role decides what it may do there.
    "fund": _ALL,
    "audit.verify": frozenset({OWNER, ADMIN, RISK, AUDITOR}),
    "audit.export": frozenset({OWNER, AUDITOR}),
    "logs.raw": frozenset({OWNER, ADMIN}),
    # Trading actions keep their own gates on top of these (owner-only, step-up, typed phrases).
    "trade.start": frozenset({OWNER, ADMIN, TRADER}),
    "trade.stop": frozenset({OWNER, ADMIN, TRADER, RISK}),
    "calendar": frozenset({OWNER, ADMIN, TRADER, OPS}),
    "research.write": frozenset({OWNER, ADMIN, TRADER, RISK}),
    "algos.rename": frozenset({OWNER, ADMIN, TRADER}),
    "ops.write": frozenset({OWNER, ADMIN, TRADER, OPS}),
    # Accounts, roles, devices, passkeys, code, real money, risk settings.
    "owner": frozenset({OWNER}),
}
# Not desk permissions: who may call these is decided elsewhere (nobody signed in, or the partner portal).
PUBLIC, INVESTOR = "public", "investor"

_P = {
    "public": [
        ("POST", "/api/auth/login"), ("POST", "/api/auth/device/claim"), ("GET", "/api/auth/passkeys/available"),
        ("POST", "/api/auth/passkeys/authenticate/options"), ("POST", "/api/auth/passkeys/authenticate"),
        ("GET", "/health"), ("GET", "/api/public/status"),
    ],
    "enroll": [
        ("GET", "/api/auth/me"), ("POST", "/api/auth/logout"), ("POST", "/api/auth/renew"),
        ("GET", "/api/auth/totp"), ("POST", "/api/auth/totp/enroll"), ("POST", "/api/auth/totp/confirm"),
        ("GET", "/api/rbac"),
    ],
    "self": [
        ("POST", "/api/auth/verify"), ("POST", "/api/auth/ws-ticket"), ("PATCH", "/api/operators/me"),
        ("POST", "/api/operators/me/password"), ("POST", "/api/audit/presentation"),
        ("GET", "/api/push"), ("POST", "/api/push/subscribe"), ("POST", "/api/push/unsubscribe"),
        ("POST", "/api/push/remove"), ("POST", "/api/push/test"), ("DELETE", "/api/auth/totp"), ("POST", "/api/auth/totp/recovery-codes"),
        # One's own saved views (Blotter, Journal, Reports filters); the owner may also delete anyone's.
        ("POST", "/api/views"), ("DELETE", "/api/views/{view_id}"),
    ],
    "devices.read": [("GET", "/api/auth/devices"), ("GET", "/api/auth/passkeys")],
    "audit.read": [("GET", "/api/audit"), ("GET", "/api/audit/retention")],
    "audit.verify": [("GET", "/api/audit/verify")],
    "audit.export": [("GET", "/api/audit.csv")],
    "logs.raw": [("GET", "/api/logs.csv"), ("GET", "/api/logs.txt")],
    "desk.read": [
        ("GET", p) for p in (
            "/api/status", "/api/snapshot", "/api/trades", "/api/events", "/api/events/types", "/api/equity",
            "/api/reports/eod", "/api/runs", "/api/commands", "/api/replay",
            "/api/control/holidays", "/api/control/special-sessions", "/api/control/exit-settings",
            "/api/tuning", "/api/tuning/programs",
            "/api/algos", "/api/algos/gate-catalogue", "/api/algos/{algo_id}", "/api/algos/{algo_id}/shadow",
            "/api/health/detail", "/api/news", "/api/market/nifty", "/api/market/chain", "/api/desk/metrics",
            "/api/desk/early-signs",
            "/api/market/flow", "/api/market/expiry-outlook", "/api/ticker", "/api/reports", "/api/reports.csv",
            "/api/reports.pdf", "/api/tax", "/api/tax.csv", "/api/tax.pdf", "/api/tearsheet", "/api/tearsheet.pdf",
            "/api/logs", "/api/research", "/api/research/execution", "/api/research/rules",
            "/api/research/ticks.csv", "/api/research/candles.csv", "/api/trades/{trade_id}/detail",
            "/api/research/expectation", "/api/trades/paths/coverage", "/api/trades/{trade_id}/path",
            "/api/marketdata/providers", "/api/backtests", "/api/backtests/{backtest_id}",
            "/api/backtests/{backtest_id}/compare", "/api/reliability", "/api/reliability/alerts",
            "/api/reliability/host", "/api/reliability/close-check", "/api/reliability/slo",
            "/api/views", "/api/trade-reviews", "/api/trades/{trade_id}/review", "/api/alerts", "/api/alerts/count",
            "/api/premarket", "/api/planner/week",
        )
    ],
    "trade.start": [
        ("POST", "/api/control/engine/start"), ("POST", "/api/control/engine/restart"),
        ("POST", "/api/control/resume"), ("POST", "/api/control/reload-scrip"), ("POST", "/api/control/schedule"),
        ("POST", "/api/algos/{algo_id}/start"),
    ],
    "trade.stop": [
        ("POST", "/api/control/engine/stop"), ("POST", "/api/control/halt"), ("POST", "/api/control/flatten"),
        ("POST", "/api/control/sell-now"), ("POST", "/api/control/nuke"), ("POST", "/api/algos/{algo_id}/stop"),
    ],
    "calendar": [
        ("POST", "/api/planner/notes"),
        ("POST", "/api/control/holidays"), ("DELETE", "/api/control/holidays/{day}"),
        ("POST", "/api/control/special-sessions"), ("DELETE", "/api/control/special-sessions/{day}"),
    ],
    # Research notes and post-trade reviews: annotations, never a trade's figures.
    "research.write": [("POST", "/api/research/expectation"), ("POST", "/api/trades/{trade_id}/review")],
    "algos.rename": [("PATCH", "/api/algos/{algo_id}")],
    "ops.write": [
        ("POST", "/api/reliability/ack"), ("POST", "/api/reliability/alerts/test"),
        ("POST", "/api/reliability/close-check/run"), ("POST", "/api/alerts/ack"), ("POST", "/api/premarket/tick"),
    ],
    "owner": [
        ("POST", "/api/auth/sessions/revoke-all"), ("POST", "/api/auth/devices/{device_id}/approve"),
        ("POST", "/api/auth/devices/{device_id}/deny"), ("DELETE", "/api/auth/devices/{device_id}"),
        ("POST", "/api/auth/passkeys/register/options"), ("POST", "/api/auth/passkeys/register"),
        ("DELETE", "/api/auth/passkeys/{credential_id}"),
        ("GET", "/api/operators"), ("POST", "/api/operators"), ("POST", "/api/operators/{name}/password"),
        ("POST", "/api/operators/{name}/disable"), ("POST", "/api/operators/{name}/enable"),
        ("DELETE", "/api/operators/{name}"), ("POST", "/api/operators/{name}/role"),
        ("POST", "/api/operators/{name}/totp/required"), ("DELETE", "/api/operators/{name}/totp"),
        ("POST", "/api/audit/retention"),
        ("POST", "/api/control/mode"), ("POST", "/api/control/exit-settings"),
        ("POST", "/api/control/exit-settings/reset"), ("POST", "/api/tuning"), ("POST", "/api/tuning/reset"),
        ("POST", "/api/algos"), ("GET", "/api/algos/{algo_id}/versions/{version_id}"),
        ("GET", "/api/algos/{algo_id}/diff"), ("POST", "/api/algos/{algo_id}/activate"),
        ("POST", "/api/algos/{algo_id}/mode"), ("POST", "/api/algos/{algo_id}/switch"),
        ("GET", "/api/algos/{algo_id}/removal"), ("DELETE", "/api/algos/{algo_id}"), ("POST", "/api/algos/{algo_id}/shadow"),
        ("POST", "/api/backtests"), ("DELETE", "/api/backtests/{backtest_id}"),
    ],
}

ROUTES: dict[tuple[str, str], str] = {}
for _perm, _routes in _P.items():
    for _key in _routes:
        if _key in ROUTES:
            raise RuntimeError(f"route {_key} is mapped twice")
        ROUTES[_key] = _perm


def _prefix_perm(path: str) -> str | None:
    if path.startswith("/api/fund/"):
        return "fund"
    if path.startswith("/api/investor/"):
        return INVESTOR
    return None


def permission_for(method: str, path: str) -> str | None:
    """The permission a route needs, or None when the route is not in the map (refused)."""
    method = "GET" if method == "HEAD" else method.upper()
    return ROUTES.get((method, path)) or _prefix_perm(path)


def normalize(stored: str | None) -> str:
    """An operator account's stored role as a desk role. Anything unknown is the least
    privileged reader (auditor) rather than an error that would lock the account out."""
    r = (stored or "").strip().lower()
    r = LEGACY.get(r, r)
    if r == OWNER:
        return AUDITOR   # the owner role is never stored for an operator account
    return r if r in ROLES else AUDITOR


def role_allows(role: str, perm: str) -> bool:
    if role in FULL_POWER:
        return perm in PERMS
    return role in PERMS.get(perm, frozenset())


def can(principal, perm: str) -> bool:
    if getattr(principal, "restricted", False) and perm != "enroll":
        return False
    return role_allows(getattr(principal, "desk_role", None) or OWNER, perm)


def perms_of(role: str) -> list[str]:
    return sorted(p for p in PERMS if role_allows(role, p))


def denied_detail(role: str) -> str:
    return f"your desk role ({ROLE_LABEL.get(role, role)}) cannot do this"


OWNER_ONLY_DETAIL = "owner only"
RESTRICTED_DETAIL = "set up your authenticator first (the owner requires it for this account)"


def enforce(principal, request: Request) -> None:
    """403 unless the principal's desk role holds the permission this route needs."""
    route = request.scope.get("route")
    path = getattr(route, "path", None) or request.scope.get("path", "")
    perm = permission_for(request.method, path)
    if perm is None:
        log.error("no desk permission is mapped for %s %s: refused", request.method, path)
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="this route has no permission mapped")
    if perm in (PUBLIC, INVESTOR):
        # A desk token on an open or partner route: nothing to add here.
        return
    if getattr(principal, "restricted", False) and perm != "enroll":
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=RESTRICTED_DETAIL)
    role = getattr(principal, "desk_role", None) or OWNER
    if not role_allows(role, perm):
        # Owner-only routes answer exactly as they always have (the dashboard reads this).
        detail = OWNER_ONLY_DETAIL if perm in ("owner", "logs.raw") else denied_detail(role)
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=detail)
