# Risk register: the trading program, v21 to v25

Every problem found in the risk review of 22 December 2026, and what was done about each the same day.

- **Fixed in v23**, **Fixed in v23.2**: the program file has the fix. It counts once the owner uploads it. v23.2 is v23
  with more order-handling fixes; it has every fix of v23. v24 has every fix of v23.2 too,
  built a second time from v23; it was first built as v23.3, and only the label changed.
- **Fixed in v24**: that file and v25 have it. v23.2 was not checked for it.
- **Fixed in v25**: only that file has it. v25 is v24 with another entry (section 12) and every fix of v24.
- **Fixed on the server**: in this repository. It counts once the VM is updated.
- **Watched**: nothing was changed, but the dashboard now looks for it and says so.
- **Server: alert**: the dashboard notices it from what the program writes, whichever version runs, and sends a message
  ([RUNBOOK.md](RUNBOOK.md), section 18).
- **Owner decides**: the fix would change a size, a limit or a rule. Section 9 has the measured options.
- **No fix**: a property of the strategy or the market.

v23 is v21 with its order handling rewritten: the same entries, exits, sizes and halts
(see [PROGRAM_CHANGELOG.md](PROGRAM_CHANGELOG.md)). Its faults were tested against a simulated broker,
not the real one. It was first built as v21.1 and renumbered the same day; it is not the "v23 study"
on the branch `v22-profit-exit`, which changed no program.

On 23 December 2026 the owner had v23 put through five tests (section 10). They found nine more faults, F22 to F30, in
its order handling. They are fixed in v23.2, which changes nothing else. Building the same fixes again as v24 found three
more, F32 to F34.

This repository is public. Rupee results, the live record, account details and security items stay
with the owner. Results below are in percent, profit factor or counts. "Account" means a model
account sized for two lots.

v22 is v21 plus two exits for winning trades: a profit floor (`FLOOR`) and a volatility exit
(`IV_GAIN`). Its change-log entry is on the branch `v22-profit-exit`.

**Conclusion: do not upload v22.** It made money in the backtest and lost money on data it had
never seen. v21 did the same. A second, independent data source confirmed both.
Section 2 is about the breakout entry of v11 to v24. v25 has another entry, judged in section 12.

How each item is known:

- **Reproduced**: the program's own trading loop did it against a simulated broker.
- **Measured**: calculated from real NIFTY option prices.
- **Modelled**: option prices calculated by formula, not real quotes.
- **Read**: seen in the code, not run.

## 1. Order handling and program faults

