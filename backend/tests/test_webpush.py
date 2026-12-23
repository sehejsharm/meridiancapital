"""Phone notifications: the message a phone receives decrypts to what was sent, and only a push service is ever called."""

from __future__ import annotations

import json
import struct

import pytest
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.hazmat.primitives.asymmetric.utils import encode_dss_signature
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.kdf.hkdf import HKDF

from app import notify, webpush
from shared.db import Database
from tests.test_desk import auth, client  # noqa: F401

ENDPOINT = "https://fcm.googleapis.com/fcm/send/abc123"


class Phone:
    """What a browser holds: a key pair and an auth secret. It decrypts as RFC 8291 says a receiver must."""

    def __init__(self):
        self.key = ec.generate_private_key(ec.SECP256R1())
        self.public = self.key.public_key().public_bytes(serialization.Encoding.X962,
                                                         serialization.PublicFormat.UncompressedPoint)
        self.auth = b"0123456789abcdef"
        self.p256dh, self.auth_b64 = webpush.b64u(self.public), webpush.b64u(self.auth)

    def decrypt(self, body: bytes) -> bytes:
        salt, (rs, idlen) = body[:16], struct.unpack("!IB", body[16:21])
        assert rs == 4096 and idlen == 65
        as_public = body[21:86]
        shared = self.key.exchange(ec.ECDH(), ec.EllipticCurvePublicKey.from_encoded_point(ec.SECP256R1(), as_public))
        ikm = HKDF(hashes.SHA256(), 32, self.auth, b"WebPush: info\x00" + self.public + as_public).derive(shared)
        cek = HKDF(hashes.SHA256(), 16, salt, b"Content-Encoding: aes128gcm\x00").derive(ikm)
        nonce = HKDF(hashes.SHA256(), 12, salt, b"Content-Encoding: nonce\x00").derive(ikm)
        plain = AESGCM(cek).decrypt(nonce, body[86:], None)
        assert plain.endswith(b"\x02")
        return plain[:-1]


@pytest.fixture
def db(tmp_path):
    return Database(tmp_path / "push.db")


def test_rfc8291_example_vector():
    """The worked example in RFC 8291, section 5: same keys and salt in, the same bytes out."""
    sender = ec.derive_private_key(int.from_bytes(webpush.unb64u("yfWPiYE-n46HLnH0KqZOF1fJJU3MYrct3AELtAQ-oRw"), "big"),
                                   ec.SECP256R1())
    body = webpush.encrypt(b"When I grow up, I want to be a watermelon",
                           "BCVxsr7N_eNgVRqvHtD0zTZsEc6-VV-JvLexhqUzORcxaOzi6-AYWXvTBHm4bjyPjs7Vd8pZGH6SRpkNtoIAiw4",
                           "BTBZMqHH6r4Tts7J_aSIgg", salt=webpush.unb64u("DGv6ra1nlYgDCS1FRnbzlw"), sender=sender)
    assert webpush.b64u(body) == ("DGv6ra1nlYgDCS1FRnbzlwAAEABBBP4z9KsN6nGRTbVYI_c7VJSPQTBtkgcy27mlmlMoZIIgDll6e3vCYLocInmYWAmS6Tlz"
                                  "AC8wEqKK6PBru3jl7A_yl95bQpu6cVPTpK4Mqgkf1CXztLVBSt2Ks3oZwbuwXPXLWyouBWLVWGNWQexSgSxsj_Qulcy4a-fN")


def test_a_phone_decrypts_exactly_what_was_sent_and_the_sender_is_signed(db):
    phone, calls = Phone(), []
    webpush.subscribe(db, ENDPOINT, phone.p256dh, phone.auth_b64, "my phone")
    out = webpush.send_all("Trade entered", "NIFTY 24500 CE at ₹212.40", "entry", "info", db=db,
                           deliver=lambda url, body, headers: calls.append((url, body, headers)) or 201)
    assert out == {"sent": 1, "failed": 0, "removed": 0}
    url, body, headers = calls[0]
    msg = json.loads(phone.decrypt(body))
    assert url == ENDPOINT and msg["title"] == "Trade entered" and msg["body"] == "NIFTY 24500 CE at ₹212.40"
    assert headers["Content-Encoding"] == "aes128gcm" and headers["Urgency"] == "normal"
    # The VAPID token is a JWT for this push service, signed by the key the phone subscribed with.
    token, k = headers["Authorization"].removeprefix("vapid t=").split(", k=")
    head, claims, sig = token.split(".")
    assert json.loads(webpush.unb64u(claims))["aud"] == "https://fcm.googleapis.com"
    raw = webpush.unb64u(sig)
    public = ec.EllipticCurvePublicKey.from_encoded_point(ec.SECP256R1(), webpush.unb64u(k))
    public.verify(encode_dss_signature(int.from_bytes(raw[:32], "big"), int.from_bytes(raw[32:], "big")),
                  f"{head}.{claims}".encode(), ec.ECDSA(hashes.SHA256()))
    assert k == webpush.status(db)["public_key"]                 # the same key every time, not a new one per send


