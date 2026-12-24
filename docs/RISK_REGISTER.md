# Risk register: the trading program, v21 to v25

Every problem found in the risk review of 22 December 2026, and what was done about each the same day.

- **Fixed in v23**, **Fixed in v23.2**, **Fixed in v24**, **Fixed in v25**: that program file has the fix. It counts once the
  owner uploads it. v23.2 and v24 are two separate builds on v23, and both have every fix of v23. v24 (first built as v23.3; only
  the label changed) has the fixes of F22 to F30, built a second time, and F32 to F34. It was not tested for F35 to F38, or for
  F40 to F45. v25 is v24 with another entry (section 12) and the fixes of F46 to F48.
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

On 23 December 2026 the owner had v23 put through five tests (section 10). They found nineteen more faults in its order
handling, F22 to F30, F35 to F38 and F40 to F45, and one in the server, F31. Building the first nine fixes again as v24 found
three more, F32 to F34. All twenty-two are fixed in v23.2, which changes nothing else.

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
| F2 | The same on a sell | Sells twice and is left short; only a warning is logged | v21, v22 | Reproduced | Fixed in v23, the same way, unless the order list itself is more than about 10 seconds behind: fixed in v23.2 (F35). Server: a stop that booked no sale says so, instead of "sold on its way out" |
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
| F13 | A fast fall jumps past the resting stop | The stop will not sell more than 5% below its trigger, so it can stay unfilled. In 17 recorded sessions, prices passed that limit in 0.7% of stop crossings | v22 | Read, measured | No change needed while the program runs: it sells by itself, 1.5 seconds after such a jump in the test. It matters only if the program is down at that moment, or if the price it reads stands still (F36) |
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
| F26 | Angel gives an order number and there is no order behind it | The program waits for that sale until 15:20, or the trade has no resting stop | v23 | Reproduced | Fixed in v23.2: sent again after about 30 seconds, once an order list that is sure to be up to date does not have it (F35) |
| F27 | The order list stands still | The sale waits until the list moves again | v23 | Reproduced | Fixed in v23.2: the sale goes out, and a fill in any of Angel's lists closes the trade. What may have been sold already is not sold again (F35) |
| F28 | The log cannot be written (a full disk, a closed pipe) | The program ends with the trade open | v23 | Reproduced | Fixed in v23.2: printing can no longer end it |
| F29 | The balance is read while a buy is not yet confirmed | The cost of that buy is taken for money withdrawn, which moves the day's limits | v23 | Reproduced | Fixed in v23.2: no such check until the buy is confirmed |
| F30 | Angel refuses the stop several times | Up to about 4 minutes without a stop at the exchange; the program watches the price meanwhile | v23 | Reproduced | Fixed in v23.2: tried again every 30 seconds. Server: alert |
| F31 | The program crashes, is killed, or cannot start (one failed login at 09:05 is enough) | The server wrote "restarting" five times and never started it. An open trade was left to its stop at the exchange, and the program stayed down, the next mornings too, until someone pressed Start | The server | Reproduced: found by killing v23.2 with a trade open under the real server | Fixed on the server: one wait of 30 seconds, then a real start, at most 5 times a session; the count ends with the session. TRADE LEFT OPEN is not sent while a restart is due, so nobody sells by hand just as the program takes the trade up again |
| F32 | Angel's gateway answers a cancel instead of Angel ("too many requests", an error page) while the order list is down | Taken for a cancelled stop: the program sells while the stop still rests, and that can sell the same lots again | v23 | Reproduced | Fixed in v23.2 and v24: an answer without a status is no answer |
| F33 | Angel answers no cancel request, while its order list is fine | The sale waits for that answer. If Stop is pressed, the program ends with the trade open | v23 | Reproduced | Fixed in v23.2, v24 and the program template: after 10 seconds Angel's own stop does the selling, moved up to just under the price |
| F34 | The answer to a stop order is lost and the trade is sold before Angel's list shows that order | The stop stays resting after the sale; if it is hit it sells what is no longer held | v23 | Reproduced | Fixed in v23.2 and v24: looked for after the sale and cancelled. v23.2 also writes every stop and every change of it down before it is sent, takes the stop over as soon as any list shows it, and looks again at the next start that day. If the program is being stopped and Angel's list is more than about 2 minutes behind, a message says so (section 10) |
| F35 | All of Angel's lists stand still, or give only errors, just as the trade is sold or its stop is hit | They go on showing the trade as held, and the program sold it a second time: left short | v23, and the program template | Reproduced: of 112 test cases v23 failed 48, 32 of them short | Fixed in v23.2 and in the template: before anything that sells goes out a second time, one lot is bid for at ₹0.05, which cannot fill, and cancelled at once. An order list that shows it has every order Angel took before it. Until then nothing more is sold, and the program says so every minute. Server: alert |
| F36 | The option's price stands still at Angel while the option itself falls through the stop and past its limit | The program sells by that price, so it saw nothing to sell. The stop at the exchange was hit and could not fill (F13). Open until 15:10, with no alert | v23 | Reproduced. Rare: in 878 real trades the price stood still for 3 minutes or more once | Fixed in v23.2: a price that has not moved for 3 minutes is reported, and a stop that was hit and does not fill while the price stands still is sold about a minute later. Server: alert |
| F37 | Angel's order list is wrong or cannot be read just as a sale fills only in part, or as the price falls through the stop | Nothing says what is left to sell. v23 ended short in 66 of 432 test cases; in others the rest stayed unsold until Angel's own square-off around 15:20. One lot alone cannot fill in part | v23 | Reproduced | Fixed in v23.2: Angel is asked for that one order by itself. What it says of a finished order cannot change, so it is kept with the trade and no list that is behind can undo it. If that answer cannot be used either, nothing more is sold until the order list is up to date (F35) |
| F38 | The server's disk is full when the program buys or sells | A buy that could not be written down is forgotten in a crash, and bought again. A finished trade whose line could not be written stayed open in the books, and was sold again or got a new stop | v23 | Reproduced | Fixed in v23.2: no buy that cannot be written down first (v24 has this too). A finished trade is booked and closed at once, and its line is written when there is room |
| F39 | The best offer is far above the last price at the moment of buying | The program buys at market and pays that offer; it never looks at bid and offer first | v23, v23.2 | Read. Rare: of 60,240 quotes for the options it would buy, recorded on 9 days, none was more than 2.6% above the last price | **Owner decides**, because a guard changes when the program buys. v24 has one: no buy while the best offer is more than 3% above the last price, looked at again every 20 seconds. The same guard for v23.2 is built apart and not in it |
| F40 | Angel answers no cancel, and the price has fallen through the limit of the resting stop | The stop cannot fill, and nothing may be sold beside it. The trade stayed open until Angel's own square-off around 15:20, and nothing said so | v23, and the program template | Reproduced | Fixed in v23.2 and in the template: a sale that is not done is always told, after 3½ minutes at the latest (template: 90 seconds), and every few minutes from then on. Once an order list that is sure to be up to date shows that nothing of the stop has sold, the stop is moved down to where it can sell. If Angel does not change it either, only the app is left, and the alert says so. Server: alert |
| F41 | Angel answers that the stop is cancelled, and it is not | The program sells, and the stop rests on. When the price falls to it, it sells the same lots again: left short | v23, and the program template | Reproduced: v23 ended short in 84 of 1,080 test cases and never said so | Fixed in v23.2 and in the template: a stop whose end no list has shown counts as resting. No second one is put beside it, nothing is sold beside it once the price has been at it, and after the sale it is looked for at once, and again and again until a list that is sure to be up to date shows its end |
| F42 | The server dies between two steps of a sale or of its booking | v23 books the sale twice when it dies just after writing the trade's line. When it dies while a sale is unanswered and the lists lag, it sells again: left short | v23 | Reproduced: the program was killed just before every request to Angel and every write of 21 trades | Fixed in v23.2: whatever is about to be sent is on file first. The next start finds out what became of it, books the sale once and at the price it really got, and sells only what is still held. The template keeps to the same order of steps |
| F43 | Angel refuses a sale, the alert asks for a sale by hand, and somebody sells in the app while Angel's lists stand still | The program goes on trying, and an old list shows the trade as held: sold again, left short | v23, and the program template | Reproduced: short in 48 of 132 test cases | Fixed in v23.2 and in the template: from 15 seconds after such an alert, each further try to sell needs an order list no more than 10 seconds behind that shows the trade as still held (F35), and no new stop is put in place, not even when a Stop ends with the trade open. The next start after such a Stop goes by the same rule |
| F44 | Somebody cancels the program's stop in the Angel app and sells the trade there some seconds later. Angel does the same when it squares off around 15:20 | The program took the missing stop for a fault and put a new one in place at once. Hit later, it sold the same lots again: left short | v23, and the program template | Reproduced: v23 ended short in 97 of 240 test cases, in 9 of them with Angel's lists in order (the server had gone down and come back meanwhile) | Fixed in v23.2 and in the template: a stop that somebody else cancelled is not put back for 60 seconds, and then only for what an order list no more than 10 seconds behind shows as still held (F35). The program says at once that no stop rests. Its own sale waits half a minute and looks first; after Stop or Sell now it sells as soon as an order list made since then shows the trade as held |
| F45 | Somebody places a second stop in the app, beside the program's own | When the price falls to them both sell: left short. With one lot for each ₹1,00,000, Angel would normally refuse the second one for lack of margin | v23, and the program template | Reproduced: short in all 27 test cases | Fixed in v23.2 and in the template: v23.2 cancels its own stop and manages the other one like it; the template takes its own off and watches the price itself. Before a sale, whatever would sell the trade is cancelled, whoever placed it. No stop is placed for lots that the order list already shows as sold |

