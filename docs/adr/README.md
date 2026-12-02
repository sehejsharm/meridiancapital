# Architecture decision records

Phase 3 (safety) of `docs/ROADMAP.md`. Each record lists the options with their
trade-offs, recommends one, and ends with a cutover plan. **Status: Proposed** means the
owner has not decided; nothing in a proposed record is wired into live trading, and no
step of a cutover plan starts without the owner's written go-ahead (CLAUDE.md ground
rules 2–4). No figures, credentials or exploit detail here: the repository is public.

| # | Record | Status | Owner decision | Prototype |
|---|---|---|---|---|
| 0001 | [Execution gateway / OMS and pre-trade risk engine](0001-execution-gateway-oms-risk.md) | Proposed | D3 | `backend/oms/` (paper only), `tests/test_oms_*.py` |
| 0002 | [Strategy sandboxing in containers](0002-strategy-sandboxing.md) | Proposed | D12 | `backend/sandbox/`, `tests/test_sandbox_static.py` |
| 0003 | [Promotion workflow, paper to live](0003-promotion-paper-to-live.md) | Proposed | D4 | none yet (`app/paper_first.py` counts sessions today) |
| 0004 | [Secrets out of strategy files](0004-secrets-out-of-strategy-files.md) | Proposed | D5 | none |

How the four fit together: the gateway (0001) becomes the only thing that holds the
broker session, so programs no longer need credentials (0004) and can run in a sandbox
whose only network route is the gateway (0002); promotion (0003) decides when a version
may send real orders through it. Each can also be adopted on its own, in the order the
owner prefers; each record says what it needs from the others.

Status values: Proposed → Accepted (owner approved the decision) → Implemented (cutover
done) | Rejected | Superseded by NNNN. The Status line in each file is what the Safety
page reads.
