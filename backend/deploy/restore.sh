#!/usr/bin/env bash
# Put a backup back in place of the live database (docs/RUNBOOK.md, section 5).
#
#   sudo bash backend/deploy/restore.sh            the newest backup on this VM
#   sudo bash backend/deploy/restore.sh --list     which backups there are
#   sudo bash backend/deploy/restore.sh FILE       this one: .db.gz, .db.gz.enc (opened with
#                                                  MERIDIAN_BACKUP_PASSPHRASE) or .db
#   --yes                                          with either: do not ask first
#
# The backup is unpacked and checked before anything is touched, and only then does it ask. The desk is down for
# the few seconds it takes to put the file in place. A trading program that is running is a process of its own:
# it goes on, and the desk takes it up again.
#
# The database is up to three files. What was written last is in meridian.db-wal until SQLite folds it into
# meridian.db, and SQLite folds in whatever -wal it finds there. A backup copied over meridian.db alone, as the
# runbook used to say, therefore gets the old database's last pages written into it, which ruins it (measured
# 22 Dec 2026). So all of them are moved aside together, and kept.
#
# A backup is also the desk as it was. An algorithm stopped, moved to paper or given another version since is back
# as it was then, and so is a password changed since. So in the restored database nothing is armed (nothing starts
# until someone presses Start) and everyone is signed out.

set -euo pipefail
umask 077

ENV_FILE="${MERIDIAN_ENV_FILE:-/etc/meridian/meridian.env}"

env_value() {  # one value from the env file, without sourcing it (its values are not shell)
    local key="$1" line
    [[ -r "$ENV_FILE" ]] || return 0
    line="$(grep -m1 -E "^${key}=" -- "$ENV_FILE" || true)"
    line="${line#*=}"
    line="${line%\"}"; line="${line#\"}"
    line="${line%\'}"; line="${line#\'}"
    printf '%s' "$line"
}

setting() {  # the environment wins, then the env file
    local key="$1" val="${!1:-}"
    [[ -n "$val" ]] || val="$(env_value "$key")"
    printf '%s' "$val"
}

log() { printf '\n==> %s\n' "$*"; }
die() { printf '%s\n' "$*" >&2; exit 1; }
when() { TZ=Asia/Kolkata date -r "$1" '+%a %d %b %Y %H:%M IST'; }

DATA_DIR="$(setting MERIDIAN_DATA_DIR)"; DATA_DIR="${DATA_DIR:-/var/lib/meridian}"
DB="${MERIDIAN_DB_PATH:-$DATA_DIR/meridian.db}"
BACKUP_DIR="${MERIDIAN_BACKUP_DIR:-$DATA_DIR/backups}"
PASSPHRASE="$(setting MERIDIAN_BACKUP_PASSPHRASE)"
SERVICES="${MERIDIAN_SERVICES-meridian-api meridian-feed}"          # empty: none to stop and start
HEALTH_URL="${MERIDIAN_HEALTH_URL:-http://127.0.0.1:8080/health}"
SPARE_MB="${MERIDIAN_BACKUP_SPARE_MB:-1024}"                        # left on the disk for everything else

chosen="" ask=1 list=0
while [[ $# -gt 0 ]]; do
    case "$1" in
        --yes) ask=0 ;;
        --list) list=1 ;;
        -*) echo "unknown option: $1" >&2; exit 2 ;;
        *) chosen="$1" ;;
    esac
    shift
done

[[ -w "$(dirname -- "$DB")" ]] || die "Run it with sudo: $(dirname -- "$DB") cannot be written."
[[ ! -L "$DB" ]] || die "refusing: $DB is a symbolic link"
BASE="$(cd -- "$(dirname -- "$DB")" && pwd -P)"
DB="$BASE/$(basename -- "$DB")"

PY_BIN="${MERIDIAN_PYTHON:-/opt/meridian/backend/.venv/bin/python3}"
[[ -x "$PY_BIN" ]] || PY_BIN="$(command -v python3)"
BACKEND="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)"
gently() { "$PY_BIN" -I "$BACKEND/deploy/gently.py" "$@"; }         # leaves the disk to a program that is trading

