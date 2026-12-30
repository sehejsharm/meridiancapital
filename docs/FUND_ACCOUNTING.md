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
- **Paper money is never in the books.** Each sample is stored with paper or real beside it, and
  only real-money ones count. A day that ran on paper only is a day without a session. An
  algorithm that has never traded real money is worth the cash booked to it, and nothing if none
  is. The pages list it as "on paper" with its paper account's own figures, and add it to nothing:
  not to the NAV, AUM, profit, proprietary capital, the alerts or the checks against Angel.
- Days with no real-money sample carry the previous value forward (weekends, holidays): no P&L.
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

## What a partner has, and what a partner owns

Every page and the partner's own portal show the same figures (`views.money_of`), and they add up:

    put in + profit made - paid out  =  in the fund now  =  capital still in + profit still in

- **A payout is profit first.** It comes out of the profit in the account, and only what is more
  than that comes out of the capital. The profit there is to take is what was there at the last
  close or what is there with that day's result, whichever is larger. At a loss a payout takes its
  part of the loss with it: half of the account paid out is half of the capital gone. A redemption
  and a distribution count the same here.
- **Share of the capital** (`share_of_capital_pct`): the partner's capital still in, out of all the
  partners'. This is what a partner owns, and taking a profit out does not change it.
- **Share of the money in the fund** (`share_of_fund_pct`): the partner's account out of the NAV.
  A day's P&L is shared out by this one (step 2 above): whoever leaves a profit in has more money
  working and earns more on it.
- **Unrealised** is the partner's part of what the open real-money trades add to the NAV, taken from
  the same sample as the NAV. **Realised** is all the rest of the profit made, after charges and fees.

The first two are bookkeeping beside the capital account: no step of the allocation or the fees reads them.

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
  The overview's funds and `GET /api/fund/funds/{id}` carry `partners`: every partner's money, the
  totals, and the fees still in the fund (no partner's). The lines and those fees are the NAV.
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
  contributed, distributed, current value, P&L absolute and %, fees paid by type, HWM, and the
  figures of "What a partner has" above), `GET /api/investor/nav?fund_id`,
  `GET /api/investor/transactions` (a payout says how much of it was profit),
  `GET /api/investor/statements`, `GET /api/investor/statements/{period}.pdf`,
  `GET /api/investor/updates`.

## Onboarding checklist (tracked per investor; documents are referenced, not stored here)

Eligibility and ticket size confirmed; PAN; identity proof; address proof; bank account
proof; photograph; FATCA/CRS self-certification; PEP and sanctions screening; risk profile;
nominee; fee schedule acknowledged; offering document acknowledged; subscription /
contribution agreement signed; side letter (if any). Each item: status, date, by whom.

## As built (backend): details and additions the sections above leave open

Code: `backend/app/fund/` (models, nav, accounting, fees, analytics, investors, statements,
views) and `backend/app/routers/fund.py`, `investor.py`. Tables `fund_*`, created on first use.
Money is stored as decimal strings; the API returns rupees as numbers rounded to the paisa
and percentages as numbers (`1.25` = 1.25 %). Dates are `YYYY-MM-DD` (IST).

Rules the spec left open, decided here:
- **Closing equity** is the session's last equity sample; the series runs over calendar days
  from the fund's inception to today. NAV = sum of the algorithm accounts' equity, plus cash
  booked to no account (only possible while the fund holds no algorithm).
- **Cash flows name an account.** `contribution`, `redemption`, `distribution` and the new
  `fee_payment` take an optional `algo_id`; with one algorithm in the fund it is implied, with
  several it is required (400 otherwise). Between sessions, booked cash is added to that
  account's carried equity, so a weekend deposit or one before the program's first session
  is not P&L. An algorithm can join from a date (`{algo_id, since}`; default inception) and
  cannot leave once cash is booked to it. Cash flows cannot be dated before inception or in
  the future; a redemption or distribution cannot exceed the account's value after the
  accrued performance fee at the previous close.
- **Same-day order**: redemptions and distributions first (at the previous close's figures),
  then contributions. A redemption of cash R crystallizes the fraction f = R / (capital -
  accrued fee) of the accrued performance fee, takes R + that fee from capital, and scales
  the HWM by (1 - f). A distribution is treated exactly like a redemption.
- **The manager's balance** (fees collected, rounding residuals) stays in the fund and takes
  its pro-rata share of the day's P&L until paid out with a `fee_payment` (no investor).
- **Management fee** accrues only while the investor's capital is positive (basis
  `committed` included: no fee before the first contribution).
- **Performance fee periods**: term `year_end_month` (default 3, the Indian financial year):
  annual periods end on the last day of that month, quarterly every third month from it.
  `hurdle_pct` applies per period to the HWM, as in the formula above. With `hwm: false` the
  HWM resets to capital at every period end. `POST .../crystallize` books an extra
  crystallization at the end of `period_end`.
- **Terms are dated**: `PATCH /api/fund/funds/{id}` with `terms` takes `terms_effective`
  (default today); the books before that day keep the old terms.
- **Called** = max(sum of calls, sum of contributions); uncalled = committed - called (not
  below 0).
- The books are rebuilt from what is stored on every read (cached until anything they depend
  on changes); nothing is locked at period end. A back-dated flow changes the books after it.

Additional endpoints (owner + step-up, audited): `GET /api/fund/funds/{id}` (fund + summary),
`DELETE /api/fund/transactions/{id}` (voids; the row stays, `voided: true` with
`?include_voided=1`), `DELETE /api/fund/investors/{id}/login` (removes portal access and
open invites). `GET /api/fund/transactions?fund_id&investor_id`.

