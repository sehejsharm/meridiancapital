# Architecture

The current shape of the system, route by route and table by table. No figures, hosts or
credentials here: the repository is public. Fund accounting has its own contract
(`docs/FUND_ACCOUNTING.md`); deployment and operations are in `docs/DEPLOYMENT.md` and
`docs/RUNBOOK.md`; the plan is `docs/ROADMAP.md`.

The constraint everything follows from: **an algorithm holds real positions, so the process
that trades must be the thing least likely to be disturbed.** The dashboard, the API and
their deploys can all fail without touching it.

```
 browser ──HTTPS──▶ Vercel: Next.js 16 dashboard (frontend/)
    │                  ├─ proxy.ts           the doors: sealed desk / partner cookies
    │                  ├─ /api/proxy/*       desk relay ─┐   signs each call with
    │                  ├─ /api/investor-proxy/* partner relay (GET allow-list) ─┤ MERIDIAN_RELAY_SECRET
    │                  └─ /api/session*, /api/investor/session*, /api/ws-ticket ┘
    │                                                     │
    └──WSS (ticket)──────────────────────────────┐        ▼
                                                 ▼   Oracle Always Free VM (backend/)
                                Caddy (TLS) ─┬▶ meridian-api :8080 (uvicorn, FastAPI)
                                             │   ├─ relay lock (403 to anything unsigned)
                                             │   ├─ read queue (4 reads at once; actions never queue)
                                             │   ├─ Fleet: one Supervisor per algorithm ──spawns──▶ program / engine (detached)
                                             │   ├─ Scheduler (level-triggered start/stop)
                                             │   ├─ Upkeep (heartbeat, close check, weekly, retention)
                                             │   └─ StatusPublisher (the status → kv feed:status, for the feed)
                                             └▶ meridian-feed :8081 (/ws/live only; the API's copy if down)
                                                 └─ Hub (one DB reader → N WebSockets)
                                                          │
                                         SQLite (WAL) /var/lib/meridian — the bus and the record
```

Each thread keeps one SQLite connection per database and reuses it (`Database.conn()` in
`shared/db.py`): a fresh connection reads the whole schema on its first query, which cost about
0.13 ms a call against 0.002 ms for a small query, and two thirds of the API's CPU under load. A
block that raised, or left a transaction or a statement open, gets a clean connection next time;
a block opened inside another gets one of its own.

Both processes collect once after startup and then freeze what is left (`app/gc_tuning.py`):
Python's cycle collector stops the process while it works, and a full pass over everything the API
held paused it for 65–76 ms under load; with startup's objects frozen it takes about 10 ms.
`MERIDIAN_GC_FREEZE=0` turns it off (the test suite does, because it starts the app hundreds of times).
Every five minutes both collect what only reference cycles still hold and hand the freed memory back
(about 20–30 ms): the collector of Python 3.14.0–3.14.4, which Ubuntu 26.04 has, lets the closed
connections of the live feed pile up. Each open dashboard has a compressor of about 32 KB
(`app/ws_compress.py`) instead of uvicorn's 256 KB. Before both, the feed grew by about 1 GB a day
in a long run with 30 connections a minute.

The journal (`events`) reaches about a million lines a year (365 days are kept), so reads of it must not
grow with it. Measured on a year of data (20 Dec 2026), three traps, each now avoided in `shared/db.py`:
a text search (`LIKE '%…%'`) walks every line when nothing matches, so a repeated one reads only the
lines since its last call (`newest_event_containing`, and `events_containing` for Reports' SLIPPAGE and
ENTER BUY lines, whose ids it remembers); a filter on one algorithm with a date range must
be read from the ts index (`+algo_id` steers the planner, which otherwise walks all of the algorithm's
lines); and a long period's newest lines are read newest first, not by sorting the whole period. A
polled endpoint should not recompute all-time figures it does not show (`/api/trades?summary=false`).

## Frontend (`frontend/`)

Next.js 16 App Router (read `node_modules/next/dist/docs/` before relying on an API; see
`frontend/AGENTS.md`), React 19, Tailwind 3, `lightweight-charts`. Every page is a client
component that fetches through a relay; the server never renders account data into HTML.

### Doors, cookies and relays