# ── which one ────────────────────────────────────────────────────────────────
# Globbed, never parsed from `ls`; links are skipped, as in the other backup scripts.
found=()
shopt -s nullglob
for f in "$BACKUP_DIR"/meridian-*.db.gz "$BACKUP_DIR"/meridian-*.db.gz.enc; do
    if [[ -f "$f" && ! -L "$f" ]]; then found+=("$f"); fi
done
shopt -u nullglob
if (( list )); then
    for f in "${found[@]}"; do
        printf '%s\t%s  %6s  %s\n' "$(date -r "$f" +%s)" "$(when "$f")" "$(du -h -- "$f" | cut -f1)" "$f"
    done | sort -n | cut -f2-
    exit 0
fi
if [[ -z "$chosen" ]]; then
    for f in "${found[@]}"; do
        if [[ -z "$chosen" || "$f" -nt "$chosen" ]]; then chosen="$f"; fi
    done
    [[ -n "$chosen" ]] || die "There is no backup in $BACKUP_DIR. Fetch the copy kept off the machine and name it: $0 FILE"
fi
[[ -f "$chosen" ]] || die "There is no such file: $chosen"
made="$(when "$chosen")"

# ── unpacked and checked, with nothing touched yet ───────────────────────────
# Beside the data folder, not in it: on the same disk, so it is put in place by a rename, and in a folder the
# service account cannot write.
work="$(mktemp -d -- "$BASE.restore-XXXXXX")"
trap 'rm -rf -- "$work"' EXIT
new="$work/$(basename -- "$DB")"

size_kb=$(( $(stat -c %s -- "$chosen") / 1024 ))
[[ "$chosen" == *.db ]] || size_kb=$(( 10 * size_kb ))              # what it may unpack to: a year of data, 6.4 times
free_kb="$(df --output=avail -k -- "$work" | tail -n 1)"
(( free_kb >= size_kb + SPARE_MB * 1024 )) || die "NO ROOM TO UNPACK IT: $((free_kb / 1024)) MB free, \
$((size_kb / 1024 + SPARE_MB)) MB needed. Make room first (docs/RUNBOOK.md, section 22). Nothing was changed."

log "Unpacking $(basename -- "$chosen"), made $made"
unopened="It cannot be opened: the file is damaged. Nothing was changed. The others: sudo bash $0 --list"
case "$chosen" in
    *.db.gz.enc)
        [[ -n "$PASSPHRASE" ]] || die "It is encrypted, and MERIDIAN_BACKUP_PASSPHRASE is not in $ENV_FILE. Nothing was changed."
        MERIDIAN_BACKUP_PASSPHRASE="$PASSPHRASE" openssl enc -d -aes-256-cbc -pbkdf2 -iter 200000 -in "$chosen" \
            -pass env:MERIDIAN_BACKUP_PASSPHRASE 2>/dev/null | gunzip -c 2>/dev/null | gently write "$new" \
            || die "${unopened/the file is damaged/MERIDIAN_BACKUP_PASSPHRASE is not the one it was made with, or the file is damaged}" ;;
    *.db.gz) gunzip -c -- "$chosen" 2>/dev/null | gently write "$new" || die "$unopened" ;;
    *.db) gently snapshot "$chosen" "$new" || die "$unopened" ;;     # with its own -wal, when there is one beside it
    *) die "Not a backup this can open (.db.gz, .db.gz.enc or .db): $chosen" ;;
esac

log "Checking it"
"$PY_BIN" -I - "$new" "$DB" "$BASE" <<'PYEOF' || exit 1
import contextlib
import glob
import os
import sqlite3
import sys
from urllib.parse import quote

new, live, base = sys.argv[1:4]
NEEDED = ("trades", "events", "algos", "algo_versions", "audit_log", "kv")
COUNTED = {"trades": "trades", "algo_versions": "program versions", "fund_investors": "partners",
           "fund_transactions": "partner money entries", "fund_updates": "letters to partners", "devices": "devices",
           "backtests": "backtests", "planner_notes": "notes", "audit_log": "audit entries", "events": "journal lines"}


def read(path, sql):
    con = sqlite3.connect(f"file:{quote(path)}?mode=ro", uri=True)
    try:
        return con.execute(sql).fetchall()
    finally:
        con.close()