Where the fixes are tested. The program: on a simulated Angel that runs its own trading loop, every fault above at least
once (section 10). The template: its own self-test and `backend/tests/test_program_template_orders.py`. The server, in
`backend/tests/`: `test_stop_once.py` (F5, F18, F19), `test_crash_restart.py` (F31), `test_server_address.py` (F16),
`test_api.py` and `test_trade_watch.py` (F20 and the alerts), `test_program_records.py` (F21), `test_early_signs.py`
(S12).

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
| T1 | Slippage removes the profit | Break-even is ₹3.53 a side on all trades. Against the assumed ₹0.30, ₹1 a side takes away 22% of the profit and ₹2 takes 53% | Watched: a message when real fills cost more than ₹1. At today's costs break-even is ₹3.07 |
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
settings were chosen on and 141 that no setting was ever chosen on. One lot, ₹0.30 slippage a side (half the gap between
bid and offer was ₹0.20 to ₹0.28 on 9 recorded days), STT at 0.15%. The marks were written down before each test ran.
v23.2 makes the same 878 trades, to the minute: 860 of them order for order as v23, and 18 with the sale at most 5
seconds apart. So the results are its results too. Sections 2 to 5 used v22's rules or an earlier list of 873 trades, so
their figures differ a little.

| Test | Mark | Result | |
|---|---|---|---|
| 1. Stress | No crash, gap or high-volatility trade costs more than 10% of ₹1,00,000. Still a profit at ₹1 slippage a side, and break-even at ₹2 or more. Still a profit when every stop fills at the worst price of its minute, and of the 3 minutes after it | Worst trade 6.0%. Days NIFTY fell 2% or more: 15 trades, profit factor 10.1. Days it opened 1% or more lower: 22 trades, 6.3. All trades 1.39; at ₹1 a side 1.28, at ₹2 1.15, break-even ₹3.25. Stops at the worst price of their minute 1.27, of the next 3 minutes 1.11, of the next 10 minutes 0.96 | **Passed** |
| 2. Scenarios | No what-if costs more than 30% of ₹1,00,000 | NIFTY jumps against the trade by 1%, 3%, 5%, 10%: 8.9%, 16.6%, 22.3%, 27.1%. Implied volatility falls by a fifth, a third, a half: 8.1%, 9.6%, 13.0%. Interest rate up 2 points: next to nothing. Worst of all: 27.7%, and about 20% from ₹2,00,000 up | **Passed** |
| 3. Monte Carlo, 20,000 years | Losing year 25% or less; halted at −30% in 10% of years or less; the drawdown of 1 year in 20 at most 35% | ₹2,00,000: 20%, 6%, 30%. ₹1,25,000: 14%, 9%, 31%. ₹1,00,000: 19%, **18%**: halted too often. ₹3,00,000 and more: 16% or less, 10% or less. Half the profit gone: 45% losing years; all of it gone: 70%. Drawn from the unseen trades alone: 88%, and 54% halted | **Passed from ₹1,25,000**, on all trades |
| 4a. Walk-forward | Settings chosen again every six months on the past only: a profit after costs, and half or more of what the choice promised | 671 trades, profit factor 1.25 to 1.32; 50% to 78% of the promise | **Passed** |
| 4b. Unseen trades | The 141 trades no setting was chosen on make a profit after costs | Profit factor 0.91: a small loss (December 2020 to May 2021 1.03, June to December 2026 0.85) | **Not passed** |
| 5. Pre-mortem | Every cause has a tested guard, a decision by the owner, or is named as open | The table below. It found F22 to F38 and F40 to F45 | **Done** |

