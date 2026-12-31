"""A stand-in for Angel's gateway: real TLS on a real socket, under Angel's name, with a certificate of its own.
It answers, or it closes, cuts, resets or stalls at the moment a test chooses, and remembers every byte it was sent."""

from __future__ import annotations

import contextlib
import gzip
import datetime as dt
import json
import re
import socket
import ssl
import struct
import threading
import time
from pathlib import Path

from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.x509.oid import NameOID

HOST = "apiconnect.angelone.in"
NOW = dt.datetime.now(dt.timezone.utc)


def _signed(name: str, issuer=None, days: int = 30):
    """A certificate and its key; its own issuer when none is given."""
    key = ec.generate_private_key(ec.SECP256R1())
    subject = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, name)])
    by, by_key = issuer or (None, key)
    root = issuer is None
    usage = dict.fromkeys(("content_commitment", "key_encipherment", "data_encipherment", "key_agreement", "encipher_only",
                           "decipher_only"), False)
    cert = (x509.CertificateBuilder().subject_name(subject).issuer_name(by.subject if by else subject)
            .public_key(key.public_key()).serial_number(x509.random_serial_number())
            .not_valid_before(NOW - dt.timedelta(days=60)).not_valid_after(NOW + dt.timedelta(days=days))
            .add_extension(x509.BasicConstraints(ca=root, path_length=None), critical=True)
            .add_extension(x509.KeyUsage(digital_signature=True, key_cert_sign=root, crl_sign=root, **usage), critical=True)
            .add_extension(x509.SubjectKeyIdentifier.from_public_key(key.public_key()), critical=False)
            .add_extension(x509.AuthorityKeyIdentifier.from_issuer_public_key(by_key.public_key()), critical=False))
    if not root:
        cert = cert.add_extension(x509.SubjectAlternativeName([x509.DNSName(name)]), critical=False)
    return cert.sign(by_key, hashes.SHA256()), key


def _pem(folder: Path, name: str, cert, key) -> str:
    path = folder / f"{name}.pem"
    path.write_bytes(cert.public_bytes(serialization.Encoding.PEM) + key.private_bytes(
        serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()))
    return str(path)


def certificates(folder: Path) -> dict[str, str]:
    """Angel's, and three that must be refused: another machine's, an expired one, one nobody vouches for."""
    root, stranger = _signed("Test root"), _signed("A stranger")
    (folder / "trusted.pem").write_bytes(root[0].public_bytes(serialization.Encoding.PEM))
    return {"trusted": str(folder / "trusted.pem"), "angel": _pem(folder, "angel", *_signed(HOST, root)),
            "another name": _pem(folder, "name", *_signed("example.com", root)),
            "expired": _pem(folder, "expired", *_signed(HOST, root, days=-1)),
            "unknown": _pem(folder, "unknown", *_signed(HOST, stranger))}


class Gateway:
    """`plan(connection, nth, path)` says what happens to a request, the nth on its connection:
    answer | chunked | gzip | too long (a few bytes more than announced) | old (HTTP/1.0, closed) | page (for a browser)
    | then close | close | reset | cut | stall | a status code | 0.002: an answer, and closed 2 ms later, about when the
    next request comes. `seen` holds every request that arrived whole."""

    def __init__(self, certificate: str, plan=None, headers: str = ""):
        self.context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        self.context.load_cert_chain(certificate)
        self.plan, self.headers = plan or (lambda *_: "answer"), headers
        self.seen: list[dict] = []
        self.opened = 0
        self._lock, self._over = threading.Lock(), threading.Event()
        self._door = socket.create_server(("127.0.0.1", 0), backlog=64)
        self.port = self._door.getsockname()[1]
        threading.Thread(target=self._accept, daemon=True).start()

    def close(self) -> None:
        self._over.set()
        self._door.close()

    def orders(self) -> list[dict]:
        return [r for r in self.seen if r["path"].endswith("Order")]

    def _accept(self) -> None:
        while True:
            try:
                raw, _ = self._door.accept()
            except OSError:
                return
            with self._lock:
                self.opened += 1
                number = self.opened
            threading.Thread(target=self._serve, args=(raw, number), daemon=True).start()

    def _serve(self, raw, number: int) -> None:
        raw.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
        with contextlib.suppress(OSError):              # a refused certificate, a caller that hung up
            with self.context.wrap_socket(raw, server_side=True) as line, line.makefile("rb") as coming:
                nth = 0
                while self._one(line, coming, number, nth := nth + 1):
                    pass
        raw.close()

    def _one(self, line, coming, number: int, nth: int) -> bool:
        head = b""
        while not head.endswith(b"\r\n\r\n"):
            row = coming.readline()
            if not row:
                return False
            head += row
        size = re.search(rb"(?i)\r\ncontent-length: (\d+)", head)
        body = coming.read(int(size[1])) if size else b""
        method, path, _ = head.decode().split(" ", 2)
        what = self.plan(number, nth, path)
        with self._lock:
            self.seen.append({"conn": number, "nth": nth, "method": method, "path": path, "head": head, "body": body})
        said = json.dumps({"status": True, "message": "SUCCESS", "errorcode": "", "data": {
            "path": path, "asked": body.decode(), "conn": number}}).encode()
        code = what if isinstance(what, int) else 200
        kind = "text/html" if what == "page" else "application/json"
        reply = (f"HTTP/1.1 {code} X\r\nContent-Type: {kind}\r\nContent-Length: {len(said)}\r\n{self.headers}\r\n"
                 ).encode() + said
        if what in ("chunked", "gzip"):
            body = gzip.compress(said) if what == "gzip" else said
            parts = (body[:40], body[40:90], body[90:])
            reply = (b"HTTP/1.1 200 X\r\nContent-Type: application/json\r\nTransfer-Encoding: chunked\r\n"
                     + (b"Content-Encoding: gzip\r\n" if what == "gzip" else b"") + b"\r\n"
                     + b"".join(b"%x\r\n%b\r\n" % (len(p), p) for p in parts if p) + b"0\r\n\r\n")
        if what == "old":
            reply = b"HTTP/1.0 200 X\r\nContent-Type: application/json\r\n\r\n" + said
        if what == "too long":
            reply += b"\r\nstray"
        if what == "stall":
            self._over.wait(10)
        if what == "reset":                             # the connection is torn down, not closed
            line.setsockopt(socket.SOL_SOCKET, socket.SO_LINGER, struct.pack("ii", 1, 0))
        if what in ("close", "stall", "reset"):
            return False
        line.sendall(reply[:-20] if what == "cut" else reply)
        if isinstance(what, float):
            time.sleep(what)
        return what in ("answer", "chunked", "gzip", "too long", "page") or isinstance(what, int)
