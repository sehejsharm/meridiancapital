# Can v24 sell near the top? (written before any result, 30 December 2026)

Where it comes from: the live trades that were stopped by hand. The stops that beat the program had a higher best gain before them, had already slipped a little from
the best and came earlier in the day. None of it is beyond luck after 28 looks. (The live figures are left out: this repository is public.)

Base: v24's own trades and exits, one lot, after charges and slippage. A new exit may only sell earlier than v24 does: decided at a closed minute, sold at the next minute's open.

Families (every setting counted):
 A  slip: best gain at least G, now D points of gain below it.                        G 20..60, D 2..10
 B  slip, morning only: A before a clock time T.
 C  surge then slip: A, and at least a share s of the gain was made in the last 10 minutes before the best.
 D  stretched NIFTY: gain at least G, NIFTY k sd past its 20-minute average, first minute without a new NIFTY extreme.
 E  stall: best gain at least G and no new best for M minutes.
 F  keep a share: best gain at least G, now under q of it.
 G  sell the touch: gain at least G at a minute's close.   (known to be worse; here as the reference for "sell winners early")
 H  a model that learns "sell now or hold" from all the features at each minute, trained only on earlier years.
Chosen on May 2021 to May 2026 only. Judged once on days never tuned on, and there also without 14 October 2026 onwards, the days the idea came from.
A pass needs: better total than v24 on the tuned years with 95% after counting every setting; better on the unseen days with 90%; better with bad fills; then 1,000,000 simulated years.

Added after families A to G failed, before looking at either:
 I  sell and buy back: sell on a slip of D from the best once it is at least G; buy the same contract again at the next open once the option closes above the old best; again and again; v24's own exit ends it.
 H  gradient boosting and a straight-line model; sell when the predicted edge of selling now over holding is above a threshold; on all minutes, or only with a gain of 10% or more.
