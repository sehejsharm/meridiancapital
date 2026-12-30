"""Is this server still at the address Angel knows? Asked before the market opens, not at the first order.

Angel takes orders only from the one address registered for the API key (AG7002 from any other, sales included),
and a program that names its address refuses to start from a different one (F16, docs/RISK_REGISTER.md). The first
sign used to be that refusal, at 09:05, while registering a new address takes longer than the ten minutes left
before the open. This compares the address this server's traffic leaves from with every address written down for it:

* ``ANGEL_PUBLIC_IP`` in the server's settings;
* the ``PUBLIC_IP`` an uploaded program carries in its own code (parsed, never run), unless it also reads the
  settings and those are right;
* with neither written down, the one seen the last time this was asked.

No address is ever put in a message, the journal or the database: the last one is kept as a fingerprint.
"""

from __future__ import annotations

import ast
import hashlib
import ipaddress

from app.programs import cached_fact, runtime_of_version
from engine import config as engine_config
from engine.public_ip import real_public_ip

K_SEEN = "server:address_seen"          # {"fingerprint", "day"} of the last address this server was at


def look_up() -> str | None:
    """The address this server's traffic leaves from, or None when it cannot be read."""
    return _address(real_public_ip())


def boot_id() -> str:
    """Changes each time the machine starts: a restart is when an address that is not reserved changes."""
    try:
        with open("/proc/sys/kernel/random/boot_id", encoding="utf-8") as f:
            return f.read().strip()[:8]
    except OSError:
        return ""


def _address(value) -> str | None:
    try:
        return str(ipaddress.ip_address(str(value or "").strip()))
    except ValueError:
        return None


def declared_in(source: str) -> str | None:
    """The address a program's code names as its own: ``PUBLIC_IP = "..."`` at the top level, or the fallback in
    ``PUBLIC_IP = os.environ.get("ANGEL_PUBLIC_IP", "...")``. None when it names none."""
    try:
        tree = ast.parse(source)
    except (SyntaxError, ValueError):
        return None
    for node in tree.body:
        target = node.targets[0] if isinstance(node, ast.Assign) and len(node.targets) == 1 else (
            node.target if isinstance(node, ast.AnnAssign) else None)
        if not isinstance(target, ast.Name) or target.id not in ("PUBLIC_IP", "ANGEL_PUBLIC_IP") or node.value is None:
            continue
        values = [node.value, *(node.value.args[1:] if isinstance(node.value, ast.Call) else [])]
        found = next((_address(v.value) for v in values if isinstance(v, ast.Constant) and _address(v.value)), None)
        if found:
            return found
    return None


def reads_settings(source: str) -> bool:
    """Whether the program also takes the address from the server's settings (v23 does)."""
    return "ANGEL_PUBLIC_IP" in source


def _fingerprint(address: str) -> str:
    return hashlib.sha256(address.encode()).hexdigest()[:16]


def compare(db, real: str, day: str) -> dict:
    """``wrong``: who expects another address. ``changed_since``: the day of the last look, when nothing written
    down matches this address and it is not the one seen then. ``live``: a real-money algorithm is affected."""
    settings_ip = _address(engine_config.PUBLIC_IP)
    wrong, right, live = [], False, False
    if settings_ip:
        right = settings_ip == real
        if not right:
            wrong.append("the server's settings (ANGEL_PUBLIC_IP)")
    any_live = False
    for algo in db.algos():
        meta = db.version_meta(int(algo["active_version"])) if algo.get("active_version") else None
        real_money = algo.get("mode") == "live" and bool(algo.get("enabled"))
        any_live = any_live or real_money
        if not meta or not (real_money or algo.get("enabled")) or runtime_of_version(db, meta) != "program":
            continue
        named = cached_fact(db, meta, "address", declared_in)
        if named == real:
            right = True
        elif named and not (settings_ip == real and cached_fact(db, meta, "address_settings", reads_settings)):
            wrong.append(algo.get("name") or algo["id"])
            live = live or real_money
    seen = db.kv_get(K_SEEN, None) or {}
    changed = seen.get("day") if seen.get("fingerprint") not in (None, _fingerprint(real)) and not right and not wrong else None
    db.kv_set(K_SEEN, {"fingerprint": _fingerprint(real), "day": day})
    # The settings' address is what the desk's own Angel calls and the programs without one of their own rely on.
    return {"wrong": wrong, "changed_since": changed, "live": live or (any_live and bool(wrong or changed))}


def text(found: dict) -> str | None:
    """What to say, or None when the address is the one expected."""
    if found["wrong"]:
        what = f"This server's public address is not the one in {' and '.join(found['wrong'])}."
    elif found["changed_since"]:
        what = f"This server's public address has changed since {found['changed_since']}."
    else:
        return None
    return (f"{what} Angel takes orders only from the address registered for the API key and refuses the rest, sales "
            f"included (AG7002); a program that names another address does not start. Put it right before 09:05: "
            f"docs/RUNBOOK.md, section 19.")
