# Security

## Rotate the Angel One credentials

The `ganesh_kavach_9.py` this system was ported from contained live credentials as
plain-text defaults:

```python
os.environ.setdefault("ANGEL_API_KEY",     "...")
os.environ.setdefault("ANGEL_CLIENT_ID",   "...")
os.environ.setdefault("ANGEL_PASSWORD",    "...")   # the account PIN
os.environ.setdefault("ANGEL_TOTP_SECRET", "...")   # the 2FA seed
```

Together those four are complete account takeover. The TOTP secret is the seed your
authenticator app derives codes from — anyone holding it generates valid 2FA codes
forever, so two-factor authentication provides no protection once it leaks.

**Rotate all four in the Angel One portal.** Regenerate the API key, change the PIN, and
re-enrol TOTP so a new seed is issued — changing the PIN alone leaves the seed valid.

Assume the old values are compromised. A file like that gets copied into chat windows,
pasted into issues, synced to cloud drives, and committed to repositories; you cannot
audit every place it reached.

## How this system handles them

Credentials are read from the environment only, at `backend/engine/broker.py`. There is
no default, no fallback, and no config file in the repository that holds them. If any are
missing the engine refuses to start rather than logging in with partial state.

On the VM they live in `/etc/meridian/meridian.env`, owned `root:meridian` with mode
`0640` — readable by the service account, not by other users on the box. `.gitignore`
excludes `.env` and `.env.*`.

A test enforces this: `test_no_broker_credentials_are_baked_into_source` scans every
non-test Python file in `backend/` and fails if an `ANGEL_*` variable is ever given a
source default again.

## Dashboard authentication

Getting in takes two things: the operator's PIN, and a device an operator approved.

- **PIN** — PBKDF2-HMAC-SHA256, 320,000 rounds, per-hash random salt. Generate with
  `scripts/bootstrap_secrets.py`, which prompts without echoing so the PIN never
  enters shell history.
- **Approved devices** (`app/devices.py`) — each browser holds a random 256-bit secret
  in an httpOnly, SameSite=Strict cookie the page's script cannot read; the server
  stores only its SHA-256. The right PIN on a device nobody approved does not sign in:
  the device is shown an 8-character code and the operator is alerted. An operator
  approves it by typing that code on a signed-in device or on the VM
  (`deploy/devices.sh`). Requiring the code means approval cannot be given by
  accident or to a request the operator never saw. A passkey sign-in approves the
  device it is used on (passkeys are enrolled only from a signed-in session).
- **Sessions** — HS256 tokens. A session ends 30 minutes after its sign-in, and after 5 minutes
  without use; a renewal never moves the 30 minutes (`MAX_SESSION_SEC`, `IDLE_SEC` in
  `app/security.py`, and `lib/sessionPolicy.ts`). Every token names its device, and the server checks
  that device on every call: removing a device, signing out, or "sign out everywhere"
  ends sessions on the server immediately, open live feeds included.
- **The cookie** — the token is sealed with AES-256-GCM under a key only the dashboard
  deployment holds, in an httpOnly, Secure, `__Host-` cookie. `proxy.ts` opens it
  before serving any page or relaying any call, so a forged or altered cookie never
  reaches a page. The browser never sees the token in readable form and never learns
  the API origin; every REST call is relayed server-side.
