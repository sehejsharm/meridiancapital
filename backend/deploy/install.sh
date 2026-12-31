#!/usr/bin/env bash
#
# Meridian Capital — one-time provisioning for an Oracle Cloud Always Free VM.
#
#   sudo bash deploy/install.sh api.your-host.example
#
# Idempotent: safe to re-run after a code update. It never changes a value in
# /etc/meridian/meridian.env once it exists (it only adds MERIDIAN_DATA_KEY when that is missing).
#
# Options:
#   --force     update even while the market is open or an algorithm is running.
#               Without it the script refuses then: an update restarts the API,
#               and a failed one leaves you without the dashboard mid-session.
#   --staging   set this machine up as a staging copy: the same desk, paper only.
#               For a second VM, never the one that trades (see docs/DEPLOYMENT.md).
#   --packages  bring every Python package to the version that was tested (requirements.lock).
#               A new server gets those anyway. An update leaves the ones it does not need to
#               change as they are, because the trading programs run with them: let a program
#               run on paper for a session after this.
#
# Before running, in the OCI console: VCN > Security List > add ingress rules for
# TCP 80 and 443 from 0.0.0.0/0. The console rule and the local firewall rule
# below are two separate gates and traffic needs both.

set -euo pipefail

FORCE=0
STAGING=0
PACKAGES=0
POSITIONAL=()
for arg in "$@"; do
    case "$arg" in
        --force) FORCE=1 ;;
        --staging) STAGING=1 ;;
        --packages) PACKAGES=1 ;;
        --*) echo "unknown option: $arg (known: --force, --staging, --packages)" >&2; exit 2 ;;
        *) POSITIONAL+=("$arg") ;;
    esac
done

DOMAIN="${POSITIONAL[0]:-}"
# The dashboard's own origin. Caddy 403s any browser request whose Origin is not
# on the allow-list, and the WebSocket live feed does send one — so a wrong value
# here shows up as a dashboard that logs in fine and then never updates.
DASHBOARD_ORIGIN="${POSITIONAL[1]:-}"
APP_USER="meridian"
APP_DIR="/opt/meridian"
DATA_DIR="/var/lib/meridian"
ENV_DIR="/etc/meridian"
ENV_FILE="${ENV_DIR}/meridian.env"
REPO_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"

log() { printf '\n\033[1;36m==> %s\033[0m\n' "$*"; }
warn() { printf '\033[1;33m[!] %s\033[0m\n' "$*"; }

[[ $EUID -eq 0 ]] || { echo "Run with sudo." >&2; exit 1; }

# Updates belong outside the session. Checked before anything is touched.
# shellcheck source=market-hours.sh
source "$(dirname "${BASH_SOURCE[0]}")/market-hours.sh"
if reason="$(update_blocked_reason "$REPO_DIR")"; then
    if [[ $FORCE -eq 1 ]]; then
        warn "Updating although ${reason} (--force)."
    else
        echo >&2
        echo "Not updating: ${reason}." >&2
        echo "An update restarts the API. Run this after 15:30 IST, once nothing is running." >&2
        echo "If it cannot wait:  sudo bash backend/deploy/install.sh --force" >&2
        exit 3
    fi
fi

if [[ $STAGING -eq 1 && -f "$ENV_FILE" ]] && ! grep -qE '^MERIDIAN_STAGING=(1|true|yes)$' "$ENV_FILE"; then
    echo "Refusing --staging: $ENV_FILE exists and is not a staging copy's." >&2
    echo "This looks like the machine that trades. Staging belongs on a second VM." >&2
    exit 4
fi

if [[ -z "$DASHBOARD_ORIGIN" && -f /etc/caddy/Caddyfile ]]; then
    # An update run without the origin keeps the one already in force. It used to
    # rewrite the Caddyfile with the template's placeholder, which 403'd the
    # dashboard's live feed until the next run that named the origin.
    kept="$(grep -m1 -oE 'not header Origin https://[^[:space:]]+' /etc/caddy/Caddyfile | awk '{print $4}' || true)"
    if [[ -n "$kept" && "$kept" != "https://meridian.vercel.app" ]]; then
        DASHBOARD_ORIGIN="$kept"
        echo "Keeping the dashboard origin already in force: ${DASHBOARD_ORIGIN}"
    fi