| ID | Problem | What happens | Seen in | Known by | Status |
|---|---|---|---|---|---|
| F1 | The reply to a buy is lost and the broker's position list is 8 or more seconds late | Buys twice | v21, v22 | Reproduced | Fixed in v23: a lost answer is looked up in the order list, never sent again blind |
| F2 | The same on a sell | Sells twice and is left short; only a warning is logged | v21, v22 | Reproduced | Fixed in v23, the same way. If the order list itself lags more than about 10 seconds, a second sale is still possible; it is then reported. Server: a stop that booked no sale says so, instead of "sold on its way out" |
| F3 | The balance request times out | The program stops checking its own stop until the request ends | v21, v22 | Reproduced; also seen in the live log | Fixed in v23: the open trade's price is checked first on every pass |
| F4 | The state file is cut off by a crash or a full disk | Forgets the open trade, can buy again, and resets the drawdown halt and the losing streak. The old stop order stays at the broker | v21, v22 | Reproduced | Fixed in v23: written in one step with a copy kept; if neither can be read, no new trades that day. Server: alert when a program comes back without the trade it held |
| F5 | Stop is pressed twice, or Emergency Stop after Stop | The program can die with the trade open and no stop at the broker | v21, v22 | Reproduced | Fixed in v23, and on the server: a second stop waits for the first, and a program that runs out of time is reported as cut off, not as stopped |
| F6 | The broker ends the login | Cannot sell, even at 15:10. Only the broker's resting stop and its own square-off remain | v21, v22 | Reproduced | Fixed in v23: logs in again by itself. Server: alert if it cannot |
| F7 | The server dies just after a buy | Buys again on restart | v22 (v21 not tested) | Reproduced | Fixed in v23: every buy is written down before it is sent and looked for on restart. Server: alert, as for F4 |
| F8 | The order list cannot be read | Does not sell until the list is back | v22 (v21 not tested) | Reproduced | Fixed in v23: sells by moving the broker's own stop up to just under the price |
| F9 | A market sell does not fill | Keeps retrying, with no resting stop meanwhile | v22 (v21 not tested) | Reproduced | Fixed in v23: after a refused or unfilled market sale it tries a limit order 5–10% under the price |
| F10 | One wrong price reading | Sells at once, with no second check | v22 (v21 not tested) | Reproduced | Fixed in v23: a jump of more than 10% is read again before it is acted on |
| F11 | Repeated price refusals | Each pause doubles, up to 60 seconds, and does not reset that day | v22 (v21 not tested) | Reproduced; not seen live | Fixed in v23 |
| F12 | Just after a buy | No stop at the broker for about 2 seconds. If the broker refuses the stop 5 times, there is none | v22 | Read | Fixed in v23: the stop goes in right after the fill, and a missing stop is reported. Server: alert |
| F13 | A fast fall jumps past the resting stop | The stop will not sell more than 5% below its trigger, so it can stay unfilled. In 17 recorded sessions, prices passed that limit in 0.7% of stop crossings | v22 | Read, measured | No change needed while the program runs: it sells by itself, 1.5 seconds after such a jump in the test. It matters only if the program is down at that moment |
| F14 | The option price cannot be read | The program's own exits go quiet, with no alert | v22 | Read | Fixed in v23: reported after 30 seconds. Server: alert |
| F15 | The server reboots | The program is killed without selling | v22 | Read | Fixed in v23: leaves the trade under the broker's stop and takes it up again when the server is back |
| F16 | The server's IP address changes | The program refuses to start | v22 | Read | Fixed in v23: also accepts the address in the server's settings, so no new file is needed. Server: the address is checked from 08:30, before the program starts |
| F17 | Manual trades in the same account | Distort the program's profit, limits and lot size | v22 | Read | Watched: an option the program did not buy is reported, and so is a balance that moves while it holds nothing. Owner decides whether to stop manual trades in this account |
| F18 | Two starts at once: the Start button and the scheduler, or two algorithms | Two copies, or two algorithms on real money, on one account | The server | Reproduced | Fixed on the server: starts are taken one at a time |
| F19 | The API restarts after "off for today" (Halt, Flatten) | The program is started again the same day | The server | Reproduced | Fixed on the server: the day's stop is written down |
| F20 | A stop or an alert about a paper trade | Said to square it off at the broker. A paper copy holds the live program's own contract, so that sells the real trade | The server | Reproduced | Fixed on the server: a paper trade is named as one, and nothing is to be sold for it |
| F21 | A paper run whose trade file does not have "paper" in its name | Its trades are booked as real money: Blotter, NAV and tax | The server | Reproduced | Fixed on the server: the run decides, not the file's name |
| F22 | The exchange is shut for half an hour or more during a trade | Angel takes 1,000 order requests an hour (orders placed, changed and cancelled, refused ones too) and then refuses every one. The program's tries to sell used them up, so at the reopening it could not sell | v23 | Reproduced, with Angel's published limits | Fixed in v23.2: after 200 order requests in an hour it tries once a pass, further and further apart, at most a minute |
| F23 | Angel's order list is old, empty or cut short, and is believed | Sells twice and is left short, or puts a second stop at the exchange | v23 | Reproduced | Fixed in v23.2: a day's list only grows, so one that lacks a known order is not believed |
| F24 | A quantity comes back blank | Taken as zero: bought or sold again | v23 | Reproduced | Fixed in v23.2: a blank is "not known"; `complete` without a count is the whole order |
| F25 | A buy that Angel accepted is missing from a late list | Given up as lost: held without a stop, or bought again | v23 | Reproduced | Fixed in v23.2: a buy with an order number is never given up |
| F26 | Angel gives an order number and there is no order behind it | The program waits for that sale until 15:20, or the trade has no resting stop | v23 | Reproduced | Fixed in v23.2: given up only when Angel refuses to cancel it, no fill is listed and every unit is still held; then sent again, about 75 seconds later |
| F27 | The order list stands still | The sale waits until the list moves again | v23 | Reproduced | Fixed in v23.2: goes by the position list and the trade list |
| F28 | The log cannot be written (a full disk, a closed pipe) | The program ends with the trade open | v23 | Reproduced | Fixed in v23.2: printing can no longer end it |
| F29 | The balance is read while a buy is not yet confirmed | The cost of that buy is taken for money withdrawn, which moves the day's limits | v23 | Reproduced | Fixed in v23.2: no such check until the buy is confirmed |
| F30 | Angel refuses the stop several times | Up to about 4 minutes without a stop at the exchange; the program watches the price meanwhile | v23 | Reproduced | Fixed in v23.2: tried again every 30 seconds. Server: alert |
| F31 | The program crashes, is killed, or cannot start (one failed login at 09:05 is enough) | The server wrote "restarting" five times and never started it. An open trade was left to its stop at the exchange, and the program stayed down, the next mornings too, until someone pressed Start | The server | Reproduced: found by killing v23.2 with a trade open under the real server | Fixed on the server: one wait of 30 seconds, then a real start, at most 5 times a session; the count ends with the session. TRADE LEFT OPEN is not sent while a restart is due, so nobody sells by hand just as the program takes the trade up again. Replayed on 26 December with v25 itself, the released server and a simulated Angel, real-money mode, killed with a trade open: started again after 31 s, no second BUY, the same stop left in place, sold at 15:10:05; killed ten seconds before 15:10: started again after 41 s and sold at 15:10:31 |
| F32 | Angel's gateway answers a cancel instead of Angel ("too many requests", an error page) while the order list is down | Taken for a cancelled stop: the program sells while the stop still rests, and that can sell the same lots again | v23 | Reproduced | Fixed in v24: an answer without a status is no answer |
| F33 | Angel answers no cancel request, while its order list is fine | The sale waits for that answer. If Stop is pressed, the program ends with the trade open | v23 | Reproduced | Fixed in v24: after 10 seconds Angel's own stop does the selling, moved up to just under the price |
| F34 | The answer to a stop order is lost and the trade is sold before Angel's list shows that order | The stop stays resting after the sale; if it is hit it sells what is no longer held | v23 | Reproduced | Fixed in v24: looked for after the sale and cancelled. If the program is being stopped and Angel's list cannot be read for 2 minutes, a message says so |
| F38 | A version runs on paper on the account that holds the real money | The fund's NAV took the program's last balance of the day, which has the paper trade's result in it. The NAV was wrong for that day, and the next real session put it right | The server | Reproduced: v25 on paper under the live server's code, with a trade | Fixed on the server: each balance is stored with paper or real beside it, and a paper day closes at Angel's own balance that morning. Days stored before are put right from the list of runs |
| F39 | Several programs are armed for the same morning | The server started them all in the same second. Each logs in to Angel as it comes up, Angel allows an account about one login a second, and it refused one: on 30 December the program on real money, which ended and was started again half a minute later. With a trade to look after it would have kept trying by itself | The server | Seen on the desk, then reproduced | Fixed on the server: one start every 15 seconds, real money first, the same after a restart of the server or a crash (`backend/tests/test_autostart.py`) |
| F40 | An algorithm meant for another Angel account runs beside the first one | Every program was given the server's one login: it would have logged in, and on real money traded, on the first account | The server | Found on 30 December by reading how a program is started | Fixed on the server: a program can have a login of its own, is given no other, and is not started when it is not complete (`backend/tests/test_own_login.py`). Still one program on real money at a time |
| F41 | A connection to Angel is kept open between requests, and Angel has just closed it, or it has died without a word | On an order: an order without an answer. On a read: no answer, or a wait of 7 seconds | The server's quicker line, while it was designed | Reproduced on a stand-in for Angel's gateway | Cannot happen to an order: each has a new connection of its own and is sent once. A read goes once more on a new connection, a dead one is given up after 1.5 seconds. A program tries it out with its second read: if that goes wrong there are no open connections until its next start. Later, two in a row end them for ten minutes, then twenty, then forty. 58,000 requests under constant faults: 8,888 orders, each arrived once, every read answered (`backend/tests/test_angel_line.py`) |

