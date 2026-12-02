# 0001. Execution gateway / OMS and pre-trade risk engine

- **Status:** Accepted — the owner approved the design on 2 Dec 2026. Nothing is cut over: each cutover step in this record still needs the owner's go-ahead when it comes up.
- **Date:** 2026-12-02
- **Owner decision:** D3 (the design, and every step of the cutover)
- **Prototype:** `backend/oms/` (paper only, not imported by anything live), tests `backend/tests/test_oms_*.py`

## Context

Today the real-money trader is an operator-uploaded program (`algo_versions.source`, not in
this repository). It logs in to Angel One itself and places, modifies and exits its own
orders. The control plane can only reach it from outside:

- SIGINT: the program sells and exits;
- the control file (v13+): `entries: halt` and a one-shot `exit_now` (`app/program_control.py`);
- after the fact: the ledger reconciliation (`app/ledger.py`), the after-close check
  (`app/close_check.py`), the journal.

So every limit that protects the account (size, order rate, price sanity, daily loss) lives
inside the program, and a bug in a new version is caught only after the broker has the order.
There is no single place that sees every order before it leaves, no idempotency across a
program restart, and no way to enforce a kill switch on an order the program is about to send.
Angel allows one session per API key, so anything else that logs in logs the program out.

## Decision drivers

1. A limit must hold even when the strategy code is wrong.
2. An order is placed at most once, whatever retries, restarts or lost replies happen.
3. Exits must stay possible under every switch except an explicit kill (which exits for you).
4. The trading process stays the least disturbed thing on the VM (`docs/ARCHITECTURE.md`).
5. One VM, Always Free: no new paid service, nothing heavy.
6. Every step reversible to today's behaviour by activating the previous program version.

## Options

| | Option | For | Against |
|---|---|---|---|
| A | **Status quo + more post-trade monitoring** | No change to the program; nothing new can break trading | Limits still live in strategy code; a bad order is seen after it fills |
| B | **Risk library imported by the program** | Small; no new process; no added hop | The program can skip or misconfigure it; a new library version means a new program version each time; not a single view across programs |
| C | **Local gateway service on the VM** (recommended) — a separate systemd unit holds the only broker session; programs submit order *intents* over a Unix socket; the gateway stores, risk-checks, sends and reports fills back | One door for every order; limits outside strategy code; idempotency and a full order record in one place; kill switch enforced at the door; the broker session moves out of programs (enables 0004) | A new process on the trading path (a new failure mode); needs a new program version that submits instead of calling Angel; latency of one local hop |
| D | **C, with programs sandboxed so the gateway is their only route** (0002) | Programs physically cannot bypass the gateway | Depends on C and 0002; most moving parts |
| E | Third-party OMS / broker-side risk only | Proven software | Cost, another vendor with account access; Angel's own limits are not configurable per strategy |

## Recommendation

**C now, D once 0002 is accepted.** The prototype in `backend/oms/` is the shape of C:

| Piece | Prototype | What it does |
|---|---|---|
| Order model and state machine | `oms/model.py` | `NEW → ACCEPTED → SENT → OPEN → PARTIALLY_FILLED → FILLED`, with `RISK_REJECTED`, `REJECTED`, `CANCEL_PENDING → CANCELLED`, `EXPIRED`, and `UNKNOWN` (a send whose outcome is not known). Only listed transitions are possible; a late message cannot move a filled order back. |
| Idempotent store | `oms/store.py` | Own SQLite file, tables `oms_*`; `(account, client_order_id)` unique; same key + same request returns the stored order, same key + different request is refused; fills unique by fill id; optimistic versioning; append-only event trail. Refuses to open the control-plane database. |
| Pre-trade risk engine | `oms/risk.py` | Pure function of an explicit `RiskConfig` (no defaults) and the account's state. |
| Gateway | `oms/gateway.py` | Intake → risk → send → apply broker events; halt, kill, daily loss lock, reconciliation of `UNKNOWN`. |
| Paper broker | `oms/paper.py`, `oms/recorded.py` | Deterministic fills from prices the control plane recorded (`chain_minutes`, after-close candles); refuses a symbol with no recording. |
| Replay | `oms/replay.py` | A recorded day minute by minute through the gateway (CLI against a *copy* of the database). |

### Order lifecycle

```
strategy ──intent(client_order_id)──▶ gateway: store (idempotent) ─▶ risk ─▶ broker
   ▲                                         │                      │ reject: RISK_REJECTED
   └──────────── fills / state (stream) ◀────┴──────────── acks, fills, cancels
```

- **Idempotency key.** `client_order_id` is chosen by the strategy and is stable across its
  own restarts, e.g. `<algo>:<version>:<session date>:<sequence>`. The gateway would also send
  it to the broker in the order-tag field where Angel's API accepts one (to be verified per
  order type), so a lost reply can be matched in the broker's order book.