| Piece | What it does |
|---|---|
| `proxy.ts` (Next "proxy", formerly middleware) | Public paths (`lib/publicPaths.ts`: `/`, `/investor` exactly; `/login`, `/offline`, `/sw.js`, `/investor/login`, `/investor/activate`, `/api/session*`, `/api/investor/session*`) pass; most of them never reach it (its `matcher` leaves them out, so they do not wait for it to start; `tests/proxyMatcher.test.ts`). `/investor/portal` and `/api/investor-proxy/*` open only with the **partner** cookie; everything else only with the **desk** cookie. A failed check drops the cookie and redirects (pages) or answers 401 (API). |
| Desk cookie | `meridian_session` (`__Host-meridian_session` on Vercel): the control plane's JWT sealed with AES-256-GCM under a key derived (HKDF) from `MERIDIAN_SESSION_SECRET`, else `MERIDIAN_RELAY_SECRET` (`lib/session-cookie.ts`). httpOnly, SameSite=Lax. |
| Partner cookie | `meridian_investor` (`__Host-` on Vercel): the partner's token, sealed under its **own** derived key, so neither cookie opens the other's door. httpOnly, SameSite=Strict, browser-session only. |
| Device cookie | `meridian_device`: a random secret identifying the browser to the device-approval list (400 days). |
| Tab markers | sessionStorage `meridian_tab_signed_in` (desk, `lib/awayGuard.ts`) and `meridian_investor_tab` + `meridian_investor_signed_at` (partner, `lib/investor/guard.ts`). A tab that did not sign in itself, or was hidden 30 s or more, signs out; partner sessions are also capped at 30 min. |
| `/api/proxy/[...path]` | Desk relay. Forwards only `/api/*` paths with `Authorization: Bearer <token>` and the relay signature `X-Meridian-Relay: v1.<ts>.<HMAC>` (`lib/server-api.ts`). Writes must come from the desk's own pages (Sec-Fetch-Site / Origin, `lib/request-guard.ts`). Polled reads time out fast; downloads and slow reads get two minutes; actions are never cut short. A 401 clears the cookie. ETag/304 for polls (`lib/etagCache.ts`). Its connection to the VM is kept for a minute (`Keep-Alive` from Caddy on HTTP/1.1), so a click does not pay for a new one; one that has died without a word costs a read nothing but another try, and is found out before an action is sent (`lib/steadyFetch.ts`). |
| `/api/investor-proxy/[...path]` | Partner relay. GET only (405 otherwise) and only the allow-listed reads (`lib/investor/relayPolicy.ts`): `/api/investor/{me,accounts,nav,transactions,statements,statements/<period>.pdf,updates}`. Off-list paths answer 404. |
| `/api/session` (+ `/passkey`, `/claim`) | Desk sign-in (password, passkey, device-claim code) → sets the sealed cookie; DELETE signs out. |
| `/api/investor/session` (+ `/activate`, `/confirm`) | Partner sign-in (username + password + TOTP), activation with an invite code and authenticator enrolment; DELETE signs out on the server too. |
| `/api/ws-ticket` | Exchanges the desk session for a one-minute WebSocket ticket (`/api/auth/ws-ticket`). |

Step-up: code, real money and risk-setting writes need the owner's password within five
minutes; the client asks for it on the specific 403 and retries once (`lib/stepUp.ts`).
Presentation mode (`lib/presentation.ts`) hides figures for screen sharing and is written
to the audit log (`/api/audit/presentation`).

### Live data

`lib/useLive.ts` / `lib/LiveContext.tsx`: the desk layout opens
`wss://<api>/ws/live?ticket=…` directly (Vercel cannot hold a socket). Caddy sends it to the
**feed process** (`meridian-feed`, `app/feed_main.py`), so a busy API never slows the feed: when
the API served the feed itself a flood of reads slowed the heartbeat to 2–5 s. The API publishes
the system status to the database once a second (`app/feed.py`); the feed process reads it, with
snapshots and events, and pushes the latest snapshot (`rev`) and new events (`id > last_seen`).
It asks SQLite whether anything was committed (`PRAGMA data_version`, microseconds, no lock) when the
kernel reports a write to the database's log (`app/file_watch.py`, inotify), and reads only when something
was, or once a second regardless; with no dashboard connected it sleeps until one connects. The program
follower hears of a running program's writes the same way: a status is read when it is written, a trade
booked when its row is finished and a printed line filed when it is printed (ten times a second at most, the
trade before its line: the dashboard re-reads the trade list when the line arrives). A report is only a hint:
both still look four times a second, everything is still read in the 2-second round, and where the kernel
cannot be asked they look every 20 ms, as they did before. With no program running the follower wakes only
for its 2-second round, which finds a program that has just started. The live figures and the feed's status
are replaced every few seconds, so saving them does not wait for the disk (`kv_set(…, wait_for_disk=False)`);
every record (trades, journal, equity samples, settings) does.

Measured 22 Dec 2026 in a simulated session (the real supervisor, follower and feed, a stand-in program, one
dashboard, a year of data), before and after: a figure from the program's file to the dashboard's socket,
22 ms to 4 ms (median); a printed line, up to 2 s to 4 ms; a booked trade, up to 2 s to 25 ms; CPU of the API
and the feed together, 2.0 s to 0.9 s a minute.