- **WebSocket** — a browser cannot send an `Authorization` header on a WS handshake, and
  putting a session token in a URL leaves it in proxy logs. Instead the dashboard mints a
  ~60-second, single-purpose ticket over authenticated HTTP. It opens one feed (the feed
  process and the API's stand-in each remember the tickets they let in), can never be
  replayed against the REST API, and the socket closes when the session behind it ends.
  A dashboard only listens: a client that goes on sending is closed.
- **Login throttling** — five wrong PINs from an address lock it out, doubling to an
  hour. An approved device has a lockout of its own for each account, so guesses from
  elsewhere never lock the operator out, and a colleague's own sign-in on that device
  does not clear what was guessed at another account there; that lockout is alerted. Wrong PINs from unapproved devices are also capped across all
  addresses together: past the cap, PIN sign-in from new devices pauses for an hour. A
  guess counts from the moment its check starts, so guesses sent at once get no more tries.
- **Requests from other sites** — every state-changing route refuses a request whose
  `Origin` / `Sec-Fetch-Site` says it did not come from the desk's own pages.
- **Audit log** — every sign-in, failed attempt, device approval or removal, control
  action, operator-account change, algorithm upload (with its change summary), and
  presentation mode on/off is recorded under the account that did it, with action,
  detail, the visitor's address and, for algorithm actions, the algorithm's id. Readable
  at `/api/audit` (filters: `actor`, `action`, `algo_id`, paging with `before_id`) and on
  the Journal page. Passwords and credentials never go into it.

## Operators and roles

- **Owner** — the PIN account above (`MERIDIAN_OPERATOR`, `MERIDIAN_PASSWORD_HASH`).
  The owner signs in with their name and the PIN, can set a display name, and is the only one
  who can enrol or remove passkeys (a passkey signs in as the owner). The owner and founders
  create, disable, enable and delete operators, give them roles, and set or reset their passwords.
  What gives someone access (creating or enabling an account, a new password, a role) asks
  for the password again; what takes it away (disable, delete) never waits for it.
  The owner's PIN is changed only with `scripts/bootstrap_secrets.py`, never in the app.
- **Operator** — an account the owner creates in the app (`app/operators.py`). Nothing
  is seeded: no operator or password comes from the environment, a script or a
  migration. Passwords are at least 8 characters, stored as PBKDF2 hashes (same rounds
  as the PIN), and never logged or returned. What an operator may do is their role (below).
- **Sign-in** — `{operator, password}`. An unknown or disabled name is checked against
  a hash nobody can match and answers "invalid password", the same work and the same
  reply as a wrong password, so names cannot be discovered. The same lockouts and the
  same device approval apply to everyone; a device's approval is for the device, so
  any signed-in account may approve one, and the session it then claims belongs to the
  account that entered the password.
- **Sessions** — every token names its account and role. An operator's token is checked
  against the account on every call: disabling or deleting the account, or resetting
  its password, ends its sessions (live feeds included) at once. Tokens issued before
  named operators carry no role and are the owner's.
- **Presentation mode** — leaving it re-checks the signed-in account's own password
  (`/api/auth/verify`), under the same lockout as sign-in.

## Roles, authenticator codes and the audit chain (Phase 4)

- **Desk roles** (`backend/app/rbac.py`): Owner, Founder (everything the owner can do, except the
  owner's own PIN and passkeys), Admin, Trader, Risk, Ops, Auditor. Every
  route the API serves has one permission in a single map, checked in `require_auth` on
  every call; a route missing from the map is refused. The owner-only gates, the step-up
  and the fund's management roles still run after it. Operators from before roles read as
  Trader, which is exactly what they could do before. Only the owner and founders change a role
  (the password again within five minutes), it applies on the next request, and it is audited.
  `tests/test_rbac.py` walks every route for every role. What makes today a trading day or a
  closed one starts or stops programs, so it needs the permission to do that as well.
- **Phone alerts** go to phones that an active account added on a device that is still approved;
  a disabled account's phones get nothing, and one account cannot push another's phone off the list.
- **Sign-in name required.** A blank name used to sign in as the owner; it is now refused.
  The owner signs in with their name (`MERIDIAN_OPERATOR`, shown on Admin → Operators).
- **Authenticator codes** (`backend/app/totp.py`): any account can add one (QR enrolment,
  ten recovery codes shown once and stored as salted PBKDF2 hashes); the owner can require
  one per operator. Nobody is required on upgrade; an account required to have one and
  without it signs in with its password and can then only enrol. Each code is accepted
  once. Wrong codes are counted for each approved device by itself, and for all other devices
  together: five pause sign-in with a code for 15 minutes where they were typed, so a stranger's
  wrong codes never keep the account out on its own devices.
  The right password without its code from a device not approved is audited and alerted.
  Secrets are sealed with `MERIDIAN_DATA_KEY` when it is set.
- **Pending sign-in requests** record who typed the password, the address, the browser and
  a location taken only from the hosting platform's own request headers (nothing is looked
  up from a third party; without them no location is shown), with their expiry, and alert
  the owner, who approves with the code or denies in Controls → Devices.
- **Audit chain** (`backend/shared/audit_chain.py`): each entry carries the SHA-256 of its
  fields and of the entry before it; SQLite triggers refuse edits and deletions. `GET
  /api/audit/verify` (owner, admin, risk, auditor) or `scripts/verify_audit.py` on the VM
  name any edited, removed or cut-off entry; write the head hash down somewhere off the VM
  now and then. `GET /api/audit.csv` exports it (owner, auditor). Retention: keep
  everything until the owner decides (D7); no setting below a year is accepted.
- **CSRF token**: every change relayed from a page carries a token derived from the relay
  secret and the session (subject, device, sign-in time); the relay refuses a change
  without it and the API checks it again (`MERIDIAN_CSRF_REQUIRED=1` makes the API demand
  it too). A tab opened before an update is told to reload.
- **Rate limits** (`backend/app/edge_limit.py`): token buckets per address and account on
  sign-in (`MERIDIAN_RATE_AUTH`, default 20 per minute) and on changes
  (`MERIDIAN_RATE_WRITE`, default 120 per minute). Reads and the trading controls (start,
  stop, halt, flatten, sell, the kill switch) are never limited.
- **What a request may carry** (`backend/app/params.py`, `backend/app/main.py`): bodies up to
  4 MB, dates that exist, ids without paths or control characters; a refusal says what is
  wrong without repeating what was sent. Text in every CSV download is written so that a
  spreadsheet shows it and does not run it. `backend/tests/test_abuse.py` sends odd values to
  every parameter the API's schema lists.
- **API headers**: HSTS, a deny-all CSP, Permissions-Policy, COOP/CORP, no framing or
  sniffing, and an `X-Request-ID` on every answer for matching WAF and proxy logs.

## Secrets the processes do not get

The API starts trading programs, the after-close check and the acceptance gate. None
of them is given the API's own secrets (the dashboard's signing key, PIN hash, relay
secret, backup passphrase and upload address): a program that prints its environment
cannot leak a way into the dashboard. The acceptance gate, which imports uploaded code
before it is trusted, gets no secret at all — broker credentials included
(`app/child_env.py`).

