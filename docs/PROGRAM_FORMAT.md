# Meridian Capital: algorithm program format (spec v1.1, 22 Dec 2026)

This is the format the Meridian dashboard expects from an uploaded trading algorithm. Hand this
file and `docs/templates/meridian_program_template.py` to any agent writing a new algorithm. Every rule below
comes from the dashboard's own code (`backend/app/programs.py`, `supervisor.py`, `fleet.py`,
`program_status.py`, `program_trades.py`, `program_control.py`, `shared/event_types.py`).

Ganesh Kavach (`ganesh_kavach_og_real.py`) is the reference implementation of this format. For how orders are
sent and followed, the reference is the template (section 8.1).

**New in v1.1** (programs written to v1 still run): section 8.1 on orders, what to do on SIGTERM and on a full disk, exit
code 3 when a trade is left open, two copies of the state file, `equity` left empty until it is known, the reason `OUTSIDE`.

---

## 0. Ground rules for whoever writes the algorithm

1. **Real money.** The program logs in to Angel One and places its own orders. Nothing else in
   the system can square off for it.
2. **No credentials in the file. Ever.** Read them from the environment (section 3). Never print them.
3. **Paper must never place a real order.** Paper mode simulates fills at real market prices.
4. **Backtest on real market data only** (real 1-minute option and index prices). No synthetic
   data. A strategy must be backtested before it trades real money.
5. **It must pass its own `--selftest`** before upload (section 9).
6. **New algorithms start on paper.** Only one algorithm can trade real money at a time
   (section 2.4).

---

## 1. What the file is

- **One Python file** (`.py`), Python 3.11+, at most **512 KB**.
- It must run itself: it ends with a top-level `if __name__ == "__main__":` block. That is how the
  dashboard recognises a complete program. A file without it is treated as an "engine strategy
  module" (a different, older format) or rejected.
- It must accept **`--paper` and `--live`** flags (the literal strings `"--paper"` and `"--live"`
  must appear in the source). Alternatively it reads the `MERIDIAN_TRADING_MODE` environment
  variable. A file with neither is **never started**.
  - Do both: the dashboard passes the flag *and* sets `MERIDIAN_TRADING_MODE=paper|live`.
- Third-party imports allowed: `SmartApi` (smartapi-python), `pyotp`, `requests`, `pandas`,
  `numpy`. Anything else must be installed on the server by the owner first. The dashboard lists
  missing packages after upload.
- It is uploaded on the dashboard's **Algorithms** page. Every upload becomes a new version of
  that algorithm **and switches it off**: press Start once, or it will not run the next morning.

---

## 2. How the dashboard runs it

