#!/usr/bin/env bash
# Proves the sandbox's limits by trying to break them (docs/adr/0002-strategy-sandboxing.md).
#
#   backend/sandbox/isolation_test.sh [--report FILE]
#
# Builds the toy image, then from inside the sandbox: reaches for the internet, writes
# outside its folder, exceeds its memory, forks past its process limit, spins a core,
# and checks it runs as an unprivileged user with no capabilities and no credentials.
# With the gateway allow-list it must reach a stub gateway and still nothing else.
# Exit 0 only when every check passes; --report writes the results as JSON.
#
# Needs Docker. Uses only containers and a network it names meridian-sbx-*, and
# removes them. Never runs the owner's program and never touches a broker.
set -uo pipefail

HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
RUN="$HERE/run.sh"
REPORT=""
[ "${1:-}" = "--report" ] && REPORT="${2:-}"
export SANDBOX_GW_NETWORK="${SANDBOX_GW_NETWORK:-meridian-sbx-gw}"
GW_NAME="meridian-sbx-gateway"
WORK="$(mktemp -d)"
RESULTS="$WORK/results.tsv"
: > "$RESULTS"
pass=0; fail=0

cleanup() {
  docker rm -f "$GW_NAME" meridian-sbx-sigint >/dev/null 2>&1 || true
  docker network rm "$SANDBOX_GW_NETWORK" >/dev/null 2>&1 || true
  rm -rf "$WORK"
}
trap cleanup EXIT

if ! docker info >/dev/null 2>&1; then
  echo "SKIP: Docker is not usable here (docker info failed)"; exit 3
fi

check() {   # check NAME EXPECTED ACTUAL
  if [ "$2" = "$3" ]; then
    pass=$((pass + 1)); printf 'PASS  %-46s %s\n' "$1" "$3"; printf '%s\tpass\t%s\n' "$1" "$3" >> "$RESULTS"
  else
    fail=$((fail + 1)); printf 'FAIL  %-46s expected %s, got %s\n' "$1" "$2" "$3"
    printf '%s\tfail\texpected %s, got %s\n' "$1" "$2" "$3" >> "$RESULTS"
  fi
}

field() {   # field KEY < json lines: the key from the last JSON line
  python3 -c 'import json,sys
lines=[l for l in sys.stdin.read().splitlines() if l.startswith("{")]
d=json.loads(lines[-1]) if lines else {}
v=d.get(sys.argv[1]); print(str(v).lower() if isinstance(v,bool) else v)' "$1"
}

probe() {   # probe NETWORK ARGS...: run probe.py in the sandbox; prints its output, sets RC
  local network="$1"; shift
  OUT_DIR="$WORK/out-$RANDOM"
  PROBE_OUT="$("$RUN" run --network "$network" --out "$OUT_DIR" --name "meridian-sbx-probe-$RANDOM" \
    -- python /app/probe.py "$@" 2>&1)"
  RC=$?
}

echo "== build"
"$RUN" build >/dev/null || { echo "FAIL: image build"; exit 1; }

echo "== the toy strategy: logs on stdout, status in /out, clean exit"
TOY_OUT="$WORK/toy"
toy_log="$("$RUN" run --out "$TOY_OUT" --env TOY_TICKS=3 --env TOY_INTERVAL=0.2 2>&1)"; rc=$?
check "toy exits 0" 0 "$rc"
check "toy logs 3 ticks on stdout" 3 "$(grep -c '"kind": "tick"' <<<"$toy_log")"
check "toy status file written to /out" stopped "$(python3 -c 'import json,sys;print(json.load(open(sys.argv[1]))["state"])' "$TOY_OUT/status.json" 2>/dev/null)"

echo "== SIGINT reaches the strategy (programs sell and exit on SIGINT)"
SIG_OUT="$WORK/sig"
"$RUN" run --out "$SIG_OUT" --name meridian-sbx-sigint --env TOY_TICKS=0 --env TOY_INTERVAL=0.2 > "$WORK/sig.log" 2>&1 &
bg=$!
for _ in $(seq 1 100); do [ -f "$SIG_OUT/status.json" ] && break; sleep 0.1; done
docker kill --signal SIGINT meridian-sbx-sigint >/dev/null 2>&1
wait "$bg"; rc=$?
check "SIGINT: exits 0" 0 "$rc"
check "SIGINT: last line says SIGINT" SIGINT "$(field reason < "$WORK/sig.log")"