fi

log "System packages"
export DEBIAN_FRONTEND=noninteractive
apt-get update -qq
apt-get install -y -qq python3 python3-venv python3-pip git curl ca-certificates \
    debian-keyring debian-archive-keyring apt-transport-https chrony netfilter-persistent

log "Clock discipline"
# The engine refuses to start if NTP says the clock is off by more than 30s,
# because a skewed clock would move the entry and force-close windows.
systemctl enable --now chrony
timedatectl set-timezone UTC
chronyc -a makestep >/dev/null 2>&1 || true

log "Service account and directories"
id -u "$APP_USER" >/dev/null 2>&1 || useradd --system --home "$APP_DIR" --shell /usr/sbin/nologin "$APP_USER"
mkdir -p "$APP_DIR" "$DATA_DIR" "$ENV_DIR"
chown -R "$APP_USER:$APP_USER" "$DATA_DIR"
chmod 750 "$DATA_DIR"

log "Python packages"
# Before the code: when a package cannot be had, the update ends here and the desk is as it was. It used to end with
# the new code in place and the old packages, for the next restart to find.
VENV="$APP_DIR/backend/.venv"
mkdir -p "$VENV" "$APP_DIR/.cache"
chown "$APP_USER:$APP_USER" "$VENV" "$APP_DIR/.cache"
# The service account installs them, and it may not read the checkout in the owner's home folder.
install -o "$APP_USER" -g "$APP_USER" -m 644 "$REPO_DIR"/backend/requirements.{txt,lock} "$APP_DIR/.cache/"
sudo -u "$APP_USER" python3 -m venv "$VENV"
# Nothing in it yet: a new server, one whose first install did not get this far, or one with a new Python.
sudo -u "$APP_USER" "$VENV/bin/python" -c 'import uvicorn' 2>/dev/null || PACKAGES=1
if [[ $PACKAGES -eq 1 ]]; then
    # Every one at the version that was tested, its checksum compared, and ready-made: nothing is built here.
    wanted=(--only-binary :all: --require-hashes -r "$APP_DIR/.cache/requirements.lock")
else
    wanted=(-r "$APP_DIR/.cache/requirements.txt")
fi
if ! sudo -u "$APP_USER" "$VENV/bin/pip" install -q --disable-pip-version-check "${wanted[@]}"; then
    echo >&2
    echo "The Python packages could not be installed (the reason is above). The code was not touched and the desk" >&2
    echo "goes on as it was. Run this again when pypi.org can be reached." >&2
    exit 5
fi

log "Application code"
if [[ "$REPO_DIR" != "$APP_DIR" ]]; then
    rsync -a --delete \
        --exclude '.git' --exclude '.venv' --exclude 'frontend/node_modules' \
        --exclude '__pycache__' --exclude '.next' \
        "$REPO_DIR/" "$APP_DIR/"
fi
# The copy has no git history, so record which commit it is: the deck shows it
# beside the dashboard's own, which answers "is the server updated?".
if git -C "$REPO_DIR" rev-parse HEAD >/dev/null 2>&1; then
    git -C "$REPO_DIR" log -1 --format='%h %cI' --abbrev=7 > "$APP_DIR/BUILD"
    echo "    commit $(cut -d' ' -f1 "$APP_DIR/BUILD")"
fi
# The code is root's and the service only reads it: root runs the nightly backup from this folder, so nothing that
# runs as the service, a trading program included, may be able to change it. The modes are set here, not taken from
# the checkout: closed to everybody else, and readable for the service whatever the checkout's umask was. The Python
# packages and pip's downloads stay the service's: they are fetched, and only ever run, without root's rights.
mkdir -p "$APP_DIR/backend/.venv" "$APP_DIR/.cache"
find "$APP_DIR" -path "$APP_DIR/backend/.venv" -prune -o -path "$APP_DIR/.cache" -prune -o -exec chown -h "root:$APP_USER" {} +
find "$APP_DIR" -path "$APP_DIR/backend/.venv" -prune -o -path "$APP_DIR/.cache" -prune -o ! -type l -exec chmod u=rwX,g=rX,o= {} +
chown -R "$APP_USER:$APP_USER" "$APP_DIR/backend/.venv" "$APP_DIR/.cache"