### 2.1 Start
- The server starts it at **09:05 IST** on trading days (holidays and special sessions come from
  the desk's calendar). It can also be started by hand from the desk.
- Command: `python -u <folder>/<algo_id>.py --paper` (or `--live`).
- **Working directory = its own folder** (`/var/lib/meridian/programs/<algo_id>/` on the VM).
  - Every version of the same algorithm runs from the same folder.
  - Keep all state files there, with relative paths, so a new upload doesn't forget an open position.
- Environment: `MERIDIAN_TRADING_MODE`, `MERIDIAN_ALGO_ID`, `PYTHONUNBUFFERED=1`, the `ANGEL_*`
  values (section 3), and nothing secret from the dashboard itself.
- stdout and stderr are captured and shown in the **Journal** (section 6).

### 2.2 Stop
- The server stops it at **15:25 IST** (and the desk can stop it any time) by sending **SIGINT**
  (Ctrl-C), **once per stop**. Stop pressed twice, Emergency stop after Stop, and the 15:25 stop
  while one is under way all wait for the first; none of them interrupts the program again. Let a
  further signal change nothing anyway.
- Handle SIGINT by **setting a flag** that the main loop acts on, as the template does. An exception
  raised in the middle of an order leaves you not knowing whether it was placed.
  Ignore both signals once everything is done: a late one would turn a clean exit into a crash.
- On SIGINT the program must:
  1. cancel its resting exchange orders (stop-loss etc.);
  2. **sell any open position** and confirm the fill;
  3. write the trade to the trades CSV and a final status;
  4. exit with code 0.
- **If it could not sell**, or does not know what became of its last order: keep `position` in the last status, print an
  `ERROR:` line that says so, and exit with code **3**. Exit code 0 means flat, with nothing left waiting at the exchange.
- It has **150 seconds** (aim for under 75). After that it gets SIGTERM, then, for a forced stop, SIGKILL, which could
  leave a position open. Give up in time to say so yourself (the template: after 55 seconds).
- **SIGTERM on its own** means the server is shutting down, and the network may go first. Selling takes the stop off the
  exchange first, so do not start that then: leave an open trade under its resting stop (sell only if none rests there),
  keep it in the state file and in the last status, print `SERVER STOPPING with <qty> <tsym> open ...` and exit with code
  3. The program is started again when the server is back and must pick the trade up. Never reboot the server with a
  trade open all the same.
- **Your own strategy must be flat before 15:25.** Ganesh Kavach flattens at 15:10. Treat SIGINT
  as the emergency path, not the normal exit.

### 2.3 Crash
- A non-zero exit is reported and the program is started again 30 to 60 seconds later, at most 5 times a session. A start
  that fails (no login, no funds) counts too, so end it with a non-zero code and the reason as the last line.
- Never end with code 0 during the session, not even when done for the day: the program is then started again within 15
  seconds, without a limit. Keep running and say why nothing is traded.
- On restart it must **re-read its state file and Angel's positions** and resume managing any open
  position, never open a second one.
- It can be killed at any moment, between an order and its reply too. So the state file is written atomically and flushed
  to disk, the copy before it is kept, and an order is written there **before** it is sent (section 8.1).
- If the state file and its copy are both damaged, **refuse to start** (exit code 2), or take no new trade that day.
  Never carry on with an empty one: that forgets an open position.

### 2.4 One live algorithm at a time
- All algorithms share **one Angel account** (`ANGEL_*` credentials). Angel reports positions
  per account, so two live programs can't tell their positions apart. The dashboard **refuses**
  to start a second algorithm on `--live` while another is live.
- Any number of algorithms can run on **paper** alongside the live one.
- A new algorithm therefore runs on paper until the owner decides to make it the live one.
  Running two live strategies would need a second Angel account and server change. Not supported today.

---

## 3. Credentials and settings (environment only)

| Variable | What |
|---|---|
| `ANGEL_API_KEY` | SmartAPI key |
| `ANGEL_CLIENT_ID` | Angel client code |
| `ANGEL_PASSWORD` | Angel PIN |
| `ANGEL_TOTP_SECRET` | TOTP seed for `pyotp` |
| `ANGEL_PUBLIC_IP` | The server's whitelisted static IP (send it as the client public IP) |
| `MERIDIAN_TRADING_MODE` | `paper` or `live` |
| `MERIDIAN_ALGO_ID` | The algorithm's id on the desk |

- Read with `os.environ.get(...)`. If a credential is missing in live mode, print
  `Refusing to start: <which> missing` and exit with code 2. Never fall back to a hard-coded value.
- Never print, log or write any of them to a file. The dashboard redacts tokens it recognises,
  but don't rely on it.

---

## 4. The status file (what the Desk shows, and what the fund's NAV is built from)

**File:** any name containing `status` and ending `.json` in the program's folder, e.g.
`<algo_id>_status.json`. The newest such file is read.

**Write it:**
- every 2–5 seconds while running;
- **atomically** (write `x.json.tmp`, then `os.replace` to `x.json`);
- with `pid` = `os.getpid()`. A file from an older run is ignored, and one older than 120 s is
  treated as stale.

**Important:** `equity` is sampled into the database once a minute, and **the fund's daily NAV
is the last equity sample of each day**. In live mode `equity` must be the Angel account's real
value: available cash + realised P&L + the open position marked to market, as Angel reports it.
If `equity` is wrong, every investor's capital account is wrong. Until it has been read, write `null`, never 0: the desk
then keeps the last figure it had.

### Fields (all optional except `ts`, `pid`, `equity`)

```json
{
  "ts": "2026-12-18T11:20:07",          // IST, no timezone suffix
  "pid": 12345,
  "version": "MyAlgo v1",               // shown on the desk
  "state": "RUNNING",                   // "RUNNING" or "STOPPED" (last status before exit)
  "phase": "SCANNING",                  // one of: MARKET CLOSED, PRE-ENTRY WINDOW, SCANNING,
                                        //         IN POSITION, ENTRY WINDOW CLOSED, HALTED
  "market_open": true,
  "entry_window": {"start": "10:15", "cutoff": "14:00", "force_close": "15:10"},

  "equity": 150000.00,                  // REQUIRED for the NAV (see above)
  "day_pnl": 1800.00,                   // today's P&L, net of charges
  "peak_equity": 155000.00,
  "drawdown_pct": -3.2,
  "realised_today": 1800.00,
  "realised_week": 3000.00,

  "spot": 24512.35,                     // underlying index now
  "signal": "CE",                       // "CE", "PE" or "" (current view)
  "channel_high": 24480.0,              // optional: your signal levels, if they are a range
  "channel_low": 24310.0,
  "lookback": 90,
  "bar_close": 24510.0, "bar_age_sec": 7, "bars_loaded": 120,

  "halted": false, "week_halted": false, "locked_profit": false,
  "trades_today": 0, "max_trades": 1, "consec_losses": 0,
  "guards": {
    "daily_kill": 12000, "weekly_kill": 25000, "profit_lock": 20000,
    "streak_halt": 4, "dd_halt_pct": 30, "capital_floor": 0,
    "deploy_fraction": 0.5, "equity_cap": 0.6, "per_trade_risk": 12000, "max_lots": 10
  },

  "position": null,                     // or, while holding:
  "position_example": {
    "right": "CE", "strike": 24400, "expiry": "2026-12-22", "tsym": "NIFTY22DEC2624400CE",
    "lots": 2, "qty": 130, "entry": 182.5, "live_premium": 201.0,
    "stop_price": 127.75, "peak_pct": 14.2, "trail_pct": null,
    "spot": 24470.1, "opened_ts": "2026-12-18T10:41:00",
    "exchange_orders": {"sl": {"oid": "2512180001", "qty": 130, "trig": 127.75, "px": 121.35,
                               "status": "trigger pending"}}
  },

  "money": {                            // optional: Angel's own figures
    "balance": 150000.00, "opening_balance": 148200.00, "added": 0,
    "day_gross": 1880.0, "charges": 80.00, "charges_estimated": false,
    "equity": 150000.00, "day_net": 1800.00, "source": "Angel RMS"
  }
}
```

- `position` must be `null` when flat. Write a status right after a buy fills and right after a sale: the desk
  alerts when a program stops with a position still on its last status and no sale in the trades file, and when one
  starts again and does not show the position its last run held. So read the state file before the first status, and
  give the same `opened_ts` as before.
- `live_premium` is the price **read now**, or `null` when it cannot be read. Never repeat the last one: the desk
  alerts after 30 seconds of `null`, or 3 minutes of the same price, while a position is open.
- `exchange_orders` (live only): what is resting at Angel for this position now, `{}` when nothing is, with Angel's
  own `status` for each order. The desk alerts when a real-money position has had no resting stop for 30 seconds.
  Leave the field out only if the program never places one.
- The last status written on SIGINT may be `{"ts":..., "pid":..., "state":"STOPPED", "reason":"..."}`
  without figures. The desk keeps the last figures it had.

---

## 5. The trades file (Blotter, Reports, Analytics, reconciliation)

**File:** a CSV whose name contains `trades`, in the program's folder:
- live: `<algo_id>_trades.csv`;
- paper: `<algo_id>_trades_paper.csv`. **The word `paper` in the file name is what marks trades
  as paper.** If a run the desk started on paper writes to a file without it, its trades are booked as
  paper all the same, and the Journal says so.

**Rules:**
- Write the header once.
- **Append one row when a trade closes.** Never rewrite or reorder old rows.
- **Write the whole row with its line end, close the file, then print the `EXIT` line** (as the template does).
  The desk books a trade as soon as the file is closed, before it files the line, and never corrects it: a last row
  without its line end is taken for half a row and waits until the file has been left alone for 2 seconds.
- The desk de-duplicates on (`entry_ts`, `right`, `strike`, mode), so each trade must have a
  unique entry time.

| Column | Type | Example | Notes |
|---|---|---|---|
| `entry_ts` | `YYYY-MM-DD HH:MM:SS` IST | 2026-12-18 10:41:00 | **required** |
| `exit_ts` | same | 2026-12-18 13:02:00 | |
| `view` | text | breakout up | why it entered |
| `right` | CE / PE | CE | |
| `strike` | int | 24400 | |
| `expiry` | `YYYY-MM-DD` | 2026-12-22 | |
| `tsym` | Angel symbol | NIFTY22DEC2624400CE | **give it for anything other than NIFTY** |
| `lots` | int | 2 | |
| `qty` | int | 130 | |
| `entry_prem` | float | 182.50 | average fill |
| `exit_prem` | float | 221.40 | average fill |
| `spot_entry` | float | 24470.10 | |
| `spot_exit` | float | 24561.80 | |
| `peak_pct` | float | 24.6 | best % gain while held |
| `gross` | float | 5057.00 | (exit − entry) × qty |
| `charges` | float | 80.03 | brokerage, STT, exchange, GST, stamp |
| `net` | float | 4976.97 | gross − charges |
| `reason` | text | TRAIL | exit reason, a short upper-case code (below) |
| `hold_min` | float | 141.0 | |
| `equity` | float | 205110.07 | account equity after the trade |

**Reasons with a fixed meaning**, to be used exactly as written. A trade counts as closed by the program unless its
reason is one of the first three, and only those trades are held against the backtest:

| Reason | Who closed it |
|---|---|
| `MANUAL` | a person, with "Sell now" on the desk |
| `STOPPED` | a person, with Stop (or the server going down) |
| `OUTSIDE` | somebody else: sold in the Angel One app, or squared off by Angel |
| `SL@EXCH`, `TP@EXCH` | the program's own order resting at the exchange |
| any other code | the program's own rules |

A trade sold in several parts is **one row**, at the average price of the parts, written when the last one is sold.

---

## 6. Printed output (the Journal)

Everything printed goes to the Journal and the live tape as it is printed. Lines are
typed by pattern, so use these forms:

| Print this | Filed as |
|---|---|
| `[HH:MM:SS] ENTER CE 24400 x2 lots @ 182.50 ...` | trade entry |
| `[HH:MM:SS] EXIT TRAIL CE 24400 @ 221.40 net +3,500.00` | trade exit |
| `... order placed ... order id 2512...` | order placed |
| `... FILLED 130 @ 182.50` | order filled |
| `... REJECTED by Angel: <reason>` | order rejected (error) |
| `... ORDER FAILED: <reason>` | order failed (error) |
| `DAILY KILL ...` / `WEEKLY KILL ...` / `KILL SWITCH ...` / `MAX DRAWDOWN ... breached` | kill switch |
| `PROFIT LOCK ...` | profit lock |
| `MISMATCH: Angel shows 260, this program holds 130 ...` | position mismatch (error; phone alert) |
| `NO PRICE from Angel for <tsym> ...`, then `the price of <tsym> is readable again` | phone alert, and its end |
| `NO STOP IS RESTING AT ANGEL ...` | phone alert |
| `ANGEL LOGIN LOST ...`, then `logged in to Angel again` | phone alert, and its end |
| `ENTRY UNVERIFIED ...`, `... cannot confirm what is held`, `ORDER(S) MAY STILL BE RESTING ...` | phone alert: look in the Angel app |
| `STOP EXIT FAILED ...`, `... IS STILL OPEN — square it off` | phone alert: a trade is still open |
| `STATE FILE COULD NOT BE ...` | phone alert |
| `WARNING: SELL 130 <tsym> NOT CONFIRMED (<why>): looking for it ...` | warning: an order that was never answered (section 8.1) |
| `login failed: ...`, or a line with Angel's own code (`AG8001 Invalid Token`) | login lost (error; the desk alerts if it lasts 15 s) |
| `logged in to Angel` | logged in (closes that alert) |
| `WARNING: ...` | warning |
| `ERROR: ...` | error |
| `Refusing to start: ...` | refusal |
| `END OF DAY ...` | session end |
| `[HH:MM:SS]   KEY : value` lines in the startup block, **indented** by two spaces or more | settings (info) |
| `SLIPPAGE entry\|exit [REASON] <tsym>: <reference> <price>, fill <price>, worse\|better\|same ...` | slippage on a real fill (Reports) |

- **At startup, print a settings block:** version, mode, entry window, every risk and exit setting,
  for example:

      [09:06:41]   version    : MyAlgo v1
      [09:06:41]   daily kill : Rs 12,000
      [09:06:41]   entries 10:15–14:00, flat by 15:10
      [09:06:41]   drawdown halt -30%

  The owner reads this to confirm what is running. Without the indent, `daily kill : …` is filed as a kill
  switch that has gone off.
- **Print one `SLIPPAGE` line for every real fill** (not in paper: a paper fill is not a real one).
  Reports reads them into its Slippage card and the CSV/PDF downloads, and flags any fill worse
  than ₹0.50 a unit. Measure an entry against the LTP read just before the order, your own sell
  against the LTP you decided on, and Angel's resting stop or target against its trigger or limit
  (reason `SL@EXCH` / `TP@EXCH`). The exact form (`backend/app/slippage.py` parses it):
  - `SLIPPAGE entry NIFTY08DEC2625700PE: LTP before the order 204.05, fill 204.10, worse by Rs 0.05 a unit (Rs 3.25 on 65 qty), 1.1s after that price was read`
  - `SLIPPAGE exit EOD NIFTY08DEC2625700PE: decision LTP 228.90, fill 228.70, worse by Rs 0.20 a unit (Rs 13.00 on 65 qty), 2.4s after that price was read`
  - `SLIPPAGE exit SL@EXCH NIFTY08DEC2625700PE: stop trigger 150.00, fill 150.00, same`

  The amounts in brackets and the age are optional. The sign is read from the two prices, not the words.
- **Don't print** a full status board every few seconds. The status file is for that. Print events.
- Print a traceback on a crash (the default). Never print credentials or full API responses. Angel's library prints
  **and files** the request headers of every failed call, API key and login token included: switch its log off, as
  `angel_login()` in the template does, and print a one-line summary instead.

---

## 7. The control file (Desk buttons "Halt new entries" and "Sell now, keep running")

**File:** `gk50k_control.json` in the program's folder. The desk writes it; the program only reads it.
For the desk to enable these buttons, the source must contain the string `gk50k_control.json`
**and** a function named `control_state(`.

Shape:

```json
{"entries": "halt" | "allow", "entries_ts": 1734500000.0,
 "exit_now": {"id": "a1b2c3d4e5f6", "ts": 1734500100.0}}
```

- Read it **every loop**.
- `entries == "halt"`: take no new trade; keep managing an open one.
- `exit_now`: sell the open position now through the normal exit path, exit reason `MANUAL`.
  - Honour each `id` **once**, and only if `ts` is less than 120 seconds old. Once taken, remember it in the state file
    until the position is sold, however many tries that takes.
- A missing or unreadable file means "allow, no exit".

---

## 8. Risk guards every algorithm must have

Each guard is checked by the program itself, before every entry (and the daily ones after every exit):

| Guard | Example (Ganesh Kavach v21) |
|---|---|
| Max trades per day | 1 |
| Daily loss limit (stop new entries) | ₹12,000 |
| Weekly loss limit | ₹25,000 |
| Losing streak pause | 4 in a row → sit out next session |
| Drawdown halt from peak equity (deposits raise the peak) | −30% |
| Per-trade rupee risk cap (premium × qty × stop) | ₹6,000 per lot, floor ₹9,000 |
| Lot sizing from equity | 1 lot per ₹1,00,000 |
| Entry window / forced flat time | 10:15–14:00 / 15:10 |
| No entry on old candles: the newest closed one began too long ago, or its close is far from the index now | 180 s / 25 points of NIFTY |
| A hard stop on every position, resting at the exchange when possible | −30% |

Guard values go in **named constants at the top of the file** (UPPER_CASE), so they can be read and
reviewed.

Work the signal out on **closed candles only**. Angel also gives the candle of the running minute: its close is only the
latest price, a breakout on it can be gone by the end of the minute, and a backtest never sees it. The candle of the minute
just past can come a few seconds late: ask again within that minute.

### 8.1 Orders

With real money most goes wrong when a reply is lost, a list is late or the login ends. Each rule below answers a way of
losing money listed in `docs/RISK_REGISTER.md` (the code in brackets). The template does all of this: keep its order code
and write only the strategy.

1. **Write the order down, then send it.** Side, contract, quantity and a unique tag go to the state file first; the tag
   goes to Angel as `ordertag` (at most 20 characters). (F1, F2, F7)
2. **No answer is not a refusal.** After a timeout or an unreadable reply, look the order up by its tag. Send nothing else
   until it is found, or has been missing for 20 seconds from a list that has proved to be up to date (rule 16). (F1, F2)
   **An answer without a `status` is no answer either**, to a cancel too: words such as "Too Many Requests" come from the
   gateway in front of Angel. (F32)
   **A day's order list only grows.** One that lacks an order Angel gave you a number for is old, empty or cut short: it
   counts as "could not be read", and says nothing about any other order. (F23, F27)
3. **A buy is never sent twice.** If it cannot be found, there is no other buy that day; if it turns up, in the order list
   or the position list, manage it. (F1, F7)
4. **A sale never sells more than Angel shows.** A position list that is late or cannot be read is "not known", never
   "nothing held". (F2, F8) **A blank is not zero**, in any field: `complete` without a count is the whole order, and
   another final state without one is "not known". (F24)
5. **One seller at a time.** The resting stop is off the exchange before the program sells, and back on it if the sale
   does not fill. (F2, F9) If nobody answers the cancel for 10 seconds, the stop does the selling: move it up to just under
   the price, and again when the price rises. (F33) Once the price is under the stop's limit, that stop sells nothing any
   more: move it down to where it can sell, as soon as a list that is up to date shows that nothing of it has sold. (F40)
   A stop order nobody answered for may rest there all the same: look for it, also after the sale, until a list that is up
   to date has answered. (F34)
   **"Cancelled" in Angel's answer is not enough either:** such a stop can rest on. Until a list that is up to date shows its
   end, put no other stop beside it, sell nothing once the price has been at it, and after the sale look for it at once and
   go on looking. (F41)
6. **A stop rests at the exchange from the pass in which the buy fills**, and is asked for again as long as the position
   is open. It is a stop-limit order, so the price can jump past it: the program watches the same level itself. (F12, F13,
   F30)
7. **An order that does not fill is cancelled and sent again** after a few seconds, at the new price, without long pauses.
   (F9, F11)
8. **Nothing slow in the main loop.** Balance and index are read beside it, every call has a short timeout, and a login that
   has ended is renewed every 30 seconds. (F3, F6)
9. **The fixed-time sale, "Sell now" and Stop need no price and no working signal code.** (F14)
10. **One odd price decides nothing.** A price more than 15% away from the last one counts once it has been read twice. (F10)
11. **Compare with Angel's position list** every 15 seconds while nothing is on its way. Fewer than expected: somebody
    else sold (`OUTSIDE`). More, or fewer than none: print `MISMATCH:` and leave it to a person.
12. **After every exit** keep comparing for a few minutes: nothing may still be held, and nothing may be short.
13. **Angel takes 1,000 order requests an hour**, 500 a minute and 9 a second, for the whole account: orders placed, changed
    and cancelled count together, refused ones too, and past the limit every one is refused, the sale included. Space out
    whatever repeats: a sale that keeps being refused, a stop that follows the price, a cancel that is never confirmed. (F22)
14. **An order number is not yet an order.** If a list that is up to date does not show it, Angel refuses to change or
    cancel it, and the position list still shows every unit, there is nothing behind it: send another, and expect that number
    in no list from then on. (F26)
15. **Writing to the log can fail** (a full disk, a closed pipe) and must never end the program. (F28)
16. **All of Angel's lists can stand still**, and nothing in them says so: they go on showing a trade that has been sold.
    So before anything that sells goes out a second time (a sale, or a stop in place of one that seems to be missing),
    send an order that can do no harm, a `BUY` of one lot at ₹0.05, and cancel it at once. An order list that shows it has
    every order Angel took before it. Until then nothing more is sold, also while that list gives only errors, and the
    program says every minute that it cannot confirm what is held. Angel's "success" on a cancel proves nothing. The bid
    must be younger than what you ask: to learn what a stop did before it was cancelled, send it after the cancel. Three
    refusals of it in a row mean that Angel takes no such order, and its other lists decide; a refusal of a while ago means
    nothing, for Angel may have refused everything then. (F35)
    Not in the template: Angel also answers for one order by itself (`GET .../order/v1/details/{uniqueorderid}`, at most 10 a
    second). What it says of an order that is finished cannot change, however old the answer. Of one still waiting, or of
    what is held, it proves nothing. (F37)
17. **A program can be killed between any two steps**, before and after every order and every write. Each next start must find
    enough in the state file to go on: an order written down before it is sent, a finished trade saved before its row goes to
    the trades file, and that row written later only if it is not there yet, at the price the sale really got. Test it by
    killing the program at every step of a trade. (F42)
18. **A sale that is not done is always told**, whatever holds it up: `IS STILL OPEN — square it off` after 90 seconds
    without another message about it, and every minute from then on. (F40)
19. **Told to look, a person may have sold by hand.** From 15 seconds after such a message, each further try to sell needs a new
    bid (rule 16) and a list no more than 10 seconds behind that shows the trade still held. No new stop is put in place from
    then on: the person has cancelled the old one before selling, and a new one would sell the trade once more. The last words
    of a program that ends with a trade open say whether a stop still rests at Angel, and ask for a sale by hand: so the next
    start of a program that ended during a sale begins by this rule too. (F43)
20. **A stop that somebody else cancelled is not put back at once.** In the app a person cancels the stop first and sells some
    seconds later, and a stop put back in between sells the trade once more. Place none for 60 seconds, say that none rests
    and watch the level yourself; then place it only for what a list that is up to date (rule 19) shows as still held. A sale
    of the program's own waits 30 seconds after such a cancel, and looks first too. Write down that a cancel is the program's
    own before it is sent, or a restart takes it for somebody else's. What is already booked as sold by hand must not count
    a second time. (F44)
21. **Orders that somebody else placed to sell the same contract sell it too.** With a stop placed by hand at Angel, rest none
    of your own beside it: hit, both would sell. Take yours off, watch the level yourself, and name that order in your last
    words. When that stop is cancelled, rule 20 holds. Before a sale, cancel every order that would sell the contract,
    whoever placed it, and do not sell while one of them still waits. And place no stop for what the order list already shows
    as sold: that list shows a sale by hand before the position list does. Orders for lots that somebody bought in the app
    himself are none of the program's business. (F45)

What code cannot remove: with a sale never answered, or lists that stand still, nobody can tell whether the trade has been
sold. The program then waits and says so, up to Angel's own square-off if need be, and a person looks in the app. That can
cost part of the premium. Selling again could leave the account short, and a short option has no limit on its loss. Nor can
it see a sale made by hand in the same seconds as its own.

**Choices for the owner, not for whoever writes the program:**

| Choice | In the template |
|---|---|
| `PRODUCT`: `INTRADAY` (Angel squares off a forgotten position) or `CARRYFORWARD` (it stays open overnight) | `INTRADAY` |
| `ORDER_KINDS`: priced or market orders. Angel's April 2026 notice bars algorithms from market orders (`docs/COMPLIANCE.md`) | `LIMIT` 3% through the last price, `MARKET` after a refusal |
| When the server goes down: hold with the stop resting at the exchange, or sell | hold; sells only if no stop rests there |
| How far a price may jump before it needs a second reading, and how far below its trigger the stop may sell | 15%, 5% |

### 8.2 When the server's disk is full

Every write then fails with an error, **a `print` included**: what is printed goes to a file. An error nobody
catches ends the program with its trade open, and the next start ends the same way. The template handles each of
these; a program of your own must too, and test it:

- **Printing** (`say`): catch the error, keep the line, print it later. Libraries that print or log need the same.
- **The status file:** go without it.
- **The state file:** try again on every pass, and take **no new trade** until it is saved.
- **The trades file** (`append_trade`): a row whole or not at all, kept in the state until it is written. One that is
  still not written when the program is stopped is printed with its figures.
- **Exits, the stop and SIGINT work as always.** They never wait for the disk.

---

## 9. Self-test, money harness, backtest

- `python <file> --selftest` runs offline checks with **no network and no credentials**:
  - sizing;
  - every exit rule on synthetic price paths (pure logic only; backtests use real data);
  - the guards;
  - status JSON and trades CSV round-trips;
  - control-file handling;
  - the order rules of section 8.1 against a simulated Angel (`SimAngel` in the template), with replies lost, lists late,
    calls failing, the login ending and the program killed in the middle of an order.

  It prints `SELFTEST: N passed, M failed` and exits 0 only when M = 0.
- Keep the strategy's decisions in **pure functions** (no I/O): `signal(...)`, `size_position(...)`,
  `stop_level(...)`, `should_exit(...)`. Then a backtest can call exactly the same code the live
  program runs.
- Before real money: a backtest on real 1-minute data, the self-test, then at least 3 full paper
  sessions on the desk, then the owner's go-ahead.
- Paper sends no orders, so it proves nothing about section 8.1. The template's order code has been tested against its
  simulated Angel only, never against Angel itself: start real money with one lot and the Angel One app open, and compare
  `equity` with the app on the first day.

---

## 10. Checklist before upload

- [ ] Single `.py`, under 512 KB, ends with `if __name__ == "__main__":`
- [ ] Accepts `--paper` / `--live` and reads `MERIDIAN_TRADING_MODE`; paper never places real orders
- [ ] No credentials in the file; reads `ANGEL_*` from the environment; refuses live if missing
- [ ] All files are relative to its own folder
- [ ] SIGINT → cancel resting orders, sell, record, final status, exit 0 within 75 s; a second one changes nothing; exit 3
      with `position` kept if it could not sell
- [ ] SIGTERM on its own → an open trade is left under its stop at the exchange and taken up by the next run
- [ ] Flat by its own cut-off time, before 15:25
- [ ] Restarts safely with an open position, and after being killed between an order and its reply
- [ ] Refuses to start on a damaged state file; keeps a second copy
- [ ] Orders follow section 8.1: written down before they are sent, looked up by tag, never sent twice blind; every fault
      in it tested against a fake broker
- [ ] Keeps managing and selling its trade when every write fails, prints included (section 8.2)
- [ ] Angel's library log is switched off
- [ ] `*status*.json` written atomically every 2–5 s with `ts`, `pid`, `equity` (real Angel value in live)
- [ ] `*trades*.csv` appended on each close; `paper` in the name for paper
- [ ] Reads `gk50k_control.json` via `control_state()`
- [ ] Startup settings block printed; events printed in the Journal forms, a `SLIPPAGE` line per real fill
- [ ] Every guard in section 8 present, as named constants
- [ ] `--selftest` passes
- [ ] Backtested on real data; 3 paper sessions before live
