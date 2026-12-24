import sys; sys.path.insert(0, "/lab/edge")
from trend import *
Ts = {k: Trend(*v) for k, v in MK.items()}; V = dict(own=False, back=None); part = sys.argv[1]
def pool(f, tag, keys=("N", "BN", "S", "BM")):
    PP, NN, DD, o = [], [], [], []
    for k in keys:
        n, p, d = f(k); s = stat(p, n, d) if np.isfinite(p).sum() > 8 else None; o.append(f"{s['avg']:+5.2f}% t{s['t']:5.2f} n{s['n']:4d}" if s else f"{'-':>20s}"); PP.append(p); NN.append(n); DD.append(d)
    s = stat(np.concatenate(PP), np.concatenate(NN), np.concatenate(DD)); print(f"{tag:46s} " + "  ".join(f"{x:>20s}" for x in o) + f"   all {s['avg']:+5.2f}% t{s['t']:5.2f} chance {s['chance']:.1%} n{s['n']:5d} pf {s['pf']:.2f}", flush=True)
def T_(k, **kw):
    T = Ts[k]; e = {a: kw.pop(a) for a in ("q", "t0", "t1") if a in kw}; F, W = T.entry(**e); n, p, r = T.run(F, W, **{**V, **kw}); return n, p, T.C.date[T.days]
print(f"{'':46s} {'NIFTY 21-26':>20s}  {'BANKNIFTY 21-24':>20s}  {'SENSEX 23-26':>20s}  {'BANKNIFTY 24-26':>20s}")
if part == "a":
    print("days to expiry of the contract (v24: 2 to 6)")
    for a, b in ((0, 0), (1, 1), (2, 3), (4, 6), (7, 8), (2, 6), (2, 8)): pool(lambda k: T_(k, DMIN=a, DMAX=b), f"trend day, contract {a}-{b} days")
    print("neighbouring settings")
    for t0, q in ((689, 1.5), (689, 1.75), (689, 2.0), (704, 1.5), (704, 1.75), (704, 2.0), (719, 1.5), (719, 1.75), (719, 2.0), (734, 1.75), (764, 1.5), (764, 1.75), (764, 2.0)): pool(lambda k: T_(k, t0=t0, q=q), f"from {(t0+1)//60}:{(t0+1)%60:02d}, {q} x usual")
else:
    def v24(k, vixmin=0, skip=None):
        T = Ts[k]; F, W = T.C.entries(days=T.days); W = np.where(T.evn[T.days] > vixmin, W, 0); n, p, r = T.run(F, W, **V); return n, p, T.C.date[T.days], F, W
    def union(k, vixmin, first):
        T = Ts[k]; F, W = T.C.entries(days=T.days); W = np.where(T.evn[T.days] > vixmin, W, 0); F2, W2 = T.entry(); G, H = F.copy(), W.copy()
        use2 = (W2 != 0) & ((W == 0) | ((F2 < F) if first == "first" else np.ones(len(F), bool) if first == "trend" else np.zeros(len(F), bool))); G[use2], H[use2] = F2[use2], W2[use2]; n, p, r = T.run(G, H, **V); return n, p, T.C.date[T.days]
    def both(k, vixmin):
        T = Ts[k]; n1, p1, d, F, W = v24(k, vixmin); n2, p2, _ = T_(k); return np.r_[n1, n2], np.r_[p1, p2], np.r_[d, d]
    pool(lambda k: v24(k)[:3], "v24"); pool(lambda k: v24(k, 12)[:3], "v24 + VIX above 12"); pool(lambda k: T_(k), "trend day"); pool(lambda k: (lambda r: (r[0], np.where(Ts[k].evn[Ts[k].days] > 12, r[1], np.nan), r[2]))(T_(k)), "trend day + VIX above 12")
    pool(lambda k: union(k, 0, "first"), "one trade: whichever signal comes first"); pool(lambda k: union(k, 12, "first"), "  the same, breakouts only above VIX 12"); pool(lambda k: union(k, 12, "v24"), "one trade: breakout, else trend day"); pool(lambda k: union(k, 12, "trend"), "one trade: trend day if any, else breakout*"); pool(lambda k: both(k, 12), "one lot each: breakout and trend day")
    def split(k, same):
        T = Ts[k]; F, W = T.C.entries(days=T.days); F2, W2 = T.entry(); n, p, r = T.run(F2, W2, **V); before = (W != 0) & (F < F2); ok = (before & (W == W2)) if same == "same" else (before & (W == -W2)) if same == "against" else ~before; return n, np.where(ok, p, np.nan), T.C.date[T.days]
    pool(lambda k: split(k, "same"), "trend day after a breakout the same way"); pool(lambda k: split(k, "against"), "trend day after a breakout the other way"); pool(lambda k: split(k, "none"), "trend day with no breakout before it")
