# Fund accounting, the management control center and the investor portal

The contract the three parts are built against: the accounting engine and API (backend),
the management control center (`/management`) and the investor portal (`/investor/...`).
No figures in this file; the repository is public.

## Model

| Thing | What it is |
|---|---|
| **Fund** | A pooled vehicle with its own fee terms. Holds one or more algorithms. Currency INR. |
| **Algorithm account** | Each algorithm trades its own Angel demat account (one algorithm, one account). An algorithm belongs to at most one fund. |
| **Investor** | A person or entity with a capital account in a fund. The house (Meridian's own money) is an investor flagged `fee_exempt`. |
| **Commitment** | Capital an investor has promised to a fund. |
| **Capital call** | A request for part of the commitment (called). |
| **Contribution** | Money actually received (contributed). Uncalled = committed - called. |
| **Redemption / distribution** | Money returned to the investor. |

## Daily NAV (real data only)

- An algorithm's daily closing equity is the last equity sample of the session the program
  recorded (its Angel balance figure). A fund's NAV is the sum over its algorithms.
- Days with no sample carry the previous value forward (weekends, holidays): no P&L.
- Fund gross P&L for a day = NAV(close) - NAV(previous close) - net external flows booked that
  day. Flows are effective at the start of their day. A deposit into an Angel account must be
  booked as a contribution, or it would read as profit; the desk's existing "fund transfer"
  detection (`ledger_gap`) flags any balance move that no flow explains.

## Allocation and fees (capital-account / partnership method)

Per fund, per day, in order:
1. Apply the day's flows to each investor's capital (contributions add, redemptions subtract).
2. Allocate the day's gross P&L pro rata to each investor's capital after step 1.
3. **Management fee**: `capital × mgmt_fee_pct / 365` accrued daily (basis `nav`, default) or
   `commitment × pct / 365` (basis `committed`). Deducted from the investor's capital, credited
   to the manager. `fee_exempt` investors pay nothing.
4. **Performance fee**: per investor, against that investor's own **high-water mark (HWM)**.
   HWM starts at the first contribution, rises by every later contribution, falls in
   proportion to a redemption, and resets to post-fee capital at each crystallization.
   Accrued daily for display (`perf_fee_accrued` = `perf_fee_pct × max(0, capital - HWM ×
   (1 + hurdle))`), **crystallized** at the end of each period (`annual` default, or
   `quarterly`) and on a redemption (pro rata). Crystallized fees leave the capital account
   and go to the manager.
- Defaults: management 2 %, performance 20 %, hurdle 0 %, HWM on, crystallization annual.
- Money is `Decimal`, rounded to the paisa; any rounding residual goes to the manager account,
  so investor capital + manager balance always equals fund NAV exactly (a test checks this).

## Roles

| Role | Reaches |
|---|---|
| owner | everything; every write below needs the 5-minute password step-up |
| operator | management control center read-only; the desk as today |
| investor | only `/api/investor/*`, and only their own capital accounts. No desk, no management, no other investor. |

Investor sign-in: the owner creates the investor, then issues a one-time **invite code**
(valid 72 h, single use). The investor activates with it: chooses a username and password
(12+ characters) and enrols an authenticator app (TOTP, mandatory). Sign-in is username +
password + TOTP code; lockout as for operators. Investor sessions carry scope `investor`; the
dashboard keeps them in their own sealed cookie, separate from the desk's.

## API

Management (`/api/fund/*`, owner or operator; writes owner-only + step-up, all audited):

- `GET /api/fund/overview` → firm totals (AUM, committed, called, uncalled, day / MTD / YTD /
  ITD return and P&L, fees accrued and collected by type), per-fund and per-algorithm
  summaries, alerts (unexplained balance moves, stale NAV, overdue calls, KYC expiring).
- `GET|POST /api/fund/funds`, `PATCH /api/fund/funds/{id}` (name, terms, inception, status).
- `POST /api/fund/funds/{id}/algos` `{algo_id}` / `DELETE .../algos/{algo_id}`.
- `GET /api/fund/funds/{id}/nav?from&to` → daily rows: date, nav, flows, gross_pnl,
  mgmt_fee, perf_fee_accrued, perf_fee_crystallized, net_return_pct.
- `GET|POST /api/fund/investors`, `GET|PATCH /api/fund/investors/{id}` (name, type
  individual/HUF/company/trust/LLP, contact (private: never logged), status
  prospect/onboarding/active/redeemed, fee_exempt, onboarding checklist, notes).
- `POST /api/fund/investors/{id}/commitments` `{fund_id, amount, date}`.
- `GET|POST /api/fund/transactions` `{investor_id, fund_id, type: call|contribution|
  redemption|distribution, amount, date, note}`.
- `POST /api/fund/funds/{id}/crystallize` `{period_end}`; `GET /api/fund/fees?fund_id`.
- `GET /api/fund/investors/{id}/statement?period=YYYY-MM` → PDF.
- `POST /api/fund/investors/{id}/invite` → `{code, expires}` (shown once).
- `GET|POST /api/fund/updates` (letters to investors: title, body, fund, date).
- `GET /api/fund/analytics?scope=firm|fund:{id}|algo:{id}&from&to` → daily and monthly
  returns, CAGR, volatility, Sharpe, Sortino, Calmar, max drawdown and its duration, win
  rate, profit factor, expectancy, best and worst day, rolling 30-day return and volatility,
  correlation between algorithms, P&L attribution by algorithm.

Investor (`/api/investor/*`, scope investor, own data only):

- `POST /api/investor/activate` `{code, username, password}` → `{otpauth_uri}`;
  `POST /api/investor/activate/confirm` `{code, totp}`.
- `POST /api/investor/login` `{username, password, totp}`; `POST /api/investor/logout`.
- `GET /api/investor/me`, `GET /api/investor/accounts` (per fund: committed, called,
  contributed, distributed, current value, P&L absolute and %, fees paid by type, HWM,
  share of fund), `GET /api/investor/nav?fund_id`, `GET /api/investor/transactions`,
  `GET /api/investor/statements`, `GET /api/investor/statements/{period}.pdf`,
  `GET /api/investor/updates`.

## Onboarding checklist (tracked per investor; documents are referenced, not stored here)

Eligibility and ticket size confirmed; PAN; identity proof; address proof; bank account
proof; photograph; FATCA/CRS self-certification; PEP and sanctions screening; risk profile;
nominee; fee schedule acknowledged; offering document acknowledged; subscription /
contribution agreement signed; side letter (if any). Each item: status, date, by whom.

## Legal note

Managing other people's money for a fee in India is regulated (SEBI: Portfolio Management
Services, Alternative Investment Funds Category III, investment advisers), with minimum
ticket sizes, registration, disclosure and advertising rules. This software keeps the books;
it does not make the structure lawful. Take the vehicle, the fee terms, the documents and any
performance shown to prospects through a SEBI-registered structure and a lawyer before
accepting outside capital.
