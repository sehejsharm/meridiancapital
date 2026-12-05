# Roadmap

The owner's brief, phase by phase, as a checklist. Status is one of **todo**, **in
progress**, **done**, **needs-owner-decision**. Items marked **OWNER** need an explicit
decision or approval from the owner before work starts or before cutover; nothing that
touches trading logic, risk parameters, the uploaded program or a live account changes
without it (CLAUDE.md ground rules 2–4). No figures or security to-dos with exploit detail
go in this file: the repository is public.

Statuses as of the `platform` branch on 1 Dec 2026 (Phase 0, Phase 1 and Phase 6 merged).

## Owner decisions waiting

| # | Decision | Phase |
|---|---|---|
| D1 | Reports now default to inception (ITD) with period and ITD side by side: confirm the canonical return definition in `metrics_core.py` (time-weighted vs money-weighted, gross vs net of fees) | 1 |
| D2 | Market-data vendor: Angel feed as primary, which vendor in the second slot, cost | 1 |
| D3 | Execution gateway / OMS + risk engine design (ADR) and the cutover plan from programs placing their own orders — **decided 2 Dec 2026: design accepted (ADR 0001); each cutover step still needs the owner's go-ahead** | 3 |
| D4 | Promotion gates paper → live: how many paper sessions (N), which metrics, who is the checker in maker-checker — **decided 2 Dec 2026: design accepted (ADR 0003), report-only first** | 3 |
| D5 | Secrets out of strategy files: vault/KMS choice and rotation cadence; this changes how the uploaded program logs in, so it needs a new program version and the full equivalence process — **decided 2 Dec 2026: design accepted (ADR 0004); the program change still needs its own go-ahead and the equivalence process** | 3 |
| D6 | Role set and who holds each role — **decided 2 Dec 2026: both founders (Sehej, the owner account, and Raghav) hold full powers; Raghav's account gets the Founder role (Admin → Operators). Authenticator codes not required for now** | 4, 6 |
| D7 | Audit-log retention period and SIEM target (with counsel: docs/COMPLIANCE.md) — **decided 2 Dec 2026: kept at least 12 months (the minimum the setting allows; the default keeps everything)**; SIEM open | 4 |
| D8 | Postgres + PITR migration: go/no-go, hosting, RPO/RTO targets — **decided 2 Dec 2026: RPO about 1 hour via hourly backups 09:00–16:00 IST on weekdays (meridian-backup-hourly.timer); Postgres not now** | 5 |
| D9 | KYC gate override policy: who may override, second approver | 6 |
| D10 | Letters: compliance approval step required before publishing? | 6 |
| D11 | Whether visual snapshots stay a hard CI gate or become advisory if they prove flaky across market hours (see F-9) | 0 |
| D12 | Strategy sandbox runtime (containers vs systemd hardening), measured limits, and the cutover from plain processes (ADR 0002) — **decided 2 Dec 2026: design accepted; cutover needs the owner's go-ahead** | 3 |
| D13 | Hedge-on-loss, entry filters, contract choice, sizing (wave 6 research, Dec 2026) — **decided 5 Dec 2026: keep v19 and its sizing unchanged for now.** A 3%-of-balance risk sizing was the only borderline candidate (lower drawdown, same expected return); revisit only on the owner's request | 3 |

## Phase 0 — Baseline

- [x] **done** Route map: every route, its data sources and API endpoints, relays, cookies, WebSocket, backend modules, tables, deploy scripts (`docs/ARCHITECTURE.md`).
- [x] **done** E2E smoke of every route at 1280 / 820 / 390 px against a local production build and the check API: loads signed in (desk via relay token + sealed cookie + tab marker; partner via the partner session route), no 4xx/5xx, no console error (`frontend/e2e/routes.spec.ts`).
- [x] **done** Axe scan per route and width; serious/critical violations baselined in `frontend/e2e/known-issues.json` so new ones fail (findings below).
- [x] **done** Visual regression snapshots (animations off, figures/clocks/charts masked, font pinned), Linux snapshots committed; `npm run e2e:update` to re-record (`frontend/e2e/README.md`).
- [x] **done** Security headers test: CSP with `frame-ancestors 'none'`, `X-Frame-Options: DENY`, HSTS on Vercel (asserted through `next.config.mjs` with `VERCEL=1`), `nosniff`, `Referrer-Policy`, control-plane headers, real cross-origin framing refused (`frontend/e2e/headers.spec.ts`).
- [x] **done** CI `e2e` job (`.github/workflows/ci.yml`), trace off, diffs uploaded on failure.
- [x] **done** Compliance questions for counsel (`docs/COMPLIANCE.md`).

