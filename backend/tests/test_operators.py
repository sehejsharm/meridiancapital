"""Named operators: the owner's PIN sign-in unchanged, accounts the owner creates,
no way to learn which names exist, and a disabled account's sessions refused."""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from app.security import hash_password
from tests.auth_helpers import approve, device_headers, owner_name

OWNER_PIN = "owner-test-pin-4242"
RAGHAV_PW = "raghav-pass-123"


@pytest.fixture
def client(monkeypatch, tmp_path):
    from app import deps, operators
    from app.config import settings
    from tests.test_algos import FakeSupervisor

    monkeypatch.setattr(settings, "db_path", tmp_path / "ops.db")
    monkeypatch.setattr(settings, "password_hash", hash_password(OWNER_PIN, rounds=1000))
    monkeypatch.setattr(deps, "Supervisor", FakeSupervisor)
    # Fewer PBKDF2 rounds for operators' passwords keeps the suite quick.
    monkeypatch.setattr(operators, "hash_password", lambda p: hash_password(p, rounds=1000))

    from app.main import app

    with TestClient(app) as c:
        yield c


def _login(client, body: dict, device: str | None = None):
    kw = {"device": device} if device else {}
    approve(**kw)
    return client.post("/api/auth/login", json={"operator": owner_name(), **body}, headers=device_headers(**kw))


def _bearer(r) -> dict:
    assert r.status_code == 200, r.text
    return {"Authorization": f"Bearer {r.json()['token']}"}


@pytest.fixture
def owner(client):
    return _bearer(_login(client, {"password": OWNER_PIN}))


def _create_raghav(client, owner, **extra):
    r = client.post("/api/operators", json={"name": "Raghav", "password": RAGHAV_PW, **extra}, headers=owner)
    assert r.status_code == 200, r.text
    return r.json()["operator"]


@pytest.fixture
def raghav(client, owner):
    _create_raghav(client, owner, display_name="Raghav S")
    return _bearer(_login(client, {"operator": "raghav", "password": RAGHAV_PW}))


# ── the owner ────────────────────────────────────────────────────────────────
def test_a_blank_name_is_refused_never_read_as_the_owner(client):
    """It used to be: a blank (or missing) name signed in as the owner. Now it signs in as nobody."""
    from app.deps import ctx

    approve()
    for body in ({"password": OWNER_PIN}, {"operator": "", "password": OWNER_PIN},
                 {"operator": "   ", "password": OWNER_PIN}, {"operator": None, "password": OWNER_PIN}):
        r = client.post("/api/auth/login", json=body, headers=device_headers())
        assert r.status_code == 400 and r.json()["detail"] == "enter your sign-in name", body
        assert "token" not in r.json()
    assert not [a for a in ctx().db.audit_tail(20) if a["action"] == "login.success"]


def test_owner_login_with_the_owners_name_and_pin(client):
    from app.config import settings

    r = _login(client, {"password": OWNER_PIN})
    assert r.status_code == 200
    assert r.json()["operator"] == settings.operator
    me = client.get("/api/auth/me", headers=_bearer(r)).json()
    assert me["role"] == "owner" and me["operator"] == settings.operator
    assert me["display_name"] == settings.operator


def test_owner_login_by_name_any_case(client):
    from app.config import settings

    r = _login(client, {"operator": settings.operator.upper(), "password": OWNER_PIN})
    assert r.status_code == 200 and r.json()["operator"] == settings.operator


def test_token_without_a_role_claim_is_the_owner(client):
    from app import security
    from app.config import settings

    dev = approve()
    tok = security.issue_token(settings.operator, 600, device=dev)  # as issued before named operators
    r = client.get("/api/auth/me", headers={"Authorization": f"Bearer {tok}"})
    assert r.status_code == 200 and r.json()["role"] == "owner"


def test_owner_sets_display_name(client, owner):
    r = client.patch("/api/operators/me", json={"display_name": "Sehej"}, headers=owner)
    assert r.status_code == 200 and r.json()["display_name"] == "Sehej"
    assert client.get("/api/auth/me", headers=owner).json()["display_name"] == "Sehej"
    rows = client.get("/api/audit?action=operator", headers=owner).json()["rows"]
    assert rows[0]["action"] == "operator.display_name"


