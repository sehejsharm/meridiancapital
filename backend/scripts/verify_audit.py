#!/usr/bin/env python3
"""Check the audit log's hash chain (shared/audit_chain.py) from the VM's shell.

    sudo -u meridian /opt/meridian/backend/.venv/bin/python /opt/meridian/backend/scripts/verify_audit.py
    ... verify_audit.py --db /path/to/a/restored/copy.db   # e.g. a backup, before trusting it

Opens the database read-only and changes nothing (rows not sealed yet are reported, not
sealed). Prints the number of entries checked, the head (id and hash: worth writing down
somewhere off this machine) and any problems: an edited entry, a removed one, a gap, or
entries cut off the end. Exit status 0 when the chain verifies, 1 when it does not.
Prints no entry's contents.
"""

from __future__ import annotations

import argparse
import json
import os
import sqlite3
import sys
from pathlib import Path

BACKEND = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BACKEND))

from shared import audit_chain  # noqa: E402


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--db", default=os.environ.get("MERIDIAN_DB_PATH", "/var/lib/meridian/meridian.db"))
    ap.add_argument("--json", action="store_true", help="print the full result as JSON")
    args = ap.parse_args(argv)
    path = Path(args.db)
    if not path.exists():
        print(f"no database at {path}", file=sys.stderr)
        return 2
    conn = sqlite3.connect(f"file:{path}?mode=ro", uri=True)
    conn.row_factory = sqlite3.Row
    try:
        cols = {r["name"] for r in conn.execute("PRAGMA table_info(audit_log)")}
        if "hash" not in cols:
            print("this database has no audit chain yet (start the API once on the new code to seal it)")
            return 1
        meta = conn.execute("SELECT name FROM sqlite_master WHERE type='table' AND name='audit_chain_meta'").fetchone()
        if meta is None:
            print("this database has no audit chain yet (start the API once on the new code to seal it)")
            return 1
        out = audit_chain.verify(conn)
    finally:
        conn.close()
    if args.json:
        print(json.dumps(out, indent=2))
    else:
        print(f"{'OK' if out['ok'] else 'BROKEN'}: {out['checked']} entries checked, "
              f"head #{out['head']['id']} {out['head']['hash']}")
        if out["pruned_through"]:
            print(f"entries up to #{out['pruned_through']} were removed by retention (anchored)")
        for p in out["problems"]:
            print(f"  #{p['id']} {p['kind']}: {p['detail']}")
    return 0 if out["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