**What was tried for 4b, and why the rules were left alone.** Of 27,648 combinations of exit settings, 26% make a profit on the
unseen trades and none of the best 1% does. Of 69 simple entry filters, the best is no better than shuffled data
gives one time in four. The quiet-day rule of section 9 lifts the unseen profit factor from 0.91 to 0.99, still short.
Stopping after a run of bad trades does not help. Picking whatever setting happens to win on these 141 trades would turn
the test green and prove nothing: the trades would no longer be unseen.

**Markets it was never tuned on:** BANKNIFTY 1.32 (171 trades), SENSEX 1.03 (396 trades), of which 0.87 on the 191 days
without a NIFTY trade. Those 191, BANKNIFTY and the 141 unseen NIFTY trades together, 503 in all: 1.05, a small plus that
luck explains. So the edge is neither shown nor ruled out. The next 60 real trades are the first check (section 7, rank 1).

**A second study, not checked here,** ran the file of v24, which has the same rules, on NIFTY options of 2017 to 2020 as
well (branch `risk-work`, `docs/VALIDATION.md`, section 10). Those 124 trades made a profit (profit factor 1.86). All
268 trades the rules were not built on: 1.14, and a 79% chance that the average trade makes money. Its mark was 95%, and
its call is no real money for now.

**The regime matters more than the crash.** The worst six months of the six years were April to October 2026: quiet and
choppy. India VIX at 12 or lower the evening before: 0.83. Between 14 and 17: 1.85.

