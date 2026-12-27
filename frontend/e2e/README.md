# End-to-end suite

Playwright against a local production build and the throwaway check API
(`backend/scripts/site_check_server.py`: made-up data, no broker, public demo
credentials). Never point it at a real deployment.

| File | What it checks |
|---|---|
| `routes.spec.ts` | Every route (`support.ts` `ROUTES`) at 1280, 820 and 390 px: loads signed in (no 4xx/5xx, not bounced to a sign-in page), no console error, no serious/critical axe violation (WCAG 2.0–2.2 A/AA), visual snapshot |
| `layout.spec.ts` | The header at 390 to 1440 px, the rail's More menu, the splash once per tab |
| `session.spec.ts` | The warning before a session ends, and "Stay signed in" |
| `lost-answer.spec.ts` | An action whose answer never comes says that it may have been done, and what to do |
| `relay.spec.ts` | What needs a session and what opens without one; what is said with a deletion reaches the control plane |
| `headers.spec.ts` | CSP with `frame-ancestors 'none'`, `X-Frame-Options: DENY`, `nosniff`, `Referrer-Policy` on pages, redirects and the relay; HSTS through `next.config.mjs` with `VERCEL=1`; the control plane's headers; a real cross-origin iframe refused |
| `known-issues.json` | Today's axe violations and console errors per route (findings F-… in `docs/ROADMAP.md`). Anything not listed fails |
| `global-setup.ts` | Signs in once: desk (relay token + sealed `meridian_session` cookie + the tab marker in sessionStorage) and partner (through `/api/investor/session` with a TOTP code) |

## Run

```bash
cd frontend
npm run build          # with MERIDIAN_API_URL=http://127.0.0.1:8090
npm run e2e            # starts the check API (:8090) and `next start` (:3100) when not up
```

CI builds with a clock ten days slow, because a release is usually some days old when somebody opens the desk:
`NODE_OPTIONS="--require ./e2e/older-build.cjs" npm run build`. A page that writes today's date into its HTML at build
time then fails on the page error React gives (#418). Today's date comes from `lib/istDay.ts`, after the page is open.

Other ports or servers you started yourself: `E2E_BASE_URL`, `E2E_API_URL`,
`E2E_DATA_DIR` (the check API's data folder, for the trade id) and the same
`MERIDIAN_RELAY_SECRET` in all three processes. `E2E_PYTHON` picks the Python
that has `backend/requirements.txt`.

## Visual snapshots

The pictures in `__screenshots__/<project>/<route>-linux.png` are what CI compares
against, so they must come from Linux with the pinned Playwright (1.63.0) and its
Chromium (`npx playwright install --with-deps chromium`). Figures, clocks, charts
and icons are masked and the font is forced to Liberation (`screenshot.css`), so a
snapshot checks layout, not numbers. After an intended visual change:

```bash
npm run e2e:update     # re-records every route at the three widths
git add e2e/__screenshots__
```

Review the changed PNGs before committing. On macOS or Windows the suite writes
`-darwin`/`-win32` files that CI ignores; do not commit those.

## After fixing an accessibility finding

Delete its rule from `known-issues.json` (a listed rule that no longer fires is
reported as a `fixed?` annotation). To take stock from scratch:
`E2E_RECORD=1 npx playwright test --project=w1280 --project=w820 --project=w390`
then `node e2e/record-baseline.cjs`, and record any new entry in `docs/ROADMAP.md`.