Where the fixes are tested. The program: on a simulated Angel that runs its own trading loop, every fault above at least
once (section 10). The server, in `backend/tests/`: `test_stop_once.py` (F5, F18, F19), `test_crash_restart.py` (F31), `test_server_address.py` (F16),
`test_api.py` and `test_trade_watch.py` (F20 and the alerts), `test_program_records.py` (F21), `test_early_signs.py` (S12),
`test_angel_line.py` (F41).

What the worst cases cost, at two lots:

| Event | Share of the account |
|---|---|
| Normal full stop | 4–6% |
| Option goes to zero and nothing sells | 14–19% |
| The same after F1 (bought twice) | 29–38% |
| The same after buying three times (the code allows it; not reproduced) | 43–57% |
| Short after F2 | No limit |

## 2. The strategy's edge is not proven

Real option prices, two lots, ₹0.30 slippage a side, broker charges with STT at 0.15%.

| Period | Trades | v22 profit factor | v22 wins | v22 average per trade, % of premium | v21 result |
|---|---|---|---|---|---|
| Before the backtest (Dec 2020 – May 2021) | 57 | 1.07 | 39% | +1.9% | Small profit |
| Backtest (May 2021 – May 2026) | 737 | 1.58 | 52% | +4.8% | Profit, factor 1.54 |
| After the backtest (Jun – Dec 2026) | 84 | 0.74 | 43% | −2.2% | Loss, about half of v22's |

| ID | Problem | Evidence | Status |
|---|---|---|---|
| S1 | v22 loses on unseen data | 141 unseen trades, profit factor 0.85. If the backtest were true, seven months as bad as June–December 2026 would come up about once in 200 tries or less | Confirmed. No fix: more exits fitted to the same data would make it worse |
| S2 | v22 hits its own −30% halt | Replaying June–December 2026 with the program's own sizing, it halts on 23 September 2026. v21 falls 28.4% and just misses | Confirmed, and worse: with STT at 0.15% v21 halts on the same day |
| S3 | v22's profit floor looks over-fitted | Added about 3% to the backtest profit; made the unseen result worse | v23 does not have it |
| S4 | v22's volatility exit is untested | Fired on about 7 backtest trades and on no unseen trade | v23 does not have it |
| S5 | v21's previous-day exit (`PDAY_LOST`) looks over-fitted | Added about 8% to the backtest profit; made the unseen result worse | Confirmed. Left in: choosing a version from the unseen data would repeat the mistake |
| S6 | Good backtest settings do not carry over | Of 30,000 random settings, the best 1% in the backtest did worse on unseen data than the average setting | No fix |
| S7 | Re-tuning does not help | Re-choosing settings every six months gave 40% of the promised profit | No fix |
| S8 | Bad for the whole type of strategy, not only these versions | Only 5% of the 30,000 settings made money in June–December 2026 | No fix |
| S9 | Profit depends on a few trades | The best 20 of 737 trades made 56% of the backtest profit. Without the best 40, about 7% of it is left | No fix. At today's costs on all 873 trades, the best 20 made 72% |
| S10 | The sample is small | 141 unseen trades show the backtest is too optimistic, not that the edge is zero. Being sure would take about 360 trades, or 2.5 years | Watched: average of the last 60 real trades |
| S11 | Costs were understated | The lab and v22's code use STT 0.10%; the broker charges 0.15%. The profit floor keeps slightly less than stated | Fixed in v23, on the dashboard, in the program template and in the research lab |
| S12 | Live results are a mix | Some live trades were closed by hand. Judge the program only on trades it closed itself | Fixed on the server: Analytics counts the two apart, and "Live against the backtest" and the quarterly study leave out trades closed by hand |
| S13 | v25's evidence is thin on the days it can trade now | Its main test passed on Mondays and Tuesdays. From Wednesday to Friday, all it can trade since NIFTY expires on Tuesdays, NIFTY made +1.3% a trade on 169 trades: 78%, not 95%. Corrected for lucky index moves and at the quoted spread +1.4%, 83%. Eight ideas to improve it failed, Mondays and Tuesdays in next week's contract among them (section 12). No contract it could buy on a Monday or Tuesday now passes either: 1 day left 36%, the expiring one 94% (53% with stops at the worst price of their minute), next week's 83%, SENSEX 68% on 18 trades (`research/trendday/calendar/montue.txt`). On unseen NIFTY days from Wednesday to Friday it is the weakest of the 12 sets of rules the program has had: profit factor 0.88 on 58 trades. v18's rules are the best there, 1.29 on 182, but not proven: 83% after counting 12 tries (`research/trendday/versions.txt`) | Decided 26 December: real money after its three paper sessions. Confirmed by the owner the same day, after seeing the comparison with every other version and the Monday and Tuesday test, against the advice to stay on paper |