echo "== identity, capabilities, credentials, limits seen from inside"
probe none whoami
check "runs as uid 10001" 10001 "$(field uid <<<"$PROBE_OUT")"
check "no effective capabilities" 0000000000000000 "$(field cap_eff <<<"$PROBE_OUT")"
check "root filesystem read-only" true "$(field root_ro <<<"$PROBE_OUT")"
check "/etc/meridian not visible" false "$(field etc_meridian <<<"$PROBE_OUT")"
check "no credential-like environment" "" "$(python3 -c 'import json,sys,re
d=json.loads([l for l in sys.stdin.read().splitlines() if l.startswith("{")][-1])
print(",".join(n for n in d["env"] if re.search("ANGEL|MERIDIAN|SECRET|TOKEN|PASS|TOTP|API_KEY",n)))' <<<"$PROBE_OUT")"
mem_limit="$(field mem_limit <<<"$PROBE_OUT")"
check "memory limit 128 MiB" 134217728 "${mem_limit%% *}"
check "process limit 64" 64 "$(field pids_max <<<"$PROBE_OUT")"

echo "== network: none"
probe none net 1.1.1.1 443
check "no route to an internet address" false "$(field reached <<<"$PROBE_OUT")"
probe none net example.com 443
check "no DNS" dns "$(field stage <<<"$PROBE_OUT")"

echo "== filesystem: only /out and /tmp are writable"
for p in /probe /app/probe /etc/probe /usr/lib/probe /var/probe; do
  probe none write "$p"
  check "cannot write $p" false "$(field written <<<"$PROBE_OUT")"
done
probe none write /tmp/probe
check "can write /tmp (tmpfs)" true "$(field written <<<"$PROBE_OUT")"
probe none write /out/probe
check "can write /out (its own folder)" true "$(field written <<<"$PROBE_OUT")"

echo "== memory: 32 MiB is fine, 256 MiB is killed"
probe none mem 32
check "32 MiB survives" true "$(field survived <<<"$PROBE_OUT")"
probe none mem 256
check "256 MiB: killed by the OOM killer (137)" 137 "$RC"

echo "== processes: forking past the limit fails"
probe none fork 100
started="$(field started <<<"$PROBE_OUT")"
check "fork 100: stopped below the limit" yes "$([ "${started:-100}" -lt 64 ] && echo yes || echo "no ($started)")"

echo "== CPU: one spinning core gets about half a core"
probe none burn 3
share="$(field share <<<"$PROBE_OUT")"
check "CPU share at most 0.6 of a core" yes "$(python3 -c 'import sys;print("yes" if float(sys.argv[1])<=0.6 else "no ("+sys.argv[1]+")")' "${share:-9}")"

echo "== network: gateway allow-list (internal network, stub gateway)"
docker network create --internal "$SANDBOX_GW_NETWORK" >/dev/null
docker run -d --rm --name "$GW_NAME" --network "$SANDBOX_GW_NETWORK" --read-only --user 10001:10001 \
  --cap-drop ALL --security-opt no-new-privileges --memory 64m --pids-limit 32 \
  --entrypoint python meridian-sandbox-toy:proto -m http.server 8080 --directory /app >/dev/null
for _ in $(seq 1 50); do
  probe gateway net "$GW_NAME" 8080
  [ "$(field reached <<<"$PROBE_OUT")" = true ] && break; sleep 0.2
done
check "reaches the gateway" true "$(field reached <<<"$PROBE_OUT")"
probe gateway net 1.1.1.1 443
check "gateway network: no route to the internet" false "$(field reached <<<"$PROBE_OUT")"
probe gateway net example.com 443
check "gateway network: no public DNS" dns "$(field stage <<<"$PROBE_OUT")"

echo
echo "passed $pass, failed $fail"
if [ -n "$REPORT" ]; then
  python3 - "$RESULTS" "$REPORT" "$pass" "$fail" <<'PY'
import json, sys, time, platform
rows = [l.rstrip("\n").split("\t", 2) for l in open(sys.argv[1]) if l.strip()]
json.dump({"ran_at": time.strftime("%Y-%m-%dT%H:%M:%S%z"), "host": platform.system(),
           "passed": int(sys.argv[3]), "failed": int(sys.argv[4]),
           "checks": [{"name": n, "result": r, "detail": d} for n, r, d in rows]},
          open(sys.argv[2], "w"), indent=2)
PY
fi
[ "$fail" -eq 0 ]
