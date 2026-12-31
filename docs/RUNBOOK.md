# Runbook

What to do when something is wrong, in the order to do it. Keep this page open on a
second device during the session. Nothing here needs a code change.

**The rule that comes first:** if a position is open and you are unsure what the
system is doing, close the position in the Angel One app yourself. The app is always
the last word; the dashboard and the program are conveniences on top of it.

## 1. The dashboard will not load, or the VM is unreachable, and a position is open

1. Open the **Angel One app** → Positions. If the position is there, square it off in
   the app. Do not wait for the VM.
2. In the app's order book, cancel any stop order still resting for that contract, so
   it cannot sell again after you have sold.
3. Only then look at the VM: `ssh` in and run `sudo bash ~/meridiancapital/backend/deploy/diagnose.sh`.
   For its state as a whole (updates, who can get in, settings that are missing, rights, backups, the database):
   `sudo python3 -I ~/meridiancapital/backend/deploy/server_check.py`. It changes nothing, and its report holds no secret.
4. If the API is down but the VM is up: `sudo systemctl restart meridian-api`. A running
   program is a separate process and is adopted again when the API comes back. The live
   feed has its own service, `meridian-feed`: if only the feed is stuck,
   `sudo systemctl restart meridian-feed` (the API serves the feed while it is down).
5. To stop a program without the dashboard, on the server. First the API, so that it does not start the program again;
   then tell the program, **once**: it sells what it holds and ends, which can take two and a half minutes, and told a
   second time it can be cut off in the middle of its sale.

   ```bash
   sudo systemctl stop meridian-api
   ```

   ```bash
   sudo pkill -INT -f '/var/lib/meridian/program[s]/'
   ```

   `pgrep -af '/var/lib/meridian/program[s]/'` prints nothing once it has ended. Check the position in the Angel One app.
   Start the API again after 15:30 (`sudo systemctl start meridian-api`): during the session it would start an armed
   program again at once. (After a restore, section 5, nothing is armed.)
6. Do not start the program again that day until you know why it stopped.

## 2. Angel's API is failing (timeouts, rate limits, "upstream" errors)

1. Look at Reliability → Angel API errors. A handful is normal; a wall of them is not.
2. If a position is open, watch it in the Angel app, not on the dashboard.
3. If the program logs "EXIT COULD NOT BE PLACED" or "IS STILL OPEN", sell in the app
   at once, then press Stop on the dashboard so the program does not try again. Look at the
   position once more afterwards: a minus quantity means it sold too, so buy it back at once.
4. With no position open: press Stop and leave it stopped until the errors clear.

## 3. The Angel app and the dashboard disagree

The app is right. Then:

1. Reliability → "Run the after-close check now". It compares the desk's records with
   Angel's position book and trade book (it asks Angel only when nothing is running).
2. A position in the app that the dashboard does not show: square it off in the app.
3. A trade on the dashboard that Angel does not have: do nothing in the market; note
   the time and send the journal for that minute.

## 4. Updating the server

After 15:30 IST only, when nothing is running:

    cd ~/meridiancapital && git pull && sudo bash backend/deploy/install.sh

The installer refuses while the market is open or an algorithm is running. `--force`
overrides that; use it only when the alternative is worse.

While the API restarts (a few seconds), the pages wait for it. A button pressed in that moment
fails and says so: press it again.

The dashboard is updated by the push to `main`, the server by this command, so for a while the new dashboard
runs on the old server. That works: every page, control and the partner portal were checked that way.

### Undoing an update

Same hours, same installer, with the commit that ran before (the deck shows the server's commit;
`git log --oneline -10` lists the others):

    cd ~/meridiancapital && git checkout <commit> && sudo bash backend/deploy/install.sh

The database needs nothing. Rehearsed on a year of data (23 Dec 2026), with a program running, from the code of
22 Dec to the new one, back, and forward again: about 2 s without the API each time, the program untouched,
nobody signed out, no row lost or changed, every page answering. The rehearsal was of the code and the database,
not of the installer on a VM. Forward again: `git checkout main && git pull`, then the installer.

The dashboard is undone on its own: Vercel → the project → Instant Rollback. It works with the newer server, but
one from before 23 Dec 2026 cannot undo a halt while the program runs: undo it first, or a halt lasts for the day.

## 5. Restoring the database

When: the phone says **THE DATABASE IS DAMAGED**, or the server is lost and a new one is installed. One command, on
the server:

```bash
cd ~/meridiancapital && sudo bash backend/deploy/restore.sh
```