### Pre-mortem of v23.2: each cause and its guard

Order faults were tested on a simulated Angel that runs the program's own trading loop: 95 planned faults; 26 halts of
the whole exchange; 33 long halts, empty order numbers and cut-short lists (one sale came 53 seconds after a 45-minute
halt had ended; the mark was 20); 2,964 cases of lists that are late, stand still or give errors; 3,936 of answers from
Angel's gateway instead of Angel, stops nobody answered for and full disks; 1,080 of a cancel that Angel confirms and
does not make; 2,772 of somebody selling, buying, or placing and cancelling orders by hand meanwhile; 3,040 days with
random faults, and 3,000 on which several of all these came at once. The program was also killed 9,420 times, just
before every request to Angel and every write of a trade, and started again.

No random day ended with a wrong position. 270 of the other cases ended short, in one of these four ways. The program
said so in all but one:

- 96: Angel never answered for the stop order, its order list was more than 2 minutes behind, and Stop was pressed in that time.
- 154: orders placed by hand within seconds of the program's own, or beside a stop that still rested. The one not told is among them.
- 17: Angel falsely said "cancelled" six times in a row while all its lists stood still.
- 3: the server went down within a second after the sale, and no list was up to date when it came back.

Where nobody could tell whether a trade was sold, it stayed open until Angel's square-off around 15:20, and the program
said so every minute. A trade sold while all lists stood still until the close is booked by the next start. v23 did
worse on the same kinds of test: a wrong position on 12 of 600 random days, in 111 of 276 gateway cases, in 84 of 1,080
false cancels, none of them told, and in 239 of 1,452 cases of orders by hand. When the answer to its stop order was
lost and Angel's lists stood still, it bought the same option six times.