def test_only_push_services_are_ever_called(db):
    phone = Phone()
    for bad in ("https://example.com/x", "http://fcm.googleapis.com/x", "https://fcm.googleapis.com.evil.io/x",
                "https://user@fcm.googleapis.com/x", "https://169.254.169.254/latest", "notaurl"):
        assert not webpush.allowed_endpoint(bad)
        with pytest.raises(ValueError):
            webpush.subscribe(db, bad, phone.p256dh, phone.auth_b64)
    assert webpush.allowed_endpoint("https://web.push.apple.com/abc")
    assert webpush.allowed_endpoint("https://updates.push.services.mozilla.com/wpush/v2/abc")
    with pytest.raises(ValueError):
        webpush.subscribe(db, ENDPOINT, "AAAA", phone.auth_b64)   # keys that cannot be encrypted to


def test_a_subscription_the_service_says_is_gone_is_forgotten_and_a_failure_never_raises(db):
    a, b = Phone(), Phone()
    webpush.subscribe(db, ENDPOINT, a.p256dh, a.auth_b64)
    webpush.subscribe(db, "https://web.push.apple.com/zzz", b.p256dh, b.auth_b64)
    out = webpush.send_all("t", "x", db=db, deliver=lambda url, *_: 410 if "apple" in url else 201)
    assert out == {"sent": 1, "failed": 0, "removed": 1}
    assert [s["endpoint"] for s in webpush.subscriptions(db)] == [ENDPOINT]

    def boom(*_):
        raise OSError("network down")
    assert webpush.send_all("t", "x", db=db, deliver=boom) == {"sent": 0, "failed": 1, "removed": 0}
    assert webpush.send_all("t", "x", db=None) == {"sent": 0, "failed": 0, "removed": 0}


def test_alerts_reach_the_phone_beside_the_other_channels(db, monkeypatch):
    for k in ("MERIDIAN_TELEGRAM_BOT_TOKEN", "MERIDIAN_TELEGRAM_CHAT_ID", "MERIDIAN_ALERT_WEBHOOK"):
        monkeypatch.delenv(k, raising=False)
    webpush.attach(db)
    try:
        assert notify.send("Trade exited", "net +₹450.00", "exit") == {}       # no phone: nothing claimed
        phone, got = Phone(), []
        webpush.subscribe(db, ENDPOINT, phone.p256dh, phone.auth_b64)
        monkeypatch.setattr(webpush, "_deliver", lambda url, body, headers: got.append(body) or 201)
        assert notify.send("Trade exited", "net +₹450.00", "exit") == {"push": True}
        assert json.loads(phone.decrypt(got[0]))["kind"] == "exit"
    finally:
        webpush.attach(None)


def test_the_routes(client, auth):  # noqa: F811
    from app.deps import ctx

    phone = Phone()
    assert client.get("/api/push").status_code == 401
    first = client.get("/api/push", headers=auth).json()
    assert len(webpush.unb64u(first["public_key"])) == 65 and first["devices"] == []
    assert client.post("/api/push/test", headers=auth).json()["ok"] is False
    body = {"endpoint": ENDPOINT, "keys": {"p256dh": phone.p256dh, "auth": phone.auth_b64}, "label": "my phone"}
    assert client.post("/api/push/subscribe", headers=auth, json={**body, "endpoint": "https://example.com/aaaaaaaaaaaaaaaa"}).status_code == 400
    r = client.post("/api/push/subscribe", headers=auth, json=body).json()
    assert r["devices"] == [{"id": webpush.phone_id(ENDPOINT), "label": "my phone", "added": r["devices"][0]["added"],
                             "service": "fcm.googleapis.com", "account": r["devices"][0]["account"], "mine": True,
                             "removable": True}]
    assert r["public_key"] == first["public_key"]
    assert "auth" not in json.dumps(r["devices"]) and "p256dh" not in json.dumps(r)   # the keys never come back out
    assert any(a["action"] == "push.subscribe" for a in ctx().db.audit_tail(5))
    assert client.post("/api/push/unsubscribe", headers=auth, json={"endpoint": ENDPOINT}).json()["devices"] == []


# ── whose phone it is ────────────────────────────────────────────────────────
def _on(db, n: int, account: str = "", device: str | None = None, label: str = "") -> str:
    phone, address = Phone(), f"https://fcm.googleapis.com/fcm/send/phone-number-{n}"
    webpush.subscribe(db, address, phone.p256dh, phone.auth_b64, label or f"phone {n}", account=account, device=device)
    return address


def _labels(db) -> list[str]:
    return [s["label"] for s in webpush.subscriptions(db)]


