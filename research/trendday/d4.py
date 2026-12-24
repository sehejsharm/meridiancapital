import sys; sys.path.insert(0, "/lab/edge")
from second import *
Ts = {k: Trend(*v) for k, v in MK.items()}; KEYS = ("N", "BN", "S", "BM")
def row(tag, get):
    PP, NN, DD, o = [], [], [], []
    for k in KEYS:
        n, p, d = get(k); s = stat(p, n, d) if np.isfinite(p).sum() > 8 else None; o.append(f"{s['avg']:+5.2f}% t{s['t']:5.2f} n{s['n']:4d}" if s else f"{'-':>20s}"); PP.append(p); NN.append(n); DD.append(d)
    s = stat(np.concatenate(PP), np.concatenate(NN), np.concatenate(DD)); print(f"{tag:50s} " + "  ".join(f"{x:>20s}" for x in o) + f"   all {s['avg']:+5.2f}% t{s['t']:5.2f} chance {s['chance']:.1%} n{s['n']:5d} pf {s['pf']:.2f}", flush=True)
print(f"{'':50s} {'NIFTY 21-26':>20s}  {'BANKNIFTY 21-24':>20s}  {'SENSEX 23-26':>20s}  {'BANKNIFTY 24-26':>20s}")
for vx in (0, 12):
    for mode in ("cross", "flat"):
        R = {k: two(Ts[k], vixmin=vx, mode=mode) for k in KEYS}; dt = {k: Ts[k].C.date[Ts[k].days] for k in KEYS}; nm = f"VIX rule on first trade: {'yes' if vx else 'no'}, {mode}"
        row(nm + ": first", lambda k: (R[k][0][0], R[k][0][1], dt[k])); row("   second chance only", lambda k: (R[k][1][0], R[k][1][1], dt[k])); row("   both together", lambda k: (np.r_[R[k][0][0], R[k][1][0]], np.r_[R[k][0][1], R[k][1][1]], np.r_[dt[k], dt[k]]))
        if mode == "flat":
            lost = {k: np.isfinite(R[k][0][1]) & (np.nan_to_num(R[k][0][1]) < 0) for k in KEYS}; row("   second chance after a losing first trade", lambda k: (R[k][1][0], np.where(lost[k], R[k][1][1], np.nan), dt[k])); row("   second chance after a winning first trade", lambda k: (R[k][1][0], np.where(np.isfinite(R[k][0][1]) & ~lost[k], R[k][1][1], np.nan), dt[k])); row("   second chance with no first trade", lambda k: (R[k][1][0], np.where(~np.isfinite(R[k][0][1]), R[k][1][1], np.nan), dt[k]))
print("second chance, neighbouring settings (flat, VIX rule on the first trade)")
for t0, q in ((689, 1.5), (689, 1.75), (689, 2.0), (719, 1.5), (719, 1.75), (719, 2.0), (749, 1.5), (749, 1.75), (749, 2.0)):
    R = {k: two(Ts[k], vixmin=12, q=q, t0=t0) for k in KEYS}; row(f"   from {(t0+1)//60}:{(t0+1)%60:02d}, {q} x", lambda k: (R[k][1][0], R[k][1][1], dt[k]))