# Compiled here, once: the service may not write in this folder, so every start compiled the desk's own code again
# (a quarter of the time a start takes). Checked by content: an old copy is never run in place of a changed file.
# With the system's Python, which the service's is made from: this only reads the code and runs none of it.
(umask 022 && cd "$APP_DIR/backend" && python3 -I -m compileall -q \
    --invalidation-mode checked-hash angel_line app engine oms sandbox scripts shared) \
    || warn "Could not compile the code beforehand: it works the same and starts a little later."

log "Environment file"
if [[ ! -f "$ENV_FILE" ]]; then
    cp "$APP_DIR/backend/deploy/meridian.env.example" "$ENV_FILE"
    warn "Created $ENV_FILE from the template — it is NOT yet usable."
    warn "Fill in the Angel One credentials, then run:"
    warn "  sudo -u $APP_USER $APP_DIR/backend/.venv/bin/python \\"
    warn "       $APP_DIR/backend/scripts/bootstrap_secrets.py"
else
    echo "    $ENV_FILE already exists — left untouched."
fi
if [[ $STAGING -eq 1 ]] && ! grep -qE '^MERIDIAN_STAGING=' "$ENV_FILE"; then
    printf '\n# This machine is a staging copy: the desk refuses real money here.\nMERIDIAN_STAGING=1\n' >> "$ENV_FILE"
    warn "Staging copy: MERIDIAN_STAGING=1 written to $ENV_FILE — paper only."
fi
# The data key that encrypts algorithm code and push secrets in the database
# (app/crypto_store.py). Made once, here, and never printed. Without it the desk
# keeps working with plaintext; with a different one, the stored code cannot be read.
if ! grep -qE '^MERIDIAN_DATA_KEY=.+' "$ENV_FILE"; then  # never replaces a key that is set
    data_key="$(head -c 32 /dev/urandom | base64 | tr -d '\n')"
    if grep -qE '^MERIDIAN_DATA_KEY=' "$ENV_FILE"; then
        sed -i "s|^MERIDIAN_DATA_KEY=.*|MERIDIAN_DATA_KEY=${data_key}|" "$ENV_FILE"
    else
        printf '\n# Encrypts algorithm code at rest. Keep a copy OFF this VM (a password manager):\n# without it, a restored backup'"'"'s code cannot be read.\nMERIDIAN_DATA_KEY=%s\n' \
            "$data_key" >> "$ENV_FILE"
    fi
    unset data_key
    warn "Created MERIDIAN_DATA_KEY in $ENV_FILE (not shown). Copy it somewhere off this VM:"
    warn "  sudo grep ^MERIDIAN_DATA_KEY= $ENV_FILE"
fi
if ! grep -qE '^MERIDIAN_RELAY_SECRET=.+' "$ENV_FILE"; then
    warn "MERIDIAN_RELAY_SECRET is empty: the API will refuse every request but /health."
    warn "Set the same value here and in Vercel (openssl rand -hex 32), then restart meridian-api."
fi
chown root:"$APP_USER" "$ENV_FILE"
chmod 640 "$ENV_FILE"

# A program whose Python cannot load this trades the usual way and says nothing, so it is tried here.
sudo -u "$APP_USER" "$VENV/bin/python" -c "import sys; sys.path.insert(0, '$APP_DIR/backend/angel_line'); import meridian_angel" 2>/dev/null \
    || warn "The quicker line to Angel does not load on this server: programs trade the usual way (docs/RUNBOOK.md, 25)."

