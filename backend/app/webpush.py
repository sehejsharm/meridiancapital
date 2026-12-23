"""Alerts on the phone's lock screen, straight from the desk (Web Push).

The dashboard, installed on the phone's home screen, registers a service worker
and hands the server a *subscription*: an address at the phone maker's push
service (Apple, Google, Mozilla) and two keys. Each alert is encrypted to those
keys (RFC 8291, ``aes128gcm``) so the push service carries it without being able
to read it, and is signed with this server's own key pair (VAPID, RFC 8292) so
the push service knows who is sending.

* The key pair is made on first use and kept in the database (which the nightly
  backup encrypts before it leaves the machine). No account, no third party.
* Only addresses at the known push services are accepted: a subscription cannot
  point the server at an arbitrary host.
* A phone belongs to the account that switched its alerts on and to the device it did so on. It gets none once
  that account is disabled or deleted, or that device is removed. Phones from before this was recorded belong to
  nobody until the desk is opened on them again.
* MAX_SUBSCRIPTIONS phones at most. The next one is refused; only an owner's or a founder's takes the place of
  another (_make_room()).
* A subscription the push service says is gone (404, 410) is forgotten.
* Sending never raises and never blocks trading: it runs in the notifier's
  thread, with a short timeout, beside Telegram and the webhook.

Nothing here can start, stop or change an algorithm.
"""

from __future__ import annotations

import base64
import hashlib
import json
import os
import struct
import threading
import time
import urllib.error
import urllib.request
from urllib.parse import urlsplit

from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.hazmat.primitives.asymmetric.utils import decode_dss_signature
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.kdf.hkdf import HKDF

from app import crypto_store, late

K_VAPID = "push:vapid"
K_SUBS = "push:subscriptions"
MAX_SUBSCRIPTIONS = 8
TIMEOUT_SEC = 8.0
TTL_SEC = 3600
RECORD_SIZE = 4096
MAX_PAYLOAD = 2800           # well inside every push service's 4 KB limit after encryption
PUSH_HOSTS = ("fcm.googleapis.com", ".push.apple.com", "updates.push.services.mozilla.com",
              ".notify.windows.com", "android.googleapis.com")

_db = None
_subject = "https://localhost"
_changing = threading.RLock()       # the list is read, changed and saved again by requests and by the sender's thread


def attach(db, subject: str = "") -> None:
    """Give the sender its database (called once when the API starts)."""
    global _db, _subject
    _db = db
    if db is not None and subject.lower().startswith("https://"):
        _subject = subject


def b64u(raw: bytes) -> str:
    return base64.urlsafe_b64encode(raw).rstrip(b"=").decode()


def unb64u(text: str) -> bytes:
    return base64.urlsafe_b64decode(text + "=" * (-len(text) % 4))


def allowed_endpoint(url: str) -> bool:
    try:
        parts = urlsplit(url)
    except ValueError:
        return False
    host = (parts.hostname or "").lower()
    if parts.scheme != "https" or not host or parts.username or parts.password:
        return False
    return any(host == h or (h.startswith(".") and host.endswith(h)) for h in PUSH_HOSTS)


# ── this server's key pair ───────────────────────────────────────────────────
def _raw_public(key: ec.EllipticCurvePrivateKey) -> bytes:
    return key.public_key().public_bytes(serialization.Encoding.X962, serialization.PublicFormat.UncompressedPoint)


def keypair(db) -> tuple[ec.EllipticCurvePrivateKey, str]:
    """The VAPID key pair, made on first use. Returns (private key, public key as base64url)."""
    # Sealed at rest (app/crypto_store.py). A sealed pair this key cannot open raises
    # rather than being replaced: a new pair would orphan every phone's subscription.
    stored = crypto_store.kv_get_secret(db, K_VAPID, None)
    if stored and stored.get("private"):
        key = serialization.load_pem_private_key(stored["private"].encode(), password=None)
        return key, stored["public"]
    key = ec.generate_private_key(ec.SECP256R1())
    pem = key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8,
                            serialization.NoEncryption()).decode()
    public = b64u(_raw_public(key))
    crypto_store.kv_set_secret(db, K_VAPID, {"private": pem, "public": public})
    return key, public