A status older than 30 s (the API down) is never passed off as current: the feed closes its sockets and refuses new
ones, and the dashboard reads the API directly. With the feed process down, Caddy uses the
API's own copy of `/ws/live`. If the socket fails, the client
falls back to polling `/snapshot` and `/events?limit=80` and says so in the header. Polls
pause when the tab is hidden (`lib/pollWhileVisible.ts`, `components/PauseWhenHidden.tsx`).
A service worker (`/sw.js`) keeps only static assets and `/offline`; with no network a page
becomes the offline page with the last saved figures marked old. Web Push
(`/api/push/*`) delivers alerts to a phone's lock screen.

### Routes

API paths below are the control plane's, without the `/api` prefix (the relay adds it).
"Desk shell" = the `(desk)` layout: `AppShell`, live context (`/snapshot`, `/events`,
WebSocket), `SessionGuard`, crash and staleness banners, emergency stop (`/control/nuke`),
alert acknowledgement (`/reliability/ack`), command palette with keyboard shortcuts (`g` then a letter, `?` for the
list; role-aware, navigation only: `lib/shortcuts.ts`, `lib/commands.ts`), the alert badge (`alerts/count`).

| Route | Audience | Purpose | Data sources (beyond the shell) |
|---|---|---|---|
| `/` | public | Welcome: two doors (desk, partners) | none (links to `/login?next=/operator`, `/login?next=/management`, `/investor`) |
| `/investor` | public | Partners' landing | none |
| `/investor/login` | public | Partner sign-in | `POST /api/investor/session` (dashboard route) |
| `/investor/activate` | public | Invite code → username, password, authenticator | `/api/investor/session/activate`, `/confirm` |
| `/investor/portal` | partner | Capital accounts, value chart, monthly heatmap, transactions, statements (PDF), letters | partner relay: `investor/me`, `accounts`, `nav?fund_id=`, `transactions`, `statements`, `statements/<period>.pdf`, `updates` |
| `/login` | public | Desk sign-in: password, passkey, device approval | `/api/session`, `/api/session/passkey`, `/api/session/claim` |
| `/operator` | desk | Operator home (the `(entry)` group): pick an algorithm, register one | `algos`, `algos/<id>`, `POST algos`, `PATCH algos/<id>`, `auth/verify` |
| `/admin` | desk (owner for writes) | Operators: add, rename, password, disable | `operators`, `PATCH operators/me`, `POST operators`, `operators/me/password`, `algos` |
| `/management` | desk (owner for writes) | Fund control center overview | `fund/overview`, `status`, `health/detail`, `ticker`, `algos` |
| `/management/funds` | desk | Funds list, create fund | `fund/funds`, `POST fund/funds` |
| `/management/funds/[id]` | desk | One fund: terms, NAV, fees, linked algorithms, crystallize, CSV | `fund/funds/<id>`, `fund/funds/<id>/nav`, `fund/fees?fund_id=`, `POST/DELETE fund/funds/<id>/algos[/<algo>]`, `POST fund/funds/<id>/crystallize`, `PATCH fund/funds/<id>` |
| `/management/investors` | desk | Investors list, create investor | `fund/investors`, `fund/funds`, `POST fund/investors` |
| `/management/investors/[id]` | desk | One investor: onboarding checklist, commitments, transactions (void), invite, remove access, statements | `fund/investors/<id>`, `fund/transactions?investor_id=`, `POST fund/investors/<id>/commitments`, `POST fund/investors/<id>/invite`, `DELETE fund/investors/<id>/login`, `POST fund/transactions`, `DELETE fund/transactions/<id>`, `fund/investors/<id>/statement?period=` (PDF) |
| `/management/reports` | desk | Fund reports and CSV exports | `fund/funds`, `fund/investors`, `fund/funds/<id>/nav`, `fund/fees?fund_id=` |
| `/management/updates` | desk | Investor letters | `fund/updates`, `POST fund/updates`, `fund/funds` |
| `/management/analytics` | desk | Firm / fund / algorithm performance analytics | `fund/analytics?scope=&from=&to=&rf=&basis=`, `fund/funds`, `algos` |
| `/desk` | desk | The deck: algorithm cards, NIFTY chart, chain, flow, liquidity, health, news | `algos`, `equity?limit=600&daily=0`, `trades?limit=80`, `market/{nifty,chain,flow,expiry-outlook}`, `tuning/programs`, `health/detail`, `news`, `ticker`, `POST algos/<id>/<start|stop|…>` |
| `/metrics` | desk | Performance vs NIFTY, market metrics | `desk/metrics` |
| `/algos` | desk | Algorithms: upload, gate report, delete | `algos`, `algos/gate-catalogue`, `POST algos`, `DELETE algos/<id>` |
| `/algos/[id]` | desk | One algorithm: versions, diff, activate, mode, start/stop/switch, shadow | `algos/<id>`, `algos/<id>/versions/<v>`, `algos/<id>/diff`, `algos/<id>/shadow`, `POST algos/<id>/{activate,mode,start,stop,switch,shadow}` |
| `/trades` | desk | Blotter with metrics headline and reconciliation status; filters (result, money, tag, reviewed, dates), saved views, notes/tags/review on closed trades | `trades?limit=500` (carries the reconciliation summary), `equity`, `trade-reviews`, `views?page=blotter`, `POST trades/<id>/review` |
| `/trades/[id]` | desk | One trade: stored price path (chart loaded lazily), Greeks, exit plan, note/tags/post-trade review | `trades/<id>/detail`, `trades/<id>/path`, `trades/<id>/review` (GET/POST) |
| `/reports` | desk | Reports from inception by default, the selected period and since-inception side by side, reconciliation status; tear sheet; tax P&L (CSV/PDF) | `reports?…`, `tearsheet?…`, `tax?year=`, `algos` (+ `.csv`/`.pdf` downloads) |
| `/analytics` | desk | Research: execution, rules, expectation; backtest import (preview/dry run, owner + step-up) and live vs backtest by day | `research`, `research/execution`, `research/rules`, `research/expectation` (GET/POST), `backtests`, `POST backtests`, `backtests/<id>/compare`, `trades?limit=1000`, `tuning/programs` |
| `/journal` | desk | Event log, filters, download | `logs?…` (+ `logs.csv`, `logs.txt`), `algos` |
| `/replay` | desk | A past session replayed, with stored trade paths | `replay?day=`, `trades/<id>/path` |
| `/reliability` | desk | Uptime, crash loops, alerts, host, after-close check, reconciliation, push | `reliability?days=` (carries the reconciliation summary), `reliability/{alerts,host}`, `POST reliability/{ack,alerts/test,close-check/run}`, `push`, `POST push/{subscribe,unsubscribe,test}` |
| `/strategy` | desk | Strategy settings as the program runs them, tuning | `tuning`, `tuning/programs`, `POST tuning`, `POST tuning/reset`, `trades?limit=200` |
| `/controls` | desk | Kill switches, schedule, holidays, special sessions, exit settings, devices | `control/{halt,resume,flatten,sell-now,nuke,schedule,engine/stop,engine/restart}`, `control/holidays`, `control/special-sessions`, `control/exit-settings?algo_id=`, `auth/devices` (+ approve/deny/delete), `auth/sessions/revoke-all`, `POST algos/<id>/start` |
| `/today` | desk | Phone-first view of today | `market/expiry-outlook` (+ shell) |
| `/alerts` | desk | Alert centre: crashes, server and backups, journal errors, after-close reconciliation; acknowledge with a note (a note only: never silences a kill switch) | `alerts?days=&source=&level=&state=`, `POST alerts/ack` |
| `/plan` | desk | Pre-market checklist (per day, who ticked) and week-ahead planner (holidays, special sessions, expiries, notes); read-only with respect to trading | `premarket?day=`, `POST premarket/tick`, `planner/week?start=`, `POST planner/notes` |
| `/offline` | public | Shown by the service worker with no network | localStorage figures only |

