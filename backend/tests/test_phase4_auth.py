"""Phase 4 sign-in hardening: authenticator codes, pending sign-in requests, rate limits,
the session-bound CSRF token and the API's security headers."""

from __future__ import annotations

import base64
import os
import time

import pytest

from app import edge_limit, rbac, totp
from tests.auth_helpers import approve, device_headers
from tests.test_operators import OWNER_PIN, _bearer, _login, client, owner  # noqa: F401  (fixtures)

OP_PW = "operator-pass-123"


def _make_operator(client, owner, name="mira", role=None):  # noqa: F811
    body = {"name": name, "password": OP_PW, **({"role": role} if role else {})}
    r = client.post("/api/operators", json=body, headers=owner)
    assert r.status_code == 200, r.text
    return r.json()["operator"]


def _op_login(client, name="mira", **extra):  # noqa: F811
    return _login(client, {"operator": name, "password": OP_PW, **extra})


def _enrol(client, headers) -> tuple[str, list[str]]:  # noqa: F811
    start = client.post("/api/auth/totp/enroll", headers=headers)
    assert start.status_code == 200, start.text
    body = start.json()
    assert body["otpauth"].startswith("otpauth://totp/") and f"secret={body['secret']}" in body["otpauth"]
    done = client.post("/api/auth/totp/confirm", json={"code": totp.code_at(body["secret"])}, headers=headers)
    assert done.status_code == 200, done.text
    return body["secret"], done.json()["recovery_codes"]


# ── authenticator ────────────────────────────────────────────────────────────
def test_nobody_needs_an_authenticator_after_the_upgrade(client, owner):  # noqa: F811
    _make_operator(client, owner)
    assert _op_login(client).status_code == 200
    assert client.get("/api/auth/totp", headers=owner).json() == {
        "enabled": False, "required": False, "required_by": None, "enabled_ms": None, "recovery_left": 0,
        "restricted": False}


def test_enrolment_then_sign_in_takes_the_code(client, owner):  # noqa: F811
    from app.deps import ctx

    secret, codes = _enrol(client, owner)
    assert len(codes) == 10 and len(set(codes)) == 10
    # Password alone: asked for the code (not a failure).
    r = _login(client, {"password": OWNER_PIN})
    assert r.status_code == 401 and r.json()["totp_required"] is True
    # A wrong code is refused.
    r = _login(client, {"password": OWNER_PIN, "totp": "000000"})
    assert r.status_code == 401 and r.json()["detail"] == "invalid authenticator code"
    # The right code (the next step: the confirm used this one) signs in, once.
    code = totp.code_at(secret, time.time() + 30)
    assert _login(client, {"password": OWNER_PIN, "totp": code}).status_code == 200
    assert _login(client, {"password": OWNER_PIN, "totp": code}).status_code == 401
    # Neither the secret, nor a code, nor a recovery code is ever written to the audit log or journal.
    text = " ".join(f"{a['action']} {a['detail']}" for a in ctx().db.audit_tail(100))
    text += " ".join(str(e) for e in ctx().db.events(200))
    assert secret not in text and code not in text and not any(c in text for c in codes)


def test_a_recovery_code_works_once(client, owner):  # noqa: F811
    _secret, codes = _enrol(client, owner)
    assert _login(client, {"password": OWNER_PIN, "totp": codes[0]}).status_code == 200
    assert _login(client, {"password": OWNER_PIN, "totp": codes[0]}).status_code == 401
    assert client.get("/api/auth/totp", headers=owner).json()["recovery_left"] == 9


def test_recovery_codes_are_stored_hashed_and_the_secret_sealed(client, owner, monkeypatch):  # noqa: F811
    from app.deps import ctx

    monkeypatch.setenv("MERIDIAN_DATA_KEY", base64.b64encode(os.urandom(32)).decode())
    secret, codes = _enrol(client, owner)
    with ctx().db.conn() as c:
        stored = c.execute("SELECT secret FROM account_totp").fetchone()[0]
        hashes = [r[0] for r in c.execute("SELECT code_hash FROM account_recovery_codes")]
    assert stored.startswith("enc:") or secret not in stored
    assert secret not in stored
    assert len(hashes) == 10 and not any(c.replace("-", "") in h or c in h for c in codes for h in hashes)


def test_wrong_codes_lock_the_device_they_are_typed_on(client, owner):  # noqa: F811
    """Not the account: five wrong codes on one device used to keep its owner out on every other."""
    secret, _ = _enrol(client, owner)
    d = "guess-device-" + "g" * 40
    approve(d)
    for i in range(6):
        r = client.post("/api/auth/login", json={"operator": "sehej", "password": OWNER_PIN, "totp": f"{i:06d}"},
                        headers=device_headers(d))
        assert r.status_code == (401 if i < 5 else 429)
    r = _login(client, {"password": OWNER_PIN, "totp": totp.code_at(secret, time.time() + 30)})
    assert r.status_code == 200