# ── accounts ─────────────────────────────────────────────────────────────────
def test_owner_creates_and_lists_operators_without_any_hash(client, owner):
    _create_raghav(client, owner, display_name="Raghav S")
    body = client.get("/api/operators", headers=owner).json()
    names = {o["name"]: o for o in body["operators"]}
    # An operator created without a role is a Trader: what an operator account could always do.
    assert names["Raghav"]["role"] == "trader" and names["Raghav"]["display_name"] == "Raghav S"
    assert names["Raghav"]["account"] == "operator"
    assert not names["Raghav"]["disabled"]
    assert set(names["Raghav"]) == {"name", "display_name", "role", "role_label", "account", "disabled",
                                    "created_at", "last_login", "totp_enabled", "totp_required"}
    text = client.get("/api/operators", headers=owner).text
    assert RAGHAV_PW not in text and "pbkdf2" not in text


@pytest.mark.parametrize("name,pw", [("r", RAGHAV_PW), ("bad name!", RAGHAV_PW), ("x" * 33, RAGHAV_PW),
                                     ("Raghav", "short"), ("me", RAGHAV_PW)])
def test_create_validates(client, owner, name, pw):
    r = client.post("/api/operators", json={"name": name, "password": pw}, headers=owner)
    assert r.status_code == 400


def test_names_are_unique_case_insensitive_and_owner_name_is_taken(client, owner):
    from app.config import settings

    _create_raghav(client, owner)
    assert client.post("/api/operators", json={"name": "RAGHAV", "password": RAGHAV_PW},
                       headers=owner).status_code == 400
    assert client.post("/api/operators", json={"name": settings.operator, "password": RAGHAV_PW},
                       headers=owner).status_code == 400


def test_operator_cannot_use_owner_only_routes(client, raghav):
    for method, path, body in [
        ("get", "/api/operators", None),
        ("post", "/api/operators", {"name": "Other", "password": RAGHAV_PW}),
        ("post", "/api/operators/Raghav/password", {"password": "another-pass-1"}),
        ("post", "/api/operators/Raghav/disable", None),
        ("post", "/api/operators/Raghav/enable", None),
        ("delete", "/api/operators/Raghav", None),
        ("post", "/api/auth/sessions/revoke-all", None),
        ("delete", "/api/auth/devices/any-device", None),
        ("post", "/api/auth/devices/any-device/approve", {"code": "ABCD-EFGH"}),
        ("post", "/api/auth/devices/any-device/deny", None),
    ]:
        kw = {"json": body} if body is not None else {}
        r = getattr(client, method)(path, headers=raghav, **kw)
        assert r.status_code == 403, (path, r.text)
        assert r.json()["detail"] == "owner only"


def test_operator_sets_own_display_name(client, raghav):
    r = client.patch("/api/operators/me", json={"display_name": "Raghav"}, headers=raghav)
    assert r.status_code == 200 and r.json()["role"] == "operator"


def test_owner_cannot_be_deleted_or_disabled(client, owner):
    from app.config import settings

    for path in (f"/api/operators/{settings.operator}/disable",):
        assert client.post(path, headers=owner).status_code == 400
    assert client.delete(f"/api/operators/{settings.operator}", headers=owner).status_code == 400
    assert client.delete("/api/operators/nobody", headers=owner).status_code == 404


# ── sign-in ──────────────────────────────────────────────────────────────────
def test_operator_logs_in_and_is_named(client, raghav):
    me = client.get("/api/auth/me", headers=raghav).json()
    assert me == {**me, "operator": "Raghav", "role": "operator", "display_name": "Raghav S"}


def test_no_user_enumeration(client, owner):
    _create_raghav(client, owner)
    wrong_pw = _login(client, {"operator": "Raghav", "password": "not-the-password"})
    no_user = _login(client, {"operator": "Nobody", "password": "not-the-password"})
    assert wrong_pw.status_code == no_user.status_code == 401
    assert wrong_pw.json() == no_user.json() == {"detail": "invalid password"}


def test_unknown_name_is_verified_against_a_dummy_hash(client, monkeypatch):
    from app import operators
    from app.routers import auth

    seen = []
    real = auth.verify_password
    monkeypatch.setattr(auth, "verify_password", lambda pw, stored: seen.append(stored) or real(pw, stored))
    _login(client, {"operator": "Nobody", "password": "whatever-123"})
    assert seen == [operators.dummy_hash()]
    assert seen[0].startswith("pbkdf2_sha256$320000$")