### Phase 0 findings

Found by the baseline suite on the check API's made-up data. Each is baselined (the suite
stays green) and must be removed from `frontend/e2e/known-issues.json` when fixed. No console
errors and no failed page loads were found at any width.

| ID | Route(s) | Issue | Evidence | Phase |
|---|---|---|---|---|
| F-1 | every desk and management page, `/admin`, `/operator`, `/investor/portal` (at 820 and 390 on desk pages, all widths on entry pages) | axe `label-content-name-mismatch` (serious, WCAG 2.5.3): the header logo link's `aria-label` ("Meridian Capital — deck" / "— welcome" / "— partner portal") does not contain its visible text | `<a class="-my-1.5 shrink-0 py-1.5" aria-label="Meridian Capital — deck" href="/desk">` | 2 — **fixed** (Phase 2a) |
| F-2 | `/`, `/investor`, `/investor/login`, `/investor/activate` | axe `color-contrast` (serious): the 9 px "Last" badge on the door cards, `text-[color:var(--plane)]` on `bg-brand` | `<span class="absolute -top-2.5 right-3 rounded-sm bg-brand … text-[9px] …">Last</span>` | 2 — **fixed** (Phase 2a) |
| F-3 | `/controls` (all widths) | axe `color-contrast` (serious): "Stop everything" button, `text-critical` on `bg-critical/15` | `<button class="min-h-[44px] … bg-critical/15 … text-critical …">Stop everything</button>` | 2 — **fixed** (Phase 2a) |
| F-4 | `/management` (all widths) | axe `color-contrast` (serious): change figure in a KPI at `opacity-80` | `<span class="ml-1 text-[0.85em] opacity-80">+0.75%</span>` | 2 — **fixed** (Phase 2a) |
| F-5 | `/management` | axe `definition-list` (serious): a `<dl>` with children other than `dt`/`dd` groups | `<dl class="mt-5 grid grid-cols-2 gap-4 border-t border-hairline pt-4">` | 2 — **fixed** (Phase 2a) |
| F-6 | `/management/analytics` | axe `aria-required-children` (critical): the monthly-returns heatmap has `role="grid"` without `row`/`gridcell` children | `<div class="grid grid-cols-[2.25rem_repeat(12,…)…]" role="grid" aria-label="Monthly returns">` | 2 — **fixed** (Phase 2a) |
| F-7 | `/management/analytics` at 390 px | axe `target-size` (serious, WCAG 2.5.8): heatmap month buttons under 24 px | `<button aria-label="Jan 2026: no return" class="flex h-7 min-w-0 …">` (12 nodes) | 2 — **fixed** (Phase 2a) |
| F-8 | `/desk` (all widths) | axe `scrollable-region-focusable` (serious): the live event feed (`role="log"`, `overflow-y-auto`, max-height 300 px) cannot be reached by keyboard | `<div class="-mx-1 overflow-y-auto px-1 pb-6 …" role="log" aria-live="polite">` | 2 — **fixed** (Phase 2a) |
| F-9 | all | Risk, not a bug: the check API dates its data from the day it runs and reports market state from the real clock, so a page's layout can differ between a run in market hours, after hours and at weekends. Snapshots mask figures and allow 3 % pixel drift; if CI flakes, re-record or make visual advisory (D11) | two local runs, fresh data each, after hours: identical | 0 |
| F-10 | `/`, `/investor`, `/investor/*` vs `/controls`, `/management` | The "Last" badge and some contrast results appear only at some widths/timings (entrance animations): the baseline is per route, union over widths | record runs | 2 |

## Phase 1 — Data trust