It takes the newest backup on the VM (`--list` shows them all; name a file to choose another), unpacks and checks it,
says what was written since and would be lost, and asks for the word `RESTORE` before it touches anything. The desk is
down for a few seconds. A trading program that is running is not touched: it goes on, and the desk takes it up again.
When it is done:

1. **Nothing starts by itself.** The backup says what was armed *then*; an algorithm may have been stopped, moved to
   paper or given a new version since. Check the version and paper/real money on its page, then press Start.
2. **Everyone signs in again.** Whatever was changed after the backup is as it was before: a device, an operator or a
   partner removed since is back, a new password is the old one again.
3. Check the blotter's last trades against the Angel app. Closed trades still in a program's own file on the server are
   booked again by themselves within seconds, as are the lines a running program printed.
4. The database that was there is kept beside the data folder (`/var/lib/meridian.before-restore-…/`), and the script
   prints the command that puts it back. Delete the folder once you are satisfied.

**With a trade open:** the program goes on managing it whatever happens to the desk's database. If you can, watch the
trade in the Angel app and restore after it is closed. If Stop does not answer and you want it stopped, section 1 says
how to do that on the server.

A copy kept off the machine: fetch it onto the server and name it, `restore.sh FILE.db.gz.enc`; it is opened with
`MERIDIAN_BACKUP_PASSPHRASE` from the env file. The code inside opens only with the same `MERIDIAN_DATA_KEY`.

By hand, if the script cannot be used: stop both services (`sudo systemctl stop meridian-api meridian-feed`); decrypt
(`openssl enc -d -aes-256-cbc -pbkdf2 -iter 200000 -in FILE.gz.enc -out FILE.gz -pass env:MERIDIAN_BACKUP_PASSPHRASE`) and
`gunzip` the backup; **move `meridian.db`, `meridian.db-wal` and `meridian.db-shm` out of `/var/lib/meridian/`, all of
them**; put the unpacked file there as `meridian.db`, owned by `meridian:meridian`; and start the services after 15:30,
because what was armed in the backup is started again at once during the session. Then disarm the automation on Controls
until you have checked each algorithm. A backup copied over `meridian.db` with the old `-wal` still beside it is ruined
within a second: SQLite writes the old database's last pages into it (tried on 22 Dec 2026).

`sudo bash backend/deploy/restore-test.sh` proves a backup can be restored without
touching the live database; it runs by itself on the 1st of each month. Every new result,
pass or fail, is sent to the alert channel within a minute (title "Restore test passed" or
"RESTORE TEST FAILED", with how long the restore took and which copy it used), and the
Reliability page shows it. A failed or missing test is also alerted once a day from 09:00.

### Recovery point and recovery time (RPO / RTO)

What the system delivers **today**, from the schedule in `backend/deploy/`. The owner set the
target on 2 Dec 2026 (D8): lose at most about an hour, by hourly backups during the session.

| | Today | Why |
|---|---|---|
| **RPO** (data that can be lost) | **about 1 hour** on weekdays 09:00–16:00 IST (the hourly copies), and up to the last nightly backup outside those hours (nothing is written then but the nightly upkeep). | `meridian-backup-hourly.timer` (09:00–16:00 IST, weekdays, lowest priority and a little at a time so nothing waits for it, copies kept 48 h) and `meridian-backup.timer` (22:30 IST, kept 30 days). SQLite has no continuous log shipping. |
| **RPO if the VM itself is lost** | the same **only if** `MERIDIAN_BACKUP_URL` or `MERIDIAN_BACKUP_REMOTE` *and* `MERIDIAN_BACKUP_PASSPHRASE` are set; otherwise **everything** (every copy is on the lost disk). The Reliability page says which. | `backup.sh` never sends an unencrypted copy off the machine. |
| **RTO, same VM** (bad database, disk intact) | a few minutes, most of it reading the question: `restore.sh` unpacks and checks a year of data (270 MB) while the desk is still up, and the desk is down for seconds. | Measured on 22 Dec 2026 on a test machine; the VM's disk is slower. The monthly restore test's `duration_sec` is the VM's own figure. |
| **RTO, new VM** | not measured yet; budget an evening (`migrate.sh`, `docs/DEPLOYMENT.md` → "Moving to a new VM"). The reserved IP and Angel's whitelist decide most of it. | |

Positions and orders are never lost with the database: they live at Angel. What is lost is
the desk's own record (trades, journal, audit, uploaded program versions since the backup),
which the after-close check and Angel's trade book can be used to re-check. A shorter RPO
than an hour needs continuous WAL shipping (Litestream) or Postgres with PITR; the options
and their costs are in `docs/adr/postgres-pitr.md`.