## Guarded actions

What can lose money when it is done by accident asks for more than a click. The words are typed
by hand; the page never fills them in.

| Action | Who | What it asks for |
|---|---|---|
| Flatten, or sell now | roles that may sell | `FLATTEN` |
| Stop everything | roles that may stop | `NUKE ALL` |
| An algorithm on real money | owner, founders | a confirmation and the password again |
| New code, or another version of it | owner, founders | the password again |
| Exit settings | owner, founders | `CHANGE EXITS` and the password again |
| Risk settings, upwards | owner, founders | `RETUNE` and the password again |

What stops or sells never waits for a password, a rate limit or a full disk. **Stop** tells a program to sell
what it holds and end. **Halt** keeps a program from opening new trades while it manages the one it has;
a program that cannot do that (it reads no control file) is stopped instead, and only while it holds nothing.

## Network exposure

The API binds to `127.0.0.1` only. Caddy terminates TLS and is the sole public listener.
With `MERIDIAN_RELAY_SECRET` set, the API answers no REST call that does not prove it
holds that secret — only the dashboard's server-side relay does — so the sign-in route
cannot even be reached from the internet. The secret itself never travels: each call
carries an HMAC over the current time, valid for five minutes, so nothing copied out of
a proxy log can be replayed later. `/health` stays open for monitoring and says only that the
service is up; the live WebSocket stays reachable and requires a valid ticket.

The dashboard's Content-Security-Policy allows no script, frame, font or image from anywhere else, and
connections only to itself and the live feed. Inline script is allowed, because Next.js needs it, so the
policy alone would not stop one injected into a page: what does is that no text from users, programs or
news is ever written into a page as HTML. Responses carry HSTS, `nosniff`,
`frame-ancestors 'none'`, COOP/CORP same-origin and `noindex`.

Two separate gates control inbound traffic on Oracle Cloud and traffic needs both: the OCI
Security List in the console, and the VM's own iptables rules. `deploy/install.sh` handles
the second; the first is a manual step in the console.

## What CI checks

Besides the tests: every tracked file and every line in the history is scanned for
credential-shaped text (`backend/scripts/secret_scan.py`, the `security` job, which also
keeps CycloneDX SBOMs of what the VM installs and what the dashboard ships) and the build fails on a high or critical advisory in the
dashboard's runtime dependencies. The workflow's token is read-only.

## Testing it yourself

Never test the live addresses: behind them is a desk that trades real money, and the companies that host it have rules
of their own for security tests. A copy with made-up data runs on any Linux machine with Python 3.11 or newer, Node.js 22
and git, in a few minutes:

```bash
git clone https://github.com/sehejsharm/meridiancapital && cd meridiancapital
python3 -m venv .venv && .venv/bin/pip install -r backend/requirements.txt
(cd frontend && npm ci && MERIDIAN_API_URL=http://127.0.0.1:8090 npm run build)
.venv/bin/python backend/scripts/site_check_server.py /tmp/meridian-copy        # the control plane; a new folder each time
```

In a second terminal, the dashboard:

```bash
cd meridiancapital/frontend
export MERIDIAN_API_URL=http://127.0.0.1:8090 MERIDIAN_RELAY_SECRET=$(printf 'site-check-relay-'; printf 'r%.0s' {1..32})
npx next start -p 3100
```

- **The desk**: `http://127.0.0.1:3100/login`, name `sehej`, password `site-check`. A browser it has not seen shows a
  code; `.venv/bin/python backend/scripts/site_check_server.py /tmp/meridian-copy --approve <code>` lets it in.
  Accounts of every other role are made on Admin → Operators.
- **The partner portal**: `http://127.0.0.1:3100/investor/login`; its name, password and authenticator seed are at the top
  of `backend/scripts/site_check_server.py`.
- **The server's set-up** (Caddy, systemd, firewall, backups): `backend/deploy/install.sh --staging` on a fresh Ubuntu 24.04
  machine of your own. `--staging` refuses real money for good.

There is no broker behind any of it and nothing on it is secret. Tell the owner privately what you find; do not open a
public issue.

## If something looks wrong

1. **Flatten** from the dashboard, or square off in the Angel One app.
2. **Stop the engine** and **disarm automation** so the scheduler does not restart it.
3. Switch the mode back to **paper** before investigating.
4. Read the Journal page — engine runs, control commands, and the audit log are all there.

If you suspect the PIN leaked or a device was lost: Controls → Devices and sessions →
remove the device (or "sign out everywhere"), then change the PIN with
`scripts/bootstrap_secrets.py --write`, which also rotates `MERIDIAN_JWT_SECRET` and so
invalidates every issued token. A stranger with the PIN still cannot sign in without an
approval you would have to type their code for.