- [x] **done** Canonical metrics module: `backend/app/metrics_core.py`, used by desk metrics, the Blotter headline, Reports (+ CSV/PDF), tear sheet, weekly, quarterly and fund analytics (`tests/test_metrics_core.py`).
- [x] **done** Reports from inception by default, the selected period and since inception side by side; the "usual balance" denominator no longer appears in the code. Owner to confirm the return definition (D1).
- [ ] **in progress** Reconciliation clarity: Blotter, Reports and Reliability carry the ledger's reconciliation summary (`ledger.py`, `components/ReconciliationStatus.tsx`) — **todo** every unexplained difference itemised with its journal lines.
- [x] **done** Journal: a type per line (`shared/event_types.py`) and severity from the type, repeats collapsed, filters and paging (`/api/events`, `components/JournalList.tsx`); Reports link to the Journal for the period.
- [x] **done** Redaction at the writer (`Database.add_event`), in archives and at the API (`shared/redact.py`); raw logs owner only (`can_read_raw_logs`).
- [x] **done** Strategy parameters never shown as "not logged" (value from the uploaded code, labelled so); drift flagged while the program runs. **OWNER**: logging every parameter at program startup needs a program change.
- [x] **done** Trade price paths stored on close and backfilled (`trade_paths.py`, `GET /api/trades/{id}/path`), shown on Replay and the trade page; chain minutes keep symbol and NIFTY with a retention setting; backtest import (owner, step-up, dry run) feeding live vs backtest by day on Analytics (`backtests.py`). Real market data only (ground rule 4).
- [ ] **in progress** `MarketDataProvider`: one provider chain in `app/marketdata/` (program feed = Angel data as the program publishes it → recorded bars → vendor slot → Yahoo only if enabled) — **needs-owner-decision** which vendor fills the slot (D2).
- [x] **done** Loading, empty and error states: `lib/resource.ts`, `lib/useResource.ts`, `components/Async.tsx` on desk, metrics, trades, reports, analytics, journal, strategy, reliability and controls.

## Phase 2 — UI/UX

- [x] **done** Responsive header at 390 / 640 / 768 / 820 / 1024 / 1084 / 1280 / 1440 px, alert bell included: the
  right cluster never shrinks and the section rail is priority+ (what does not fit goes behind "More", Controls is
  pinned; the checklist and "Switch algorithm" live in More on a desktop) (`components/AppShell.tsx`,
  `lib/navPriority.ts`, `e2e/layout.spec.ts`, `tests/navPriority.test.ts`).
- [x] **done** No splash on route change: at most once per browser session (`lib/splash.ts`, inline boot script in
  `app/layout.tsx`); `loading.tsx` page skeletons (`components/PageSkeleton.tsx`); `useResource` shows a page's last
  answer while it revalidates, flagged on screen (`lib/resource.ts` `startState`/`AnswerStore`, `components/Async.tsx`).
- [x] **done** Chart labels: the trade chart's in-pane series titles and price lines covered the SELL label; removed,
  ends padded (`components/TradePathChart.tsx`, `tests/chartLabels.test.ts`).
- [x] **done** Mission control figures never truncate: most exact form that fits, then lakhs/crores
  (`lib/format.ts` `moneyLadder`, `components/FitMoney.tsx`, `tests/moneyFit.test.ts`).
- [x] **done** WCAG 2.2 AA: F-1 … F-8 fixed and the Journal's React #418 (build-time date in the prerender);
  `e2e/known-issues.json` is empty, the axe and console gates are at zero (`tests/a11ySource.test.ts`).
- [x] **done** Session UX: two-minute warning before the 30-minute cap on every signed-in shell and before the
  5-minute idle limit where it applies (mission control, portal; the desk polls so cannot go idle), "Stay signed in"
  within the cap, "Sign in again" for the cap, `?next=` return to the same page through an allow-list
  (`components/SessionTimeout.tsx`, `lib/returnPath.ts`, `tests/returnPath.test.ts`, `e2e/session.spec.ts`).
  Cap and idle limits unchanged.
- [x] **done** Command palette: role-aware entries, keyboard shortcuts with a `?` overlay (`components/CommandPalette.tsx`,
  `lib/shortcuts.ts`, `lib/commands.ts`), saved views per operator on Blotter/Journal/Reports (`components/SavedViews.tsx`,
  `app/saved_views.py`, table `saved_views`).
- [x] **done** Trade notes and tags; post-trade review: trade page and Blotter, author or owner edits, every version kept
  and audited, Blotter tag filter (`components/TradeReview.tsx`, `lib/blotterFilter.ts`, `app/trade_reviews.py`).
