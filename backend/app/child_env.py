"""The environment handed to the processes the API starts.

The API holds secrets that are its own: the dashboard's signing key and PIN hash,
the relay secret, the backup passphrase and upload address. No program it starts
has any use for them, so none is given them: a program that prints its
environment, or a traceback that dumps it, cannot leak a way into the dashboard.

The acceptance gate imports uploaded code that has not been trusted yet, so it
gets less still: no broker credential, no alert channel, nothing secret at all.
It only checks a strategy against recorded data and needs none of it.

Every program is given the server's Angel login, unless the settings hold one for it alone:
``ANGEL_API_KEY__TRISHUL`` and the other three names, each ending in "__" and the program's id (capitals, "_" for
"-"). That one is then the only login it sees, and no other program sees it.
"""

from __future__ import annotations

import os
import re
from collections.abc import Mapping
from pathlib import Path

ANGEL_LINE = Path(__file__).resolve().parent.parent / "angel_line"

# Read only by the API itself.
API_ONLY = frozenset({
    "MERIDIAN_JWT_SECRET",
    "MERIDIAN_PASSWORD_HASH",
    "MERIDIAN_RELAY_SECRET",
    "MERIDIAN_SESSION_SECRET",
    "MERIDIAN_BACKUP_PASSPHRASE",
    "MERIDIAN_BACKUP_URL",
    "MERIDIAN_BACKUP_REMOTE",
    # Opens the encrypted code in the database (app/crypto_store.py): no program needs it.
    "MERIDIAN_DATA_KEY",
})

# Anything named like a secret, whatever it is for.
_SECRET_NAME = re.compile(r"SECRET|TOKEN|PASSW|PASSPHRASE|PRIVATE|CREDENTIAL|API_?KEY|WEBHOOK|_URL$|_PIN$|TOTP",
                          re.IGNORECASE)

# An Angel login. The four go together or not at all: one account's key with another's PIN is no login.
LOGIN = ("ANGEL_API_KEY", "ANGEL_CLIENT_ID", "ANGEL_PASSWORD", "ANGEL_TOTP_SECRET")
_OWN_LOGIN = re.compile(r"ANGEL_\w+?__\w+")


class LoginIncomplete(ValueError):
    """A program's own Angel login is in the settings, but not all of it."""


def secret_name(name: str) -> bool:
    return bool(_SECRET_NAME.search(name))


def own_name(name: str, algo_id: str) -> str:
    """What the settings call this value of one program's own login. A paper copy ("-shadow") uses its original's."""
    return f"{name}__{re.sub(r'[^A-Z0-9]', '_', algo_id.removesuffix('-shadow').upper())}"


def own_login(algo_id: str | None, base: Mapping[str, str] | None = None) -> dict[str, str]:
    """The login the settings hold for this program alone, under the names it reads; empty when there is none.

    One of the four names is enough to mean "its own". With any of them missing or empty it raises: falling back
    to the server's login would let the program trade on another account."""
    env = os.environ if base is None else base
    if not algo_id or not any(own_name(n, algo_id) in env for n in LOGIN):
        return {}
    own = {n: env.get(own_name(n, algo_id), "").strip() for n in LOGIN}
    missing = [own_name(n, algo_id) for n, v in own.items() if not v]
    if missing:
        raise LoginIncomplete(f"its own Angel login is not complete in the server's settings ({', '.join(missing)} missing)")
    return own


def login_of(algo_id: str) -> str:
    """Which Angel login the server gives a program: "own", "incomplete" (then it is not started), "server" (shared
    by all without their own) or "none"."""
    try:
        if own_login(algo_id):
            return "own"
    except LoginIncomplete:
        return "incomplete"
    return "server" if all(os.environ.get(n, "").strip() for n in LOGIN) else "none"


def for_program(base: Mapping[str, str] | None = None, algo_id: str | None = None) -> dict[str, str]:
    """A trading program's environment: everything but the API's own secrets.
    It keeps the broker credentials it trades with: its own login if it has one, else the server's; never another
    program's. Raises LoginIncomplete."""
    env = dict(os.environ if base is None else base)
    own = own_login(algo_id, env)
    for name in list(env):
        if name in API_ONLY or _OWN_LOGIN.fullmatch(name):
            del env[name]
    return {**env, **own}


def on_angel_line(mode: str, setting: str) -> bool:
    """Whether a program started in this mode sends its requests to Angel the quicker way (angel_line/)."""
    return setting == "on" or (setting == "paper" and mode == "paper")


def with_angel_line(env: Mapping[str, str], folder: Path) -> dict[str, str]:
    """The same environment for a program whose Python loads angel_line/ as it starts. The program needs no change.
    Whether Angel took to it is noted in the program's folder."""
    path = os.pathsep.join(filter(None, (str(ANGEL_LINE), env.get("PYTHONPATH"))))
    return {**env, "PYTHONPATH": path, "MERIDIAN_ANGEL_NOTES": str(folder / "angel_line.log")}


def for_gate(base: Mapping[str, str] | None = None) -> dict[str, str]:
    """The acceptance gate's environment: nothing secret."""
    env = for_program(base)
    for name in list(env):
        if name.startswith(("ANGEL_", "MERIDIAN_TELEGRAM_")) or secret_name(name):
            env.pop(name)
    return env