October–December 2026 was profitable for both versions; the losses came from June to September.

Checked again with other price sources (136 unseen trades, one lot, ₹0.30 slippage, STT 0.15%): profit factor
0.97 with v19's rules, 0.87 with v21's and 0.79 with v22's. Each set of exits added since v19 helped the
backtest and hurt the unseen result.

## 3. Drawdown and account limits

100,000 simulated years each, built from real weeks kept in blocks:

| If the future looks like | Losing year | Middle result | Worst 5% | Typical drawdown | 1-in-20 drawdown | Hits the −30% halt |
|---|---|---|---|---|---|---|
| The backtest | 6% | +67% | −5% | −15.8% | −24.4% | 0.7% |
| All 878 trades | 16% | +46% | −16% | −17.2% | −30.5% | 10% |
| Only the unseen trades | 77% | −18% | −31% | −30.1% | −31.4% | 59% |

| ID | Problem | Evidence | Status |
|---|---|---|---|
| D1 | The halt is likely over a longer run | 38% within three years on all 878 trades | Accepted by the owner, 22 December 2026: size stays at one lot per ₹1,00,000 |
| D2 | v21 carries nearly the same risk | 17% losing year and 9% halt on all 878 trades | Accepted by the owner, 22 December 2026: size stays at one lot per ₹1,00,000 |
| D3 | The halt can lock in a loss | In the 2026 replay it stopped v22 just before the October–December recovery | Owner decides. Tested: a lower halt makes this worse |
| D4 | The halts do not cap a trade | The daily, weekly and −30% limits only block new entries; they never sell an open position | No fix: the stop on each trade is what limits it |
| D5 | The halt counts from the highest unrealised balance | Once hit, it stays until someone resets it | Watched: a message at −20%. Owner decides |
| D6 | Size drops at each ₹1,00,000 step | Just below a step the program trades one lot fewer, so losses are taken at the larger size and recovered at the smaller | Accepted by the owner, 22 December 2026: size stays at one lot per ₹1,00,000 |
| D7 | Long waits and losing streaks | 297 days without a new high and 20 of 61 losing months in the backtest. Expect 8–9 losses in a row in a 1-in-20 year | No fix. At today's costs: 315 days, and 29 of 72 months |
| D8 | Faults make it worse | With assumed rates of order faults, missed trades and heavy slippage, a losing year rises from 17% to 33% | Fixed in v23 as far as the order faults go |

## 4. Stress

NIFTY jumps against an open trade before the stop can act (modelled, sold 5% below the new price):

| Jump | Typical loss, % of account | 1-in-20 | Worst |
|---|---|---|---|
| 1% | 6.5% | 8.9% | 11.3% |
| 2% | 9.4% | 12.6% | 15.7% |
| 3% | 10.6% | 14.8% | 19.2% |
| 5% | 11.2% | 16.8% | 25.3% |
| 10% | 11.3% | 17.6% | 32.0% |

| ID | Problem | Evidence | Status |
|---|---|---|---|
| T1 | Slippage removes the profit | Break-even is ₹3.53 a side on all trades. Against the assumed ₹0.30, ₹1 a side takes away 22% of the profit and ₹2 takes 53% | Watched: a message when real fills cost more than ₹1. At today's costs break-even is ₹3.07. v25: real quotes put the spread at ₹0.40, so 0.11% of the price each way; its main test still passes at 1.0% each way and nothing is left at 2.6% (NIFTY alone 1.9%). A limit order first was tried in 16 ways and costs more than it saves |
| T2 | Stops slip more than assumed | Real quotes were 0.8% below the stop level on average, and 2.6% in a 1-in-20 case. That takes away about 11% of the profit | No fix |
| T3 | Late exits | 5 minutes late on every trade costs 10% of the profit; 15 minutes costs 35% | Alerts are quicker (F6, F12, F14) |
| T4 | The program dies with a trade open | With the broker's stop resting, it costs 69–84% of an average trade's profit, worst 6% of the account. With no stop at the broker, worst 14% | Fixed in v23 (F12, F15) |
| T5 | Size can outgrow the market | The best buyer covered 130 units 89% of the time, but 650 units (10 lots) only 21%. Quotes are from Oct–Nov 2026, not a panic | Not yet a problem at two lots. Owner decides on a lower cap before the account grows |

