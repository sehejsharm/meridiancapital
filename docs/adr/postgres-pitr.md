# ADR: Postgres with point-in-time recovery (owner decision D8)

- **Status:** proposed — needs the owner's decision (D8). Nothing is migrated by this ADR.
- **Related:** `backend/shared/db.py`, `backend/shared/ratelimit.py`, `backend/deploy/backup.sh`,
  `backend/deploy/restore-test.sh`, `docs/RUNBOOK.md` → "Recovery point and recovery time".

## Context

All state lives in one SQLite file in WAL mode on the VM: trades, the journal (`events`), equity
samples, the audit log, every uploaded program version (`algo_versions.source`, possibly sealed
with `MERIDIAN_DATA_KEY`), devices, passkeys, the fund books, and the `kv` bus the engines and the
API talk through. It is also the rate-limit ledger shared by every engine process
(`shared/ratelimit.py`, `BEGIN IMMEDIATE` per broker call).

Recovery today (RUNBOOK): **RPO up to 24 h** (one nightly online backup at 22:30 IST; unbounded
if no off-machine target is set), **RTO minutes** on the same VM, not yet measured on a new one.
The monthly restore test now reports its duration to the alert channel.

The engines are written against SQLite semantics (WAL, `BEGIN IMMEDIATE`, many short-lived
connections from separate processes). Any change to the database engine is a change to the
real-money path, not only to the dashboard.

## Options

| | RPO | RTO | Cost / effort | Risk to trading |
|---|---|---|---|---|
| **0. Today** (nightly `backup.sh`) | ≤ 24 h | minutes (same VM) | none | none |
| **1. More frequent SQLite backups** (a second timer, e.g. hourly 09:00–16:00 IST plus nightly; same script) | ≤ 1 h in session | minutes | hours of work; storage ×N (rotation by `KEEP_DAYS`) | very low: the online backup API takes a read snapshot; measure its pause on the VM first |
| **2. Continuous WAL shipping for SQLite** (Litestream to object storage) | seconds | minutes–tens of minutes (restore = snapshot + WAL replay) | one extra daemon; object storage (Oracle Always Free has some); no app change | low: reads the WAL beside the app; it must never checkpoint against the engines (Litestream manages checkpoints, so `wal_autocheckpoint` interplay must be tested) |
| **3. Postgres on the same VM + WAL archiving / PITR** (e.g. `archive_command` or pgBackRest to object storage) | seconds (to the last archived WAL segment) | tens of minutes | large: port `shared/db.py` and every raw SQL call (≈35 tables incl. fund books), the rate-limit ledger, tests; ~1 GB RAM for Postgres on a small VM | high during migration: every engine's DB access changes; a slow/locked Postgres stalls broker calls |
| **4. Managed Postgres** (outside the VM) | seconds | minutes | monthly cost; network hop per query; credentials to manage (D5) | high: the trading loop then depends on a network database |

## Recommendation (for the owner to decide)

1. **Now, cheap:** option 1 (session-hours backups) cuts RPO from 24 h to ≤ 1 h with the same,
   already-tested scripts and restore test. Set an off-machine target if it is not set: without
   one the RPO on VM loss is "everything".
2. **Next:** option 2 (Litestream) if seconds of RPO are wanted — it keeps SQLite, so the engines
   are untouched.
3. **Postgres (option 3/4) only if** something other than recovery needs it (several machines,
   concurrent writers beyond one VM, reporting load). PITR alone does not justify porting the
   real-money path.

Targets the owner should set (D8): RPO in session (e.g. 1 h or 1 min), RPO outside session, RTO
on the same VM, RTO on a new VM, and how often the restore test runs.

## Dry-run migration plan (option 3), if chosen

No step touches the live database or a running program. Run on a copy, on a staging VM or a
scratch directory, outside market hours.

1. **Inventory:** list every table and index (`sqlite_master`) and every raw SQL statement
   (`grep -rn "execute(" backend/`); flag SQLite-only syntax (`INSERT OR REPLACE`, `ON CONFLICT`
   variants, `strftime`, `BEGIN IMMEDIATE`, `PRAGMA`, `rowid`, type affinity, JSON in TEXT).
2. **Schema:** write the Postgres DDL (identity keys, `timestamptz` vs the IST-naive strings the
   app writes today, `jsonb` for `kv.value`/`events.extra`, `bytea` for sealed sources).
3. **Copy:** take a fresh `backup.sh` copy, restore it with `restore-test.sh`'s steps into a
   scratch folder, blank credentials as the repo rules require, and load it into a scratch Postgres
   (`pgloader` or a small Python copier that reads with `sqlite3` and writes with `COPY`).
4. **Verify:** row counts per table equal; checksums of `trades` (id, net, session_date) and of
   `algo_versions` (sha) equal; `audit_log` order preserved; the after-close check and the
   reconciliation summary produce identical output against both databases for the last 30 days.
5. **Dual-run (read-only):** point a staging API at Postgres with paper mode only and replay a
   recorded session; compare every API answer the dashboard reads (the e2e suite) against the
   SQLite API.
6. **Rate ledger:** prove `SharedRateLimiter` keeps one account-wide budget under Postgres
   (`SELECT … FOR UPDATE` or an advisory lock) with N concurrent fake engines; measure the
   per-call latency it adds to a broker call.
7. **PITR drill:** archive WAL to object storage, destroy the scratch database, restore to a
   timestamp, re-run step 4. Record the measured RTO.
8. **Rollback plan:** keep SQLite as the system of record until the owner signs off; the cut-over
   is a weekend, every program stopped, with the last SQLite file kept read-only for 30 days.

Exit criteria for the dry run: steps 4–7 pass, RTO measured, the added broker-call latency is
within what the strategy tolerates (owner to judge), and the owner approves the cut-over date.

## Consequences

Until D8 is decided nothing changes: nightly backups, monthly restore test with its result and
duration sent to the alert channel, RPO/RTO as stated in the RUNBOOK.
