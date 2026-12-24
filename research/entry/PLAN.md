# A better entry for v24: plan written before any run (24 December 2026)

Asked for by the owner: fix the tests v24 failed (docs/VALIDATION.md section 10 on `risk-work`).
Only the entry may change. Stop, trail, every exit, size and halts stay v24's.

**Chosen on:** v24's NIFTY trades 24 May 2021 to 27 May 2026 (737). Checked on SENSEX and BANKNIFTY trades to 27 May 2026 (2-6 days
to expiry). The 268 NIFTY trades on unseen days are judged ONCE, for one rule, after it is chosen.

**Every rule means:** buy at the first minute from 10:14 to 13:58 where v24's own breakout holds AND the extra condition holds.

| Idea | Condition | Settings | Why it should work |
|---|---|---|---|
| B1 breadth today | share of the NIFTY 50 stocks up (call) or down (put) since their first minute | 50, 60, 70% | a move most stocks share is news for the whole market; one led by a few heavy stocks reverses |
| B2 breadth 90 min | the same over the last 90 minutes | 60, 70, 80% | the same, on the breakout's own window |
| B3 stocks breaking out | share of stocks at that minute outside their own 90-minute range the same way | 10, 20, 30% | the same |
| B4 busy market | the stocks' traded value since 09:15 against the mean of the last 14 sessions to the same minute | 0.9, 1.0, 1.1 | published work finds opening breakouts pay only in heavy trading |
| Q1 quiet evening | India VIX closed above X the evening before | 11.5, 12, 12.5, 13 | options need movement; the other chat's idea, on record |
| Q2 quiet evening, relative | VIX not in the lowest X% of its last 250 closes | 15, 20, 25, 30% | the same without a fixed level |
| N1 noise area | NIFTY's move since 09:15, the trade's way, over k x its mean size at that minute in the last 14 sessions | 0.75, 1.0, 1.25 | published index intraday momentum rule; scales itself to the clock and the market |
| D1 day's range | also beyond the day's own high or low so far | - | no older range left to run into |
| S1 smoothed price | mean of the last k closes outside the 90 closes before them | 3, 5 | not one minute's price |
| S2 buffer | outside by X% of NIFTY | 0.02, 0.04, 0.06 | a touch is noise |
| S3 two halves | half at the signal, half k minutes later if still in the trade (needs 2 lots; its extra charges counted) | 5, 10, 15 | not one minute's price |

34 settings. Already tested before and not repeated: hold for 1/2/5 minutes, 0.1% clearance, 20-day average, gap, weekday, BANKNIFTY's
lead, option skew, open interest, IV against realised volatility.

**Pass (all of them), against v24 on the same days:**
1. a higher t of the average trade (net result as a share of the premium) over the whole time and in both halves (split 22 March 2024);
2. total profit at least 95% of v24's;
3. the settings next to it also have a higher t than v24;
4. a filter beats 95% of random skips of as many trades (t);
5. SENSEX and BANKNIFTY together: average trade not below v24's rules there (stock ideas: SENSEX's stocks are nearly the same 50);
6. at least 70% of the profit left when bought one minute late.

**Pick:** the passing setting with the highest t. If the best one of S1-S3 and the best one of B/Q/N/D both pass, their combination is run
once and taken if its t is higher than both. If nothing passes, nothing goes to the unseen days.

**Judge, once, on the unseen days:** the same table as section 10 (edge on the 268; pooled with SENSEX and BANKNIFTY), next to v24.
Then all eight tests again on the new rule.

---

# Round 2, written after round 1's results on the old years and before its own runs. The unseen days have still not been opened.

**Round 1 (34 settings, old years):** only Q1 passes (India VIX above 12: t 4.14 against 3.73, profit 103%, neighbours 3.99 and 4.08).
B4 (busy market) does not pass (profit 68%), but its average trade is the highest in both markets: +5.9% against +3.7% on NIFTY, +5.1%
against +0.4% on SENSEX. All breadth, noise-area, day-range, smoothing, buffer and two-halves settings are worse than v24.