def tables(path):
    return {name for (name,) in read(path, "SELECT name FROM sqlite_master WHERE type='table'")}


try:
    whole = read(new, "PRAGMA integrity_check(3)")
    have = tables(new)
except sqlite3.Error as e:
    sys.exit(f"It is not a usable database ({e}). Nothing was changed. Choose another: --list")
if whole != [("ok",)]:
    sys.exit(f"This backup is damaged itself ({whole[0][0]}). Nothing was changed. Choose another: --list")
if missing := [t for t in NEEDED if t not in have]:
    sys.exit(f"This is not the desk's database: it has no {', '.join(missing)}. Nothing was changed.")

(trades, last_day), = read(new, "SELECT COUNT(*), MAX(session_date) FROM trades")
(versions,), = read(new, "SELECT COUNT(*) FROM algo_versions")
(lines, last_line), = read(new, "SELECT COUNT(*), MAX(ts) FROM events")
print(f"It is whole: {trades:,} trades (the last on {last_day or 'no day'}), {versions:,} program versions, "
      f"{lines:,} journal lines (the last at {str(last_line or '-').replace('T', ' ')[:19]} IST).")

known = {algo for (algo,) in read(new, "SELECT id FROM algos")}
for pidfile in glob.glob(os.path.join(glob.escape(base), "engine-*.pid")):
    algo = os.path.basename(pidfile)[len("engine-"):-len(".pid")]
    with contextlib.suppress(OSError, ValueError), open(pidfile, encoding="utf-8") as fh:
        pid = int(fh.read())
        os.kill(pid, 0)
        if algo not in known:
            print(f"WARNING: {algo} is running (process {pid}) and this backup does not know it, so the desk will not show "
                  f"it and cannot stop it. Stop it from the dashboard first, or on this server: sudo kill -INT {pid} (once: "
                  f"it sells what it holds and ends, which can take 2 minutes).")

if not os.path.exists(live):
    print("There is no database in its place now.")
    sys.exit(0)
lost, unread = [], []
try:
    now = tables(live)
except sqlite3.Error:
    now, unread = set(), list(COUNTED.values())
for table, word in COUNTED.items():
    if table not in now:
        continue
    try:
        (top,), = read(new, f"SELECT COALESCE(MAX(rowid), 0) FROM {table}") if table in have else [(0,)]
        (count,), = read(live, f"SELECT COUNT(*) FROM {table} WHERE rowid > {top}")
        if count:
            lost.append(f"{count:,} {word}")
    except sqlite3.Error:
        unread.append(word)
if lost:
    print(f"Written since, and NOT in it: {', '.join(lost)}.")
elif not unread:
    print("Nothing was added since.")
if unread:
    print(f"The database there now is damaged, so these cannot be counted: {', '.join(unread)}.")
PYEOF

aside="$BASE.before-restore-$(date +%Y%m%d-%H%M%S)"
[[ ! -e "$aside" ]] || aside="$aside-$$"
cat <<EOT

The desk goes back to $made. After it:
  - nothing starts by itself until you press Start on an algorithm's page;
  - everyone signs in again;
  - the database there now is kept, in $aside/
EOT
if pgrep -f "$BASE/program[s]/" >/dev/null 2>&1; then
    echo "  - a program is running. It is not touched: it goes on, and the desk takes it up again in a few seconds."
fi
if (( ask )); then
    printf '\nType RESTORE to go ahead: '
    read -r word || word=""
    [[ "$word" == "RESTORE" ]] || die "Nothing was changed."
fi

# ── the desk as it was, with nothing armed and nobody signed in ──────────────
"$PY_BIN" -I -B - "$new" "$BACKEND" "$(basename -- "$chosen")" "$made" > "$work/armed" <<'PYEOF' \
    || die "It could not be made ready. Nothing was changed."
import sys
import time

path, backend, name, made = sys.argv[1:5]
sys.path.insert(0, backend)

from shared.db import Database  # noqa: E402

db = Database(path)
for algo in db.algos(include_retired=True):
    if algo.get("enabled"):
        db.set_algo_fields(algo["id"], enabled=0)
        print(f"{algo.get('name') or algo['id']} ({'REAL MONEY' if algo.get('mode') == 'live' else 'paper'})")
