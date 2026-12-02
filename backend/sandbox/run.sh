#!/usr/bin/env bash
# Run a strategy in the sandbox prototype (docs/adr/0002-strategy-sandboxing.md).
#
# PROTOTYPE ONLY. Nothing on the VM calls this: the supervisor still runs uploaded
# programs as plain processes. This script runs the toy strategy (or a probe) and
# never the owner's program, never with credentials, never with a broker route.
#
#   backend/sandbox/run.sh build                      build the image
#   backend/sandbox/run.sh run [options] [-- cmd...]  run the toy (or cmd) in the sandbox
#
# options:
#   --network none|gateway   none (default): no network at all. gateway: only an
#                            internal Docker network (no route out) shared with the
#                            gateway container named by SANDBOX_GW_NETWORK.
#   --out DIR                the one writable host folder, mounted at /out (status file)
#   --name NAME              container name (default meridian-sbx-<pid>)
#   --detach                 run in the background (stop with: docker kill --signal SIGINT NAME)
#   --env NAME=VALUE         a plain setting for the strategy (credential-like names refused)
#
# Limits (environment, with the prototype's values; these are sandbox limits, not
# trading parameters): SANDBOX_CPUS=0.5 SANDBOX_MEMORY=128m SANDBOX_PIDS=64
# SANDBOX_TMPFS=16m. SANDBOX_BASE_IMAGE picks the base image for build.
set -euo pipefail

HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
IMAGE="${SANDBOX_IMAGE:-meridian-sandbox-toy:proto}"
BASE_IMAGE="${SANDBOX_BASE_IMAGE:-python:3.11-slim}"
CPUS="${SANDBOX_CPUS:-0.5}"
MEMORY="${SANDBOX_MEMORY:-128m}"
PIDS="${SANDBOX_PIDS:-64}"
TMPFS_SIZE="${SANDBOX_TMPFS:-16m}"
GW_NETWORK="${SANDBOX_GW_NETWORK:-meridian-sbx-gw}"

die() { echo "run.sh: $*" >&2; exit 2; }

# The flags that make a container a sandbox. isolation_test.sh and the static test
# (tests/test_sandbox_static.py) read this list; change it here only.
sandbox_flags() {
  local network="$1" out="$2"
  local net_flag
  case "$network" in
    none) net_flag="--network=none" ;;
    gateway) net_flag="--network=$GW_NETWORK" ;;
    *) die "unknown network mode: $network" ;;
  esac
  printf '%s\n' \
    "$net_flag" \
    "--read-only" \
    "--tmpfs=/tmp:rw,noexec,nosuid,nodev,size=$TMPFS_SIZE" \
    "--mount=type=bind,source=$out,target=/out" \
    "--cpus=$CPUS" \
    "--memory=$MEMORY" \
    "--memory-swap=$MEMORY" \
    "--pids-limit=$PIDS" \
    "--cap-drop=ALL" \
    "--security-opt=no-new-privileges" \
    "--user=10001:10001" \
    "--ulimit=nofile=256:256" \
    "--ulimit=core=0" \
    "--init" \
    "--log-driver=json-file" \
    "--log-opt=max-size=5m" \
    "--log-opt=max-file=2"
}

cmd="${1:-}"; shift || true
case "$cmd" in
  build)
    docker build --quiet --build-arg "BASE_IMAGE=$BASE_IMAGE" -t "$IMAGE" "$HERE"
    ;;
  run)
    network=none; out=""; name="meridian-sbx-$$"; detach=(); envs=()
    while [ $# -gt 0 ]; do
      case "$1" in
        --network) network="$2"; shift 2 ;;
        --out) out="$2"; shift 2 ;;
        --name) name="$2"; shift 2 ;;
        --detach) detach=(--detach); shift ;;
        --env)
          # plain settings only; a name that looks like a credential is refused
          case "${2%%=*}" in *KEY*|*SECRET*|*TOKEN*|*PASS*|*PIN*|*TOTP*|ANGEL*|MERIDIAN*) die "refusing to pass $2 into a sandbox" ;; esac
          envs+=(--env "$2"); shift 2 ;;
        --) shift; break ;;
        *) die "unknown option: $1" ;;
      esac
    done
    [ -n "$out" ] || out="$(mktemp -d)"
    mkdir -p "$out"
    out="$(cd "$out" && pwd)"
    # The strategy's user must be able to write its status file there and nothing else.
    if [ "$(id -u)" = 0 ]; then chown 10001:10001 "$out" && chmod 0700 "$out"; else chmod 0777 "$out"; fi
    if [ "$network" = gateway ] && ! docker network inspect "$GW_NETWORK" >/dev/null 2>&1; then
      die "network $GW_NETWORK does not exist (docker network create --internal $GW_NETWORK)"
    fi
    mapfile -t flags < <(sandbox_flags "$network" "$out")
    entry=()
    if [ $# -gt 0 ]; then entry=(--entrypoint "$1"); shift; fi
    exec docker run --rm "${detach[@]}" --name "$name" "${flags[@]}" "${envs[@]}" "${entry[@]}" "$IMAGE" "$@"
    ;;
  flags)
    sandbox_flags "${1:-none}" "${2:-/tmp/out}"
    ;;
  *)
    sed -n '2,26p' "$0"; exit 2 ;;
esac