Real crash days were not the problem: v22 won on 6 of the 8 trades it took on the ten biggest NIFTY falls.

## 5. Market scenarios

| ID | Problem | Evidence | Status |
|---|---|---|---|
| M1 | Quiet markets lose money | 164 trades with India VIX at 12 or lower the evening before lost money overall | Watched, and measured: see sections 9 and 11. Owner decides |
| M2 | Profit needs wild days | The wildest 5% of days made about 60% of all profit. The calmest quarter lost heavily. Both are known only afterwards | No fix |
| M3 | A long flat market | 2015–2018 (modelled option prices): 575 trades, profit factor 1.03, so close to nothing for four years | No fix |
| M4 | Volatility falls while NIFTY stands still | A 30% fall typically costs 2% of the account, and 4% in a 1-in-20 case (modelled) | No fix |
| M5 | Weekly options could end | 670 of the 878 trades used weekly contracts | No fix: test again if it happens |

## 6. Rules and compliance

From search summaries, not the full rules. Not legal advice; the questions for counsel are in
[COMPLIANCE.md](COMPLIANCE.md).

| ID | Problem | Why it matters | Status |
|---|---|---|---|
| C1 | Market orders from algorithms | The broker's pages conflict: one says prohibited, another says converted to limit orders. A refused exit is the danger. Get the answer in writing | Owner: ask the broker in writing. v23 falls back to a limit order if a market order is refused |
| C2 | API access rules | A fixed IP address is required and there is an order-rate limit. On a normal day the program makes about 10 order requests an hour, against a limit of 1,000; only in a long trading halt did v23 go past it (F22). A breach could block API access | Owner. The address can now be changed without a new file. The rate is held down in v23.2 |
| C3 | Trading other people's money | A self-built algorithm is for its owner and close family. Managing outside money needs registration | Owner and counsel, before more outside money |
| C4 | Showing returns to investors | Backtests and reports may count as advertising | Owner and counsel |
| C5 | Tax | F&O is business income. Filing late loses the right to carry losses forward | Owner and accountant |

## 7. Pre-mortem: v22 has blown up. Why?

Ranked by likelihood times cost. The ranking is judgement; the evidence is above. Analytics → "Early signs" reads
the signs of every rank but 6 and 8 after each close, and sends one that turns on ([RUNBOOK.md](RUNBOOK.md), section 20).

| Rank | Cause | Items | Early sign | What prevents it |
|---|---|---|---|---|
| 1 | The profit was partly fitted to the past | S1–S7 | Average trade below zero after 60 new trades | Paper first; add no more exits to the same data |
| 2 | A long quiet market | M1–M3 | VIX under 12, small daily ranges | Smaller size, or a tested quiet-market rule |
| 3 | The program bought or sold twice | F1, F2, F4, F7 | Position differs from the Journal | Fix order handling before real money |
| 4 | The halt locked in the loss | D3, D5 | Drawdown past −20% | Decide in advance what happens at −20% and −30% |
| 5 | A position was left without a stop | F5, F6, F9, F12 | Balance or login errors in the log | Fix the faults; keep the broker's app open as a backup |
| 6 | A sudden jump during a trade | Section 4, F13 | None | Only smaller size helps |
| 7 | Size grew faster than liquidity | T5 | Slippage above ₹1 a side | Cap the lots; watch the slippage report |
| 8 | The rules changed | M5, C1–C3 | SEBI, exchange or broker circulars | Re-test before trading under new rules |
| 9 | Hand-closed trades hid the program's own result | S12 | Program-closed trades negative | Judge only trades the program closed |
| 10 | Luck was trusted | S9 | Missed trades, downtime | Keep the server up on every trading day |

## 8. How far to trust this

- The new price data matched the lab's old data on every overlapping trade, and v22's own code gave
  nearly the same June–December 2026 result as the replay.
- Sudden jumps, volatility falls and everything before December 2020 use modelled option prices.
- Fault rates in D8 are assumptions.
- **Do not pick a new version from the unseen data.** A few variants did better on it, but choosing
  one now would repeat the over-fitting.

## 9. The options, measured

One year of a ₹2,00,000 model account, 4,000 futures drawn from real four-week blocks of all 873 trades with
v21's rules and STT at 0.15%. "Weaker" is the same with half the profit per trade, which is closer to what
a strategy keeps once it leaves its backtest.

| Choice | Losing year | Halted at −30% | Middle result | 1-in-20 drawdown | Weaker: losing year | Weaker: middle result |
|---|---|---|---|---|---|---|
| As now: one lot per ₹1,00,000 | 19% | 5% | +38% | 30% | 44% | +7% |
| One lot per ₹2,00,000 | 10% | 1% | +24% | 22% | 28% | +11% |
| As now, but one lot once 20% down | 18% | 4% | +38% | 29% | 42% | +8% |
| As now, but halt at −20% | 23% | 34% | +34% | 21% | 47% | +3% |
| As now, but no trade after a quiet day (India VIX closed at 12 or lower) | 13% | 2% | +44% | 26% | 32% | +21% |

- **Size** is the strongest lever. If the profit is weaker than the backtest, one lot per ₹2,00,000 ends the
  middle year ahead of today's size with fewer losing years.
  **The owner chose to keep one lot per ₹1,00,000 (22 December 2026)**, knowing these figures.