def test_required_authenticator_restricts_the_session_to_enrolling(client, owner):  # noqa: F811
    _make_operator(client, owner)
    r = client.post("/api/operators/mira/totp/required", json={"required": True}, headers=owner)
    assert r.status_code == 200 and r.json()["totp"]["required"] is True
    # Not locked out: the password still signs in...
    r = _op_login(client)
    assert r.status_code == 200 and r.json()["totp_setup"] is True
    mira = _bearer(r)
    # ...but the session can only set an authenticator up.
    s = client.get("/api/status", headers=mira)
    assert s.status_code == 403 and s.json()["detail"] == rbac.RESTRICTED_DETAIL
    assert client.get("/api/rbac", headers=mira).json()["can"] == ["enroll"]
    _secret, _codes = _enrol(client, mira)
    assert client.get("/api/status", headers=mira).status_code == 200
    # Required: cannot be turned off by the operator; the owner can reset it.
    r = client.request("DELETE", "/api/auth/totp", json={"password": OP_PW, "code": "123456"}, headers=mira)
    assert r.status_code == 403
    assert client.delete("/api/operators/mira/totp", headers=owner).status_code == 200
    assert client.get("/api/status", headers=mira).status_code == 403


def test_only_the_owner_requires_or_resets_and_it_is_audited(client, owner):  # noqa: F811
    from app.deps import ctx

    _make_operator(client, owner)
    _make_operator(client, owner, name="adam", role="admin")
    adam = _bearer(_op_login(client, "adam"))
    assert client.post("/api/operators/mira/totp/required", json={"required": True}, headers=adam).status_code == 403
    assert client.delete("/api/operators/mira/totp", headers=adam).status_code == 403
    client.post("/api/operators/mira/totp/required", json={"required": True}, headers=owner)
    assert any(a["action"] == "operator.totp_required" for a in ctx().db.audit_tail(10))


def test_turning_off_ones_own_authenticator_needs_password_and_code(client, owner):  # noqa: F811
    secret, _ = _enrol(client, owner)
    r = client.request("DELETE", "/api/auth/totp", json={"password": "wrong-pin", "code": "000000"}, headers=owner)
    assert r.status_code == 400
    code = totp.code_at(secret, time.time() + 30)
    r = client.request("DELETE", "/api/auth/totp", json={"password": OWNER_PIN, "code": code}, headers=owner)
    assert r.status_code == 200 and r.json()["enabled"] is False
    assert _login(client, {"password": OWNER_PIN}).status_code == 200


def test_rfc6238_reference_vector():
    """RFC 6238 appendix B, SHA-1, T = 59 s: 94287082 (the last six digits)."""
    secret = base64.b32encode(b"12345678901234567890").decode().rstrip("=")
    assert totp.code_at(secret, 59) == "287082"


# ── pending sign-in requests ─────────────────────────────────────────────────
def _relay(**extra) -> dict:
    from app.config import settings
    from app.security import relay_token

    return {"X-Meridian-Relay": relay_token(settings.relay_secret), **extra}


def test_a_pending_sign_in_shows_who_where_and_until_when(client, owner, monkeypatch):  # noqa: F811
    from app import devices
    from app.deps import ctx
    from app.routers import auth

    sent = []
    monkeypatch.setattr(auth, "_alert", lambda title, text, level="warn": sent.append((title, text)))
    new = "pending-phone-" + "p" * 40
    h = {**device_headers(new, "iPhone · Safari"), **_relay(**{
        "X-Meridian-Client-IP": "198.51.100.23",
        "X-Meridian-Client-UA": "Mozilla/5.0 (iPhone; CPU iPhone OS 18_0 like Mac OS X) Safari/605.1",
        "X-Meridian-Client-Geo": "Mumbai%2C%20MH%2C%20IN"})}
    r = client.post("/api/auth/login", json={"operator": "sehej", "password": OWNER_PIN}, headers=h)
    assert r.status_code == 403 and r.json()["pending"] is True
    pending = devices.listing(ctx().db)["pending"][0]
    assert pending["requested_by"] == "sehej" and pending["location"] == "Mumbai, MH, IN"
    assert "iPhone" in pending["user_agent"] and pending["last_ip"] == "198.51.100.23"
    assert 0 < pending["expires_in"] <= devices.CODE_TTL_MS // 1000 and pending["expires_ms"] > time.time() * 1000
    assert sent and "Mumbai" in sent[0][1] and "198.51.100.23" in sent[0][1] and "expires" in sent[0][1]
    # The owner can deny it.
    r = client.post(f"/api/auth/devices/{pending['id']}/deny", headers=owner)
    assert r.status_code == 200 and r.json()["pending"] == []


def test_no_location_is_made_up(client, owner):  # noqa: F811
    from app import devices
    from app.deps import ctx

    new = "pending-laptop-" + "l" * 40
    r = client.post("/api/auth/login", json={"operator": "sehej", "password": OWNER_PIN},
                    headers=device_headers(new, "Mac · Firefox"))
    assert r.status_code == 403
    assert devices.listing(ctx().db)["pending"][0]["location"] is None