log "systemd unit"
install -m 644 "$APP_DIR/backend/deploy/meridian-api.service" /etc/systemd/system/
install -m 644 "$APP_DIR/backend/deploy/meridian-feed.service" /etc/systemd/system/
install -m 644 "$APP_DIR/backend/deploy/meridian-backup.service" /etc/systemd/system/
install -m 644 "$APP_DIR/backend/deploy/meridian-backup.timer" /etc/systemd/system/
install -m 644 "$APP_DIR/backend/deploy/meridian-backup-hourly.service" /etc/systemd/system/
install -m 644 "$APP_DIR/backend/deploy/meridian-backup-hourly.timer" /etc/systemd/system/
install -m 644 "$APP_DIR/backend/deploy/meridian-restore-test.service" /etc/systemd/system/
install -m 644 "$APP_DIR/backend/deploy/meridian-restore-test.timer" /etc/systemd/system/
systemctl daemon-reload
systemctl enable meridian-api
# The dashboard's live feed in its own process (app/feed_main.py), so a busy API never slows it.
systemctl enable meridian-feed
systemctl enable --now meridian-backup.timer
# Every hour of the session too, so a lost disk costs at most about an hour of records.
systemctl enable --now meridian-backup-hourly.timer
# Once a month the newest backup is restored to a scratch copy and checked.
systemctl enable --now meridian-restore-test.timer

log "Service logs: at most 200 MB of the disk"
install -D -m 644 "$APP_DIR/backend/deploy/meridian-journald.conf" /etc/systemd/journald.conf.d/meridian.conf
systemctl restart systemd-journald \
    || warn "Could not set the limit now; it takes effect at the next reboot."

log "Disk writes: no program may hold up the others"
# See the file for what it prevents and the figures. Kept over a reboot; in force at once.
install -m 644 "$APP_DIR/backend/deploy/meridian-sysctl.conf" /etc/sysctl.d/99-meridian.conf
sysctl -q -p /etc/sysctl.d/99-meridian.conf \
    || warn "Could not set the limits now; they take effect at the next reboot."

log "Operating-system updates: at night"
# Ubuntu's own time for installing them is 11:30-12:30 IST. Still every day, after the nightly backup.
for timer in apt-daily.timer apt-daily-upgrade.timer; do
    systemctl cat "$timer" >/dev/null 2>&1 || continue
    mkdir -p "/etc/systemd/system/${timer}.d"
    install -m 644 "$APP_DIR/backend/deploy/${timer}.conf" "/etc/systemd/system/${timer}.d/meridian.conf"
    systemctl daemon-reload
    systemctl try-restart "$timer"      # only if it is running: one switched off by hand stays off
    echo "    ${timer}: $(grep '^OnCalendar=.' "$APP_DIR/backend/deploy/${timer}.conf" | cut -d= -f2)"
done
# Snaps (Oracle's own agent is one) look for updates four times a day, at any hour of the session. Here: once a
# night, 01:30-02:30 IST, after Ubuntu's own. A time already set by hand stays.
if command -v snap >/dev/null 2>&1 && ! snap get system refresh.timer >/dev/null 2>&1; then
    snap set system refresh.timer=20:00-21:00 >/dev/null 2>&1 && echo "    snaps: 20:00-21:00 UTC" || true
fi

log "Caddy (TLS termination)"
if ! command -v caddy >/dev/null 2>&1; then
    curl -fsSL https://dl.cloudsmith.io/public/caddy/stable/gpg.key \
        | gpg --dearmor -o /usr/share/keyrings/caddy-stable-archive-keyring.gpg
    curl -fsSL https://dl.cloudsmith.io/public/caddy/stable/debian.deb.txt \
        | tee /etc/apt/sources.list.d/caddy-stable.list >/dev/null
    apt-get update -qq
    apt-get install -y -qq caddy
fi
mkdir -p /var/log/caddy && chown caddy:caddy /var/log/caddy

if [[ -n "$DOMAIN" ]]; then
    sed "s/api\.meridiancapital\.example/${DOMAIN}/g" \
        "$APP_DIR/backend/deploy/Caddyfile" > /etc/caddy/Caddyfile
    echo "    Caddyfile written for ${DOMAIN}"

    if [[ -n "$DASHBOARD_ORIGIN" ]]; then
        sed -i "s#https://meridian\.vercel\.app#${DASHBOARD_ORIGIN}#g" /etc/caddy/Caddyfile
        echo "    Origin allow-list set to ${DASHBOARD_ORIGIN}"
    else
        warn "No dashboard origin given — the Origin allow-list still names the"
        warn "placeholder https://meridian.vercel.app, which will 403 your live feed."
        warn "Re-run as: sudo bash deploy/install.sh ${DOMAIN} https://your-app.vercel.app"
    fi
