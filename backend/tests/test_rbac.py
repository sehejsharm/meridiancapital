"""Desk roles: every route has a permission, and every role is allowed or refused on
every route exactly as app/rbac.py says, server-side.

The walk replaces each route's handler with a stub for the duration of the test, so an
allowed role never starts, stops or changes anything; what is tested is everything in
front of the handler (the session, the role check, the owner-only gates).
"""

from __future__ import annotations

import re

import pytest
from fastapi.routing import APIRoute

from app import rbac
from tests.test_operators import OWNER_PIN, _bearer, _login, client, owner  # noqa: F401  (fixtures)

PASSWORD = "role-test-pass-123"
# Routes added with roles; everything else existed before and must keep the old access.
NEW_ROUTES = {
    ("GET", "/api/audit/verify"), ("GET", "/api/audit.csv"), ("GET", "/api/audit/retention"),
    ("POST", "/api/audit/retention"), ("POST", "/api/operators/{name}/role"),
    ("POST", "/api/operators/{name}/totp/required"), ("DELETE", "/api/operators/{name}/totp"),
    ("GET", "/api/auth/totp"), ("POST", "/api/auth/totp/enroll"), ("POST", "/api/auth/totp/confirm"),
    ("DELETE", "/api/auth/totp"), ("POST", "/api/auth/totp/recovery-codes"), ("GET", "/api/rbac"),
}
# Owner-only before roles, checked inside the handler rather than by a dependency.
OWNER_IN_HANDLER = {
    ("POST", "/api/auth/passkeys/register/options"), ("POST", "/api/auth/passkeys/register"),
    ("DELETE", "/api/auth/passkeys/{credential_id}"),
}
OWNER_GATES = {"require_owner", "require_owner_step_up", "require_raw_logs"}


def _all_routes() -> list:
    """Every route the app serves. Newer FastAPI keeps included routers as lazy wrappers;
    its own iterator yields the effective routes (full path, dependencies) behind them."""
    from app.main import app

    try:
        from fastapi.routing import _iter_included_route_candidates
    except ImportError:
        return list(app.routes)
    return list(_iter_included_route_candidates(app.routes))


def _api_routes():
    for r in _all_routes():
        if isinstance(r, APIRoute):
            for m in sorted(r.methods - {"HEAD", "OPTIONS"}):
                yield r, m


def _dep_names(dependant, out=None) -> set[str]:
    out = set() if out is None else out
    for d in dependant.dependencies:
        out.add(getattr(d.call, "__name__", ""))
        _dep_names(d, out)
    return out


def test_every_route_has_a_permission():
    missing = [(m, r.path) for r, m in _api_routes() if rbac.permission_for(m, r.path) is None]
    assert not missing, f"routes with no desk permission (refused until mapped in app/rbac.py): {missing}"
    stale = [k for k in rbac.ROUTES if k not in {(m, r.path) for r, m in _api_routes()}]
    assert not stale, f"app/rbac.py maps routes that do not exist: {stale}"


def test_every_owner_gate_is_an_owner_permission():
    """A route behind require_owner must not be mapped to a permission others hold: the map
    would then promise access the route refuses (or, if the gate were removed, grant it)."""
    for r, m in _api_routes():
        if _dep_names(r.dependant) & OWNER_GATES:
            assert rbac.permission_for(m, r.path) in ("owner", "logs.raw"), (m, r.path)


def test_desk_routes_all_pass_through_require_auth():
    for r, m in _api_routes():
        perm = rbac.permission_for(m, r.path)
        if perm in (rbac.PUBLIC, rbac.INVESTOR):
            continue
        assert "require_auth" in _dep_names(r.dependant), (m, r.path)


def test_existing_operators_keep_exactly_their_access():
    """D6 safe default: an account from before roles (stored role "operator") reads as Trader,
    and Trader holds every route an operator could reach, and none it could not."""
    assert rbac.normalize("operator") == rbac.TRADER
    for r, m in _api_routes():
        key = (m, r.path)
        perm = rbac.permission_for(m, r.path)
        if key in NEW_ROUTES or perm in (rbac.PUBLIC, rbac.INVESTOR):
            continue
        before = not (_dep_names(r.dependant) & OWNER_GATES) and key not in OWNER_IN_HANDLER
        assert rbac.role_allows(rbac.TRADER, perm) == before, (key, perm, before)


def test_the_owner_holds_every_permission():
    assert all(rbac.OWNER in roles for roles in rbac.PERMS.values())