## 6. The monthly drill (on paper, ten minutes)

On the first trading day of the month, with the program on **paper**:

1. Start it; wait for a paper position (or the first status).
2. Press **Halt new entries**; confirm the journal says so.
3. Press **Flatten**; confirm the position closes and the journal shows the sale.
4. Press **Stop everything**; confirm the card says stopped and nothing restarts.
5. Reliability → send a test alert; confirm it reaches your phone.
6. Write the date and anything that surprised you in your own notes.

If any step does not do what it says, do not trade real money until it does.

## 7. A new program version

Three full paper sessions before real money. The algorithm's page shows the count for
the active version, and the switch to real money warns when it is short. What each version
changed and why is in `docs/PROGRAM_CHANGELOG.md`.

**An upload switches the algorithm off.** It does not start by itself the next morning until
Start is pressed once. After uploading, on **Algorithms**:

1. Press **Start** and pick paper or real money. Outside market hours the program starts, the
   server stops it again within about 15 seconds, and it stays armed. That is normal.
2. The badge must read **Armed · real money at 09:05**. "Off" means it will not start; "Armed ·
   automation off" means the switch on the Controls page is off.
3. The desk names a program by the version written in its file ("v24"), read before it is sent: the upload
   button must name the version you mean. "Upload 27" beside it only counts uploads. Under **Versions**, the active version's code (12 characters) must match the first 12
   characters of the delivered file's SHA-256.
4. There must be one card per program. A second card with the same name means the file went in as
   a new algorithm: it has none of the old one's state, and the old one may still be armed.

Whether the server itself was updated is on the desk: **Backend health → Server code: up to date**.

## 8. The quarterly study (read-only, two minutes)

After each calendar quarter, on the server:

```bash
sudo -u meridian /opt/meridian/backend/.venv/bin/python /opt/meridian/backend/scripts/quarterly_study.py
```

It prints the quarter's real-money results, each exit rule set on the trades with a recorded price path, what the
fills cost, and whether the results are inside the range the backtest allows. It changes nothing. Two dates
(`2026-07-01 2026-09-30`) choose another period; `--paper` reads the paper trades. A result below the band is a reason to
stop adding size and look, not a reason to change the program by itself: a change still needs a backtest.

## 9. Notifications on the phone

Reliability → Alerts → "Notifications from the desk itself" → **Turn on on this device**, then **Send a test**.
On an iPhone, first add the dashboard to the home screen (Share → Add to Home Screen) and open it from there; Apple does
not deliver notifications to a website in a Safari tab. Telegram and the webhook keep working beside it. If a test does
not arrive: turn it off and on again on the phone, and check the phone's own notification settings for the app.

With no network the dashboard shows an offline page with the last figures the phone saw, marked old. It never shows a
stored page as if it were live. The trading program does not depend on the phone.

## 10. Angel values in the server's settings

The desk's after-close check (15:35) reads Angel's books with the four Angel values in
`/etc/meridian/meridian.env`. A program that keeps its credentials only in the server's settings (v14) also
needs them there; v15 and later carry their own. Set them without editing anything by hand (nothing is shown
on screen):

```bash
cd ~/meridiancapital && git pull
sudo bash backend/deploy/configure.sh        # step 4: copy them from the uploaded program, or type them
# or directly:
sudo /opt/meridian/backend/.venv/bin/python backend/scripts/set_angel_credentials.py --from-program
sudo /opt/meridian/backend/.venv/bin/python backend/scripts/set_angel_credentials.py     # type new ones after rotating
```

It writes `ANGEL_API_KEY`, `ANGEL_CLIENT_ID`, `ANGEL_PASSWORD` and `ANGEL_TOTP_SECRET`, checks the TOTP seed
by making a code from it, and restarts the API (configure.sh does so at its end; the tool offers to).
After rotating keys at Angel, update both the program file and these settings.

Reliability → Server shows whether they are set. A v14 program with any missing stops at start-up and names
what is missing; it places no order. Keep the previous version until one paper session has logged in and run.

### A program on another Angel account