- **A halt at −20%** is worse in every column but the drawdown.
- **The quiet-day rule**: chosen on trades up to 21 March 2024 only, it then raised the later profit by 7%
  and cut the drawdown. Against it: a search on shuffled volatility finds a gain this large 5% of the time,
  the option's own implied volatility does not show the same effect, and the idea came from looking at all the data.

## 10. The five tests of v23, 23 December 2026

Real NIFTY option prices, December 2020 to December 2026: 878 trades by v23's own rules, 737 of them from the years its
settings were chosen on and 141 that no setting was ever chosen on. One lot, ₹0.30 slippage a side, STT at 0.15%. The
marks were written down before each test ran. v23.2 makes the same 878 trades, to the minute and the tick, so the results
are its results too. Sections 2 to 5 used v22's rules or an earlier list of 873 trades, so their figures differ a little.

| Test | Mark | Result | |
|---|---|---|---|
| 1. Stress | No crash, gap or high-volatility trade costs more than 10% of ₹1,00,000. Still a profit at ₹1 slippage a side, and break-even at ₹2 or more. Still a profit when every stop fills at the worst price of its minute, and of the 3 minutes after it | Worst trade 6.0%. Days NIFTY fell 2% or more: 15 trades, profit factor 10.1. Days it opened 1% or more lower: 22 trades, 6.3. All trades 1.39; at ₹1 a side 1.28, at ₹2 1.15, break-even ₹3.25. Stops at the worst price of their minute 1.27, of the next 3 minutes 1.11, of the next 10 minutes 0.96 | **Passed** |
| 2. Scenarios | No what-if costs more than 30% of ₹1,00,000 | NIFTY jumps against the trade by 1%, 3%, 5%, 10%: 8.9%, 16.6%, 22.3%, 27.1%. Implied volatility falls by a fifth, a third, a half: 8.1%, 9.6%, 13.0%. Interest rate up 2 points: next to nothing. Worst of all: 27.7%, and about 20% from ₹2,00,000 up | **Passed** |
| 3. Monte Carlo, 20,000 years | Losing year 25% or less; halted at −30% in 10% of years or less; the drawdown of 1 year in 20 at most 35% | ₹2,00,000: 20%, 6%, 30%. ₹1,00,000: 19%, **18%**: halted too often. ₹3,00,000 and more: 16% or less, 10% or less. Half the profit gone: 45% losing years; all of it gone: 70%. Drawn from the unseen trades alone: 88%, and 54% halted | **Passed from ₹2,00,000**, on all trades |
| 4a. Walk-forward | Settings chosen again every six months on the past only: a profit after costs, and half or more of what the choice promised | 671 trades, profit factor 1.25 to 1.32; 50% to 78% of the promise | **Passed** |
| 4b. Unseen trades | The 141 trades no setting was chosen on make a profit after costs | Profit factor 0.91: a small loss (December 2020 to May 2021 1.03, June to December 2026 0.85) | **Not passed** |
| 5. Pre-mortem | Every cause has a tested guard, a decision by the owner, or is named as open | The table below. It found F22 to F30 | **Done** |

**What was tried for 4b, and why the rules were left alone.** Of 27,648 combinations of exit settings, 26% make a profit on the
unseen trades and none of the best 1% does. Of 69 simple entry filters, the best is no better than shuffled data
gives one time in four. The quiet-day rule of section 9 lifts the unseen profit factor from 0.91 to 0.99, still short.
Stopping after a run of bad trades does not help. Picking whatever setting happens to win on these 141 trades would turn
the test green and prove nothing: the trades would no longer be unseen.

**Markets it was never tuned on:** BANKNIFTY 1.32 (171 trades), SENSEX 1.03 (396 trades), of which 0.87 on the 191 days
without a NIFTY trade. Those 191, BANKNIFTY and the 141 unseen NIFTY trades together, 503 in all: 1.05, a small plus that
luck explains. So the edge is neither shown nor ruled out. The next 60 real trades are the first check (section 7, rank 1).

**The regime matters more than the crash.** The worst six months of the six years were April to October 2026: quiet and
choppy. India VIX at 12 or lower the evening before: 0.83. Between 14 and 17: 1.85.

### Pre-mortem of v23.2: each cause and its guard

Order faults were tested on a simulated Angel that runs the program's own trading loop: 95 planned faults, 26 halts of the whole exchange, 33 long halts, empty order
numbers and cut-short lists, and 1,200 days with random faults. None ended with a wrong position (v23: 12 of 600 days did).