**Question:** is "busy market" real, and is there a form of it that needs no stock feed? Stock prices end on 8 April 2026, so B4 itself
cannot be judged on the days since 28 May 2026; a form made from NIFTY's own minutes can.

| Idea | Condition | Settings |
|---|---|---|
| B4 | as before, mean of the last 10, 14 or 20 sessions | 0.9, 1.0, 1.1, 1.2 |
| B5 path | sum of NIFTY's 1-minute moves (sizes) since 09:15 over its mean to the same minute in the last 14 sessions | 0.9, 1.0, 1.1, 1.2 |
| B6 range | NIFTY's high-low range since 09:15, the same way | 0.9, 1.0, 1.1, 1.2 |
| + Q1 | each of the best with India VIX above 12 | - |

**An independent check that is neither the old years nor the judged days:** NIFTY and the stocks' real minutes for 2015-2020 with option
prices from a formula (their test 3.1), leaving out every day of the 2017-2020 archive's 2-6 day window (the 124 judged trades).

**A rule goes to the unseen days only if** it passes 1, 3, 4, 5 and 6 of round 1, and 2 is replaced by: profit at the same worst fall
(profit divided by the deepest fall of the closed trades) at least v24's. Of those, the highest t goes. Total profit is reported next to it,
because trading less often costs money if the size stays the same: that choice is the owner's.

---

# Round 3, written before its runs. The unseen days have still not been opened.

**Found in round 2:** on 718 days of 2015-2020 that no study had used (real minutes, formula option prices fitted to real ones; 0.90 correlation
on 651 trades with both) v24's rules make +0.07% a trade. Busy market: +0.6% on busy days, -0.3% on the others, so the direction holds but it
proves nothing. An entry chosen on 2021-2026 alone is therefore not good enough.

**Chosen on 11 years:** every session 2 Feb 2015 to 28 Dec 2020 (without the judged days) and 24 May 2021 to 8 Apr 2026, one formula option a day
(two strikes in the money, 4 days to expiry, volatility as fitted), v24's exits. Four periods: A 2015-17, B 2018-20, C May 2021 to
21 Mar 2024, D from 22 Mar 2024.

**Entries tried** (each with first minute 9:45, 10:00, 10:15, 10:30, 11:00, 11:30; last minute 12:00 or 14:00; and no filter, busy 1.0, busy 1.1,
or VIX above 12):
- range of the last 30, 45, 60, 75, 90, 105, 120, 150, 180, 240, 300 minutes;
- the day's own range; the day's range and yesterday's high or low;
- the first 15, 30, 45, 60, 75 minutes' range;
- noise area: move past the open or yesterday's close by 0.5, 0.75, 1, 1.25, 1.5, 2 times the usual size at that minute;
- distance from the day's average price by 0.5, 0.75, 1, 1.5 times the usual move;
- at a fixed time (10:15, 10:45, 11:15, 11:45, 12:15) the side of the move since yesterday's close, if it is at least 0, 0.25, 0.5, 0.75, 1 of a
  usual day's move.

**Pick:** average trade above zero in all four periods; then the highest mean t of the entry and its neighbours (one step in each setting),
so that a lone peak cannot win. Its own t must be above v24's on the same days.
**Then, on real prices 2021-2026:** t not below v24's, and SENSEX and BANKNIFTY not below v24's rules there. If it fails, the next in line is NOT tried:
the answer is then that no entry here is better, and the pick of round 1 (VIX above 12) is what goes to the unseen days.

---

# Round 4, written before its run. The unseen days have still not been opened.

**Round 3's result:** 1,364 entries tried. The pick (noise area 1.5 from 10:30) led v24 on 11 years of formula prices (t 5.7 against 4.2), but FAILED the
check on real prices (t 1.3 against 3.7 on NIFTY 2021-2026). Cause found: on the same days the formula overstates it by 2.3% a trade (6.3 against
4.0), while it is right for v24's trades (3.9 against 4.0). Real options are dearer after a big move. As planned, the next in line was not tried.