def vapid_header(key: ec.EllipticCurvePrivateKey, public: str, endpoint: str, subject: str, now: float | None = None) -> str:
    parts = urlsplit(endpoint)
    claims = {"aud": f"{parts.scheme}://{parts.netloc}", "exp": int((now or time.time()) + 12 * 3600), "sub": subject}
    head = b64u(json.dumps({"typ": "JWT", "alg": "ES256"}, separators=(",", ":")).encode())
    body = b64u(json.dumps(claims, separators=(",", ":")).encode())
    r, s = decode_dss_signature(key.sign(f"{head}.{body}".encode(), ec.ECDSA(hashes.SHA256())))
    sig = b64u(r.to_bytes(32, "big") + s.to_bytes(32, "big"))
    return f"vapid t={head}.{body}.{sig}, k={public}"


# ── encryption to the phone (RFC 8291) ───────────────────────────────────────
def encrypt(payload: bytes, p256dh: str, auth: str, *, salt: bytes | None = None,
            sender: ec.EllipticCurvePrivateKey | None = None) -> bytes:
    ua_public = unb64u(p256dh)
    auth_secret = unb64u(auth)
    if len(ua_public) != 65 or len(auth_secret) != 16:
        raise ValueError("not a push subscription's keys")
    sender = sender or ec.generate_private_key(ec.SECP256R1())
    salt = salt or os.urandom(16)
    as_public = _raw_public(sender)
    shared = sender.exchange(ec.ECDH(), ec.EllipticCurvePublicKey.from_encoded_point(ec.SECP256R1(), ua_public))
    ikm = HKDF(hashes.SHA256(), 32, auth_secret, b"WebPush: info\x00" + ua_public + as_public).derive(shared)
    cek = HKDF(hashes.SHA256(), 16, salt, b"Content-Encoding: aes128gcm\x00").derive(ikm)
    nonce = HKDF(hashes.SHA256(), 12, salt, b"Content-Encoding: nonce\x00").derive(ikm)
    sealed = AESGCM(cek).encrypt(nonce, payload + b"\x02", None)      # 0x02: the last (only) record
    return salt + struct.pack("!IB", RECORD_SIZE, len(as_public)) + as_public + sealed


# ── subscriptions ────────────────────────────────────────────────────────────
def phone_id(endpoint: str) -> str:
    """What the dashboard calls a phone: its address at the push service is as good as a key and stays here."""
    return hashlib.sha256(endpoint.encode()).hexdigest()[:16]


def _allowed(db, s: dict) -> bool:
    """Its account may still use the desk, and its device is still approved."""
    from app import devices, operators

    account, device = s.get("account"), s.get("device")
    if account and not operators.is_owner_name(account):
        row = operators.get(db, account)
        if row is None or row["disabled"]:
            return False
    if device:
        row = devices.get(db, device)
        if row is None or row["status"] != devices.APPROVED:
            return False
    return True


def subscriptions(db) -> list[dict]:
    """The phones that get the alerts. Sealed at rest; unreadable (wrong data key) reads as none."""
    try:
        return [s for s in crypto_store.kv_get_secret(db, K_SUBS, None) or [] if _allowed(db, s)]
    except crypto_store.Unreadable:
        return []


def subscribed() -> bool:
    """Whether any phone asked for alerts."""
    try:
        return _db is not None and bool(subscriptions(_db))
    except late.FAILED:
        return False


def _full_power(db, account: str | None) -> bool:
    from app import operators, rbac

    if operators.is_owner_name(account):
        return True
    row = operators.get(db, account) if account else None
    return row is not None and rbac.normalize(row["role"]) in rbac.FULL_POWER


def _make_room(db, subs: list[dict], account: str) -> None:
    """The list is full. The one whose place is taken: the oldest of an account without owner powers, then the
    oldest of one's own, then one nobody is known to use. Never another owner's or founder's."""
    if _full_power(db, account):
        for may_go in (lambda s: s.get("account") and not _full_power(db, s["account"]),
                       lambda s: (s.get("account") or "").lower() == account.lower(),
                       lambda s: not s.get("account")):
            oldest = next((s for s in subs if may_go(s)), None)
            if oldest is not None:
                subs.remove(oldest)
                return
    raise ValueError(f"{MAX_SUBSCRIPTIONS} devices get the alerts already: turn them off on one of those first, or ask "
                     "the owner to remove one")


def subscribe(db, endpoint: str, p256dh: str, auth: str, label: str = "", account: str = "",
              device: str | None = None) -> int:
    if not allowed_endpoint(endpoint):
        raise ValueError("that is not an address at a known push service")
    encrypt(b"check", p256dh, auth)                                   # the keys must be usable
    with _changing:
        # A browser that asks again has a new address: its old one goes.
        subs = [s for s in subscriptions(db) if s["endpoint"] != endpoint and not (device and s.get("device") == device)]
        if len(subs) >= MAX_SUBSCRIPTIONS:
            _make_room(db, subs, account)
        subs.append({"endpoint": endpoint, "p256dh": p256dh, "auth": auth, "label": label[:60],
                     "account": account or None, "device": device,
                     "added": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())})
        crypto_store.kv_set_secret(db, K_SUBS, subs)
        return len(subs)