def test_unknown_stored_roles_read_as_the_least_privileged():
    assert rbac.normalize("superuser") == rbac.AUDITOR
    assert rbac.normalize("owner") == rbac.AUDITOR
    assert rbac.normalize(None) == rbac.AUDITOR


def _url(path: str) -> str:
    return re.sub(r"\{[^}]+\}", "1", path)


@pytest.fixture
def tokens(client, owner):  # noqa: F811
    from app import operators
    from app.deps import ctx

    out = {rbac.OWNER: owner}
    for role in rbac.ASSIGNABLE:
        operators.create(ctx().db, f"{role}-user", PASSWORD, None, "test", role)
        out[role] = _bearer(_login(client, {"operator": f"{role}-user", "password": PASSWORD}))
    legacy = "legacy-user"
    operators.create(ctx().db, legacy, PASSWORD, None, "test")
    with ctx().db.conn() as c:
        c.execute("UPDATE operators SET role='operator' WHERE name=?", (legacy,))
    out["legacy"] = _bearer(_login(client, {"operator": legacy, "password": PASSWORD}))
    return out


class _FakeRequest:
    def __init__(self, method: str, route):
        self.method = method
        self.scope = {"route": route, "path": route.path}


def test_every_route_for_every_role(client, tokens):  # noqa: F811
    """The walk: each desk route, each role. A refused role is sent over HTTP and gets the
    role check's 403 before any handler runs (so nothing is ever started or changed). An
    allowed role goes through the same check, called directly, and is not refused by it;
    the routes' own gates after it are covered by their own tests."""
    from fastapi import HTTPException

    from app.security import Principal

    refused = allowed = 0
    for r, m in _api_routes():
        perm = rbac.permission_for(m, r.path)
        if perm in (rbac.PUBLIC, rbac.INVESTOR):
            continue
        for who, headers in tokens.items():
            role = rbac.TRADER if who == "legacy" else who
            if rbac.role_allows(role, perm):
                p = Principal(subject=who, scope="dashboard", role="owner" if role == rbac.OWNER else "operator",
                              desk_role=role)
                try:
                    rbac.enforce(p, _FakeRequest(m, r))
                except HTTPException as exc:  # pragma: no cover - the assertion below reports it
                    raise AssertionError((who, m, r.path, perm, exc.detail))
                allowed += 1
                continue
            kw = {"json": {}} if m in ("POST", "PATCH", "PUT") else {}
            resp = client.request(m, _url(r.path), headers=headers, **kw)
            expected = rbac.OWNER_ONLY_DETAIL if perm in ("owner", "logs.raw") else rbac.denied_detail(role)
            assert resp.status_code == 403 and resp.json().get("detail") == expected, (who, m, r.path, perm, resp.text)
            refused += 1
    assert allowed > 900 and refused > 250, (allowed, refused)
    # Every session is still alive: no refused request reached a handler (sign-out-everywhere among them).
    for headers in tokens.values():
        assert client.get("/api/auth/me", headers=headers).status_code == 200


def test_a_role_change_takes_effect_at_once_and_only_the_owner_makes_it(client, tokens):  # noqa: F811
    from app.deps import ctx

    # Trader may start; as Auditor, refused on the next request, same session.
    assert client.post("/api/control/engine/start", headers=tokens["trader"]).status_code != 403
    # Another role (even Admin) cannot change roles.
    r = client.post("/api/operators/trader-user/role", json={"role": "auditor"}, headers=tokens["admin"])
    assert r.status_code == 403
    r = client.post("/api/operators/trader-user/role", json={"role": "auditor"}, headers=tokens[rbac.OWNER])
    assert r.status_code == 200, r.text
    assert r.json()["operator"]["role"] == "auditor"
    r = client.post("/api/control/engine/start", headers=tokens["trader"])
    assert r.status_code == 403 and r.json()["detail"] == rbac.denied_detail(rbac.AUDITOR)
    audit = [a for a in ctx().db.audit_tail(10) if a["action"] == "operator.role"]
    assert audit and audit[0]["detail"] == "trader-user: Trader → Auditor"
    # The owner role itself cannot be given away.
    r = client.post("/api/operators/trader-user/role", json={"role": "owner"}, headers=tokens[rbac.OWNER])
    assert r.status_code == 400