- [x] **done** Alert centre with acknowledgement (who/when/note), filters and the header badge (`app/(desk)/alerts`,
  `components/AlertBadge.tsx`, `app/alert_centre.py`, table `alert_acks`). Ack never silences a kill switch.
- [x] **done** Plain-language labels on the investor side, figures unchanged (`lib/investor/plainWords.ts`,
  `components/investor/Portal.tsx`).
- [x] **done** Pre-market checklist and week-ahead planner (`app/(desk)/plan`, `components/PreMarket.tsx`,
  `app/premarket.py`; tables `premarket_checks`, `planner_notes`). Read-only with respect to trading.

## Phase 3 — Safety (design first; **OWNER** approves every cutover)

- [ ] **needs-owner-decision** ADR: execution gateway / OMS + risk engine, first on a paper broker (D3) — ADR proposed (`docs/adr/0001-execution-gateway-oms-risk.md`); paper-only prototype `backend/oms/` (state machine, idempotent `oms_*` store, risk engine with no default limits, paper broker filling only at recorded real prices, recorded-day replay), not imported by anything live (`tests/test_oms_*.py`).
- [ ] **needs-owner-decision** Strategy sandboxing in containers, with isolation tests (no network but the broker, no filesystem but its own, resource limits) (D12) — ADR proposed (`docs/adr/0002-strategy-sandboxing.md`); prototype `backend/sandbox/` runs a toy strategy, `isolation_test.sh` proves each limit (Docker), static checks in `tests/test_sandbox_static.py`.
- [ ] **needs-owner-decision** Promotion workflow paper → live: mandatory gates, N paper sessions (`paper_first.py` counts them today), maker-checker (D4) — ADR proposed (`docs/adr/0003-promotion-paper-to-live.md`).
- [ ] **needs-owner-decision** Secrets out of strategy files, vault/KMS, rotation runbook (D5) — ADR proposed (`docs/adr/0004-secrets-out-of-strategy-files.md`).

## Phase 4 — Security and governance

- [x] **done** (role assignment **needs-owner-decision**, D6) Desk RBAC: Owner / Admin / Trader / Risk / Ops / Auditor (Investor is the separate portal), one permission per route enforced in `require_auth` (`backend/app/rbac.py`), fail closed for an unmapped route; `tests/test_rbac.py` walks every route for every role. Existing operators read as Trader: exactly their old access. Only the owner changes roles (step-up, audited). Users/roles screen: Admin → Operators.
- [x] **done** TOTP for desk accounts (`backend/app/totp.py`): optional, owner can require it per operator (that session may only enrol), QR enrolment, hashed recovery codes, per-account throttle, secrets sealed with `crypto_store`. Pending sign-in requests show who, IP, browser, location from the host's own headers only (no geo/ASN lookup), expiry, and alert the owner (`devices.py`, `routers/auth.py`). The "Owner if blank" fallback is gone: a blank name is refused (`tests/test_operators.py`).
- [x] **done** (retention and SIEM **flag for compliance**, D7) Hash-chained, append-only audit log (`backend/shared/audit_chain.py`): triggers, `GET /api/audit/verify`, `scripts/verify_audit.py`, CSV export `GET /api/audit.csv` (owner, auditor), retention off by default (keep everything; minimum a year when set).
- [x] **done** Rate limiting at the API edge (`backend/app/edge_limit.py`, `MERIDIAN_RATE_AUTH` / `MERIDIAN_RATE_WRITE`; trading controls never limited), session-bound CSRF token checked by the relay and the API (`frontend/lib/csrf.ts`, `security.csrf_check`, `MERIDIAN_CSRF_REQUIRED`), WAF-ready API headers (HSTS, Permissions-Policy, COOP, X-Request-ID).
- [x] **done** Secret scanning of the tree and the whole history (`backend/scripts/secret_scan.py`) and CycloneDX SBOMs (pip, npm) as CI artifacts (`security` job); `pip-audit` / `npm audit` unchanged.

## Phase 5 — Reliability

