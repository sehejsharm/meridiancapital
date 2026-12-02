# 0002. Strategy sandboxing in containers

- **Status:** Accepted — the owner approved the design on 2 Dec 2026. Nothing is cut over: each cutover step in this record still needs the owner's go-ahead when it comes up.
- **Date:** 2026-12-02
- **Owner decision:** D12 (runtime choice and cutover)
- **Prototype:** `backend/sandbox/` (toy strategy only), tests `backend/tests/test_sandbox_static.py`

## Context

Uploaded programs run as plain detached processes under the API's service user
(`app/supervisor.py`, `app/programs.py`). Uploads are screened statically
(`engine/sandbox.py`) and the acceptance gate runs in a resource-limited process
(`engine/gate_runner.py`), but a running program can reach any network host, read whatever
the service user can read, and use as much CPU and memory as the VM has. A mistake (or a
hostile line) in a program therefore reaches the database, the other programs and any host
on the internet.

What must keep working: the program's own Angel session (until 0001), SIGINT means "sell
and exit", the control file, the status and trade files the control plane reads, and
**programs survive an API restart and are adopted again**.

## Decision drivers

1. A program can reach only what it needs: the broker (or later the gateway), its own folder.
2. A runaway program cannot starve the VM, the API or another program.
3. Nothing about isolation may kill a program that holds a position by surprise.
4. Works on the existing Oracle Always Free VM; no paid service.

## Options

| | Option | For | Against |
|---|---|---|---|
| A | **systemd hardening of the program process** (a transient unit per program: `DynamicUser`, `ProtectSystem=strict`, `ReadWritePaths=` its folder, `MemoryMax`, `CPUQuota`, `TasksMax`, `RestrictAddressFamilies`, `IPAddressDeny=any` + allow-list) | Nothing new to install; systemd already runs the API; small change to the supervisor | IP allow-lists, not host names (broker addresses change); weaker filesystem view than a container; the supervisor's adoption logic changes |
| B | **Containers (Docker or rootless Podman)** — the prototype | Strong, well-understood isolation: own filesystem, no network or an internal network only, cgroup limits, no capabilities, non-root | A container runtime on the VM; adoption by container name; a daemon restart can stop containers unless configured (see failure modes) |
| C | MicroVMs / gVisor (Firecracker, `runsc`) | Strongest isolation | Heavy for one small VM; ARM/kernel support to verify; more to operate |
| D | Status quo + static screening only | No change | Screening cannot prove what code does at run time |

## Recommendation

**B, introduced in two network stages**, with A as a fallback if the owner prefers not to run
a container runtime on the VM.

The prototype runs a toy with, from `backend/sandbox/run.sh`:

| Limit | Flag | Proven by `isolation_test.sh` |
|---|---|---|
| No network | `--network=none` | no route to an internet address; no DNS |
| Gateway only | `--network=<internal network>` shared only with the gateway | reaches the stub gateway; no internet; no public DNS |
| Read-only root | `--read-only` | cannot write `/`, `/app`, `/etc`, `/usr/lib`, `/var` |
| Scratch space | `--tmpfs=/tmp:noexec,nosuid,nodev,size=…` | can write `/tmp` |
| Its own folder | one bind mount at `/out` | can write `/out`; status file appears on the host |
| Memory | `--memory` = `--memory-swap` | a small allocation survives; a large one is OOM-killed (exit 137) |
| CPU | `--cpus` | a spinning core gets at most the quota |
| Processes | `--pids-limit` | a fork storm stops below the limit |
| Privilege | `--user=10001`, `--cap-drop=ALL`, `no-new-privileges` | uid 10001, no effective capabilities |
| Credentials | nothing mounted; `run.sh` refuses credential-like `--env` names | no `/etc/meridian`, no credential-like variables |
| Signals | `--init` | SIGINT reaches the program; it writes its last status and exits 0 |

All 28 checks passed on Docker 29 in the development container (cgroup v1). The values in
the prototype (half a core, 128 MiB, 64 processes) are sandbox placeholders for a toy,
**not proposals**: real limits must be measured on the real program over full paper sessions
with generous headroom (driver 3).

### How logs, status and control flow

| Channel | Today | In a container |
|---|---|---|
| Output / journal | program stdout to a file beside it, read by `program_output.py` | stdout → the container log (size-capped) or a file in `/out`; the same reader |
| Status | status file beside the program (`program_status.py`) | `/out/status.json` on a host folder the control plane reads |
| Trade log | file beside the program (`program_trades.py`) | in `/out` |
| Control file | `gk50k_control.json` beside the program | a separate host folder mounted **read-only** at the path the program expects; the desk writes it on the host |
| Stop | SIGINT to the pid | `docker kill --signal SIGINT <name>` (tini forwards it) |
| Adopt after API restart | pidfile + `/proc/<pid>/cmdline` | container name/label; the container belongs to the runtime, not the API, so an API restart does not touch it |

### Network stages

1. **Broker egress only** (before 0001): the container's only route is an egress proxy that
   allows Angel's API host names and nothing else. The program keeps logging in itself.
2. **Gateway only** (after 0001): the internal network with the gateway as its only member;
   the program has no route to the broker at all and holds no credentials (0004).

### Failure modes

| What fails | Effect | Mitigation |
|---|---|---|
| Container runtime restarts or upgrades | Containers stop (a stop is SIGTERM, not SIGINT) unless configured | `live-restore` in the daemon configuration; runtime upgrades only outside market hours (the existing deploy freeze); stop signal set to SIGINT |
| Memory limit too low | OOM kill mid-position; positions stay at the broker | Limits from measurement with headroom; OOM alert; treated as a crash by the scheduler's crash budget |
| CPU limit too low | Slow loop, late exits | Measure; alert on loop lag from the status file |
| Egress proxy down (stage 1) | Program loses the broker | Proxy as a systemd unit with restart; break-glass exit in Angel's app |
| Host folder permissions wrong | Program cannot write status | Checked at start; refuse to start rather than run blind |

## Cutover plan (each step needs the owner's written go-ahead)

0. **Prototype** (this change): toy only; nothing on the VM builds or runs it.
1. **Owner decides D12**: container runtime (Docker / rootless Podman) or systemd hardening.
2. **Measure**: run the real program on paper on the VM as today while recording its CPU,
   memory, processes, files and hosts contacted; set limits from that.
3. **Paper in a container**: the supervisor gets a second launcher behind a per-algorithm
   setting (`runtime: process|container`, default `process`); paper sessions only; compare
   the journal, status and trades with process runs of the same version.
4. **Live in a container** for one algorithm, owner present, outside a busy session.
5. **Gateway-only network** after 0001 reaches its live step.

No program change is needed for steps 2–4 if the program finds its files where it does
today (mounted paths); this must be verified on the program by the owner before step 3.

**Rollback:** set the algorithm's runtime back to `process` (or stop using the second
launcher); the container image and network can be removed without touching anything else.
