import sys; sys.path.insert(0, "/lab/edge")
from trend import *
Ts = {k: Trend(*v) for k, v in MK.items()}; EN = {k: T.entry() for k, T in Ts.items()}
sl = {2: 1, 4: 2, 6: 3}
print("trend-day entry (12:00, 1.75), open days: average trade as a share of the premium, t; rupees a lot"); hd = f"{'exits':34s} {'strikes in':>10s}   " + "   ".join(f"{k:>21s}" for k in ("NIFTY 21-26", "BANKNIFTY 21-24", "SENSEX 23-26", "BANKNIFTY 24-26")) + f"   {'all together':>24s}"; print(hd)
for nm, kw in (("v24's exits", dict(own=False, back=None)), ("v24's exits + end of signal", dict(own=False)), ("30% stop + end of signal", dict()), ("no stop, end of signal only", dict(STOP=.99)), ("30% stop only, else 15:09", dict(back=None))):
    for itm in (2, 4, 6):
        o, PP, NN, DD = [], [], [], []
        for k in ("N", "BN", "S", "BM"):
            T = Ts[k]; n, p, r = T.run(*EN[k], itm=itm, slip=T.C.slip * sl[itm], **kw); d = T.C.date[T.days]; s = stat(p, n, d); o.append(f"{s['avg']:+5.2f}% t{s['t']:5.2f} Rs{s['rs']:+5.0f}"); PP.append(p); NN.append(n); DD.append(d)
        s = stat(np.concatenate(PP), np.concatenate(NN), np.concatenate(DD)); print(f"{nm:34s} {itm:10d}   " + "   ".join(o) + f"   {s['avg']:+5.2f}% t{s['t']:5.2f} chance {s['chance']:.1%} n {s['n']} pf {s['pf']:.2f}")