| Cause | Guard | Tested | Still open |
|---|---|---|---|
| The edge is weaker than the backtest, or gone | Weekly loss limit, a pause after 4 losses in a row, the −30% halt, the early sign after 60 trades | Tests 3 and 4 | **Yes.** No code can fix it: size and patience. Owner decides |
| A long quiet market | Early sign on VIX; the quiet-day rule is measured (section 9) | Test 4 | **Owner decides** |
| Bought or sold twice, or left short | Every order written down first and looked up; late, old, blank and cut-short lists not believed; words from Angel's gateway are no answer; an order the lists do not settle is asked for by itself; nothing sold a second time without proof that the order list is up to date; "cancelled" is not believed until a list shows it (F1, F2, F23 to F27, F32 to F35, F37, F38, F41) | Bench. Lists up to 2 minutes late, standing still for a minute or the rest of the day, or giving errors only: sold once (v23 sold twice from 28 seconds) | **In part.** While nobody can tell whether the trade is sold, nothing is sold, at worst up to Angel's own square-off around 15:20. That holds for the first sale too when Angel never answered for the stop order, or when the price was at the stop as it was cancelled: that stop may have sold. No stop may rest at Angel meanwhile. The alert says so once a minute. Chosen because a short has no limit. Of 1,872 test cases with a half-filled sale or a price past the stop, none ended short; in 460 part of the trade stayed open until then |
| A stop order is left at the exchange after the trade is sold | A stop nobody answered for is taken over as soon as any list shows it, looked for after the sale, and again at the next start that day (F34) | Bench | **In part.** All of this at once: Angel never answers for the stop order, its order list is more than about 2 minutes behind or stands still, and Stop is pressed in that time. The trade is then sold and that stop may still rest. The alert says so: cancel it in the Angel app ([RUNBOOK.md](RUNBOOK.md), section 18) |
| Someone sells by hand, and the program sells too | Once it has asked for a look in the app, or somebody else has cancelled its stop, it sells nothing more until an order list no more than 10 seconds behind shows the trade as still held, and puts no new stop in place meanwhile (F37, F43, F44). A stop placed by hand takes the place of its own (F45) | Bench: 2,772 cases; 154 of them short. Of the 1,452 that v23 ran too, 70 (v23: 239) | **In part.** A sale by hand in the same seconds as the program's own, or while its stop still rests at Angel and is hit right after. Angel normally refuses the second kind for lack of margin. Use Stop on the dashboard, or cancel the program's open orders in the app first and then sell ([RUNBOOK.md](RUNBOOK.md), section 18) |
| A trade that should be sold is not, and nobody knows | Every way of waiting is told: at once when Angel refuses, after a minute when the lists cannot be trusted, after 3½ minutes whatever the reason (F40). An error that comes back on every pass is told as well | Bench | **In part.** Angel neither cancels nor changes a stop that the price has fallen through: only the app can sell, or Angel's square-off around 15:20 |
| The price the program reads is wrong, missing or stands still | A jump is read twice. An alert after 30 seconds without a price, or 3 minutes without a change. The stop at the exchange does not need that price; one that was hit and does not fill is sold (F10, F14, F36) | Bench | A wrong price that moves and looks normal |
| A trade without a stop at the exchange | Placed right after the fill, asked for again every 30 seconds, an alert after 30 seconds (F12, F26, F30) | Bench | |
| The exchange or Angel is down during a trade | Tries go on, spaced out (F22); alert | Bench: shut for 4 minutes up to the rest of the day | Shut until the close: nobody can sell, and the alert says so |
| A sudden jump past the stop | None but size | Test 2 | The loss is the size's: 27% of ₹1,00,000 at a 10% jump |
| Two copies, or two algorithms, on one account | The server takes one start at a time and refuses a second (F18) | Backend tests | A copy started by hand on the VM: never do that |
| The server dies, restarts, or its disk fills | The state is written in one step with a copy; the trade is taken up again; the log cannot end the program; no buy that cannot be written down, and a finished trade is closed whether or not its line can be written; what is about to be sent is on file first (F4, F7, F15, F28, F38, F42) | Bench: killed 9,420 times, before every request and every write | **In part.** The server goes down within about a second after the sale, with no answer for the stop order and every list standing still, and the price falls 60% before it is back: short, and told at once (3 cases) |
| A new version goes in, or an old one back, with a trade open | Both read the same state file | Bench: between days, with a trade open and just after a buy, both ways | Not on purpose: upload with no trade open |
| Stop is pressed while Angel refuses everything | It tries for 55 seconds, then says the trade is still open, or may be sold already. Angel's stop stays if no sale was sent | Bench: on 27 of the 3,040 random days a trade stayed open, told each time | Look in the Angel app, then press Start: it looks again, sells what is left and books the trade |
| Hand trades in the same account | Reported (F17) | Bench | Owner decides whether to stop them |
| Size grows past the market, or past the fixed limits | At most 10 lots. The daily and weekly loss limits are fixed amounts, so they stop a larger account sooner | T5 | Owner decides before the account grows |
| The halt locks in a loss | A message at −20% | Section 9 | Owner decides beforehand what happens at −30% |
| The real Angel does something the simulated one does not, such as refusing the ₹0.05 bid of F35 or answering for one order in another form (F37) | Paper sessions send no orders, so they cannot show it. An answer it does not know is no answer: it then goes by the lists | Not tested | **Yes.** One real lot first, which tries both: [RUNBOOK.md](RUNBOOK.md), section 21; then one lot a day with the app open |
| Angel stops taking market orders from algorithms (C1) | A refused market sale goes again as a limit order | Bench | Owner asks Angel in writing |