db.kv_set("auth:sessions_after_ms", int(time.time() * 1000))          # app/devices.py K_SESSIONS_AFTER
with db.conn() as c:
    if c.execute("SELECT 1 FROM sqlite_master WHERE name = 'fund_logins'").fetchone():
        c.execute("UPDATE fund_logins SET session_id = lower(hex(randomblob(16)))")
said = f"the database was restored from the backup of {made} ({name}): what was recorded after it is not here"
db.audit("restore.sh", "database.restore", said)
db.add_event("warn", f"{said}. Nothing is armed and everyone was signed out", source="api")
PYEOF
# Into one file, so that nothing of it stays behind in a -wal of its own.
"$PY_BIN" -I -c 'import sqlite3, sys; c = sqlite3.connect(sys.argv[1]); c.execute("PRAGMA wal_checkpoint(TRUNCATE)"); c.close()' "$new"
[[ ! -s "$new-wal" ]] || die "It could not be folded into one file. Nothing was changed."

owner="$(stat -c %u:%g -- "$BASE")" mode=640
if [[ -e "$DB" ]]; then owner="$(stat -c %u:%g -- "$DB")" mode="$(stat -c %a -- "$DB")"; fi
chown -- "$owner" "$new"
chmod -- "$mode" "$new"
sync -- "$new"

# ── in its place ─────────────────────────────────────────────────────────────
services() {
    [[ -n "$SERVICES" ]] || return 0
    # shellcheck disable=SC2086                                     # a list of names
    systemctl "$1" $SERVICES
}

log "Stopping the desk"
down_at=$SECONDS
trap 'services start || true; rm -rf -- "$work"' EXIT               # whatever goes wrong from here, it is started again
services stop

open_in="$("$PY_BIN" -I - "$DB" <<'PYEOF'
import os
import sys

files = {sys.argv[1] + end for end in ("", "-wal", "-shm")}
for pid in filter(str.isdigit, os.listdir("/proc")):
    try:
        if files & {os.readlink(f"/proc/{pid}/fd/{fd}") for fd in os.listdir(f"/proc/{pid}/fd")}:
            with open(f"/proc/{pid}/cmdline", "rb") as fh:
                print(f"  {pid}: {fh.read().replace(bytes(1), b' ').decode(errors='replace')[:160]}")
    except OSError:
        continue                                                    # it ended, or closed one meanwhile
PYEOF
)"
[[ -z "$open_in" ]] || die "Something still has the database open (a backup being made?), so it was not touched. Try again when it is done:
$open_in"

log "Putting the backup in its place"
mkdir -- "$aside"
for end in "" -wal -shm -journal; do
    if [[ -e "$DB$end" ]]; then mv -T -- "$DB$end" "$aside/$(basename -- "$DB")$end"; fi
done
mv -T -- "$new" "$DB"
sync -- "$BASE"

log "Starting the desk"
trap 'rm -rf -- "$work"' EXIT
services start
answers=1
if [[ -n "$SERVICES" ]]; then
    answers=0
    for _ in $(seq 1 120); do
        if curl -fsS -m 2 -o /dev/null "$HEALTH_URL" 2>/dev/null; then answers=1; break; fi
        sleep 0.5
    done
fi
back="To go back to the database that was there: sudo bash $0 $aside/$(basename -- "$DB")"
if (( ! answers )); then
    die "THE DESK DOES NOT ANSWER after a minute. Why: sudo journalctl -u meridian-api -n 50
$back"
fi

cat <<EOT
Restored from the backup of $made. The desk was down for $((SECONDS - down_at)) s, and this took $SECONDS s in all.

NOTHING STARTS BY ITSELF NOW. On the page of each algorithm you want, check its version and whether it is on paper
or on real money, then press Start.$(if [[ -s "$work/armed" ]]; then printf ' Armed when the backup was made:'; fi)
$(sed 's/^/  - /' "$work/armed")
Whatever was changed after the backup is as it was before: a device, an operator or a partner removed since is back,
a new password is the old one again. Check them on Access and Partners.

The database that was there is in $aside/ ($(du -sh -- "$aside" | cut -f1)). Delete it once you are satisfied.
$back
EOT