def test_a_phone_stops_with_its_account_and_a_later_account_of_that_name_does_not_get_it(db):
    from app import operators
    from app.config import settings

    operators.create(db, "asha", "a-long-password-1", None, by="test")
    operators.create(db, "ravi", "a-long-password-2", None, by="test")
    _on(db, 1, settings.operator)
    _on(db, 2, "asha")
    _on(db, 3, "ravi")
    operators.set_disabled(db, "Asha", True)
    assert _labels(db) == ["phone 1", "phone 3"]
    assert webpush.send_all("t", "x", db=db, deliver=lambda *_: 201)["sent"] == 2
    operators.set_disabled(db, "asha", False)
    operators.delete(db, "ravi")
    operators.create(db, "ravi", "a-long-password-3", None, by="test")
    assert _labels(db) == ["phone 1"]


def test_a_phone_stops_when_its_device_is_removed(db):
    from app import devices
    from app.config import settings

    lost = devices.approve_secret(db, "l" * 43, "Lost phone", "127.0.0.1", by="test", via="test")["id"]
    kept = devices.approve_secret(db, "k" * 43, "Kept phone", "127.0.0.1", by="test", via="test")["id"]
    _on(db, 1, settings.operator, lost)
    _on(db, 2, settings.operator, kept)
    devices.revoke(db, lost)
    assert _labels(db) == ["phone 2"]


def test_a_browser_that_asks_again_is_on_the_list_once(db):
    from app import devices
    from app.config import settings

    device = devices.approve_secret(db, "k" * 43, "Phone", "127.0.0.1", by="test", via="test")["id"]
    for n in range(12):
        _on(db, n, settings.operator, device)
    assert _labels(db) == ["phone 11"]


def test_nobody_pushes_the_owners_phone_off_the_list(db):
    from app import operators
    from app.config import settings

    operators.create(db, "asha", "a-long-password-1", None, by="test")
    _on(db, 0, settings.operator)
    for n in range(1, webpush.MAX_SUBSCRIPTIONS):
        _on(db, n, "asha")
    with pytest.raises(ValueError, match="turn them off on one of those first"):
        _on(db, 50, "asha")
    assert _labels(db)[0] == "phone 0" and len(_labels(db)) == webpush.MAX_SUBSCRIPTIONS
    _on(db, 60, settings.operator)                    # the owner's next one always finds a place
    assert _labels(db) == ["phone 0", *(f"phone {n}" for n in range(2, webpush.MAX_SUBSCRIPTIONS)), "phone 60"]


def test_phones_from_before_accounts_were_recorded_keep_working(db):
    from app import crypto_store

    phone = Phone()
    crypto_store.kv_set_secret(db, webpush.K_SUBS, [{"endpoint": ENDPOINT, "p256dh": phone.p256dh, "auth": phone.auth_b64,
                                                     "label": "iPhone", "added": "2026-11-30T10:00:00Z"}])
    assert webpush.send_all("t", "x", db=db, deliver=lambda *_: 201)["sent"] == 1
    d = webpush.status(db, "sehej")["devices"][0]
    assert d["account"] is None and d["mine"] is False


def test_a_test_goes_to_ones_own_devices_and_a_colleagues_cannot_be_removed(client, auth, monkeypatch):  # noqa: F811
    from app import operators
    from app.config import settings
    from app.deps import ctx
    from tests.auth_helpers import approve, device_headers

    db, got = ctx().db, []
    monkeypatch.setattr(webpush, "_deliver", lambda url, *_: got.append(url) or 201)
    operators.create(db, "asha", "a-long-password-1", None, by="test")
    mine, hers = _on(db, 1, settings.operator), _on(db, 2, "asha")
    assert client.post("/api/push/test", headers=auth).json()["ok"] is True
    assert got == [mine]
    approve("asha-device-" + "a" * 40)
    t = client.post("/api/auth/login", json={"operator": "asha", "password": "a-long-password-1"},
                    headers=device_headers("asha-device-" + "a" * 40)).json()["token"]
    her = {"Authorization": f"Bearer {t}"}
    assert client.post("/api/push/remove", json={"id": webpush.phone_id(mine)}, headers=her).status_code == 404
    listed = client.get("/api/push", headers=her).json()["devices"]
    assert [(d["label"], d["mine"], d["removable"]) for d in listed] == [("phone 1", False, False), ("phone 2", True, True)]
    assert mine not in json.dumps(listed) and hers not in json.dumps(listed)      # the address is as good as a key
    left = client.post("/api/push/remove", json={"id": webpush.phone_id(hers)}, headers=auth).json()["devices"]
    assert [d["label"] for d in left] == ["phone 1"]                              # the owner may remove anybody's


def test_the_dashboard_and_the_server_call_a_phone_the_same():
    """frontend/tests/phone.test.ts has the same pair: it is how the page finds the browser it runs in on the list."""
    assert webpush.phone_id("https://fcm.googleapis.com/fcm/send/phone-number-1") == "8762e5265f44805b"
