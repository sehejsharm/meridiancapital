"""What the counting of wrong passwords and codes is tied to, and that the owner hears of it."""

from __future__ import annotations

import time

import pytest

from app import totp
from app.routers import auth
from tests.auth_helpers import approve, device_headers
from tests.test_operators import OWNER_PIN, client, owner  # noqa: F401  (fixtures)
from tests.test_phase4_auth import OP_PW, _enrol, _make_operator

HERS = "her-own-device-" + "h" * 40
NOBODYS = "a-device-nobody-approved-" + "n" * 40


@pytest.fixture
def told(monkeypatch) -> list[tuple[str, str]]:
    """The alerts sent to the owner."""
    sent: list[tuple[str, str]] = []
    monkeypatch.setattr(auth, "_alert", lambda title, text, level="warn": sent.append((title, text)))
    return sent


def _sign_in(client, name: str, password: str, device: str, **extra):  # noqa: F811
    return client.post("/api/auth/login", json={"operator": name, "password": password, **extra},
                       headers=device_headers(device, "Her laptop"))


def _audit(action: str) -> list[dict]:
    from app.deps import ctx

    return [a for a in ctx().db.audit_tail(100) if a["action"] == action]


def test_ones_own_sign_in_does_not_forgive_the_guesses_at_another_account(client, owner, told):  # noqa: F811
    from app.config import settings

    _make_operator(client, owner)
    approve(HERS, "Her laptop")
    answers = []
    for i in range(8):
        answers.append(_sign_in(client, settings.operator, f"guess-{i}", HERS).status_code)
        assert _sign_in(client, "mira", OP_PW, HERS).status_code == 200     # her own account keeps working throughout
    assert answers == [401] * 5 + [429] * 3
    assert _sign_in(client, f" {settings.operator.upper()} ", OWNER_PIN, HERS).status_code == 429   # however it is typed
    assert [t for t, _ in told] == ["Wrong passwords on an approved device"]
    assert settings.operator in told[0][1] and "Her laptop" in told[0][1]


def test_the_owner_is_told_without_the_name_that_was_typed(client, owner, told):  # noqa: F811
    """People type a password into the name box."""
    approve(HERS, "Her laptop")
    for _ in range(5):
        assert _sign_in(client, "my-secret-pin-9911", "x", HERS).status_code == 401
    assert len(told) == 1 and "9911" not in " ".join(told[0])


def test_an_open_session_is_no_place_to_guess_its_password(client, owner, told):  # noqa: F811
    answers = [client.post("/api/auth/verify", json={"password": f"guess-{i}"}, headers=owner).status_code for i in range(6)]
    assert answers == [401] * 5 + [429]
    assert [t for t, _ in told] == ["Wrong passwords on an approved device"]


def test_a_right_password_on_a_strange_device_is_told_even_without_the_code(client, owner, told):  # noqa: F811
    from app.config import settings

    _enrol(client, owner)
    told.clear()
    for _ in range(3):
        r = _sign_in(client, settings.operator, OWNER_PIN, NOBODYS)
        assert r.status_code == 401 and r.json()["totp_required"] is True
    assert [t for t, _ in told] == ["Right PIN on a new device"]                 # once, not each time
    assert OWNER_PIN not in told[0][1]
    assert len(_audit("login.code_asked")) == 3
    # On a device that was approved it is the ordinary first step of signing in.
    approve(HERS, "Her laptop")
    assert _sign_in(client, settings.operator, OWNER_PIN, HERS).json()["totp_required"] is True
    assert len(told) == 1 and len(_audit("login.code_asked")) == 3


def test_wrong_codes_from_elsewhere_do_not_keep_the_accounts_own_people_out(client, owner):  # noqa: F811
    from app.config import settings

    secret, _codes = _enrol(client, owner)
    answers = [_sign_in(client, settings.operator, OWNER_PIN, NOBODYS, totp="000000").status_code for _ in range(6)]
    assert answers == [401] * 5 + [429]
    approve(HERS, "Her laptop")
    code = totp.code_at(secret, time.time() + 30)
    assert _sign_in(client, settings.operator, OWNER_PIN, HERS, totp=code).status_code == 200


def test_all_strange_devices_share_one_allowance_of_codes(client, owner, monkeypatch):  # noqa: F811
    """Whatever the address: a new one each time does not buy more guesses."""
    from app.config import settings

    _enrol(client, owner)
    addresses = iter(f"10.0.0.{i}" for i in range(1, 50))
    monkeypatch.setattr(auth, "client_ip", lambda _request: next(addresses))
    answers = [_sign_in(client, settings.operator, OWNER_PIN, f"device-number-{i}-" + "n" * 30, totp="000000").status_code
               for i in range(7)]
    assert answers == [401] * 5 + [429] * 2


def test_a_strange_address_keeps_its_wrong_guesses(client, owner):  # noqa: F811
    from app.config import settings

    _make_operator(client, owner)
    answers = []
    for i in range(6):
        answers.append(_sign_in(client, settings.operator, f"guess-{i}", NOBODYS).status_code)
        _sign_in(client, "mira", OP_PW, NOBODYS)
    assert answers == [401] * 5 + [429]
