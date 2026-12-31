# What is a faster order worth? (31 December 2026, asked for by the owner)

v24's buys and sells on real five-second prices, 170 breakouts on 43 days (23 September to 29 December 2026), and on
all 1,115 trades since 2017 where one-minute candles are enough. Figures are in percent of the option's price (median
of the 170: 212). The 90% ranges redraw whole days, except in the 1,115 row (single trades). No program was changed.

| What is made faster | What it is worth |
|---|---|
| The BUY, 5 seconds sooner | +0.05% (-0.07% to +0.17%); first breakout of the day only: +0.10% (-0.14% to +0.36%) |
| The whole trade when bought 5 / 10 seconds after the minute's first price | -0.02% / -0.08%, neither different from zero |
| The whole trade when bought 30 / 45 seconds after it | **-1.4% / -1.0%**, both ranges below zero |
| Failed-breakout, previous-day and 15:10 sales, 5 to 20 seconds sooner | not different from zero |
| The sale after the program's own stop, 1 second sooner | 0.00% to +0.04% |
| Angel's stop raised every 5 seconds, not 15 | 0.00% |
| The price looked at every 2.5 seconds in a trade, not about every 6.5 | +0.09% to +0.22% on the 170 breakouts; -0.02% on 2,309 trades begun every 15 minutes on the same days |
| The price looked at every 15 seconds, not 30, on 1,115 trades since 2017 | -0.04% (-0.28% to +0.19%) |
| One kept-open connection instead of a new one for each request | about 6 ms of the machine's own work a request, and the trips to Angel for the handshake (not measured here) |
| Buying the moment the channel breaks, not at the minute's close (a change of rule) | +0.5% (-0.6% to +1.4%), 79%, 43 days: not proven |

- **Seconds are worth nothing that can be measured; half a minute is.** What pays is never being late by 30 seconds, not
  shaving the last second.
- Every range above comes from only 43 days, except the 1,115-trade row.
- With one-minute candles the order of the high and the low inside a minute is not known. Looks slower than 30 seconds
  change sign with that assumption; the 15 against 30 row does not.
- Angel's library opens a new connection for each request. A kept-open one that Angel has just closed fails on the next
  request; on an order that is an answer that never came, which the program must then clear up. That risk is larger than
  the gain.

`ev.py` (prices and breakouts), `path.py` (the price after a buy), `prep.py` and `intr.py` (looks during a trade),
`hist.py` (all trades since 2017), `tls.py` (connections). The scripts for the sales, the later buys and the buy at the break
share code with the owner's own trades and are not here.
