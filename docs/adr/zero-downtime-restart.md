# ADR: Zero-downtime restart of the control plane

- **Status:** proposed — design only. Nothing here is implemented; the supervisor, the
  scheduler and engine adoption are execution code and are not changed by this ADR.
- **Decision owner:** the owner (it changes how the process that starts and stops real-money
  programs is restarted).
- **Related:** `backend/deploy/install.sh`, `backend/deploy/market-hours.sh`,
  `backend/deploy/meridian-api.service`, `backend/app/supervisor.py` (`adopt`, `_is_engine`),
  `docs/RUNBOOK.md` §4.

## Context

An update today is `git pull && sudo bash backend/deploy/install.sh`, which ends in
`systemctl restart meridian-api`. What that does:

1. systemd sends SIGTERM to uvicorn only (`KillMode=process`). A running program is a detached
   child in its own session (`start_new_session=True`) and is **not** signalled. It keeps trading.
2. The API is gone for the restart (typically 5–30 s: interpreter start, imports, migrations,
   `lifespan`). For that window the dashboard, the live socket, alerts, the heartbeat and every
   control (Stop, Emergency stop) are unavailable.
3. The new process's `Supervisor.adopt()` reads each pidfile, checks the pid is alive and is an
   engine or an uploaded program (`_is_engine`, by command line), and marks it running and
   `adopted`. The scheduler's first `tick()` then reconciles.

Because of (2), `install.sh` refuses during market hours and while any algorithm runs
(`market-hours.sh`), unless `--force`. That freeze is the real protection today and stays.

What adoption cannot do today, and why "zero downtime" is not only about the API being up:

- An adopted process is not the API's child: its **exit code is lost** (`refresh()` records
  "adopted process disappeared", code `None`), so a crash after a restart is not classified as a
  crash and the crash-loop banner and alert do not count it.
- Between the old process exiting and `adopt()` there is **no supervisor**: a program that exits
  in that window is noticed late; a scheduler stop due in that window runs late.
- A command queued by the old API in that window is expired by the new one
  (`expire_stale_commands`), by design.
- Uploaded programs read no command queue; SIGINT makes them sell and exit. A restart must never
  send them a signal, and adoption must never start a second copy against the same account.

## Options

### A. Keep the freeze, shorten the gap (smallest change)

Restart only outside market hours (as today), and make the restart cheaper: pre-compile
(`python -m compileall`), run schema checks before `systemctl restart`, and have `install.sh`
wait on `/health` instead of a fixed pause. The gap shrinks to a few seconds; nothing in
supervision changes.

- Risk: none to execution. Benefit: modest. Mid-session hot-fixes still need `--force`.

### B. Socket-activated hand-over (systemd `.socket`, two API instances)

systemd owns the listening socket (`meridian-api.socket`); a new API instance starts, finishes
`lifespan` (adopts, reconciles) while the old one still answers, then the old one is stopped.
Caddy keeps one upstream; the socket queues connections during the swap.

- Requires a **single-supervisor lock**: while two instances overlap, only one may run the
  scheduler, the notifier and adoption. A SQLite advisory lock row (`kv` lease with expiry,
  taken under `BEGIN IMMEDIATE`) with the new instance taking over only after the old one has
  released it (or the lease expired).
- The live WebSocket drops once per update (the desk reconnects within 5 s and polls meanwhile;
  `lib/reconnectBudget.ts`).
- Risk: medium. The lock is new code in the supervision path; a bug there could leave **no**
  scheduler (a stop missed) or **two** (a double start, prevented today only by `adopt()` and
  `_is_engine`).

### C. Split the supervisor out of the API (two services)

`meridian-supervisor` (scheduler, fleet, adoption, notifier; rarely updated) and `meridian-api`
(HTTP, WebSocket hub, reports; updated often), talking through the SQLite bus they already share
(commands table, kv snapshots). Updating the API then never touches supervision; the supervisor
keeps its children as real children, so exit codes are never lost.

- Risk: highest effort, lowest steady-state risk. The supervisor process changes rarely and can
  stay under the market-hours freeze; the API can be restarted any time.
- Needs: moving `Scheduler`, `Fleet`, `Notifier`, `Upkeep` start-up out of `app/main.py`
  `lifespan`; control routes write commands instead of calling `fleet` directly; health of the
  supervisor reported via a heartbeat row.

### D. Blue/green on a second VM

Out of proportion for one Always Free VM, the reserved IP and Angel's IP whitelist. Rejected.

## Recommendation (for the owner to decide)

**A now, C later; not B.** A is safe and removes most of the pain without touching supervision.
C is the design that actually removes the window, because supervision stops depending on API
restarts at all; it should be built only behind the test plan below and released on a weekend.
B adds a lock to the supervision path to save seconds and keeps the lost-exit-code problem.

Keep in every option: the market-hours freeze for anything that restarts supervision; never
signal an uploaded program on restart; never start a program whose pid file names a live engine.

## Engine-adoption test plan (must pass before any option beyond A ships)

All on **paper** mode, a staging VM or a scratch data dir, with a dummy program (prints a status
line every second, writes its own status file, exits on SIGINT after "selling"). No broker calls.

| # | Scenario | Expected |
|---|---|---|
| 1 | Restart the API while a paper program runs | Same pid before and after; `adopted: true`; journal "API adopted running engine pid N"; no second process (`pgrep` count 1); snapshot keeps updating on the desk within 5 s of the API being back |
| 2 | Restart twice in 10 s | As 1; never two copies; no "adopted process disappeared" |
| 3 | Program exits during the API's down window | New API finds a stale pidfile, removes it, records the run as ended; the scheduler does **not** restart it outside its own rules; crash classification documented (today: code unknown) |
| 4 | Program crashes (exit 1) after adoption | Recorded as stopped; with option C the exit code is 1 and the crash-loop counter counts it |
| 5 | Pid reuse: pidfile names a live non-engine pid | `_is_engine` rejects it; pidfile removed; nothing adopted, nothing signalled |
| 6 | Scheduler stop falls inside the restart window | The stop is executed by the new instance within one tick of start-up |
| 7 | Emergency stop issued right after restart | Reaches the adopted program (SIGINT → it sells and exits); run ended with reason "stopped on request" |
| 8 | (B/C only) Two instances overlap | Exactly one holds the supervisor lease; killing the holder hands over within the lease expiry; never two schedulers (assert on journal "engine started" count) |
| 9 | (C only) API restarted in a loop for 10 min while a program runs | Zero signals to the program (strace/audit), zero missed status lines on the bus |
| 10 | Real-money guard | With `MERIDIAN_TRADING_MODE=paper` the whole plan runs without any live order path being reachable; the plan is never run on the live VM in market hours |

Automate 1, 2, 3, 5 and 8 as pytest cases with a fake program (the pattern in
`backend/tests/test_supervisor.py`), and run 6, 7 and 9 as a scripted drill on staging. Record the
measured API gap (seconds) per option; it is the number that justifies the change.

## Consequences

Until the owner chooses, nothing changes: updates stay outside market hours, and the RUNBOOK's
§4 is the procedure.