v24 has the guards for F1 to F34, with three differences: after Stop it tries for 90 seconds, not 55; it says so when
the open trade's price has not moved for 3 minutes, but does not sell a stop that was hit and does not fill meanwhile
(F36); and it buys nothing while the best offer is more than 3% above the last price (F39). It was not tested for F35 to
F38, or for F40 to F45. How it was tested is in [PROGRAM_CHANGELOG.md](PROGRAM_CHANGELOG.md). v25 has
v24's order handling and three more guards (F46 to F48, section 12).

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

**New order handling in v25**, because a trend day can last for hours and a breakout lasts a minute or two. (Before the two branches were
brought together these were F35 to F37.)

| ID | Problem | What happens | Seen in | Known by | Status |
|---|---|---|---|---|---|
| F46 | The disk is full while a trade is open, and the program is started again | The state file could not be saved, so the program knows of no trade today and buys again while the signal is there | v24 (1 of 420 random days) | Reproduced | Fixed in v25: a note of the day's purchase is kept in a second file, written before the buy. The open trade itself stays under Angel's stop and is reported, not managed |
| F47 | Every buy fails (refused, rejected or no answer) | With a signal that lasts, a new buy every 20 seconds: over 100 orders | v25, before the fix | Reproduced | Fixed in v25: 20 seconds, then twice as long each time, up to 15 minutes; at least 5 minutes after a buy Angel never answered |
| F48 | A session is missing from Angel's candles, or its last candle is | The move would be measured from the wrong close | v25, before the fix | Reproduced | Fixed in v25: Angel's own previous close has to agree within 0.3%, otherwise no trade that day |

**Not known yet:** v25 has only met a simulated Angel. New on the real one are three requests for 36 days of candles before the market opens, and the previous close Angel quotes for NIFTY.
The program writes both into its log every morning.
