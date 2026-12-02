# 0003. Promotion workflow, paper to live

- **Status:** Accepted — the owner approved the design on 2 Dec 2026. Nothing is cut over: each cutover step in this record still needs the owner's go-ahead when it comes up.
- **Date:** 2026-12-02
- **Owner decision:** D4 (N, the metrics, who checks), with D6 (who holds which role)
- **Prototype:** none yet. Today `app/paper_first.py` counts full paper sessions per version.

## Context

The desk's rule is three full paper sessions before a new version trades real money.
`app/paper_first.py` counts them from the run history (a full session is 300 of the 375
market minutes on paper) and the desk **warns** before real money when the count is short;
it does not refuse, and the warning goes to the journal (`routers/algos.py`). Separately, any
change to a program must pass its self-test, its money harness and backtest equivalence with
the version it replaces (CLAUDE.md). Nothing records who decided that a version may trade
real money, against what evidence.

## Decision drivers

1. A version reaches real money only on evidence from real market data (ground rule 4).
2. The person who uploads or switches a version is not the only person who approves it.
3. An emergency is still possible: the owner can act, and the act is recorded with a reason.
4. Nothing changes for today's users until the owner decides; the gate starts in report-only mode.

## Gates (candidates; the owner picks the set and the thresholds)

| Gate | Evidence already in the system | Notes |
|---|---|---|
| N full paper sessions of *this* version | `paper_first.by_version` | N = 3 today; options 3 / 5 / 10 |
| No crash or restart loop in those sessions | `engine_runs`, `reliability.py` | |
| Paper trades reconciled and the after-close check clean | `close_check.py`, `ledger.py` | for paper: the program's own records agree with themselves |
| Paper vs backtest by day within tolerance | `backtests.py` (live vs backtest by day) | needs a backtest imported for the version (real data only) |
| Paper fills vs recorded prices (slippage) within tolerance | `trade_paths.py`, `research.py`, OMS paper broker (0001) | |
| No risk-engine refusal of a kind the owner marks blocking | OMS store (after 0001) | |
| Self-test, money harness, backtest equivalence passed | today outside the desk (delivered with the file) | record the result with the version |

## Options for enforcement

| | Option | For | Against |
|---|---|---|---|
| A | **Warn only** (today) | No friction | The rule depends on memory and discipline |
| B | **Hard gate, owner override with a reason** (recommended) | The rule holds by default; an emergency is possible and visible; override needs step-up and is audited | One more step before real money |
| C | Hard gate, no override | Strongest | A real emergency (a fix to a live bug) waits N sessions |

### Maker-checker options

| | Maker | Checker |
|---|---|---|
| 1 | Operator who requests "promote to live" | Owner (today the only person with real-money step-up) |
| 2 | Any desk operator | A Risk role holder distinct from the maker (D6) |
| 3 | Owner | A second named person; owner self-approval only with an override reason |

## Recommendation

**B with maker-checker option 1 now (option 2 once roles exist, D6).** Workflow per version:

```
uploaded ─▶ paper ─(gates met)─▶ eligible ─(maker requests)─▶ requested ─(checker approves)─▶ approved ─▶ live
    ▲                                                     └─(checker refuses, reason)─▶ paper
    └──────────── demoted (crash loop, loss lock, reconciliation break, owner) ◀──────────── live
```

- The gate report is computed from the existing records and shown before the request; it is
  stored with the approval (what the checker saw), so later changes cannot rewrite history.
- Override: owner only, step-up password, free-text reason, journal and audit entry, and the
  version is flagged "promoted by override" until it meets the gates.
- Approval expires if the version is not started live within an agreed window, or if a new
  version is uploaded.

## Cutover plan (each step needs the owner's written go-ahead)

0. **This record.**
1. **Owner decides D4**: N, the gate set and tolerances, A/B/C, the checker.
2. **Report-only**: compute the gates for every version and show them (Safety page,
   algorithm page). No refusal; the existing warning unchanged.
3. **Request/approve recorded, not enforced**: the desk records maker and checker when a
   version goes live; going live without them still works and is labelled.
4. **Enforce**: starting a version in real money without an approval (or an override) is
   refused by the API. This is a change to the start path (`routers/algos.py`, the
   scheduler's live start) and therefore needs its own explicit approval and tests.

**Rollback:** a setting returns enforcement to report-only; the records stay. Schema: one
additive table for requests/approvals, created on first use.
