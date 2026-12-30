#!/usr/bin/env python3
"""Put the four Angel One values in the server's settings file, without editing it by hand.

    sudo /opt/meridian/backend/.venv/bin/python backend/scripts/set_angel_credentials.py
        asks for each value (nothing is shown as you type, nothing goes in shell history)

    sudo /opt/meridian/backend/.venv/bin/python backend/scripts/set_angel_credentials.py --from-program
        copies them from the newest uploaded program that has them written in
        (v13 and older, v15 onward); nothing to type.

    ... --for trishul
        the login of that one program alone (its id is under its name on its page). Every other program goes on
        with the login it has. Works with both ways above.

Then restart the API (it does this for you if you answer yes):  sudo systemctl restart meridian-api

The values are written to /etc/meridian/meridian.env only. They are never printed: the
script shows each one as "set, N characters". The TOTP seed is checked by making a code
from it, so a typo is caught here rather than at the next login. Every other line of the
file is left as it was, and the file keeps its owner and permissions.
"""

from __future__ import annotations

import argparse
import getpass
import os
import re
import sqlite3
import subprocess
import sys
import tempfile
from pathlib import Path

ENV_PATH = Path("/etc/meridian/meridian.env")
DB_PATHS = (Path(os.environ.get("MERIDIAN_DB_PATH", "/var/lib/meridian/meridian.db")),)
KEYS = ("ANGEL_API_KEY", "ANGEL_CLIENT_ID", "ANGEL_PASSWORD", "ANGEL_TOTP_SECRET")
LABELS = {"ANGEL_API_KEY": "SmartAPI key", "ANGEL_CLIENT_ID": "Client code",
          "ANGEL_PASSWORD": "PIN", "ANGEL_TOTP_SECRET": "TOTP seed (the long code shown when you set up the authenticator)"}


def own_name(key: str, algo_id: str) -> str:
    """The setting's name for one program's own login. As app/child_env.py, which reads it."""
    return f"{key}__{re.sub(r'[^A-Z0-9]', '_', algo_id.removesuffix('-shadow').upper())}"


def problem(key: str, value: str) -> str | None:
    """Why a value cannot be right, or None. Never includes the value."""
    v = value.strip()
    if not v:
        return "it is empty"
    if any(c.isspace() for c in v) or "'" in v or '"' in v:
        return "it contains a space or a quote"
    if key == "ANGEL_PASSWORD" and not v.isdigit():
        return "the Angel PIN is digits only"
    if key == "ANGEL_CLIENT_ID" and not re.fullmatch(r"[A-Za-z0-9]{4,20}", v):
        return "a client code is letters and digits"
    if key == "ANGEL_API_KEY" and not re.fullmatch(r"[A-Za-z0-9_-]{4,64}", v):
        return "an API key is letters and digits"
    if key == "ANGEL_TOTP_SECRET":
        try:
            import pyotp

            code = pyotp.TOTP(v.replace(" ", "").upper()).now()
            if not (len(code) == 6 and code.isdigit()):
                return "no code could be made from it"
        except Exception:
            return "it is not a valid authenticator seed (letters A-Z and digits 2-7)"
    return None


def from_source(source: str) -> dict[str, str]:
    """The four values written into a program's source, if all four are there and filled in."""
    out = {}
    for key in KEYS:
        m = re.search(r'os\.environ\["%s"\]\s*=\s*"([^"]+)"' % key, source)
        if m:
            out[key] = m.group(1).strip()
    return out if len(out) == len(KEYS) else {}


def data_key(env_path: Path | None = None) -> str:
    """MERIDIAN_DATA_KEY from the environment, else from the settings file (never printed)."""
    key = os.environ.get("MERIDIAN_DATA_KEY", "").strip()
    if key or env_path is None:
        return key
    try:
        for line in env_path.read_text(encoding="utf-8").splitlines():
            if line.startswith("MERIDIAN_DATA_KEY="):
                return line.split("=", 1)[1].strip().strip('"').strip("'")
    except OSError:
        pass
    return ""


def open_source(algo_id: str, version: int, stored: str, key_b64: str) -> str:
    """A stored version's code: plaintext as it is, or opened when sealed (app/crypto_store.py)."""
    if not stored.startswith("enc:v1:"):
        return stored
    if not key_b64:
        return ""
    import base64

    from cryptography.hazmat.primitives.ciphers.aead import AESGCM

    try:
        blob = base64.b64decode(stored[7:], validate=True)
        aad = f"algo_versions:{algo_id}:{int(version)}".encode()
        return AESGCM(base64.b64decode(key_b64)).decrypt(blob[:12], blob[12:], aad).decode("utf-8")
    except Exception:
        return ""


def programs(db_path: Path) -> list[str]:
    """The ids of the programs on the desk."""
    con = sqlite3.connect(f"file:{db_path}?mode=ro", uri=True)
    try:
        return [r[0] for r in con.execute("SELECT id FROM algos WHERE kind != 'builtin' ORDER BY id")]
    finally:
        con.close()


class Several(Exception):
    """Programs with different logins written in them: whose is meant has to be said."""


