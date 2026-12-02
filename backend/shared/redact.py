"""Journal text with anything shaped like a credential or an address blanked.

Used twice, on purpose:

* by the log writer (``Database.add_event``, and the journal archive), so a line
  is stored without its secrets in the first place; and
* by the API on every read (``app/log_redact.py``), for rows written before the
  writer did this, and in case a new shape slips past the writer.

What is masked: Angel credential names and values (API key, client code, PIN,
password, TOTP seed), session tokens (JWT, bearer, refresh, feed), HTTP headers
that carry them (Authorization, Cookie/Set-Cookie, X-* keys and tokens), and
anything that places the machine (IPv4 and IPv6 addresses, the server's public
IP among them, and MAC addresses). Trading text — symbols, strikes, prices,
quantities, times — is left alone; the tests in ``tests/test_redaction.py``
hold both sides of that line.

Pure functions with no imports from ``app``: the engine's own writer uses this
module too, and a failure here must never stop a line being written (the
caller falls back to a fully masked line, never to the raw one).
"""

from __future__ import annotations

import re

MASK = "•••"

_V = r"""(['"]?)[^\s'",;)}\]]+\2"""   # a value, optionally quoted; group 2 is the quote


def _quoted(m: re.Match) -> str:
    """The name and its quotes kept, the value masked: 'X-PrivateKey': '•••'."""
    return m.group(1) + m.group(2) + MASK + m.group(2)


_RULES: tuple[tuple[re.Pattern, object], ...] = (
    # ── HTTP headers ─────────────────────────────────────────────────────────
    # 'Authorization': 'Bearer eyJ…' / Authorization: Basic abc= / Proxy-Authorization
    (re.compile(r"""(?i)((?:proxy-)?authorization['"]?\s*[:=]\s*['"]?)(?:(?:bearer|basic|token)\s+)?[^\s'",}]+"""),
     lambda m: m.group(1) + MASK),
    # Cookie: a=b; c=d  /  Set-Cookie: sid=…  (the whole value: cookies are all secrets)
    (re.compile(r"""(?i)((?:set-)?cookie['"]?\s*[:=]\s*['"]?)[^'"\n}]+"""), lambda m: m.group(1) + MASK),
    # 'X-PrivateKey': '…', X-Api-Key: …, X-Auth-Token: …, X-ClientPublicIP / X-MACAddress (addresses)
    (re.compile(r"""(?i)(\bX-[A-Za-z0-9-]*(?:key|token|auth|secret|session|signature|ip|mac\w*)['"]?\s*[:=]\s*)"""
                + _V),
     _quoted),
    # ── named credentials ────────────────────────────────────────────────────
    # ANGEL_API_KEY=..., ANGEL_PASSWORD: ..., os.environ["ANGEL_TOTP_SECRET"] = "..."
    (re.compile(r"""(ANGEL_[A-Z_]+['"\]]*\s*[=:]\s*)""" + _V), _quoted),
    # password=..., pin: ..., totp_secret = ..., api_key=..., client_code=..., jwtToken: ..., "clientcode": "..."
    (re.compile(r"""(?i)\b((?:api[_-]?key|apikey|secret|\w*token|password|passwd|pwd|m?pin|totp(?:[_-]?secret)?|"""
                r"""client[_-]?(?:code|id)|clientcode|private[_-]?key|privatekey|passphrase|session[_-]?id)"""
                r"""['"\]]*\s*[=:]\s*)""" + _V),
     _quoted),
    # ── shapes that are secrets wherever they appear ─────────────────────────
    # A JWT (or its first segment).
    (re.compile(r"\beyJ[A-Za-z0-9_-]{8,}(?:\.[A-Za-z0-9_-]+){0,2}"), lambda m: MASK),
    # "Bearer <token>" outside a header.
    (re.compile(r"(?i)(\bbearer\s+)(?!•)[A-Za-z0-9._~+/=-]{8,}"), lambda m: m.group(1) + MASK),
    # A base32 TOTP seed: 16+ characters of A-Z and 2-7 with at least one digit.
    # (Index option and future symbols such as BANKNIFTY27NOV25FUT are left alone.)
    (re.compile(r"\b(?!(?:BANK|FIN|MIDCP)?NIFTY|SENSEX|BANKEX)(?=[A-Z2-7]*[2-7])[A-Z2-7]{16,}={0,6}(?![A-Za-z0-9])"),
     lambda m: MASK),
    # An Angel client code named as one ("client A123456", "user: AB12345", "logged in as A123456").
    (re.compile(r"(?i)\b(client|user(?:\s*id)?|login|logged in as|account)(\W{1,3})([A-Z]{1,3}\d{4,9})\b"),
     lambda m: m.group(1) + m.group(2) + MASK),
    # ── addresses ────────────────────────────────────────────────────────────
    # A MAC address: six hex pairs joined by : or - (a clock time has three groups, never six).
    (re.compile(r"(?i)(?<![0-9a-f:-])(?:[0-9a-f]{2}[:-]){5}[0-9a-f]{2}(?![0-9a-f:-])"), lambda m: MASK),
    # An IPv4 address (four 0-255 octets), with an optional :port. Prices have one dot, dates are not dotted.
    (re.compile(r"(?<![\d.])(?:(?:25[0-5]|2[0-4]\d|1\d\d|[1-9]?\d)\.){3}(?:25[0-5]|2[0-4]\d|1\d\d|[1-9]?\d)"
                r"(?::\d{1,5})?(?![\d.])"),
     lambda m: MASK),
    # An IPv6 address: eight groups, or a compressed form with "::". A clock time (09:15:00) has neither.
    (re.compile(r"(?i)(?<![0-9a-f:])(?:(?:[0-9a-f]{1,4}:){7}[0-9a-f]{1,4}"
                r"|(?:[0-9a-f]{1,4}:){1,6}:(?:[0-9a-f]{1,4}(?::[0-9a-f]{1,4}){0,5})?"
                r"|::(?:[0-9a-f]{1,4}(?::[0-9a-f]{1,4}){0,6}))(?![0-9a-f:])"),
     lambda m: MASK),
)


def redact(text: str | None) -> str:
    """``text`` with every credential- or address-shaped value replaced by ``MASK``."""
    out = str(text or "")
    for rx, repl in _RULES:
        out = rx.sub(repl, out)  # type: ignore[arg-type]
    return out


# A key in an event's ``extra`` whose value is a secret or an address whatever it looks like.
_SECRET_KEY = re.compile(r"(?i)authorization|cookie|token|secret|password|passwd|^m?pin$|totp|api[_-]?key|"
                         r"private[_-]?key|client[_-]?(?:code|id)|clientcode|session[_-]?id|^x-.*(?:key|ip|mac)|"
                         r"(?:^|_)ip$|ip[_-]?addr|mac[_-]?addr")


def redact_extra(extra):
    """A copy of an event's ``extra`` with every string in it redacted (nested dicts and lists too); the value
    of a key named like a secret (``Cookie``, ``api_key``, ``ip``) is masked outright."""
    if isinstance(extra, str):
        return redact(extra)
    if isinstance(extra, dict):
        return {k: (MASK if isinstance(v, (str, int, float)) and _SECRET_KEY.search(str(k)) else redact_extra(v))
                for k, v in extra.items()}
    if isinstance(extra, (list, tuple)):
        return [redact_extra(v) for v in extra]
    return extra


def safe_redact(text: str | None) -> str:
    """``redact`` for the writer: never raises; if redaction itself fails the line is stored fully masked."""
    try:
        return redact(text)
    except Exception:
        return MASK