| Cause | Guard | Tested | Still open |
|---|---|---|---|
| The edge is weaker than the backtest, or gone | Weekly loss limit, a pause after 4 losses in a row, the −30% halt, the early sign after 60 trades | Tests 3 and 4 | **Yes.** No code can fix it: size and patience. Owner decides |
| A long quiet market | Early sign on VIX; the quiet-day rule is measured (section 9) | Test 4 | **Owner decides** |
| Bought or sold twice, or left short | Every order written down first and looked up; late, old, blank and cut-short lists not believed (F1, F2, F23 to F27) | Bench. A sale without an answer while both lists run up to 2 minutes late: sold once (v23 sold twice from 28 seconds) | |
| A trade without a stop at the exchange | Placed right after the fill, asked for again every 30 seconds, an alert after 30 seconds (F12, F26, F30) | Bench | |
| The exchange or Angel is down during a trade | Tries go on, spaced out (F22); alert | Bench: shut for 4 minutes up to the rest of the day | Shut until the close: nobody can sell, and the alert says so |
| A sudden jump past the stop | None but size | Test 2 | The loss is the size's: 27% of ₹1,00,000 at a 10% jump |
| Two copies, or two algorithms, on one account | The server takes one start at a time and refuses a second (F18) | Backend tests | A copy started by hand on the VM: never do that |
| The server dies, restarts, or its disk fills | The state is written in one step with a copy; the trade is taken up again; the log cannot end the program (F4, F7, F15, F28) | Bench | |
| A new version goes in, or an old one back, with a trade open | Both read the same state file | Bench: between days, with a trade open and just after a buy, both ways | Not on purpose: upload with no trade open |
| Stop is pressed while Angel refuses everything | It tries for 55 seconds, then says the trade is still open; Angel's stop stays | Bench: 6 of the 1,200 days | Press Start: it sells and books the trade |
| Hand trades in the same account | Reported (F17) | Bench | Owner decides whether to stop them |
| Size grows past the market, or past the fixed limits | At most 10 lots. The daily and weekly loss limits are fixed amounts, so they stop a larger account sooner | T5 | Owner decides before the account grows |
| The halt locks in a loss | A message at −20% | Section 9 | Owner decides beforehand what happens at −30% |
| The real Angel does something the simulated one does not | Paper sessions send no orders, so they cannot show it | Not tested | **Yes.** One real lot first: [RUNBOOK.md](RUNBOOK.md), section 21; then one lot a day with the app open |
| Angel stops taking market orders from algorithms (C1) | A refused market sale goes again as a limit order | Bench | Owner asks Angel in writing |

v24 has all of these guards, with two differences: after Stop it tries for 90 seconds, not 55, and it says so when the open
trade's price has not moved for 3 minutes. It also buys nothing while the best offer is more than 3% above the last price. How it
was tested is in [PROGRAM_CHANGELOG.md](PROGRAM_CHANGELOG.md).

## 11. The tests v24 failed: what a better entry can and cannot fix, 24 December 2026

The validation study failed v24 on eight tests. Its results were reproduced here to the trade (268 trades, +1.20%, profit factor 1.14, 79%), then
better entries were looked for on the years the rules were built on, on SENSEX and BANKNIFTY, and on 2015 to 2020. Plan, code and every
round: [research/entry](../research/entry/README.md).

**One change helped: no new trade on a day when India VIX closed at 12 or lower the evening before.** Entries, exits and size stay v24's.

| Test | v24 | With the rule | Mark | |
|---|---|---|---|---|
| Chance that the average trade makes money, 268 days it was not built on, the program's own fills | 79% | 83% | 95% | **Not passed** |
| The same with 631 SENSEX and BANKNIFTY trades (the one-lot test) | 77% (79% in the study, which measured what real fills lose on more trades) | 88% | 80% | **Passed** |
| Cross-validation: paths in profit | 8 of 9 | 9 of 9 | 90% | **Passed** |
| Bought a minute late, from the program's real first minute | 68% kept | 72% kept | 70% | **Passed**, barely |
| White, Hansen, with every new try counted | 0.110, 0.035 | 0.133, 0.025 | 0.05 | White **not passed** |
| Deflated Sharpe | 0.03 | 0.09 | 0.95 | **Not passed** |
| All settings moved up to 20%: share that keeps half the profit | 53% | 41% (the VIX level moves too) | 90% | **Not passed** |
| Price sources agree | 94% to 98% | the same | 99% | Harmless: the trades come out the same |

- **Over all 881 trades** the rule leaves out 164, lifts the profit factor from 1.38 to 1.50, keeps 107% of the profit and makes the worst fall a fifth smaller.
  Any level from 11.5 to 12.5 does much the same.
- **It is a small plus, not a cure.** The days since December 2020 had been measured with it before (section 9). Its only first look was 2017 to 2020,
  and there it changed nothing: +3.8% a trade before, +3.7% after. SENSEX and BANKNIFTY helped to choose it, so 88% flatters it.
- **Deflated Sharpe and White cannot be fixed in the program.** They count how many settings were tried, so every new search makes them harder to
  pass. Only frozen rules and new days help. At about 10 trades a month the 95% takes some 8 months if new trades go like the backtest, and over 3 years if they go like the 268.
- **What did not help:** the breadth of the 50 stocks, the day's range, smoothed prices, buffers, 1,364 other kinds of entry over 11 years (the best one
  fell apart on real option prices), and strikes deeper in the money.
- **One lead to watch, not a rule:** v24's trades on days when the 50 stocks had traded more shares than usual by the breakout averaged +3.3%, the others +0.9% (1,967 trades
  outside the 268). It was not tried on the 268 days. Only days still to come can judge it.
- **2015 to 2020 with modelled option prices:** 718 trades outside the judged days made +0.1% on average, the same picture as M3.

## 12. v25: another entry, and the tests v24 failed, 24 December 2026

The owner's condition for a new version: the main test at 95% or more, and a clear edge. No setting of the breakout entry got there (section 11), so
the entry was replaced. v25 buys on **trend days**: once NIFTY stands 1.75 times its usual distance from the previous close, between 11:45 and 13:59.
Contract, size, stops, exits and halts are v24's. Plan, code and every result: [research/trendday](../research/trendday/README.md).