- **`UNKNOWN`.** If the broker does not answer, the order is `UNKNOWN`: the gateway asks the
  broker (order book by tag / id) before anything else and never resends blind. Not found →
  `REJECTED` ("safe to resend under a new key"). Tested in `test_unknown_send_*`.
- **Restart.** On start the gateway reconciles every non-terminal order with the broker's order
  book and positions before accepting new intents.

### Risk checks

All limits are configuration the owner writes; nothing is copied from production.

| Check | Rule | Exits (reduce-only) |
|---|---|---|
| Kill switch | nothing from strategies | refused (the gateway exits for you) |
| Halt | entries refused | allowed |
| Daily loss lock | realised + marked P&L at or below −limit locks entries for the day; working entries cancelled; reset needs two people | allowed |
| Reduce-only | an exit may not open or flip a position, counting working exits | — |
| Lot multiple, max lots per order | quantity in whole lots, at most N per order | checked |
| Max position | position + working orders + this order within N lots | not checked |
| Max orders per minute | per account, rolling 60 s | not counted |
| Reference price | entries need a recorded price no older than N seconds | allowed without |
| Price band | a limit within ±N % of the reference price | checked |

Why exits stay open under halt and loss lock: a lock that also blocked exits would trap the
position it exists to limit. Reduce-only orders cannot add exposure, so they are not
rate-limited.

### Kill-switch interplay with today's controls

| Desk control today | Under the gateway |
|---|---|
| Halt new entries (control file) | Gateway halt: entries refused at the door, also for programs that ignore the file |
| Sell now (`exit_now`) | Program's own reduce-only exit, accepted under halt |
| Flatten / Stop everything (`nuke`) | Gateway kill: refuse all, cancel working orders, close positions with its own reduce-only market orders (chunked to the per-order limit), then SIGINT the program as today |
| Engine stop (SIGINT) | Unchanged; the program's exit goes through the gateway |

Either side being on is enough: the gateway reads the control plane's switches (`upstream`
in the prototype) as well as its own. Resetting a kill or a loss lock needs a maker and a
different checker (the prototype enforces two distinct names; who may be the checker is D6).

### Failure modes

| What fails | Effect | Mitigation |
|---|---|---|
| Gateway process crashes | No new orders; positions stay at the broker | systemd restart in seconds; reconcile on start; the program sees "gateway unavailable" and must not fall back to calling Angel itself |
| Gateway down for long, position open | Program cannot exit through it | Break-glass: the owner exits in Angel's own app; the runbook says so; alert on gateway health |
| Broker timeout | `UNKNOWN` | Reconcile by tag, never resend blind |
| Repeated fill / ack message | none | Fill id unique; state machine refuses impossible moves |
| Two submits of one key (retry, restart) | One order | Unique key + fingerprint |
| Same key, different order | Refused | Strategy bug surfaced, not traded |
| Database locked / disk full | Intake refused (fail closed for entries) | Own SQLite file, small; disk alerts exist (`upkeep.py`) |
| Stale market data | Entries refused (`NO_REFERENCE_PRICE`) | Exits still allowed |
| Broker rate limit | Gateway owns the shared budget (`shared/ratelimit.py`) | Per-account order-rate limit below the broker's |
| Session logged out | Gateway re-logs in; programs never log in (0004) | One session per key held in one place |

### Latency budget

The strategies act on one-minute data; a few milliseconds per order do not matter, a stuck
gateway does. Budget for the local hop: **p99 under 50 ms** from intent to the broker call,
excluding the broker's own time. The paper prototype, in-process with five SQLite commits
per order on this container, measured p50 ≈ 10 ms, p99 ≈ 15 ms over 300 orders (it reads
the day's fills on every check; a real gateway would keep positions in memory). Above budget
for a whole session → alert; above a hard timeout → the intent is refused, never queued
for later.

## Cutover plan (each step needs the owner's written go-ahead)

0. **Prototype** (this change): paper only, isolated, tested. Nothing live imports it.
1. **Owner decides D3**: option, the limit values, who may reset a kill or loss lock.
2. **Shadow, no program change**: the gateway reads each live trade from the trade log and
   records what its risk engine *would* have said. Read-only; nothing is sent. Run for an
   agreed number of sessions; review every "would have refused".
3. **Gateway service, paper**: a systemd unit with the paper broker only. A new program
   version that submits intents instead of calling Angel, delivered as a file, passing its
   self-test, money harness and backtest equivalence with the version it replaces; paper
   sessions per 0003.
4. **Live, smallest size**: the gateway with the Angel adapter for one algorithm, one lot,
   during a session the owner chooses; the previous version stays uploaded.
5. **Live, normal size**, then other algorithms one at a time.

**Rollback at any step:** activate the previous program version (it calls Angel directly as
today) and stop the gateway unit. The gateway's store is its own file; removing it touches
nothing else. Schema changes to the control-plane database: none.
