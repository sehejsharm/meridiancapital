"""Encryption at rest for what the database holds that would hurt if the file leaked.

An uploaded program's source carries the operator's Angel One credentials and the
strategy itself; the push-notification key pair and the phones' subscriptions are
secrets too. Each is sealed with AES-256-GCM under one data key,
``MERIDIAN_DATA_KEY`` (32 random bytes, base64) in /etc/meridian/meridian.env,
which install.sh writes once and never prints.

Stored form: ``enc:v1:`` + base64(12-byte nonce | ciphertext | 16-byte tag). The
associated data names the row (``algo_versions:<algo_id>:<version>``,
``kv:<key>``), so a sealed value copied onto another algorithm or version does
not open.

Trading must never depend on this module working:

* No key: everything is stored and read as plaintext, exactly as before, and the
  Server card says so. The API does not refuse to start.
* Reads accept plaintext and ``enc:v1`` alike, so a half-migrated database works.
* A key that does not open a row (wrong or changed key): the row's source is read
  instead from the program file already on disk when its SHA-256 matches the
  version's, so a program that ran before starts exactly as it did. Failing that
  the source reads as empty (the desk refuses to start it with a clear journal line
  and an alert); nothing raises into the fleet or the scheduler.

Decrypted text is the uploaded text: ``open_text(seal_text(s)) == s`` for every
string, so the file a program is materialised to holds the same bytes.
"""

from __future__ import annotations

import base64
import binascii
import hashlib
import logging
import os
import threading
import time
from pathlib import Path
from typing import Any

log = logging.getLogger("meridian.crypto")

KEY_ENV = "MERIDIAN_DATA_KEY"
PREFIX = "enc:v1:"
NONCE_BYTES = 12

# kv entries that hold secret material (app/webpush.py).
SECRET_KV_KEYS = ("push:vapid", "push:subscriptions")


class Unreadable(Exception):
    """A sealed value that the configured key cannot open (or no key to open it)."""


# ── the key ──────────────────────────────────────────────────────────────────
_key_cache: dict[str, bytes | None] = {}


def _raw_key() -> str:
    return os.environ.get(KEY_ENV, "").strip().strip('"').strip("'")


def _parse_key(raw: str) -> bytes | None:
    if raw in _key_cache:
        return _key_cache[raw]
    key: bytes | None = None
    try:
        decoded = base64.b64decode(raw, validate=True)
        if len(decoded) == 32:
            key = decoded
    except (binascii.Error, ValueError):
        try:
            decoded = base64.urlsafe_b64decode(raw + "=" * (-len(raw) % 4))
            if len(decoded) == 32:
                key = decoded
        except (binascii.Error, ValueError):
            key = None
    _key_cache.clear()
    _key_cache[raw] = key
    return key


def key_state() -> str:
    """"ok", "missing" (not set), or "invalid" (set, but not 32 bytes of base64)."""
    raw = _raw_key()
    if not raw:
        return "missing"
    return "ok" if _parse_key(raw) else "invalid"


def _key() -> bytes | None:
    raw = _raw_key()
    return _parse_key(raw) if raw else None


def generate_key() -> str:
    """A fresh data key, as it goes in meridian.env."""
    return base64.b64encode(os.urandom(32)).decode()


# ── sealing ──────────────────────────────────────────────────────────────────
def is_sealed(value: Any) -> bool:
    return isinstance(value, str) and value.startswith(PREFIX)


def seal_text(plaintext: str, aad: str) -> str:
    """Sealed when a usable key is configured, otherwise the plaintext unchanged."""
    key = _key()
    if key is None:
        return plaintext
    from cryptography.hazmat.primitives.ciphers.aead import AESGCM

    nonce = os.urandom(NONCE_BYTES)
    ct = AESGCM(key).encrypt(nonce, plaintext.encode("utf-8"), aad.encode("utf-8"))
    return PREFIX + base64.b64encode(nonce + ct).decode("ascii")


