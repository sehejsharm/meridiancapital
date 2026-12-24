import sys; sys.path.insert(0, "/lab/edge")
from legs import *
sym = sys.argv[1]; new, old = (E.Store(VAL + f"/{f}", sym) for f in ("store_kg", "store_all")); dn, do = ({d: i for i, d in enumerate(S.days.astype(str))} for S in (new, old))
exact = near = tot = only_new = only_old = 0; ix = []; days = 0
for d, i in dn.items():
    j = do.get(d)
    if j is None: continue
    a, b = new.x[new.d0[i]:new.d0[i + 1]], old.x[old.d0[j]:old.d0[j + 1]]; ma, mb = new.m[new.d0[i]:new.d0[i + 1]], old.m[old.d0[j]:old.d0[j + 1]]; _, u, v = np.intersect1d(ma, mb, return_indices=True)
    if len(u): ix.append(np.abs(a[u, 3] / b[v, 3] - 1).max())
    B1 = {int(x[1] + x[2]): x for x in new.blocks[new.b0[i]:new.b0[i + 1]]}; B2 = {int(x[1] + x[2]): x for x in old.blocks[old.b0[j]:old.b0[j + 1]]}
    for e in set(B1) & set(B2):
        p, q = B1[e], B2[e]; k = np.intersect1d(p[3] + np.arange(p[4]) * new.step, q[3] + np.arange(q[4]) * old.step); r1 = (p[5] + 2 * ((k - p[3]) // new.step))[:, None] + [0, 1]; r2 = (q[5] + 2 * ((k - q[3]) // old.step))[:, None] + [0, 1]
        x, y = new.p[r1.ravel(), :, 3], old.p[r2.ravel(), :, 3]; both = (x > 0) & (y > 0); tot += both.sum(); exact += (x[both] == y[both]).sum(); near += (np.abs(x[both] / y[both] - 1) < .01).sum(); only_new += ((x > 0) & (y <= 0)).sum(); only_old += ((x <= 0) & (y > 0)).sum(); days += 1
print(f"{sym}: option days in both sources {days}; closes in both {tot}: identical {exact/max(tot,1):.2%}, within 1% {near/max(tot,1):.2%}; only in the new {only_new}, only in the old {only_old}; index: largest gap in a day, median {np.median(ix):.4%}, worst {max(ix):.3%}, days off by more than 0.1%: {(np.array(ix) > .001).sum()} of {len(ix)}")
for lab, a, b in (("sealed, to 23 May 2021", "2020-01-01", "2021-05-23"), ("later", "2021-05-24", "2024-10-31")):
    g, miss, n, jump = [], [], 0, 0
    for i, d in enumerate(new.days.astype(str)):
        if not a <= d <= b or new.b0[i + 1] == new.b0[i]: continue
        q = new.blocks[new.b0[i]]; 
        if not 2 <= q[2] <= 6: continue
        n += 1; m = new.m[new.d0[i]:new.d0[i + 1]]; s = np.full(375, np.nan); s[m - 555] = new.x[new.d0[i]:new.d0[i + 1], 3] / 100; miss.append(np.isnan(s).sum()); s0 = pd.Series(s).ffill().to_numpy()
        for k0 in (60, 180, 300):
            K = int(np.floor(s0[k0] / new.step + .5) * new.step); w = (K - q[3]) // new.step
            if 0 <= w < q[4]:
                c, p = new.p[q[5] + 2 * w, k0, 3], new.p[q[5] + 2 * w + 1, k0, 3]
                if c > 0 and p > 0: g.append((c - p) / 100 - (s0[k0] - K))
    g = np.array(g) if g else np.array([np.nan]); print(f"   {lab}: {n} days 2-6 days from expiry; index minutes missing a day: median {np.median(miss) if miss else np.nan:.0f}, worst {max(miss) if miss else 0}; call minus put against index minus strike: median {np.nanmedian(g):+.1f} points, 98% inside {np.nanpercentile(g, 1):+.0f} to {np.nanpercentile(g, 99):+.0f}, n {len(g)}")
