import sys; sys.path.insert(0, "/lab/v26")
from opn import *
Ts = load(); X = []
for k, T in Ts.items():
    F, W = base(k, T); x = tr(T, F, W, k); ds = T.C.date.astype(str); ix = {d: i for i, d in enumerate(ds)}; i = np.array([ix[d] for d in x.date]); x["vix"] = T.evn[i]; x["typ"] = 100 * T.typ[i, x["min"].values - 555]; X.append(x)
b = pd.concat(X, ignore_index=True); b.to_pickle(HF + "v26/w6.pkl"); row("v25", b); print("no VIX for", int(b.vix.isna().sum()), "trades")
print("\nby India VIX the evening before"); ed = [0, 11, 12, 13, 14, 16, 19, 99]
for lo, hi in zip(ed[:-1], ed[1:]): row(f"  above {lo} to {hi}", b[(b.vix > lo) & (b.vix <= hi)])
print("\nonly above"); [row(f"  VIX above {v}", b[b.vix > v]) for v in (10.5, 11, 11.5, 12, 12.5, 13, 13.5, 14, 15, 16)]; print("the trades left out at 12:"); row("  VIX 12 or lower", b[b.vix <= 12])
print("\nby the usual move at the signal's minute (%), five equal groups"); q = np.quantile(b.typ, [0, .2, .4, .6, .8, 1]); 
for lo, hi in zip(q[:-1], q[1:]): row(f"  {lo:.2f} to {hi:.2f}", b[(b.typ >= lo) & (b.typ <= hi)])
print("\nonly above"); [row(f"  usual move above {v:.3f}%", b[b.typ > v]) for v in (.25, .275, .30, .325, .35, .375, .40, .45)]
print("\nNIFTY by year: all / VIX above 12"); n = b[b.set == "N"]; print("  ".join(f"{y}: {100*z.p.mean():+.1f}({len(z)}) / {100*z[z.vix>12].p.mean():+.1f}({(z.vix>12).sum()})" for y, z in n.groupby(n.date.str[:4])))