def open_text(stored: str, aad: str) -> str:
    """The plaintext of a stored value; plaintext passes through untouched."""
    if not is_sealed(stored):
        return stored
    key = _key()
    if key is None:
        raise Unreadable("this value is encrypted and MERIDIAN_DATA_KEY is not set (or not valid)")
    from cryptography.exceptions import InvalidTag
    from cryptography.hazmat.primitives.ciphers.aead import AESGCM

    try:
        blob = base64.b64decode(stored[len(PREFIX):], validate=True)
        if len(blob) < NONCE_BYTES + 16:
            raise ValueError("too short")
        pt = AESGCM(key).decrypt(blob[:NONCE_BYTES], blob[NONCE_BYTES:], aad.encode("utf-8"))
        return pt.decode("utf-8")
    except (InvalidTag, ValueError, binascii.Error, UnicodeDecodeError) as e:
        raise Unreadable("MERIDIAN_DATA_KEY does not open this value (wrong key, or the row was moved)") from e


# ── algorithm source ─────────────────────────────────────────────────────────
def source_aad(algo_id: str, version: int) -> str:
    return f"algo_versions:{algo_id}:{int(version)}"


def seal_source(algo_id: str, version: int, source: str) -> str:
    return seal_text(source, source_aad(algo_id, version))


def open_source(algo_id: str, version: int, stored: str) -> str:
    return open_text(stored, source_aad(algo_id, version))


# (algo_id, version) -> first time this process could not open it.
_unreadable: dict[tuple[str, int], float] = {}
_unreadable_lock = threading.Lock()


def _disk_copy(algo_id: str, version: int, sha: str | None) -> str | None:
    """The file this version was last materialised to, when its bytes are exactly this version's."""
    if not sha:
        return None
    try:
        from app.algo_store import ALGO_DIR
        from app.programs import program_path

        candidates = [program_path(algo_id), ALGO_DIR / f"{algo_id}_v{int(version)}.py"]
    except Exception:
        return None
    for path in candidates:
        try:
            raw = Path(path).read_bytes()
        except OSError:
            continue
        if hashlib.sha256(raw).hexdigest() == sha:
            try:
                return raw.decode("utf-8")
            except UnicodeDecodeError:
                continue
    return None


def _report_unreadable(db, algo_id: str, version: int, why: str, recovered: bool) -> None:
    """Once per row per process: a critical journal line and an alert. Never raises."""
    k = (algo_id, int(version))
    with _unreadable_lock:
        if k in _unreadable:
            return
        _unreadable[k] = time.time()
    tail = ("the program file on disk matched this version's checksum and was used instead"
            if recovered else "it cannot be started until the right MERIDIAN_DATA_KEY is restored")
    text = f"encryption: the stored code of '{algo_id}' v{version} cannot be decrypted ({why}); {tail}"
    log.critical(text)
    try:
        if db is not None:
            db.add_event("critical", text, source="api", algo_id=algo_id)
    except Exception:
        log.exception("could not journal the decryption failure")

    def run() -> None:
        try:
            from app import notify

            notify.send("Encryption key problem", text, kind="security", level="critical")
        except Exception:
            log.exception("encryption alert failed")

    threading.Thread(target=run, name="crypto-alert", daemon=True).start()


def unreadable_rows() -> list[dict]:
    with _unreadable_lock:
        return [{"algo_id": a, "version": v} for (a, v) in sorted(_unreadable)]


def open_version_row(row: dict, db=None) -> dict:
    """A full ``algo_versions`` row with its source in plaintext.

    Never raises. A row the key cannot open gets ``source_unreadable: True`` and,
    unless the program file on disk is byte-for-byte this version, an empty source.
    """
    stored = row.get("source")
    if not is_sealed(stored):
        return row
    algo_id, version = str(row.get("algo_id")), int(row.get("version") or 0)
    try:
        row["source"] = open_source(algo_id, version, stored)
        return row
    except Unreadable as e:
        disk = _disk_copy(algo_id, version, row.get("sha256"))
        _report_unreadable(db, algo_id, version, str(e), recovered=disk is not None)
        row["source"] = disk if disk is not None else ""
        row["source_unreadable"] = disk is None
        return row
    except Exception as e:  # anything else: same as unreadable, never into the fleet
        _report_unreadable(db, algo_id, version, type(e).__name__, recovered=False)
        row["source"] = ""
        row["source_unreadable"] = True
        return row