Response shapes (fields beyond these may appear):
- `overview`: `{firm: {aum, investor_capital, committed, called, uncalled, contributed,
  investors, as_of, returns, net_returns, fees}, funds: [fund summary], algos: [{algo_id, name,
  fund_id, equity, last_session, returns}], alerts: [{level: warn|critical, kind:
  unexplained_balance_move|stale_nav|overdue_call|kyc_expiring|books, message, fund_id?,
  algo_id?, investor_id?, date?}]}`. `returns` (gross, NAV-based) and `net_returns` (investors'
  value after all fees, net of accrued performance fee) are `{day|mtd|ytd|itd: {return_pct,
  pnl}}`, time-weighted, calendar MTD/YTD. `fees`: `{management: {collected_itd,
  collected_mtd, collected_ytd}, performance: {accrued, collected_itd, collected_ytd},
  manager_balance, paid_out}` (management fee is collected daily; performance fee is
  "collected" when crystallized). An overdue call is one not met 14 days after its date; KYC
  alerts come from checklist items with an `expires` date within 30 days.
- fund summary (`GET /funds` → `{funds, defaults}`): `{id, name, status, inception, terms,
  algos, nav, as_of, investor_capital, manager_balance, investors, committed, called,
  uncalled, contributed, returns, net_returns, fees}`. Terms: `{mgmt_fee_pct, mgmt_fee_basis,
  perf_fee_pct, hurdle_pct, hwm, crystallization, year_end_month}`.
- `nav` rows also carry `investor_capital`, `manager_balance` and `session` (a session was
  recorded that day; false = carried forward). `net_return_pct` is the investors' aggregate.
- `fees` → `{funds: [{fund_id, name, terms, management, performance, manager_balance,
  paid_out, investors: [{investor_id, name, fee_exempt, mgmt_fee_itd,
  perf_fee_crystallized_itd, perf_fee_accrued, hwm}], crystallizations: [{date, investor_id,
  name, amount, reason: period_end|redemption|distribution|manual}]}]}`.
- investor (`GET /investors/{id}` → `{investor, accounts, commitments, transactions,
  statements, portal}`): `{id, name, type, status, fee_exempt, notes, contact, onboarding:
  [{key, label, status: pending|done|na, date, by, expires?}], onboarding_done}`. `contact` is
  an object of short text fields, sealed at rest, returned to the owner only (`null` for
  operators). PATCH `onboarding` takes `{key: {status, date?, expires?}}`; `by` is set to the
  owner. `portal`: `{active, username, last_login_ms, invite_pending_until_ms}`.
- account (investor `accounts`, and per investor in the control center): `{fund_id,
  fund_name, as_of, committed, called, uncalled, contributed, distributed (redemptions +
  distributions paid), redeemed, capital, current_value (capital - accrued performance fee),
  pnl (current_value + distributed - contributed), pnl_pct (time-weighted since inception,
  after fees), fees_paid: {management, performance}, perf_fee_accrued, hwm,
  share_of_fund_pct}`.
- `GET /api/investor/nav?fund_id` returns the investor's own capital account by day (never
  the fund's NAV): `{date, value, capital, contributions, redemptions, pnl, mgmt_fee,
  perf_fee_crystallized, perf_fee_accrued, hwm, return_pct, itd_return_pct}`; 404 for a fund
  the investor is not in. `transactions`: `{id, fund_id, fund_name, type, amount, date}` (no
  internal notes). `statements`: `{statements: [{period, url}]}`, newest first.
- `analytics` takes `rf` (annual, as a fraction: `0.065`) and `basis=gross|net` (net: firm and
  fund only). → `{scope, basis, from, to, metrics: {days, calendar_days, total_return, pnl,
  cagr, volatility, sharpe, sortino, calmar, max_drawdown, max_drawdown_peak,
  max_drawdown_trough, max_drawdown_duration_days, max_drawdown_duration_from,
  max_drawdown_duration_to, max_drawdown_recovered, win_rate, profit_factor, expectancy,
  expectancy_return, best_day, worst_day}, daily: [{date, return, pnl, value}], monthly:
  [{month, return, pnl}], rolling_30d: [{date, return, volatility}], correlation: {algos,
  matrix}, attribution: [{algo_id, name, pnl, share}]}`. Returns here are fractions
  (`0.012` = 1.2 %). Statistics run over trading days (calendar days without a session fold
  into the next one), annualised by 252; CAGR by calendar days / 365, and only over a year or more of history (blank before, with Calmar); win rate, profit factor
  and expectancy are per trading day with a non-zero P&L. Algorithm scope uses the
  algorithm's own equity (and the cash booked to its account when it is in a fund).
- Investor sign-in: `POST /api/investor/login` → `{token, expires_in, investor: {id, name}}`.
  Sessions last 30 minutes (no renewal); `logout` ends all of that investor's sessions. Each
  TOTP code is accepted once. Wrong answers: 401; lockout: 429. Activation errors: 400.
- Statement PDF: per investor and month, one section per fund: opening value, contributions,
  redemptions paid, gross P&L, management fee, performance fee crystallized, closing value
  (capital), then accrued performance fee, net value, period and since-inception returns
  (time-weighted, after fees) and HWM. A month in progress is marked as such.
- Local site check (`backend/scripts/site_check_server.py`): a demo fund, three demo
  investors (one the fee-exempt house) and a demo investor login; the demo credentials are
  in that script's docstring (made up, local throwaway server only).

## Legal note

Managing other people's money for a fee in India is regulated (SEBI: Portfolio Management
Services, Alternative Investment Funds Category III, investment advisers), with minimum
ticket sizes, registration, disclosure and advertising rules. This software keeps the books;
it does not make the structure lawful. Take the vehicle, the fee terms, the documents and any
performance shown to prospects through a SEBI-registered structure and a lawyer before
accepting outside capital.