def test_failed_login_does_not_echo_unknown_names(client, owner):
    _login(client, {"operator": "my-secret-pass", "password": "x"})
    rows = client.get("/api/audit?action=login.failed", headers=owner).json()["rows"]
    assert rows and all("my-secret-pass" not in (r["detail"] + r["actor"]) for r in rows)
    assert rows[0]["actor"] == "unknown"


def test_disabled_operator_session_refused_and_login_refused(client, owner, raghav):
    assert client.get("/api/auth/me", headers=raghav).status_code == 200
    assert client.post("/api/operators/raghav/disable", headers=owner).status_code == 200
    assert client.get("/api/auth/me", headers=raghav).status_code == 401
    r = _login(client, {"operator": "Raghav", "password": RAGHAV_PW})
    assert r.status_code == 401 and r.json()["detail"] == "invalid password"
    assert client.post("/api/operators/raghav/enable", headers=owner).status_code == 200
    assert _login(client, {"operator": "Raghav", "password": RAGHAV_PW}).status_code == 200


def test_deleted_operator_session_refused_even_if_recreated(client, owner, raghav):
    assert client.delete("/api/operators/Raghav", headers=owner).status_code == 200
    assert client.get("/api/auth/me", headers=raghav).status_code == 401
    _create_raghav(client, owner)
    assert client.get("/api/auth/me", headers=raghav).status_code == 401


def test_password_reset_ends_sessions_and_new_password_works(client, owner, raghav):
    r = client.post("/api/operators/Raghav/password", json={"password": "brand-new-pass"}, headers=owner)
    assert r.status_code == 200 and "brand-new-pass" not in r.text
    assert client.get("/api/auth/me", headers=raghav).status_code == 401
    assert _login(client, {"operator": "Raghav", "password": RAGHAV_PW}).status_code == 401
    assert _login(client, {"operator": "Raghav", "password": "brand-new-pass"}).status_code == 200


def test_renewed_operator_session_stays_an_operator(client, raghav):
    r = client.post("/api/auth/renew", headers=raghav)
    assert r.status_code == 200
    me = client.get("/api/auth/me", headers=_bearer(r)).json()
    assert me["role"] == "operator" and me["operator"] == "Raghav"


def test_ws_ticket_of_disabled_operator_refused(client, owner, raghav):
    from app.security import authenticate_ws_ticket

    ticket = client.post("/api/auth/ws-ticket", headers=raghav).json()["ticket"]
    assert authenticate_ws_ticket(ticket).role == "operator"
    client.post("/api/operators/Raghav/disable", headers=owner)
    with pytest.raises(ValueError):
        authenticate_ws_ticket(ticket)


def test_open_socket_of_disabled_operator_is_closed(client, owner, raghav, monkeypatch):
    from starlette.websockets import WebSocketDisconnect

    from app.routers import ws as ws_router

    monkeypatch.setattr(ws_router, "RECHECK_SEC", 0.05)
    ticket = client.post("/api/auth/ws-ticket", headers=raghav).json()["ticket"]
    with client.websocket_connect(f"/ws/live?ticket={ticket}") as sock:
        sock.receive_json()  # the hello
        assert client.post("/api/operators/Raghav/disable", headers=owner).status_code == 200
        with pytest.raises(WebSocketDisconnect) as closed:
            for _ in range(200):
                sock.receive_json()
        assert closed.value.code == 1008


def test_unknown_device_still_needs_approval_and_claims_operator_session(client, owner):
    from app import devices
    from app.deps import ctx

    _create_raghav(client, owner)
    secret = "new-device-" + "e" * 40
    r = client.post("/api/auth/login", json={"operator": "Raghav", "password": RAGHAV_PW},
                    headers=device_headers(secret))
    assert r.status_code == 403 and r.json()["pending"]
    code, dev = r.json()["code"], r.json()["device"]
    assert client.post(f"/api/auth/devices/{dev}/approve", json={"code": code}, headers=owner).status_code == 200
    claim = client.post("/api/auth/device/claim", headers=device_headers(secret))
    assert claim.status_code == 200 and claim.json()["operator"] == "Raghav"
    assert client.get("/api/auth/me", headers=_bearer(claim)).json()["role"] == "operator"
    assert devices.find(ctx().db, secret)["status"] == devices.APPROVED