def from_database(db_path: Path, env_path: Path | None = None, algo_id: str | None = None) -> tuple[dict[str, str], str]:
    """(values, where they came from) from the newest uploaded version that has them: of this program, or of any
    when they all have the same."""
    con = sqlite3.connect(f"file:{db_path}?mode=ro", uri=True)
    try:
        rows = con.execute("SELECT algo_id, version, source FROM algo_versions ORDER BY id DESC").fetchall()
    finally:
        con.close()
    key = data_key(env_path)
    newest: dict[str, tuple[dict[str, str], str]] = {}
    for aid, version, source in rows:
        if aid not in newest and algo_id in (None, aid):
            found = from_source(open_source(aid, version, source or "", key))
            if found:
                newest[aid] = (found, f"{aid} version {version}")
    if len({tuple(sorted(found.items())) for found, _ in newest.values()}) > 1:
        raise Several(", ".join(sorted(newest)))
    return next(iter(newest.values()), ({}, ""))


def rewrite(path: Path, updates: dict[str, str]) -> None:
    """Replace the named lines in place (append the missing ones), keeping owner and mode."""
    existing = path.read_text(encoding="utf-8").splitlines() if path.exists() else []
    st = path.stat() if path.exists() else None
    out, seen = [], set()
    for line in existing:
        key = line.split("=", 1)[0].strip() if "=" in line and not line.lstrip().startswith("#") else ""
        if key in updates:
            out.append(f"{key}={updates[key]}")
            seen.add(key)
        else:
            out.append(line)
    out += [f"{k}={v}" for k, v in updates.items() if k not in seen]
    fd, tmp = tempfile.mkstemp(dir=str(path.parent), prefix=".meridian-env-")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            f.write("\n".join(out).rstrip() + "\n")
        os.chmod(tmp, st.st_mode & 0o777 if st else 0o640)
        if st and os.geteuid() == 0:
            os.chown(tmp, st.st_uid, st.st_gid)
        os.replace(tmp, path)
    except BaseException:
        Path(tmp).unlink(missing_ok=True)
        raise


def ask() -> dict[str, str] | None:
    values = {}
    for key in KEYS:
        for _ in range(3):
            v = getpass.getpass(f"{LABELS[key]}: ").strip()
            if key == "ANGEL_TOTP_SECRET":
                v = v.replace(" ", "").upper()
            why = problem(key, v)
            if why is None:
                values[key] = v
                break
            print(f"  not accepted: {why}. Try again.", file=sys.stderr)
        else:
            print("Stopped: nothing was changed.", file=sys.stderr)
            return None
    return values


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Put the Angel One values in the server's settings file")
    ap.add_argument("--from-program", action="store_true", help="copy them from an uploaded program that has them")
    ap.add_argument("--for", dest="algo", metavar="PROGRAM", help="this program's own login, which no other program uses")
    ap.add_argument("--env", default=str(ENV_PATH))
    ap.add_argument("--db", default=str(DB_PATHS[0]))
    ap.add_argument("--no-restart", action="store_true", help="do not offer to restart the API")
    args = ap.parse_args(argv)
    env = Path(args.env)
    try:
        known = programs(Path(args.db)) if args.algo else []
        if args.algo and args.algo not in known:
            print(f"There is no program {args.algo!r} on the desk. There is: {', '.join(known) or 'none'}. "
                  "Nothing was changed.", file=sys.stderr)
            return 1
        values, where = from_database(Path(args.db), env, args.algo) if args.from_program else ({}, "")
    except sqlite3.Error as e:
        print(f"Could not read the desk's database at {args.db} ({e}). Run with sudo.", file=sys.stderr)
        return 1
    except Several as e:
        print(f"These programs have different logins written in: {e}. Say whose with --for; the login every other "
              "program uses is typed in, without --from-program. Nothing was changed.", file=sys.stderr)
        return 1

    if args.from_program:
        if not values:
            print("No uploaded program has all four values written in. Run again without --from-program "
                  "to type them.", file=sys.stderr)
            return 1
        bad = {k: problem(k, v) for k, v in values.items() if problem(k, v)}
        if bad:
            print("The program's values do not look right: " + "; ".join(f"{LABELS[k]}: {w}" for k, w in bad.items())
                  + ". Nothing was changed.", file=sys.stderr)
            return 1
        print(f"Found all four in {where}.")
    else:
        print(f"Enter the four Angel One values{f' for {args.algo} alone' if args.algo else ''}. Nothing is shown as you type.")
        values = ask()
        if values is None:
            return 1

    try:
        rewrite(env, {own_name(k, args.algo) if args.algo else k: v for k, v in values.items()})
    except PermissionError:
        print(f"Cannot write {env}: run it with sudo.", file=sys.stderr)
        return 1
    for k in KEYS:
        print(f"  {k:<18} set, {len(values[k])} characters")
    print(f"Written to {env}" + (f", for {args.algo} alone. It uses them from its next start." if args.algo else "."))

    if args.no_restart:
        print("Restart the API to use them:  sudo systemctl restart meridian-api")
        return 0
    answer = input("Restart the API now so it uses them? A running program keeps running. [y/N] ").strip().lower()
    if answer == "y":
        r = subprocess.run(["systemctl", "restart", "meridian-api"], check=False)
        print("API restarted." if r.returncode == 0 else "The restart did not work: sudo systemctl restart meridian-api")
    else:
        print("Restart it later:  sudo systemctl restart meridian-api")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