def test_client_headers_are_believed_only_from_the_relay(client):  # noqa: F811
    from starlette.requests import Request

    from app.security import client_agent, client_geo

    req = Request({"type": "http", "headers": [(b"x-meridian-client-geo", b"Nowhere"),
                                               (b"x-meridian-client-ua", b"forged")], "method": "GET", "path": "/"})
    assert client_geo(req) == "" and client_agent(req) == ""


# ── rate limits ──────────────────────────────────────────────────────────────
def test_token_bucket_refills():
    b = edge_limit.TokenBucket(2, 10.0)
    assert b.take("k", 0.0) == 0 and b.take("k", 0.0) == 0
    assert b.take("k", 0.0) == pytest.approx(5.0)
    assert b.take("k", 5.0) == 0
    assert b.take("other", 5.0) == 0


def test_bad_settings_fall_back_to_defaults():
    assert edge_limit.parse("nonsense", (30, 60.0)) == (30, 60.0)
    assert edge_limit.parse("0/60", (30, 60.0)) == (30, 60.0)
    assert edge_limit.parse("5/10", (30, 60.0)) == (5, 10.0)


def test_writes_are_limited_per_account_and_trading_controls_never(client, owner, monkeypatch):  # noqa: F811
    monkeypatch.setitem(edge_limit.buckets, "write", edge_limit.TokenBucket(2, 600.0))
    body = {"on": True}
    assert client.post("/api/audit/presentation", json=body, headers=owner).status_code == 200
    assert client.post("/api/audit/presentation", json=body, headers=owner).status_code == 200
    r = client.post("/api/audit/presentation", json=body, headers=owner)
    assert r.status_code == 429 and int(r.headers["Retry-After"]) >= 1
    # Reads are not limited, and a stop always gets through to its own gates.
    assert client.get("/api/status", headers=owner).status_code == 200
    assert edge_limit.classify("POST", "/api/control/engine/stop") is None
    assert edge_limit.classify("POST", "/api/algos/gk-1/stop") is None
    assert edge_limit.classify("POST", "/api/control/flatten") is None
    assert edge_limit.classify("POST", "/api/auth/login") == "auth"
    assert edge_limit.classify("GET", "/api/status") is None


def test_sign_in_is_limited(client, monkeypatch):  # noqa: F811
    monkeypatch.setitem(edge_limit.buckets, "auth", edge_limit.TokenBucket(3, 600.0))
    codes = [_login(client, {"password": "wrong"}).status_code for _ in range(4)]
    assert codes[-1] == 429


# ── CSRF token ───────────────────────────────────────────────────────────────
def test_csrf_token_matches_the_dashboards_derivation():
    """The same vector is checked in frontend/tests/csrf.test.ts: both sides must agree."""
    from app.security import csrf_token

    assert csrf_token("test-secret", {"sub": "sehej", "dev": "abc123", "at": 1700000000}) == \
        "v1.qXfJJXRmV0_lU3iZaD7W7SHNBH9MhcG4tLTmYWW0c-g"


def test_a_wrong_csrf_token_is_refused_and_a_right_one_passes(client, owner):  # noqa: F811
    from app.config import settings
    from app.security import CSRF_DETAIL, csrf_token, decode_token

    payload = decode_token(owner["Authorization"].split(" ", 1)[1])
    good = {**owner, "X-Meridian-CSRF": csrf_token(settings.relay_secret, payload)}
    bad = {**owner, "X-Meridian-CSRF": "v1.forged"}
    assert client.post("/api/audit/presentation", json={"on": True}, headers=good).status_code == 200
    r = client.post("/api/audit/presentation", json={"on": True}, headers=bad)
    assert r.status_code == 403 and r.json()["detail"] == CSRF_DETAIL
    # Reads never need one.
    assert client.get("/api/status", headers=bad).status_code == 200


def test_csrf_can_be_required_at_the_api_too(client, owner, monkeypatch):  # noqa: F811
    from app.config import settings

    assert client.post("/api/audit/presentation", json={"on": True}, headers=owner).status_code == 200
    monkeypatch.setattr(settings, "csrf_required", True)
    assert client.post("/api/audit/presentation", json={"on": True}, headers=owner).status_code == 403


# ── headers ──────────────────────────────────────────────────────────────────
def test_security_headers_on_every_answer(client, owner):  # noqa: F811
    for r in (client.get("/api/status", headers=owner), client.get("/api/status"), client.get("/health")):
        h = r.headers
        assert h["strict-transport-security"].startswith("max-age=")
        assert "camera=()" in h["permissions-policy"]
        assert h["x-content-type-options"] == "nosniff" and h["x-frame-options"] == "DENY"
        assert h["cross-origin-opener-policy"] == "same-origin"
        assert len(h["x-request-id"]) >= 8
    r = client.get("/health", headers={"X-Request-ID": "caddy-req-12345678"})
    assert r.headers["x-request-id"] == "caddy-req-12345678"
    r = client.get("/health", headers={"X-Request-ID": "bad id\x00"})
    assert r.headers["x-request-id"] != "bad id"