def test_operator_cannot_enrol_a_passkey(client, raghav):
    assert client.post("/api/auth/passkeys/register/options", headers=raghav).status_code == 403


# ── verify (leaving presentation mode) ───────────────────────────────────────
def test_verify_checks_the_current_principals_password(client, owner, raghav):
    assert client.post("/api/auth/verify", json={"password": OWNER_PIN}, headers=owner).json() == {"ok": True}
    assert client.post("/api/auth/verify", json={"password": RAGHAV_PW}, headers=owner).status_code == 401
    assert client.post("/api/auth/verify", json={"password": RAGHAV_PW}, headers=raghav).json() == {"ok": True}
    assert client.post("/api/auth/verify", json={"password": OWNER_PIN}, headers=raghav).status_code == 401


def test_verify_is_throttled(client, owner):
    for _ in range(5):
        assert client.post("/api/auth/verify", json={"password": "nope"}, headers=owner).status_code == 401
    assert client.post("/api/auth/verify", json={"password": OWNER_PIN}, headers=owner).status_code == 429


# ── the audit log names who did it ───────────────────────────────────────────
def test_audit_records_the_operator(client, owner, raghav):
    client.post("/api/audit/presentation", json={"on": True}, headers=raghav)
    client.post("/api/audit/presentation", json={"on": False}, headers=owner)
    rows = client.get("/api/audit?action=presentation", headers=owner).json()["rows"]
    assert [(r["action"], r["actor"]) for r in rows[:2]] == [
        ("presentation.off", __import__("app.config", fromlist=["settings"]).settings.operator),
        ("presentation.on", "Raghav"),
    ]
    assert rows[1]["actor_display"] == "Raghav S"
    logins = client.get("/api/audit?action=login.success&actor=raghav", headers=owner).json()["rows"]
    assert logins and all(r["actor"] == "Raghav" for r in logins)
    created = client.get("/api/audit?action=operator.created", headers=owner).json()["rows"]
    assert created and RAGHAV_PW not in created[0]["detail"]


def test_no_password_anywhere_in_the_audit_log(client, owner, raghav):
    client.post("/api/operators/Raghav/password", json={"password": "second-pass-99"}, headers=owner)
    text = client.get("/api/audit?limit=500", headers=owner).text
    assert RAGHAV_PW not in text and "second-pass-99" not in text and OWNER_PIN not in text


def test_owner_changes_own_pin_in_the_app(client, owner):
    r = client.post("/api/operators/me/password", json={"current": "wrong-one-1", "new": "new-owner-pass-9"}, headers=owner)
    assert r.status_code == 400 and r.json()["detail"] == "current password is not right"
    r = client.post("/api/operators/me/password", json={"current": OWNER_PIN, "new": "short"}, headers=owner)
    assert r.status_code == 400
    r = client.post("/api/operators/me/password", json={"current": OWNER_PIN, "new": "new-owner-pass-9"}, headers=owner)
    assert r.status_code == 200 and r.json() == {"ok": True, "signed_out": False}
    assert client.get("/api/auth/me", headers=owner).status_code == 200          # still signed in
    assert _login(client, {"password": OWNER_PIN}).status_code == 401            # the old PIN no longer works
    assert _login(client, {"password": "new-owner-pass-9"}).status_code == 200
    assert client.post("/api/auth/verify", json={"password": "new-owner-pass-9"}, headers=owner).json() == {"ok": True}
    rows = client.get("/api/audit?action=password", headers=owner).json()["rows"]
    assert any(x["action"] == "password.changed" for x in rows)
    assert all("new-owner-pass-9" not in (x["detail"] or "") for x in rows)


def test_operator_changes_own_password_and_signs_in_again(client, raghav):
    r = client.post("/api/operators/me/password", json={"current": RAGHAV_PW, "new": "raghav-new-pass-2"}, headers=raghav)
    assert r.status_code == 200 and r.json()["signed_out"] is True
    assert client.get("/api/auth/me", headers=raghav).status_code == 401
    assert _login(client, {"operator": "Raghav", "password": "raghav-new-pass-2"}).status_code == 200