def _drop(db, which) -> int:
    """Take the phones off the list for which ``which`` is true. Returns how many went."""
    with _changing:
        try:
            had = list(crypto_store.kv_get_secret(db, K_SUBS, None) or [])
        except crypto_store.Unreadable:
            return 0
        left = [s for s in had if not which(s)]
        if len(left) != len(had):
            crypto_store.kv_set_secret(db, K_SUBS, left)
        return len(had) - len(left)


def unsubscribe(db, endpoint: str) -> int:
    return _drop(db, lambda s: s["endpoint"] == endpoint)


def remove(db, phone: str, account: str | None = None) -> int:
    """One phone, by what the dashboard calls it; with ``account``, only if it is that account's."""
    return _drop(db, lambda s: phone_id(s["endpoint"]) == phone
                 and (account is None or (s.get("account") or "").lower() == account.lower()))


def forget(db, account: str | None = None, device: str | None = None) -> int:
    """An account that was disabled or deleted, or a device that was removed: their phones go for good, so that
    a later account of the same name does not bring them back."""
    return _drop(db, lambda s: bool(account and (s.get("account") or "").lower() == account.strip().lower())
                 or bool(device and s.get("device") == device))


def status(db, account: str | None = None, everyones: bool = False) -> dict:
    """The key and the phones; ``mine`` marks those of ``account``, ``removable`` the ones it may take off the list:
    its own, or with owner powers (``everyones``) all of them."""
    from app import operators

    _key, public = keypair(db)
    me = (account or "").lower()
    out = []
    for s in subscriptions(db):
        mine = bool(me) and (s.get("account") or "").lower() == me
        out.append({"id": phone_id(s["endpoint"]), "label": s.get("label") or "phone", "added": s.get("added"),
                    "service": urlsplit(s["endpoint"]).hostname,
                    "account": operators.display_name(db, s["account"]) if s.get("account") else None,
                    "mine": mine, "removable": mine or everyones})
    return {"public_key": public, "most": MAX_SUBSCRIPTIONS, "devices": out}


# ── sending ──────────────────────────────────────────────────────────────────
def _deliver(endpoint: str, body: bytes, headers: dict) -> int:
    req = urllib.request.Request(endpoint, data=body, method="POST", headers=headers)
    try:
        with urllib.request.urlopen(req, timeout=TIMEOUT_SEC) as resp:  # noqa: S310 - https, known push hosts only
            return resp.status
    except urllib.error.HTTPError as e:
        return e.code


def send_all(title: str, text: str, kind: str = "info", level: str = "info", db=None, deliver=None,
             account: str | None = None) -> dict:
    """Send to every subscribed device, or to those of ``account``. Returns {"sent", "failed", "removed"}; never raises."""
    db = db or _db
    deliver = deliver or _deliver
    out = {"sent": 0, "failed": 0, "removed": 0}
    if db is None:
        return out
    try:
        subs = [s for s in subscriptions(db) if account is None or (s.get("account") or "").lower() == account.lower()]
        if not subs:
            return out
        key, public = keypair(db)
        payload = json.dumps({"title": title[:120], "body": text[:MAX_PAYLOAD - 400], "kind": kind, "level": level,
                              "ts": int(time.time())}, ensure_ascii=False).encode()[:MAX_PAYLOAD]
        gone = []
        for s in subs:
            try:
                if not allowed_endpoint(s["endpoint"]):
                    gone.append(s["endpoint"])
                    continue
                code = deliver(s["endpoint"], encrypt(payload, s["p256dh"], s["auth"]), {
                    "Authorization": vapid_header(key, public, s["endpoint"], _subject),
                    "Content-Encoding": "aes128gcm", "Content-Type": "application/octet-stream",
                    "TTL": str(TTL_SEC), "Urgency": "high" if level in ("critical", "warn") else "normal"})
                if code in (404, 410):
                    gone.append(s["endpoint"])
                elif 200 <= code < 300:
                    out["sent"] += 1
                else:
                    out["failed"] += 1
            except Exception:
                out["failed"] += 1
        if gone:
            _drop(db, lambda s: s["endpoint"] in gone)
            out["removed"] = len(gone)
    except Exception:
        out["failed"] += 1
    return out