Every program is given the login above, unless the settings hold one for it alone. To give one its own, outside
market hours (`trishul` stands for the id under the program's name on its page):

```bash
sudo /opt/meridian/backend/.venv/bin/python ~/meridiancapital/backend/scripts/set_angel_credentials.py --for trishul
```

It asks for that account's four values and saves them as `ANGEL_API_KEY__TRISHUL` and so on: the id in capitals, with
`_` for `-`. From its next start the program is given this login and no other, and no other program is given it. Its
page then says "Angel login: Its own", and its start line in the Journal ends in "with its own Angel login". With one
of the four missing it is not started, because the server's login would put it on the wrong account. To undo it, delete
the four lines and restart the API.

Three things stay as they are:

- **One program on real money at a time**, also with two accounts.
- **Angel registers a server's address for one client.** Before a second account can place real orders from this server,
  Angel has to accept the same address for its API key. Paper places no orders; its first start shows whether Angel
  takes the login and gives prices from an address it has not been told of.
- **Memory.** Every program takes its own; look at Reliability → Server before adding one to a 1 GB server.

## 11. Exit settings (v14 and later)

Controls → Exit settings shows the seven exit figures the program starts with. They can be changed only while the
program is stopped, only inside the ranges shown, with the phrase typed; the change is in force from the next start and
is written to the journal and the audit log. **Back to built-in** removes every change. Only the built-in values have a
backtest behind them. If the program finds the file damaged it ignores all of it, uses the built-in values and says so
in red at start-up.

## 12. A new phone, a lost phone, a request you did not make

**A new phone or browser.** Open the desk on it and enter the PIN: it shows a code
(ABCD-EFGH). On a device that is already signed in, Controls → Devices and sessions →
type the code → Approve. No signed-in device at hand: on the VM,

    sudo bash ~/meridiancapital/backend/deploy/devices.sh approve ABCD-EFGH

The new device signs itself in within a few seconds. A code lasts ten minutes.

**A lost or stolen device.** Controls → Devices and sessions → Remove it (or on the VM:
`devices.sh` to list, `devices.sh revoke <id>`). Its sessions end at once. Then change the
PIN (`sudo python3 backend/scripts/bootstrap_secrets.py --write` and restart
meridian-api). Unsure which device it was: Sign out everywhere, then change the PIN.

**An approval request you did not make.** Someone entered the right PIN. Refuse the
request, change the PIN now, and read the Journal's audit log for the address it came
from. They cannot get in without you typing the code from their screen.

## 13. Adding an operator (owner only)

Sign in with the PIN. Admin → Operators → **Add operator**: a name (2–32 letters, digits,
`-` or `_`, e.g. `raghav`), a display name if wanted, and a password of at least 8
characters that you choose and tell them yourself. They sign in with that name and
password; their first sign-in on a new phone or browser shows a code that you (or anyone
signed in) approve as in section 12.

- **Forgotten password:** Operators → Reset password. Their open sessions end at once.
- **Someone leaves, or a device of theirs is lost:** Disable (reversible) or Delete. Their
  sessions end on their next request. Remove their devices too (section 12).
- **Your own name on the desk:** Admin → your display name (e.g. "Sehej").
- **Changing your own password** (owner or operator): Admin → **Change my password**, typing
  the current one first, at least 8 characters. The owner stays signed in; an operator signs
  in again. The owner's new PIN is kept in the desk's database and replaces the one in
  `/etc/meridian/meridian.env` from then on.
- **Owner forgot the PIN set in the app:** on the VM, go back to the environment's PIN with
  `sudo -u meridian sqlite3 /var/lib/meridian/meridian.db "DELETE FROM kv WHERE key='operators:owner_password_hash'"`
  then `sudo systemctl restart meridian-api` (a new environment PIN: `scripts/bootstrap_secrets.py --write`).
- **Who did what:** Journal → audit log, filterable by person, action and algorithm.

- **Roles:** each operator has a desk role (Founder, Admin, Trader, Risk, Ops, Auditor; Admin →
  Operators shows what each may do). Operators from before roles are Traders, with exactly
  the access they had. Changing a role asks for your password again and is audited.
- **Founder:** everything the owner can do (accounts and roles, the algorithms' code, real
  money). Both founders hold it: the owner account by being the owner, and Raghav's account
  by being given Founder (Admin → Operators → his role → Founder). A Founder confirms with
  their own password. The owner PIN and passkeys stay the owner account's: a passkey signs in
  as the owner.
- **Sign-in name:** everyone, the owner included, types their name on the sign-in page. Yours
  is shown on Admin → Operators (it is `MERIDIAN_OPERATOR` in `/etc/meridian/meridian.env`).
- **Authenticator:** Admin → My authenticator sets one up for your own account (scan the QR,
  type a code, write down the ten recovery codes). For an operator: Require authenticator
  (their next sign-in can only set one up) or Reset authenticator (a lost phone).
- **Owner lost the phone and the recovery codes:** sign in with the passkey if one is
  enrolled, or on the VM remove the owner's authenticator:
  `sudo -u meridian sqlite3 /var/lib/meridian/meridian.db "UPDATE account_totp SET enabled=0, secret=NULL WHERE account='<owner name>'"`.
- **Audit log check:** Admin → Activity log → Verify the chain, or on the VM
  `sudo -u meridian /opt/meridian/backend/.venv/bin/python /opt/meridian/backend/scripts/verify_audit.py`.
  "BROKEN" means an entry was edited or removed outside the app: treat it as an incident.

No operator or password is ever put in the server's settings, a script or the repository.

## 14. Dashboard says forbidden

The sign-in page says the dashboard "cannot reach the trading server". The VM refused the
dashboard's relay check: the two sides do not hold the same `MERIDIAN_RELAY_SECRET`, or the
VM runs older code. Outside market hours: update the VM (section 4); if it persists, make a
new value on the VM and put the same value in Vercel (Settings → Environment Variables →
`MERIDIAN_RELAY_SECRET`, Production), then redeploy. Never paste the value into a chat.

## 15. A critical alert keeps coming back

Every **critical** alert (a kill switch, an exit that could not be placed, a crash or crash
loop, an armed algorithm that is not running, no data from a real-money program, a failed restore
test, a server problem) stays open until someone acknowledges it: Reliability → the red line →
**Acknowledge** (or the crash-loop banner's Acknowledge). Until then it is sent again every 15 minutes as "REMINDER n", and at the
second reminder it is **escalated**: sent as "ESCALATED" to the second channel too, if one is set
(`MERIDIAN_ESCALATION_TELEGRAM_CHAT_ID`: another chat for the same bot, e.g. a second person;
`MERIDIAN_ALERT_ESCALATION_WEBHOOK`). Reminders stop on acknowledgement, after 8 reminders, or
after 12 hours (marked expired). "Data back" closes the matching "no data" by itself. The
interval, the escalation step, the cap and the expiry are `MERIDIAN_ALERT_RENOTIFY_MIN`
(0 = no reminders), `MERIDIAN_ALERT_ESCALATE_AFTER`, `MERIDIAN_ALERT_MAX_RENOTIFY` and
`MERIDIAN_ALERT_EXPIRE_HOURS` in `meridian.env` (defaults 15, 2, 8, 12). Info and warning alerts
are never repeated. An alert of any kind that a channel did not take (Telegram or the network was
down) waits on the server and is sent again until it arrives, within about a minute of the channel's
return. Acknowledging stops messages only; it changes nothing about any algorithm.
Every acknowledgement is in the audit log.

## 16. Public status page

`https://<dashboard>/status` (and `/api/public-status` as JSON for an outside monitor) needs no
sign-in and shows only up / degraded / down for three things: the control plane (answered, its
database opened), the market data feed (in market hours: newest data within 30 s up, within
2 minutes degraded, older down; outside hours "Market closed"), and the last backup (within
36 h and copied off the machine: up). No figure, algorithm, address, version or time is ever on
it. It is read from the VM at most every 15 s and each visitor may load it 30 times a minute
(the VM limits its own endpoint the same way). It is safe to share with partners. A "down"
during market hours with a position open: section 1.

## 17. Logs, request ids and service levels

The API writes one JSON line per request to its service log (request id, route template,
status, duration, time in the database, the kind of caller; never a path id, query, header, body or address):

    sudo journalctl -u meridian-api -o cat | grep '"event":"request"' | tail
    sudo journalctl -u meridian-api -o cat | grep '"status":5'          # server errors
    sudo journalctl -u meridian-api -o cat | grep "slow statement"      # database statements over 250 ms

**Following one click.** A server error on a page ends with its id: "control plane unreachable (ref 59ba8dbbe90e)".
Every answer carries it too (`X-Request-ID`, in the browser's network tab).

| Where | What it says |
|---|---|
| Vercel → the project → Logs, search the id | A `relay_failure` line: the server never answered, or answered with an error. With the server down this is the only record |
| `sudo journalctl -u meridian-api -o cat \| grep <id>` | The request: its route, status, `duration_ms`, `db_ms` and `db_statements`; and any slow statement it ran |
| The journal page, search the id | The error behind an "internal error" |

An error a route did not handle answers `{"detail": "internal error", "request_id": "…"}`: find
it with `grep <request id>`. The journal gets one "API error <Type> on <route> [<fingerprint>]"
line per fault per minute. `MERIDIAN_ACCESS_LOG=0` turns the per-request lines off.

Reliability → **Service levels** shows availability, latency p50/p95/p99 over the last hour (per route group too),
how many reads had to queue because every slot was taken, and how often the feed was fresh in market hours, from the
API's own measurements (they start again when the API restarts). Tracing is off; `docs/adr/` and `app/tracing.py`
say how to turn on OpenTelemetry later without code changes (`MERIDIAN_OTEL_ENABLED=1` plus
the packages and an exporter: an owner decision).

## 18. An alert about an open trade

The desk cannot sell for a program, and does not ask Angel while one runs (a second login would end the
program's). It watches what the program writes, whichever version runs, and v23 also says what it notices itself.
For every one of these the **Angel One app is the truth: open it first.** Each alert is sent once, the critical ones
again every 15 minutes until acknowledged (section 15), and most close by themselves when the trouble ends.

| Alert | What it means | What to do |
|---|---|---|
| **Engine crashed** | The program ended by itself or was killed. The server starts it again by itself, 30 to 60 seconds later, at most 5 times a session, and it takes an open trade up again | Wait a minute, then look at the card. Do not sell by hand meanwhile. **TRADE LEFT OPEN** or a line that ends in "press Start" means that nothing is coming: do what it says. (With `MERIDIAN_RESTART_AFTER_CRASH=0` in the server's settings nothing ever is, and the message says so) |
| **TRADE LEFT OPEN** | The program is not running, no restart is due, and no sale of its trade is on record | Position there: square it off, then cancel any stop order left for it. Position gone: the exchange's stop sold it. Only then start the program again |
| **CUT OFF WHILE STOPPING** | It ran out of time while selling and was ended by force | The same |
| **EXIT FAILED** | A sale did not go through | Section 2 |
| **CHECK THE POSITION IN ANGEL** | What Angel holds is not what the program expects: bought or sold twice, or an order it cannot find | **A minus quantity is a short: buy it back at once;** a short option has no limit on its loss. More than the card shows: press Stop, then sell what is left. Then cancel any stop order left |
| **TRADE FORGOTTEN** | It crashed while holding, is running again and does not show that trade, and no sale of it is on record. Nothing manages the trade and the program can buy again | Position there: press Stop first, so that it buys nothing, then square the position off and cancel its stop order. More there than the card shows: it has bought twice. Position gone: the exchange's stop sold it, and the desk's record lacks that sale |
| **Started again with a trade open** | It was restarted while holding | Check that the position and one stop order for the same quantity are there |
| **NO PRICE for the open trade** | The option's price has been missing for 30 seconds, or the same for 3 minutes. The program's own exits wait for a price; Angel's own stop does not | Check that the stop is in the order book, and watch the price in the app until "Price back". Near 15:10 with v21: press Stop, and if the position is still in the app after 90 seconds, sell it there |
| **NO STOP AT THE EXCHANGE**, **OPEN TRADE WITHOUT A WATCH** | No stop order is resting at Angel, or the server is shutting down with a trade open | Program running: it still watches the price itself; stay with the trade until a stop appears, or press Stop so it sells. Not running: put a stop in the app, or sell |
| **ANGEL LOGIN LOST** | It cannot sell until it is logged in again. v23 keeps trying; v21 does not log in again. Logging in to the API with the same key elsewhere does this | Stop cannot sell it either. Angel's own stop still protects the trade. When it is time to sell, sell in the app, cancel the stop order, then press Stop |
| **Angel is not answering** | Three failed requests in five minutes while holding | Section 2 |
| **A trade the program did not make** | An option at Angel that the program neither bought nor manages | Yours: nothing to do, but the program's limits and lot size count it. Not yours: close it, and find out why |
| **Balance moved with no trade** | The balance changed while the program says it holds nothing | Your own deposit, withdrawal or trade: nothing to do, but its limits and lot size now count it. Otherwise look for a position it does not know of |
| **STATE FILE PROBLEM** | The program cannot read or write its own record; it takes no new trade meanwhile | Look at the disk on Backend health. A trade that is open is still managed |

**Stop first, app second.** While the program still answers, press Stop and let it sell: once it has gone it cannot
sell a second time. Never sell a trade in the app in the same moment as the program is selling it (just after Stop, Sell
now or Emergency stop): both orders can fill, and the account is then short. Wait for the answer on the screen, then
look. If you sold in the app while it was running, cancel its stop order there, press Stop, and look at the position once
more: a minus quantity must be bought back at once.

## 19. "WRONG SERVER ADDRESS"

Angel takes orders only from the one address registered for the API key and refuses every order from another,
sales included (`AG7002`). The desk checks from 08:30 each trading day, and again if the server restarts, so there is
time before 09:05.

1. **A position is open:** the program cannot sell it. Sell it in the Angel One app and cancel its stop order there.
2. On the VM, `curl -s https://api.ipify.org` shows the address it is at now.
3. **The VM lost its reserved address** (the usual cause): in Oracle, Instance → Attached VNICs → primary VNIC →
   IPv4 Addresses → Edit → *Reserved public IP* → the old one. Nothing else then has to change.
4. **The old address is gone for good:** register the new one at smartapi.angelone.in → My Apps → edit the app, and
   check on Angel's page how often it lets you change it. Then set `ANGEL_PUBLIC_IP` in `/etc/meridian/meridian.env`,
   point the hostname at the new address, and `sudo systemctl restart meridian-api`. v23 reads that setting; v21 and v22
   have the address in the file itself (`PUBLIC_IP`), so they need a new upload too.
5. Start the program and read its first lines in the Journal: it says whether the address matches.

## 20. "Early signs"

Analytics lists eight early signs from the [risk register](RISK_REGISTER.md) (section 7), each with its figure. One that
turns on is sent once, after the close. It is not an emergency, and nothing is stopped or changed by it.

- "Not enough yet" means too few trades, or a figure that could not be read. It is not the same as clear.
- **Position against Angel:** find the cause before the next trade. Compare the day's fills in the Angel One app with
  the Blotter. If you traded by hand, that explains it. If not, an order may have been sent twice.
- **Anything else** is about the size, the version or the plan, and is best decided outside market hours.

## 21. One real lot before a new version trades real money

A paper session sends no orders, so it cannot show how Angel answers them. The program can check that itself:
it buys one lot of a call priced ₹0.50 to ₹8, sells it ten seconds later through its own order code, and compares
Angel's position, trades and charges with its own. It is a real trade and costs a few rupees and the charges.

After the three paper sessions, on a trading day between 09:20 and 15:15, with **every program stopped** (a second login ends
the first one's):

```bash
sudo ls /var/lib/meridian/programs
```

Put the name shown there in place of `NAME`, twice:

```bash
sudo -u meridian bash -c 'cd /var/lib/meridian/programs/NAME && /opt/meridian/backend/.venv/bin/python NAME.py --selltest'
```

It shows the contract and waits for you to type `SELLTEST`; anything else sends nothing. The file there is the version that was
started last, on paper or live.

- **SELL PATH VERIFIED ON ANGEL**: the version may trade real money, one lot at first, with the Angel One app open.
- **SELL TEST FAILED** or **SELL FAILED**: sell the position in the app if it is still there, and do not start the version live.

## 22. The server's disk is full, or it cannot save

| Alert | What it means |
|---|---|
| Server needs attention: … % of the disk is free | A warning, days or weeks ahead. Make room when it suits you |
| THE SERVER'S DISK IS FULL | 512 MB kept back for this day have been released, so everything still works. **Make room now** |
| THE SERVER CANNOT SAVE ANYTHING | Nothing has been written for 15 seconds or more: that room is gone too, or something is holding the database |

While nothing can be saved, **Stop, Flatten, Halt and Emergency stop still work**; the answer says it is not on
record yet. The records are written, with the time each thing happened, as soon as they can be. If the server is
restarted before that they are lost, and an algorithm you had stopped may be started again: stop it again. Nothing new
can be started, and settings cannot be changed. The figures, trades and journal on the desk stand still and
catch up afterwards. A trading program may not survive a full disk (docs/PROGRAM_FORMAT.md, section 8.2), so with a
trade open watch it in the **Angel One app**, and see that its stop is resting there. A trade closed while nothing at
all could be written may be missing from the blotter: compare that day with Angel's trade book (Reliability → "Run the
after-close check now" does it).

To make room, on the VM:

    df -h /                                                              # how full
    sudo du -xh --max-depth=2 / 2>/dev/null | sort -h | tail -15         # what is large
    sudo journalctl --vacuum-size=200M                                   # old service logs (each update sets this limit)
    sudo ls -lhS /var/lib/meridian/backups | head                        # old backups: delete the oldest, keep the newest

Never delete `meridian.db`, `meridian.db-wal` or `meridian.db-shm`. Nothing needs a restart afterwards: "The server can
save again" and "The server's disk has room again" arrive by themselves.

A backup needs room for two copies of the database plus 1 GB on the disk (it works in `/var/tmp`; `/tmp` may be
memory, and far smaller), and is not made without it ("NO ROOM FOR A BACKUP" in
`journalctl -u meridian-backup -u meridian-backup-hourly`); a missed one is alerted the next morning.

## 23. "The desk's service ended by itself", "THE SERVER RESTARTED"

The desk says how it ended the last time as soon as it is back: on the phone, in the Journal (a line that begins with
`restart:`) and in the row **Last restart** under Backend health on the Deck, which stays yellow for a day.

| It says | What happened | What to do |
|---|---|---|
| The desk's service ended by itself, and is back | It crashed, or was ended for lack of memory, and systemd started it again. The programs are processes of their own: they traded on. | Nothing at once. After the close, find out why (below). |
| THE SERVER RESTARTED | The whole machine went down during a session. The programs that were running ended with it, without selling; armed ones are started again. | Look at the position in the **Angel One app** first, then compare it with the desk. |
| The desk's service was restarted during the session | An update, or a command on the server, told it to. The programs traded on. | Nothing, if that was you. |

An evening update is not reported: only the row on the Deck shows it.

**Why it ended**, on the server, after the close:

    sudo python3 -I ~/meridiancapital/backend/deploy/server_check.py

Under "the desk" it says how often the service came back by itself and how it ended each time in the last seven days:
`killed, 9/KILL, for lack of memory`; `dumped, 11/SEGV` or `exited, 1/FAILURE` is a crash, and the lines before it are in
`sudo journalctl -u meridian-api`. Under "the machine" it says how long the server has been up, and what uses its memory.

**For lack of memory:** update the server first: before the version of 31 December 2026, opening Analytics alone took up to
370 MB with 35 days of kept one-minute prices, and more with every day (it takes 35 MB now). Then run one program less, or
move to a larger server (docs/DEPLOYMENT.md, "Moving to a new VM").

## 24. Removing an algorithm

On the **Deck**, open the algorithm's desk, then **Remove** on its card (also on **Algorithms**, and on its own page).
Owner only; the desk asks for the password again when it was last entered more than five minutes ago.

| Gone for good | Kept |
|---|---|
| Its card, its desk and **every stored version of its code**. Keep your own copy of the file first: nothing brings it back. | Its trades, P&L, balances, journal and audit lines. Reports, Blotter and the fund's books read as before. |

- **Running on paper:** it is stopped first, then removed.
- **Running on real money:** it is not removed. Press **Stop** first: that sells what it holds and ends it.
- **A real-money trade with no sale on record:** the desk says which one. Look in the **Angel One app**, square it off if
  it is there, cancel any stop order left for it, and only then tick the line that says so. After the removal nothing on
  the desk looks after that trade.
- **A fund counts its account:** that account stays in the fund at its last value, and the value no longer moves.
- **It had an Angel login of its own** (section 10): its four lines stay in `/etc/meridian/meridian.env`. Delete them there.

## 25. The quicker line to Angel

Angel's library opens a new connection for every request and reads the list of trusted certificates again each time.
The desk spares the programs it starts that (`backend/angel_line/`): prices and lists share one connection that stays
open; an order still has a new connection of its own and is sent once, and saves only the reading of the list. The
program itself is not changed. Its start line in the Journal says "quick line to Angel".

It gives way by itself. A program tries it out with its second read of the run: if that goes wrong, the program works
as it always did until its next start. Later, two reads in a row gone wrong, or one without an answer, mean ten minutes
without open connections, then twenty, then forty. Each such moment is a line in `angel_line.log` in the program's folder.

| `MERIDIAN_ANGEL_LINE` in `/etc/meridian/meridian.env` | Used by |
|---|---|
| `on`, or no such line | every program, the one on real money too |
| `paper` | programs on paper |
| `off`, or any other word | none: exactly as it was before |

To switch it off, outside market hours. It is in force from a program's next start:

```bash
sudo sed -i -e '$a MERIDIAN_ANGEL_LINE=off' -e '/^MERIDIAN_ANGEL_LINE=/d' /etc/meridian/meridian.env && sudo systemctl restart meridian-api
```

What a request costs on this server, and whether Angel keeps a connection open (no login, half a minute):

```bash
sudo -u meridian /opt/meridian/backend/.venv/bin/python /opt/meridian/backend/scripts/angel_speed.py
```

What each program's line has met:

```bash
sudo find /var/lib/meridian -name angel_line.log -exec tail -n 6 {} +
```