- [x] **done** Off-site encrypted backups and monthly restore test (`backup.sh`, `restore-test.sh`, timers); every new restore-test result goes to the alert channel with pass/fail and its duration (`app/upkeep.py` `restore_report`, `app/backups.py`, `tests/test_restore_report.py`); today's RPO (≤ 24 h, unbounded on VM loss without an off-machine target) and RTO in `docs/RUNBOOK.md` §5. **OWNER**: RPO/RTO targets (D8).
- [x] **done** Alerts with acknowledgement and escalation: critical alerts stay open, are reminded every 15 min, escalated at the second reminder to a second channel if set, stop on ack / cap / 12 h (`app/escalation.py`, `/api/reliability/ack`, `/api/reliability/alerts`, `tests/test_escalation.py`); minimal UI on the Reliability page. Outside heartbeat as before (`upkeep.py`, `MERIDIAN_HEARTBEAT_URL`).
- [x] **done** Public status page: `/status` and `/api/public-status` on the dashboard, `/api/public/status` on the VM; up/degraded/down only, cached 15 s, 30/min per caller (`app/public_status.py`, `lib/publicStatus.ts`, `tests/test_public_status.py`, `tests/publicStatus.test.ts`, RUNBOOK §16).
- [ ] **needs-owner-decision** Zero-downtime restart: design and engine-adoption test plan in `docs/adr/zero-downtime-restart.md` (recommendation A now, C later). Market-hours deploy freeze stays (`install.sh`, `market-hours.sh`). No supervisor change made.
- [x] **done** WebSocket-first data: the deck re-reads trades on a pushed trade line, the journal on any pushed line with a slower backstop poll while the socket is live (`lib/pushed.ts`, `lib/usePushedTick.ts`); one GET per URL in flight (`lib/inflight.ts`); visible reconnect budget "next try in Ns · k of 20 retries used" (`lib/reconnectBudget.ts`, `ReconnectNotice`); POLL_MS 1500 / POLL_STALE_MS 5000 unchanged (`tests/liveTransport.test.ts`, `tests/pushed.test.ts`).
- [ ] **needs-owner-decision** Postgres + PITR: ADR with options, RPO/RTO and a dry-run migration plan in `docs/adr/postgres-pitr.md` (D8). Nothing migrated.
- [x] **done** Structured JSON access logs with request ids (`app/telemetry.py`, redaction via `shared/redact.py`), OpenTelemetry-ready no-op tracing hooks (`app/tracing.py`), error sink to the service log and journal (`app/errors.py`), SLO section on the Reliability page from `/api/reliability/slo` (`components/SloCard.tsx`, `tests/test_observability.py`, `tests/slo.test.ts`).

## Phase 6 — Portals

- [x] **done** E2E of fund → investor → commitment → invite → activate → partner sign-in → contribution → letter → statement (`frontend/scripts/portal-flow.cjs`, `tests/test_fund_governance.py`).
- [x] **done** P0: documents card from real KYC records.
- [x] **done** P0: "Active" and the first contribution blocked until KYC is complete, or a logged override with a second approver. **OWNER** to confirm who may approve (D9).
- [x] **done** Statements list every investor with a capital account and explain exclusions.
- [ ] **todo** Per-portal cookies (exist: `meridian_session` vs `meridian_investor`) — **todo** 2-minute warning and no lost form input.
- [x] **done** Letters: drafts, edit, approval, unpublish and soft delete. **OWNER** to confirm whether approval is mandatory (D10).
- [x] **done** Soft delete (who, when, why) for funds, investors, transactions and letters; `is_test` excluded from Mission control, Analytics, Reports and totals with a TEST badge; owner-only purge for test records or records with no money movement; commitments amend/void; VOIDED rows struck through and never summed; closing a fund needs no open commitments or an override with a reason; firm AUM vs proprietary capital. The UAT records of Nov 2026 go with the one-off `backend/scripts/purge_test_records.py` (dry run by default, backup and rehearsal first, audit entry).
- [ ] **todo** Lifecycle automation (onboarding → active → redemption → closed).
- [ ] **todo** Cr/L amounts with adaptive decimals.
- [x] **done** Invite alphabet without 0/O/1/I.
- [x] **done** Partner self-service security: password change, authenticator reset with approval, recovery codes, login history (passkeys for partners: **todo**).
- [ ] **todo** Wording fixes across the portal and management.
- [x] **done** Management roles Owner / Fund admin / Compliance / Read-only / Auditor, enforced server-side. **OWNER** to assign people (D6).
- [ ] **todo** Tests: 30 s-away logout, mobile, statement PDF content, call / redemption / distribution / crystallise / fee payment, linking an algorithm to a fund, lockout, invite reuse and expiry.