| Test | v24 | v25 | Mark | |
|---|---|---|---|---|
| **Main test**: chance that the average trade makes money, on option prices of days the entry was not chosen on (NIFTY, BANKNIFTY, SENSEX) | 85% | **99.4%** | 95% | **Passed** |
| The same on NIFTY alone | 81% | 94.4% | 80% | **Passed** |
| The signal alone, NIFTY 2008 to 2014, never opened before | 53.5% | 99.9% | 95% | **Passed** |
| Cross-validation: paths in profit | 8 of 9 | 9 of 9 | 90% | **Passed** |
| Bought a minute late | 68% kept | 94% kept | 70% | **Passed** |
| White, Hansen | 0.110, 0.035 | 0.025, 0.015 | 0.05 | **Passed**, among 180 neighbouring settings |
| All settings moved up to 20% at once: share that keeps half the profit | 53% | 91% | 90% | **Passed**, barely. On the unseen trades alone 69% |
| Deflated Sharpe, which counts the tries | 0.03, on its own tuned years | 0.98, on the main test's days | 0.95 | **Passed**, counting the three rules ever looked at on those days. NIFTY alone 0.77, not enough by itself |
| Price sources agree | 94% to 98% | 94% to 96% on the new prices | 99% | Not passed, harmless: on the 7 days of 2020 that two sources share, v25 makes the same 7 trades |

**The program makes the rule's trades.** Its own trading loop, run over every one of these NIFTY days with real prices and a simulated Angel, made 128 trades: +4.2% of the
premium each, profit factor 1.51. With them in place of the rule's own, the main test gives 99.7%, and 99.2% if every stop fills at the worst price of its minute.

**Correction, 26 December 2026: this is not shown on the days v25 can trade now.** NIFTY has expired on Tuesdays since September 2025, so v25 can only buy from Wednesday to Friday. The main test passed on its
Mondays and Tuesdays:

| Trades of v25's rule | Number | Average, % of the premium | Chance it makes money |
|---|---|---|---|
| Main test, Monday and Tuesday | 124 | +7.3% | 99.8% |
| **Main test, Wednesday to Friday** | 87 | +1.5% | **68.9%** |
| NIFTY, Wednesday to Friday, with the days it was chosen on | 169 | +1.3% | 78.1% |
| the same, since September 2025 only | 59 | −1.6% | 29.9% |

No cause was found: the signal is as good on those days in 18 years of index prices, and a contract with more days left pays the same on the same signal. It may be luck, but that is not shown (S13).

**What is still weak.** It is an edge, not a promise:

- **The main test is wider than the one v24 failed.** It adds NIFTY and BANKNIFTY days of 2020 and 2021 that nobody had opened, and SENSEX and BANKNIFTY of 2026.
  On the old test's days alone v25 has 91 trades: +2.5% each and 84%, too few to pass by themselves.
- **NIFTY since the end of May 2026 lost 2.2% a trade** (28 trades, profit factor 0.75). v24 lost there too, on three times as many trades.
- **2023 and 2025 made nothing.** NIFTY alone from 2024 to 2026: +1.35% a trade, 76% on its own.
- **It trades about once a week**, on Wednesday to Friday with today's Tuesday expiries, so the 60 trades of the early sign (section 7) take more than a year.
- **It earns less than v24's backtest promised.** v24's figure came from the days its settings were chosen on.
- On v24's own tuned years v24 still looks better. On the days neither was chosen on, v25 made about twice as much with a third of the trades and a third of the worst fall.
- One correction was made after the look. It added six trades and left the 99.4% as it was; both runs are kept.

**The owner kept one lot per ₹1,00,000 of balance for v25 (24 December 2026)**, so one lot below ₹2,00,000. The other choice was never to go under two lots. In 20,000 years drawn from real weeks,
most of them from days the entry was chosen on, the rule gives a middle year of +5% against +14% and a losing year in 41% against 22%, but a smaller worst fall (one year in ten: 16% against 21%)
and hardly ever the −30% halt (0.04% against 2%). v25 needed no change.

**New order handling in v25**, because a trend day can last for hours and a breakout lasts a minute or two:

| ID | Problem | What happens | Seen in | Known by | Status |
|---|---|---|---|---|---|
| F35 | The disk is full while a trade is open, and the program is started again | The state file could not be saved, so the program knows of no trade today and buys again while the signal is there | v24 (1 of 420 random days) | Reproduced | Fixed in v25: a note of the day's purchase is kept in a second file, written before the buy. The open trade itself stays under Angel's stop and is reported, not managed |
| F36 | Every buy fails (refused, rejected or no answer) | With a signal that lasts, a new buy every 20 seconds: over 100 orders | v25, before the fix | Reproduced | Fixed in v25: 20 seconds, then twice as long each time, up to 15 minutes; at least 5 minutes after a buy Angel never answered |
| F37 | A session is missing from Angel's candles, or its last candle is | The move would be measured from the wrong close | v25, before the fix | Reproduced | Fixed in v25: Angel's own previous close has to agree within 0.3%, otherwise no trade that day |

**Not known yet:** v25 has only met a simulated Angel. New on the real one are three requests for 36 days of candles before the market opens, and the previous close Angel quotes for NIFTY.
The program writes both into its log every morning.