Unit tests (`frontend/tests`, `node --test`) cover the pure libs; the end-to-end suite
(`frontend/e2e`, Playwright) opens every route above at 1280/820/390 px with console, axe and
visual checks plus the security headers (`frontend/e2e/README.md`); `scripts/site-check.cjs`
is the older all-pages check (sideways scroll, service worker, push, offline). Three more scripts run against the
same throwaway API, in CI too: `contract-check.cjs` asks for every answer the dashboard reads and has the compiler set
it against the type it is read as, `controls-flow.cjs` presses every button that halts, sells or stops, and
`portal-flow.cjs` goes from the control center to what the partner sees.

### Security headers (`next.config.mjs`)

CSP `default-src 'self'` with `script-src 'self' 'unsafe-inline'` (no nonces, to keep pages
static), `connect-src` limited to the site and the API's socket origin, `frame-ancestors
'none'`, `object-src 'none'`, `base-uri 'none'`; `X-Frame-Options: DENY`, `nosniff`,
`Referrer-Policy: no-referrer`, COOP/CORP same-origin, a restrictive `Permissions-Policy`,
`X-Robots-Tag: noindex`. HSTS (two years, subdomains) and `upgrade-insecure-requests` only
on Vercel (`VERCEL=1`). The API sets its own (`default-src 'none'; frame-ancestors 'none'`,
`no-store`).

## Backend (`backend/`)

FastAPI under uvicorn, one systemd unit (`meridian-api.service`, `KillMode=process`), behind
Caddy for TLS. Python 3.11.

### Request path

Steps 1 and 3, the rate limits, the read queue and the access log are one class (`RequestPath` in
`app/main.py`). Do not add `@app.middleware("http")`: each one starts a task and a message channel of
its own for every request (five of them were more than half of a small request's cost).

1. **Relay lock** (`app/main.py`): every path except `/health` needs a valid
   `X-Meridian-Relay` HMAC of the shared secret; without `MERIDIAN_RELAY_SECRET` it fails
   closed (403) while the scheduler keeps running.
2. **Auth** (`app/security.py`, `app/deps.py`): desk JWTs (operators, PBKDF2 passwords,
   lockout, device approval `app/devices.py`, passkeys `app/passkeys.py`, step-up for owner
   writes); investor tokens with scope `investor` (`app/fund/investors.py`); one-minute WS
   tickets.
3. **Security headers** and ETag/304 on the way out; slow requests logged.

### Routers (`app/routers/`)

| Router | Prefix | Endpoints |
|---|---|---|
| `auth` | `/api/auth` | login, device/claim, renew, me, verify, ws-ticket, logout, sessions/revoke-all, devices (list/approve/deny/delete), passkeys (available, register, authenticate, list, delete) |
| `operators` | `/api/operators` | list, add, `me` (rename, password), per-operator password/disable/enable/delete |
| `data` | `/api` | status, snapshot, trades, events, equity, reports/eod, runs, commands, audit, audit/presentation, replay |
| `desk` | `/api` | health/detail, news, ticker, market/{nifty,chain,flow,expiry-outlook}, desk/{metrics,early-signs}, reports(.csv/.pdf), tax(.csv/.pdf), tearsheet(.pdf), logs(.csv/.txt), research (execution, rules, expectation, ticks.csv, candles.csv), trades/<id>/detail |
| `control` | `/api/control` | engine start/stop/restart, mode, halt, resume, flatten, sell-now, reload-scrip, schedule, holidays, special-sessions, nuke, exit-settings (get/set/reset) |
| `algos` | `/api/algos` | list, upload, gate-catalogue, get, versions, patch, diff, activate, mode, start, switch, stop, delete, shadow |
| `tuning` | `/api/tuning` | get, programs, set, reset |
| `reliability` | `/api/reliability` | summary, ack, alerts (+ test), host, close-check (+ run) |
| `desk_tools` | `/api` | views (list, save, delete), trade-reviews, trades/<id>/review (GET/POST), alerts (+ count, ack), premarket (+ tick), planner/week, planner/notes. Annotations only; every write audited |
| `push` | `/api/push` | status, subscribe, unsubscribe, remove, test |
| `fund` | `/api/fund` | overview, funds (CRUD, algos link/unlink, nav, crystallize), fees, investors (CRUD, commitments, invite, login removal, statement PDF), transactions (list/add/void), updates, analytics |
| `investor` | `/api/investor` | activate (+ confirm), login, logout, me, accounts, nav, transactions, statements (+ PDF), updates |
| `history` | `/api` | trades/<id>/path, trades/paths/coverage, marketdata/providers, backtests (list, get, compare, import, delete) |
| `ws` | `/ws/live` | the live WebSocket (ticket in the query string); the fallback copy: `meridian-feed` serves it first |

### Modules

- **Process control** (never touched by UI work): `fleet.py` (one `Supervisor` per
  algorithm, isolation by `algo_id`), `supervisor.py` (spawn detached, adopt by pidfile and
  `/proc/<pid>/cmdline`), `scheduler.py` (level-triggered: arms an algorithm on start, brings
  it up at the open and down after the close; a mid-session stop disarms it for the day, over
  an API restart too; one that ended with an error is started again, five times a session at
  most), `programs.py` (standalone programs run as written, paper/live flag passed in; one live
  process at most), `program_control.py` (the control file: `entries: halt`,
  one-shot `exit_now`), `child_env.py`, `paper_first.py` (paper sessions before live),
  `special_sessions.py`, `shared/market_calendar.py`, `shared/nse_holidays.py`.
- **The programs' line to Angel** (`angel_line/`, loaded into a program by its own Python because `child_env.py` puts the
  folder on its path): `sitecustomize.py`, `meridian_angel.py`. It changes one thing, the transport the `requests`
  package picks for Angel's address. Reads share a connection (unused for 30 s or 60 s old: replaced; closed by Angel
  under a read: the read goes once more on a new one; dead: given up after 1.5 s, not 7). A program tries it out
  with its second read: if that goes wrong, every read has a new one until its next start. Later, two in a row gone wrong
  or one without an answer mean ten minutes of that, then twenty, then forty. Everything else, orders and logins first, has a
  new connection each and is sent once. Timed at a stand-in for Angel 2 ms away, with the template's order handling
  and no time for Angel's own thinking (31 December 2026):

  | From … until … reaches Angel | As the library does it | With it |
  |---|---|---|
  | the last price read, the BUY | 25 ms; at a quarter of a processor 85 ms | 11 ms; 11 ms |
  | the BUY, its stop order | 50 ms; 115 ms | 15 ms; 16 ms |
  | the first request of a sale, the SELL | 341 ms; 973 ms | 130 ms; 272 ms |
- **Reading programs**: `program_output.py` (output → journal), `program_status.py`
  (status file → snapshot), `program_trades.py` (trade log → blotter), `program_config.py`
  and `exit_rules.py`/`exit_settings.py` (what the program actually runs),
  `session_close.py`.
- **Money and records**: `ledger.py` (every real-money figure reconciled to Angel's
  ledger), `close_check.py` (after-close flatness and fill match), `angel_after_close.py`
  (read-only Angel queries in their own process), `shadow.py` (live vs paper),
  `reports.py`, `tax.py`, `tearsheet.py`, `quarterly.py`, `weekly.py`, `pdf.py`,
  `desk_metrics.py`, `trade_greeks.py`, `research.py` (per-trade price path recorder),
  `replay.py`, `chain_flow.py` (minute snapshots of the chain), `market.py`, `feeds.py`
  (news, ticker), `metrics_core.py` (the one definition of every performance figure: desk
  metrics, Blotter headline, reports, tear sheet, weekly, quarterly, fund analytics),
  `trade_paths.py` (each trade's path stored on close, backfilled), `backtests.py`
  (imported backtests and live-vs-backtest by day), `marketdata/` (one provider chain:
  program feed → recorded bars → vendor slot → Yahoo if enabled).
- **Fund accounting** (`app/fund/`): `models.py`, `nav.py`, `accounting.py`, `fees.py`,
  `analytics.py`, `statements.py`, `views.py`, `investors.py` (contract:
  `docs/FUND_ACCOUNTING.md`).
- **Safety and hygiene**: `algo_store.py` + `crypto_store.py` (sources encrypted at rest with
  `MERIDIAN_DATA_KEY`), `code_redact.py`, `log_redact.py` and `known_secrets.py` (credential-shaped lines blanked
  for display), `audit.py`, `retention.py` (journal lines older than a year archived then
  removed), `reliability.py`, `health.py`, `notify.py` (Telegram), `webpush.py`,
  `trade_watch.py` (is an open trade being looked after?), `early_signs.py` (the risk register's
  early signs), `server_address.py` (the address Angel knows, checked before the open),
  `backups.py`, `upkeep.py` (outside heartbeat, close check, early signs, server address, weekly
  summary, retention, machine warnings), `telemetry.py` and `shared/db_watch.py` (access log, service
  levels, and the database statements each request ran: `docs/RUNBOOK.md` section 17), `late.py` (records
  the database would not take, written when it does), `room.py` (disk space held back for a full disk),
  `last_run.py` (how the service ended the last time, said when it is back),
  `build.py`, `hub.py`, `config.py`.
- **Built-in engine** (`engine/`, retired by default via `MERIDIAN_BUILTIN_RETIRED`):
  `runner.py`, `strategy.py`, `config.py`, `broker.py` (Angel SmartAPI, shared rate budget
  `shared/ratelimit.py`), `gate.py` + `gate_runner.py` (acceptance gate, run in a
  resource-limited process), `sandbox.py` (static screening of uploads), `market_feed.py`,
  `telemetry.py`, `state.py`, `greeks.py`, `clock.py`.

### SQLite tables (`shared/db.py`, `app/fund/models.py`)

WAL mode; the program/engine processes write snapshots, events, trades and equity; the API
writes commands, configuration and the fund books. Every algorithm-scoped row carries
`algo_id`.

| Area | Tables |
|---|---|
| Algorithms | `algos`, `algo_versions` (encrypted `source`), `algo_version_changes`, `algo_meta`, `engine_runs` |
| Trading record | `trades`, `equity_samples`, `events` (the journal), `position_ticks` (ticks while a position is open), `trade_paths` (each closed trade's stored path), `chain_minutes`, `backtests`, `commands`, `rate_ledger`, `kv` (snapshot, chain, settings) |
| Calendar | `holidays`; special sessions (Muhurat) are a `kv` entry (`app/special_sessions.py`) |
| People and access | `operators`, `devices`, `operator_device_claims`, `passkeys`, `audit_log` |
| Desk annotations (additive, created on first use: `app/desk_tables.py`) | `saved_views`, `trade_reviews`, `trade_review_history`, `alert_acks`, `premarket_checks`, `planner_notes` |
| Fund books | `fund_funds`, `fund_terms`, `fund_algos`, `fund_investors`, `fund_commitments`, `fund_transactions`, `fund_crystallizations`, `fund_updates`, `fund_invites`, `fund_logins` |

### The program / supervisor model

The real-money trader is an operator-uploaded Python **program** stored in
`algo_versions.source` (not in this repository). The API runs it exactly as written as a
detached process (`start_new_session=True`), so an API restart or redeploy never kills a
process holding a position; a new API **adopts** running processes by pidfile after checking
`/proc/<pid>/cmdline`. Programs read no command queue: SIGINT makes them sell and exit. It is
sent once per process: a second Stop, an Emergency stop or the session's end waits for the stop in
hand (remembered over an API restart), because a second interrupt would land inside the sale and
leave the trade open with no stop at the broker. Starts are taken one at a time, so two at once
cannot put two copies, or two algorithms on real money, on one account. From v13 a control file carries "halt new entries" and a one-shot "sell now". The desk can
interrupt a program but cannot square off for it. Real money and paper run side by side,
same code path, different flag. A change to a program is delivered as a file for the owner
to upload and must pass its self-test, money harness and backtest equivalence.

The desk asks Angel nothing while a program runs: a second login would end the program's. So
`trade_watch.py` watches an open trade through what the program writes (status, journal lines,
trade log) and says when it has lost its program, its price, its stop at the exchange, its login
or its place in the program's record (`docs/RUNBOOK.md`, section 18). It only reads. What a program
notices itself (`notify.py`, `RULES`) and what the desk sees of the same trouble are one alert.

Failure modes:

| What fails | What happens |
|---|---|
| API crashes or redeploys | Programs keep trading; systemd restarts the API (2 s after a crash), which re-adopts them and files what they printed meanwhile. Caddy holds the desk's reads until it answers, up to 8 s, so a page only updates a little late; an action fails at once and says so, because two held back together could arrive in the wrong order. An end nobody ordered, or any during a session, is on the phone, in the journal and on the Deck's health card (`last_run.py`). |
| A program ends with an error | On the phone at once, with the reason. The scheduler starts it again after 30 s (it looks every 15 s), at most 5 times a session, then waits for a person, which is on the phone too. If it comes back without the trade it held, TRADE FORGOTTEN is raised. With `MERIDIAN_RESTART_AFTER_CRASH=0` it is not started again: it stays down, the next mornings too, until somebody looks in Angel and presses Start. An API restart forgets how it ended: during the session what is armed is then started at once. |
| A program ends while the API is down, or after the API had been restarted | On the phone, "reason unknown", with its last output: only the API that started it learns its exit code. Its run gets its end all the same, so the uptime and the paper-session count stay true. Armed and in the session, it is started again at once. |
| An armed program is down for any other reason (its start is refused) | On the phone within a minute of the open, once a day, with the reason. |
| VM reboots | Programs end without selling; an open trade is left to its stop at the exchange. systemd starts the API, which says what was open; the scheduler starts armed algorithms if inside the window. During a session "THE SERVER RESTARTED" is on the phone (`last_run.py`). |
| Relay secret missing | API answers only `/health`; trading and the scheduler unaffected. |
| WebSocket fails | Dashboard falls back to polling and shows it. |
| Feed process down | Caddy serves the live feed from the API instead; systemd restarts it. |
| A browser stops taking the live feed (a phone in a tunnel) | The others wait for it 0.1 s, once. It is sent what it missed, in order; after 5 s without taking a message, or 100 messages behind, it is dropped and connects again by itself (`hub.py`). |
| API swamped with reads | Reads queue (4 at once; 503 after 15 s), the period report and its downloads and Analytics' two trade reports one at a time, so that they never take every place and do not work on the same trades side by side; actions start at once; the feed is unaffected. |
| The database cannot be written (disk full, or something holds it) | A stop, halt or flatten goes out first; its journal and audit lines wait in memory and are written, with their time, when they can be (`late.py`). Starts and every other change are refused with a 503. Every loop goes on and catches up. An alert goes to the phone without the journal. |
| The API dies, or a save fails, in the middle of a change | Writes that belong together are one save (`Database.tx()` in `shared/db.py`): all of them or none. A change to the partner books includes its line in the audit log, so an entry that was refused is not on the books and can be entered again. An action whose answer never reaches the browser may have been done, and the page says so (`lib/lostAnswer.ts`): look first, except for a stop, which can always be pressed again. |
| A row in a program's trade log is cut off, or holds something that is not a time or a number | That row only is left out, or shown without the figure, and the journal says once which line it is (`program_trades.py`). |
| A program's status file holds something that is not what the format says | That box stays empty and the rest is shown. An account value that is not a number is not recorded, and a position that cannot be read is never shown as flat (`program_status.py`). |
| A program prints what it logs in with, or crashes in a login | The raw file on the server keeps it. What leaves that file (the journal, a phone, the last lines on Controls, the live screen) is blanked first: by name, by shape, and by the exact values in the program's source and the server's settings (`known_secrets.py`) |
| Part of the database file is damaged | The same: stops, halt and flatten go out, whichever table it is, and the phone is told at once (`shared/db.py` `Damaged`). With the settings table itself damaged nobody can be let in; the runbook's section 1 says how to stop a program on the server. An API that cannot start on it says that on the phone too. `deploy/restore.sh` puts a backup back. |
| The disk fills up | 512 MB held back for it are released and an alert is sent (`room.py`). |
| An alert channel, or the server's own connection, is down | What it did not take waits and is sent again until it does: after 5 s, then ever later, at least every minute (`outbox.py`). The other channels do not wait for it. Given up after 6 hours, or when it is refused three times, and then in the journal. |
| An outside source hangs (news, the public index series) | Its panel waits or shows the last good figures; it holds no place in the queue of reads, and nobody else waits for it. |
| A program prints faster than the journal takes lines | Orders, trades, warnings and errors are kept, plain lines left out and counted; what has been read of its output file is given back to the disk. |
| Dashboard offline | Trading unaffected; it never depends on the dashboard. |

## Deploy and operations (`backend/deploy/`)

| Script / unit | Role |
|---|---|
| `install.sh` | Idempotent provisioning and update (`git pull && sudo bash backend/deploy/install.sh`); never rewrites values in `/etc/meridian/meridian.env`; refuses inside market hours or while an algorithm runs unless `--force` (`market-hours.sh`). |
| `market-hours.sh` | `update_blocked_reason`: a running algorithm, or a weekday 09:00–15:30 IST that is not an NSE holiday. |
| `env.sh` | `load_settings`: reads `/etc/meridian/meridian.env` as data, as systemd does, for the scripts here. |
| `configure.sh` | Owner-only settings: outside heartbeat, Telegram alerts, off-VM backup target and passphrase. |
| `backup.sh` + `meridian-backup.{service,timer}`, `meridian-backup-hourly.{service,timer}` | Nightly (22:30 IST) and hourly (09:00–16:00 IST, weekdays) consistent SQLite copy, kept on disk and sent off the machine when configured. |
| `gently.py` | How `backup.sh` writes: 256 KB at a time, each confirmed by the disk, which then rests for twice as long. In one go, a year of data held up every other write on the VM, the trading program's included, for up to 7.7 s each hour (2.4 ms now). Anything new that writes a lot during the session should go through it. |
| `apt-daily.timer.conf`, `apt-daily-upgrade.timer.conf` | Ubuntu's own daily updates, moved from 11:30–12:30 IST to just after midnight. Snaps, which looked four times a day at any hour, follow at 01:30–02:30 IST (a line in `install.sh`). |
| `meridian-sysctl.conf` | How much unwritten data the machine may hold in memory: 8 MB, not a fifth of it. One large write by any other program (900 MB on a 48 MB/s disk) stopped every other save on the VM, the trading program's included, for 19.5 s; now 0.35 s at worst. |
| `restore-test.sh` + `meridian-restore-test.{service,timer}` | Monthly restore of the newest backup into a scratch folder, opened and checked. |
| `migrate.sh` | Move to a new VM: export/import database, programs, state, credentials. |
| `devices.sh`, `diagnose.sh`, `server_check.py` | Device approvals from the VM; a performance report; a report on the server itself (read-only, safe to pass on). |
| `backend/scripts/purge_test_records.py` | One-off: removes the UAT test fund and investor (dry run by default; backup, rehearsal on a copy, one transaction, audit entry). |
| `meridian-api.service`, `Caddyfile`, `meridian.env.example` | The unit (hardened, `KillMode=process`), TLS proxy, the environment template (no values). |

The dashboard deploys from `main` on Vercel (`test` builds previews). CI
(`.github/workflows/ci.yml`): backend ruff + pytest + pip-audit; frontend tsc + unit tests +
build + npm audit; the acceptance gate on the reference strategy; the all-pages site check;
the end-to-end suite.