# ── secret kv entries ────────────────────────────────────────────────────────
def kv_aad(key: str) -> str:
    return f"kv:{key}"


def kv_get_secret(db, key: str, default: Any = None) -> Any:
    """A kv value that may be sealed. Raises Unreadable when it is sealed and cannot be opened."""
    import json

    value = db.kv_get(key, None)
    if value is None:
        return default
    if is_sealed(value):
        return json.loads(open_text(value, kv_aad(key)))
    return value


def kv_set_secret(db, key: str, value: Any) -> None:
    """Sealed when a key is configured; stored exactly as before (plain JSON) without one."""
    import json

    if _key() is None:
        db.kv_set(key, value)
        return
    db.kv_set(key, seal_text(json.dumps(value, default=str), kv_aad(key)))


# ── migration ────────────────────────────────────────────────────────────────
def migrate(db) -> dict:
    """Seal every plaintext row in place. Idempotent; a no-op without a usable key.

    Each row is sealed, opened again and compared before it is written, and the
    UPDATE only applies while the row still holds the plaintext it read.
    """
    out = {"sources": 0, "kv": 0, "skipped": 0, "key": key_state()}
    if _key() is None:
        return out
    with db.conn() as c:
        rows = c.execute(
            "SELECT id, algo_id, version, source FROM algo_versions WHERE substr(source, 1, 7) != ?", (PREFIX,)
        ).fetchall()
    for r in rows:
        plain = r["source"]
        try:
            sealed = seal_source(r["algo_id"], r["version"], plain)
            if open_source(r["algo_id"], r["version"], sealed) != plain:
                raise ValueError("round trip mismatch")
        except Exception:
            out["skipped"] += 1
            log.exception("could not seal algo_versions row %s", r["id"])
            continue
        with db.conn() as c:
            cur = c.execute("UPDATE algo_versions SET source=? WHERE id=? AND source=?", (sealed, r["id"], plain))
            out["sources"] += cur.rowcount
    for key in SECRET_KV_KEYS:
        value = db.kv_get(key, None)
        if value is None or is_sealed(value):
            continue
        kv_set_secret(db, key, value)
        out["kv"] += 1
    return out


def status(db) -> dict:
    """For the Server card: whether the data key is in place and the stored code sealed."""
    counts = {"sealed": 0, "plaintext": 0}
    try:
        with db.conn() as c:
            row = c.execute(
                "SELECT SUM(CASE WHEN substr(source, 1, 7) = ? THEN 1 ELSE 0 END) AS sealed, "
                "SUM(CASE WHEN substr(source, 1, 7) = ? THEN 0 ELSE 1 END) AS plain FROM algo_versions",
                (PREFIX, PREFIX),
            ).fetchone()
        counts = {"sealed": int(row["sealed"] or 0), "plaintext": int(row["plain"] or 0)}
    except Exception:
        pass
    state = key_state()
    bad = unreadable_rows()
    problems: list[dict] = []
    if state == "missing":
        problems.append({"kind": "data_key_missing", "level": "warning",
                         "text": "MERIDIAN_DATA_KEY is not set: algorithm code is stored unencrypted. "
                                 "Run install.sh on the VM (outside market hours) to create it."})
    elif state == "invalid":
        problems.append({"kind": "data_key_invalid", "level": "critical",
                         "text": "MERIDIAN_DATA_KEY is set but is not 32 bytes of base64: nothing new is encrypted."})
    if bad:
        problems.append({"kind": "data_key_wrong", "level": "critical",
                         "text": f"{len(bad)} stored version(s) cannot be decrypted with this MERIDIAN_DATA_KEY: "
                                 + ", ".join(f"{b['algo_id']} v{b['version']}" for b in bad[:5])})
    return {"key": state, **counts, "unreadable": len(bad), "problems": problems}