**A change of rule, made before opening the unseen days and disclosed as such.** Rounds 1 to 3 asked a rule to beat v24's t on NIFTY 2021-2026, the very
trades v24 was tuned on. That favours v24. What decides now is everything except the unseen days, pooled:
NIFTY 2021-2026 (real), SENSEX and BANKNIFTY to 27 May 2026 (real), NIFTY 2015-2020 without the judged days (formula; 2.3% taken off each noise trade).
Average trade as a share of the premium, whole weeks resampled with all markets together.

**Candidates (five, no new settings):** v24; + VIX above 12; + busy; both; noise area 1.5 from 10:30.
"Busy" = shares traded in the 50 NIFTY stocks since 09:15, at least the mean of the last 20 sessions to the same minute (threshold 1.0). In shares,
not value, because only shares are known for the days since June 2026.

**The one with the highest chance-based t goes to the unseen days, once, with the 95% mark unchanged.** The other four are not judged there.

**Round 4's result:** pooled t: v24 2.82, VIX above 12 3.36, busy 3.02, both 2.91, noise area 2.68. So "VIX above 12" is the one that is judged.

---

# The one look at the unseen days, written before it

**Rule judged:** v24 unchanged, except that it takes no new trade on a day when India VIX closed at 12.00 or lower the evening before.
**Days:** the 268 NIFTY trades the other study judged v24 on: 57 (Dec 2020 to May 2021), 87 (28 May to 22 Dec 2026), 124 (2017 to 2020, month-end contracts,
Zenodo 10899828). v24 is shown beside it, on the same days and the same prices.
**Marks, unchanged:** chance that the average trade makes money (whole weeks resampled, 20,000 draws) at least 95%; pooled with the SENSEX and
BANKNIFTY trades at least 80%. Those two markets up to 27 May 2026 were used in round 4 to choose the rule, so only their later days are unseen.
**Whatever the result, no other rule is run on these days.** The other tests are then rerun for this rule with the same code and the same marks.

**Result of the one look (program's own fills, as in section 10):** v24 +1.20% a trade, profit factor 1.14, chance 79%; with the rule +1.62%, 1.21, 83%. The 95% mark is
missed. Backtest fills: 82.5% and 85.3%. The pooled one-lot test: 76.6% and 87.5% (mark 80%). On 2017-2020 alone the rule removed 16 trades that won on average.

---

# Round 5, written before its run: the strike

**Why:** of 6,000 settings from the lab's ranges, the 128 that keep at least half of v24's profit were each moved 60 times. The sturdiest eight all buy 3 or 4
strikes in the money, not 2. Their surroundings earn 65% to 78% of v24's profit, v24's own surroundings 50%.
**Tested:** v24 with 1, 2 (now), 3, 4, 5, 6 strikes in the money, nothing else changed, with and without the VIX rule. Slippage Rs 0.30 a side at 1 and 2 strikes, Rs 0.45 at 3,
Rs 0.60 at 4, Rs 0.90 at 5 and 6, because deeper options trade less.
**It is better than v24 only if all of this holds on the tuned years:** t of the average trade (share of the premium) not below v24's in either half; profit per worst fall in rupees
not below v24's; at least 70% left when bought a minute late; more joint moves keep half the profit than v24's. And its pooled t on SENSEX, BANKNIFTY (to 27 May 2026) and
2015-2020 (formula, without the judged days) not below v24's there.
**The unseen NIFTY days are not opened for it.** They are used up. If it passes, only days still to come can judge it.

**Result of round 5:** no. Three and four strikes in the money are sturdier when every setting is moved (68% and 66% keep half against 57%), but their average trade is weaker
in both halves (t 3.42 and 2.83 against 3.73) and they earn less per worst fall (11.1 and 6.8 against 14.4). Two strikes stay.

**Correction, written after the look:** the quiet-day rule was not new to every day it was judged on. The risk register (section 9) had measured it on the trades since
December 2020 on 22 December. For this rule only 2017-2020 was a first look, and there it changed nothing: 124 trades at +3.8%, 108 at +3.7%.
