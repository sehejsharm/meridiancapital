"""Paper-only order management prototype (Phase 3, ADR 0001). NOT WIRED INTO TRADING.

This package is a design prototype for an execution gateway: an order model and
state machine, an idempotent order store, a pre-trade risk engine and a paper
broker that fills against prices the control plane already recorded. It exists so
the design in ``docs/adr/0001-execution-gateway-oms-risk.md`` can be tested before
the owner decides whether and how to cut over (decision D3).

Hard rules, enforced by ``tests/test_oms_isolation.py``:

* nothing under ``app/``, ``engine/`` or ``shared/`` imports this package, so the
  supervisor, the scheduler and the uploaded programs never reach it;
* this package imports no broker client, no HTTP client and no socket library, and
  never logs in anywhere;
* the only broker here is :class:`oms.paper.PaperBroker`, which fills from recorded
  real market data and refuses an order it has no recorded price for (ground rule 4:
  no simulated prices);
* risk limits come from an explicit :class:`oms.risk.RiskConfig` with no defaults,
  so no production value is assumed or copied.
"""

PAPER_ONLY = True