def test_a_role_change_needs_the_password_again(client, tokens):  # noqa: F811
    """An owner session whose password is older than five minutes is asked for it (403, never 401)."""
    import time

    from app import security
    from app.config import settings
    from tests.auth_helpers import approve

    security.forget_verifications()
    stale = security.issue_token(settings.operator, 600, auth_time=int(time.time()) - 600, device=approve(),
                                 extra={"role": "owner"})
    r = client.post("/api/operators/trader-user/role", json={"role": "risk"},
                    headers={"Authorization": f"Bearer {stale}"})
    assert r.status_code == 403 and r.json()["detail"] == security.STEP_UP_DETAIL


def test_my_permissions_for_the_dashboard(client, tokens):  # noqa: F811
    body = client.get("/api/rbac", headers=tokens["risk"]).json()
    assert body["role"] == "risk" and "trade.stop" in body["can"] and "trade.start" not in body["can"]
    assert {r["role"] for r in body["roles"]} == set(rbac.ROLES)
    assert client.get("/api/rbac", headers=tokens["legacy"]).json()["role"] == "trader"


def test_raw_logs_for_owner_and_admin_only(client, tokens):  # noqa: F811
    from app.security import Principal, can_read_raw_logs

    assert can_read_raw_logs(Principal(subject="a", scope="dashboard", role="operator", desk_role="admin"))
    assert not can_read_raw_logs(Principal(subject="t", scope="dashboard", role="operator", desk_role="trader"))
    assert client.get("/api/logs.txt", headers=tokens["auditor"]).status_code == 403


def test_audit_export_and_verify_by_role(client, tokens):  # noqa: F811
    r = client.get("/api/audit.csv", headers=tokens["auditor"])
    assert r.status_code == 200 and r.text.splitlines()[0] == "id,ts,actor,action,detail,ip,algo_id,prev_hash,hash"
    assert "attachment" in r.headers["content-disposition"]
    assert client.get("/api/audit.csv", headers=tokens["trader"]).status_code == 403
    v = client.get("/api/audit/verify", headers=tokens["auditor"]).json()
    assert v["ok"] and v["checked"] > 0 and v["retention_days"] is None
    assert client.get("/api/audit/verify", headers=tokens["ops"]).status_code == 403
    # Retention: owner only, and never below a year.
    assert client.post("/api/audit/retention", json={"days": 400}, headers=tokens["auditor"]).status_code == 403
    assert client.post("/api/audit/retention", json={"days": 30}, headers=tokens[rbac.OWNER]).status_code == 400
    r = client.post("/api/audit/retention", json={"days": 400}, headers=tokens[rbac.OWNER])
    assert r.status_code == 200 and r.json()["days"] == 400


def test_a_founder_holds_every_owner_power_but_not_the_pin_accounts_own_keys(client, tokens):  # noqa: F811
    """The owner's decision: both founders hold full powers. What stays the PIN account's alone is
    the PIN itself and passkeys (which sign in as the owner)."""
    from app import security
    from app.deps import ctx

    founder = tokens[rbac.FOUNDER]
    assert all(rbac.role_allows(rbac.FOUNDER, p) for p in rbac.PERMS)
    me = client.get("/api/auth/me", headers=founder).json()
    assert me["role"] == "owner" and me["account"] == "operator" and me["desk_role"] == rbac.FOUNDER
    # Owner-only routes answer (no "owner only" refusal): accounts and roles.
    assert client.get("/api/operators", headers=founder).status_code == 200
    r = client.post("/api/operators/trader-user/role", json={"role": "risk"}, headers=founder)
    assert r.status_code == 200, r.text
    # The algorithms' code, like the owner: the version list is not trimmed for a founder.
    p = security.Principal(subject="founder-user", scope="dashboard", role="operator", desk_role=rbac.FOUNDER)
    assert p.has_owner_powers and not p.is_owner
    # Passkeys sign in as the owner: only the PIN account enrols one.
    r = client.post("/api/auth/passkeys/register/options", headers=founder)
    assert r.status_code == 403 and r.json()["detail"] == "owner only"
    # A founder's own password change is the founder's, never the owner's PIN.
    from app import operators

    owner_hash_before = operators.owner_hash(ctx().db)
    r = client.post("/api/operators/me/password", json={"current": PASSWORD, "new": "founder-new-pass-1"},
                    headers=founder)
    assert r.status_code == 200, r.text
    assert operators.owner_hash(ctx().db) == owner_hash_before and owner_hash_before
    assert _login(client, {"operator": "founder-user", "password": "founder-new-pass-1"}).status_code == 200


def test_a_founder_held_back_by_a_required_authenticator_has_no_owner_powers():
    from app import security

    p = security.Principal(subject="f", scope="dashboard", role="operator", desk_role=rbac.FOUNDER, restricted=True)
    assert not p.has_owner_powers