elif grep -qE '^[A-Za-z0-9.-]+\.[A-Za-z]{2,}' /etc/caddy/Caddyfile 2>/dev/null; then
    echo "    An update: the domain and the dashboard's address stay as they are"
else
    warn "No domain argument given, and /etc/caddy/Caddyfile names none: HTTPS will not come up."
    warn "Re-run as: sudo bash deploy/install.sh api.your-host.example https://your-app.vercel.app"
fi

# An existing Caddyfile (an update run with no domain leaves it as it is) gets the
# live-feed exemption added once: the feed is ticket-gated, and the single-origin
# check refused it from every dashboard address but one, so the desk fell back to
# polling and showed "Feed stale". Validated before use; restored if it fails.
if [[ -f /etc/caddy/Caddyfile ]] && grep -q '@blocked {' /etc/caddy/Caddyfile \
        && ! grep -q 'not path /ws/live' /etc/caddy/Caddyfile; then
    cp -p /etc/caddy/Caddyfile /etc/caddy/Caddyfile.bak-ws
    sed -i 's#^\([[:space:]]*\)@blocked {#&\n\1\tnot path /ws/live#' /etc/caddy/Caddyfile
    if caddy validate --config /etc/caddy/Caddyfile --adapter caddyfile >/dev/null 2>&1; then
        systemctl reload caddy || systemctl restart caddy || true
        echo "    Live feed: no longer limited to one dashboard address"
    else
        cp -p /etc/caddy/Caddyfile.bak-ws /etc/caddy/Caddyfile
        warn "Could not add the live-feed exemption to the Caddyfile; left it as it was."
    fi
fi

# The live feed's own process (meridian-feed, :8081): an existing Caddyfile gets the route to it
# once, with the API (:8080) as the fallback while it is down. Validated before use; restored if
# it fails, and the feed then keeps coming from the API exactly as before.
if [[ -f /etc/caddy/Caddyfile ]] && ! grep -q '127\.0\.0\.1:8081' /etc/caddy/Caddyfile \
        && grep -qE '^[[:space:]]*reverse_proxy 127\.0\.0\.1:8080 \{' /etc/caddy/Caddyfile; then
    cp -p /etc/caddy/Caddyfile /etc/caddy/Caddyfile.bak-feed
    awk '
        !done && /^[[:space:]]*reverse_proxy 127\.0\.0\.1:8080 \{/ {
            match($0, /^[[:space:]]*/); ind = substr($0, 1, RLENGTH)
            print ind "# The live feed: its own process first (meridian-feed), the API only while it is down."
            print ind "reverse_proxy /ws/live 127.0.0.1:8081 127.0.0.1:8080 {"
            print ind "\tlb_policy first"
            print ind "\tlb_try_duration 2s"
            print ind "\tfail_duration 10s"
            print ind "\theader_up X-Real-IP {remote_host}"
            print ind "\theader_up X-Forwarded-For {remote_host}"
            print ind "\theader_up X-Forwarded-Proto {scheme}"
            print ind "}"
            print ""
            done = 1
        }
        { print }
    ' /etc/caddy/Caddyfile.bak-feed > /etc/caddy/Caddyfile
    if caddy validate --config /etc/caddy/Caddyfile --adapter caddyfile >/dev/null 2>&1; then
        systemctl reload caddy || systemctl restart caddy || true
        echo "    Live feed: served by its own process (meridian-feed), the API as fallback"
    else
        cp -p /etc/caddy/Caddyfile.bak-feed /etc/caddy/Caddyfile
        warn "Could not add the live-feed route to the Caddyfile; left it as it was (the API serves the feed)."
    fi
fi

# What the desk reads waits out an API restart instead of failing (the Caddyfile says why actions do not): an
# existing Caddyfile gets that once too, with the settings its route to the API already has. Validated before use;
# restored if it fails, and reads then fail during a restart exactly as before.
if [[ -f /etc/caddy/Caddyfile ]] && ! grep -q '@reads' /etc/caddy/Caddyfile \
        && grep -qE '^[[:space:]]*reverse_proxy 127\.0\.0\.1:8080 \{' /etc/caddy/Caddyfile; then
    cp -p /etc/caddy/Caddyfile /etc/caddy/Caddyfile.bak-reads
    awk '
        !done && !inside && /^[[:space:]]*reverse_proxy 127\.0\.0\.1:8080 \{/ {
            match($0, /^[[:space:]]*/); ind = substr($0, 1, RLENGTH); settings = ""; inside = 1
            next
        }
        inside && substr($0, 1, length(ind) + 1) == ind "}" {
            print ind "# What the desk reads waits out an API restart; actions fail at once and say so, because"
            print ind "# two of them held back together could arrive in the wrong order."
            print ind "@reads {"
            print ind "\tmethod GET HEAD"
            print ind "\tnot path /ws/*"
            print ind "}"
            print ind "reverse_proxy @reads 127.0.0.1:8080 {"
            print ind "\tlb_try_duration 8s"
            printf "%s", settings
            print ind "}"
            print ind "reverse_proxy 127.0.0.1:8080 {"
            printf "%s", settings
            inside = 0; done = 1
        }
        inside { settings = settings $0 "\n"; next }
        { print }
    ' /etc/caddy/Caddyfile.bak-reads > /etc/caddy/Caddyfile
    if caddy validate --config /etc/caddy/Caddyfile --adapter caddyfile >/dev/null 2>&1; then
        systemctl reload caddy || systemctl restart caddy || true
        echo "    API restarts: what the desk reads waits for them"
    else
        cp -p /etc/caddy/Caddyfile.bak-reads /etc/caddy/Caddyfile
        warn "Could not let reads wait out an API restart; left the Caddyfile as it was."
    fi
fi

# What works as a key stays out of Caddy's log (the Caddyfile says which): an existing Caddyfile gets that once too.
# Validated before use; restored if it fails. Lines written before roll off by size.
if [[ -f /etc/caddy/Caddyfile ]] && ! grep -q 'X-Meridian-Device delete' /etc/caddy/Caddyfile \
        && grep -qE '^[[:space:]]*format console[[:space:]]*$' /etc/caddy/Caddyfile; then
    cp -p /etc/caddy/Caddyfile /etc/caddy/Caddyfile.bak-log
    awk '
        /^[[:space:]]*format console[[:space:]]*$/ {
            match($0, /^[[:space:]]*/); ind = substr($0, 1, RLENGTH)
            print ind "# What works as a key stays out of the log, as Authorization and cookies do by the rule of Caddy itself."
            print ind "format filter {"
            print ind "\twrap console"
            print ind "\tfields {"
            print ind "\t\trequest>headers>X-Meridian-Device delete"
            print ind "\t\trequest>headers>X-Meridian-Relay delete"
            print ind "\t\trequest>headers>X-Meridian-Csrf delete"
            print ind "\t\trequest>uri query {"
            print ind "\t\t\treplace ticket REDACTED"
            print ind "\t\t}"
            print ind "\t}"
            print ind "}"
            next
        }
        { print }
    ' /etc/caddy/Caddyfile.bak-log > /etc/caddy/Caddyfile
    if caddy validate --config /etc/caddy/Caddyfile --adapter caddyfile >/dev/null 2>&1; then
        systemctl reload caddy || systemctl restart caddy || true
        echo "    Caddy's log: device secrets and signatures are left out from now on"
    else
        cp -p /etc/caddy/Caddyfile.bak-log /etc/caddy/Caddyfile
        warn "Could not keep the device secrets out of Caddy's log; left the Caddyfile as it was."
    fi
fi

# The dashboard's server keeps its connection between clicks (the Caddyfile says why): an existing Caddyfile gets
# that once too. Validated before use; restored if it fails, and a click then opens a new one exactly as before.
if [[ -f /etc/caddy/Caddyfile ]] && ! grep -q 'Keep-Alive' /etc/caddy/Caddyfile \
        && grep -qE '^[[:space:]]*encode[[:space:]]' /etc/caddy/Caddyfile; then
    cp -p /etc/caddy/Caddyfile /etc/caddy/Caddyfile.bak-keep
    awk '
        { print }
        !done && /^[[:space:]]*encode[[:space:]]/ {
            match($0, /^[[:space:]]*/); ind = substr($0, 1, RLENGTH)
            print ""
            print ind "# The server of the dashboard keeps its connection for a minute instead of 4 s."
            print ind "@relay {"
            print ind "\tprotocol http/1.1"
            print ind "\tnot path /ws/*"
            print ind "}"
            print ind "header @relay Keep-Alive \"timeout=60\""
            done = 1
        }
    ' /etc/caddy/Caddyfile.bak-keep > /etc/caddy/Caddyfile
    if caddy validate --config /etc/caddy/Caddyfile --adapter caddyfile >/dev/null 2>&1; then
        systemctl reload caddy || systemctl restart caddy || true
        echo "    Dashboard: its connection to this server is kept between clicks"
    else
        cp -p /etc/caddy/Caddyfile.bak-keep /etc/caddy/Caddyfile
        warn "Could not let the dashboard keep its connection; left the Caddyfile as it was."
    fi
fi

log "Firewall"
# Oracle's Ubuntu image ships an iptables chain that drops everything except SSH,
# and it is NOT managed by ufw. The rules must sit above that catch-all REJECT.
# They used to go in at position 6, which is above it on some images and below
# it on others (Ubuntu 26.04): there they did nothing, Let's Encrypt could not
# reach port 80, and HTTPS never came up. Each run now removes any copy of its
# own rule and puts it back at the top, wherever the REJECT is.
for port in 80 443; do
    rule=(-p tcp --dport "$port" -m conntrack --ctstate NEW -j ACCEPT)
    while iptables -D INPUT "${rule[@]}" 2>/dev/null; do :; done
    iptables -I INPUT 1 "${rule[@]}"
    echo "    TCP $port open"
done
netfilter-persistent save >/dev/null

log "Starting services"
systemctl restart meridian-api
systemctl restart meridian-feed
[[ -n "$DOMAIN" ]] && systemctl restart caddy || true

log "Status"
# The API takes several seconds to import the engine; checking once after a
# fixed pause reported a healthy restart as "Couldn't connect to server".
healthy=""
for _ in $(seq 1 30); do
    if curl -fsS http://127.0.0.1:8080/health >/dev/null 2>&1; then healthy=1; break; fi
    sleep 1
done
systemctl --no-pager --lines=5 status meridian-api || true
# The restore test otherwise first runs on the 1st of the month: until then the Reliability page says "not run
# yet". Run it once now, in the background, whenever there is a backup and no result yet.
if [[ ! -f "$DATA_DIR/backups/last-restore-test.json" ]] && ls "$DATA_DIR"/backups/*.db* >/dev/null 2>&1; then
    systemctl start --no-block meridian-restore-test.service \
        && echo "    restore test started in the background (result on the Reliability page in a minute or two)" || true
fi
if [[ -n "$healthy" ]]; then
    echo "API healthy: $(curl -fsS http://127.0.0.1:8080/health)"
else
    warn "API did not answer within 30s — see: journalctl -u meridian-api -n 50 --no-pager"
fi
feed=""
for _ in $(seq 1 15); do
    if curl -fsS http://127.0.0.1:8081/health >/dev/null 2>&1; then feed=1; break; fi
    sleep 1
done
if [[ -n "$feed" ]]; then
    echo "Live feed healthy: $(curl -fsS http://127.0.0.1:8081/health)"
else
    warn "Live feed did not answer within 15s (the API serves the feed meanwhile) — see: journalctl -u meridian-feed -n 50 --no-pager"
fi

cat <<EOF

────────────────────────────────────────────────────────────────────────
Installed. On a FIRST install only, the remaining steps are:

  1. Fill in $ENV_FILE (Angel One credentials + dashboard secrets).
  2. sudo systemctl restart meridian-api
  3. Point ${DOMAIN:-your hostname} at this VM's public IP.
  4. Add TCP 80 and 443 ingress in the OCI console Security List.
  5. Check the NSE holiday calendar on the dashboard's Controls page (it loads itself).
  6. Leave MERIDIAN_TRADING_MODE=paper until a full session has run clean.
  7. Outside monitor, phone alerts, backups off the VM, Angel for the after-close check:
     sudo bash $APP_DIR/backend/deploy/configure.sh   (guided; secrets typed hidden)

Logs:    journalctl -u meridian-api -f
Engine:  journalctl -t meridian-api -f   (engine events also land in the DB)
────────────────────────────────────────────────────────────────────────
EOF
