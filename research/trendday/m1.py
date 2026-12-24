import sys, warnings; warnings.filterwarnings("ignore"); sys.path.insert(0, "/lab/edge")
from idx import *
import lightgbm as lgb
from sklearn.linear_model import RidgeCV
S = Idx(*nifty()); D = ~S.judged; r = S.c / S.pc[:, None] - 1; ro = S.c / S.first[:, None] - 1
s = np.load(VAL + "/stk.npz"); Cs, Vs = s["C"].astype(float), s["V"].astype(float); dn = {d: i for i, d in enumerate(s["days"].astype(str))}; full = np.isfinite(Cs[:, :, 374]).sum(0) >= 30
sh = np.nansum(Vs, axis=0).cumsum(1); ref = np.full_like(sh, np.nan); g = np.flatnonzero(full)
for j, i in enumerate(g):
    if j >= 20: ref[i] = sh[g[j - 20:j]].mean(0)
lr = np.diff(np.log(np.c_[S.first, S.c]), axis=1); rv = np.sqrt((lr ** 2).cumsum(1)); rvt = pd.DataFrame(rv).shift(1).rolling(14).mean().to_numpy()
hi, lo = np.maximum.accumulate(S.h, 1), np.minimum.accumulate(S.l, 1); twap = S.c.cumsum(1) / np.arange(1, 376); dret = S.last / S.pc - 1; sd20 = pd.Series(dret).shift(1).rolling(20).std().to_numpy()
r5 = pd.Series(S.last).shift(1).pct_change(5).to_numpy(); vch = np.r_[np.nan, np.diff(np.log(S.vix))]; wd = np.array([date.fromisoformat(d).weekday() for d in S.days])
rows, Y, meta = [], [], []
for k in (59, 89, 119, 149, 179, 209, 239, 269, 299):
    f = {}
    f["zpc"], f["zo"] = r[:, k] / S.typ[:, k], ro[:, k] / S.typo[:, k]; sg = sd20 * np.sqrt(1 / 375)
    for n in (15, 30, 60, 90): h_ = min(n, k); f[f"m{n}"] = (S.c[:, k] / S.c[:, k - h_] - 1) / (sg * h_ ** .5)
    f["twap"] = (S.c[:, k] / twap[:, k] - 1) / (sg * 60 ** .5); f["pos"] = (2 * S.c[:, k] - hi[:, k] - lo[:, k]) / np.maximum(hi[:, k] - lo[:, k], 1e-9)
    f["gap"] = (S.first / S.pc - 1) / sd20; f["y1"] = np.r_[np.nan, dret[:-1]] / sd20; f["y5"] = r5 / (sd20 * 5 ** .5)
    E_ = {"rvr": rv[:, k] / rvt[:, k], "rng": (hi[:, k] - lo[:, k]) / S.pc / sd20, "vix": S.vix, "vch": vch, "sdr": sd20 * 1587 / S.vix, "k": np.full(S.n, k), "wd": wd}
    br, bu = np.full(S.n, np.nan), np.full(S.n, np.nan)
    for a, d in enumerate(S.days):
        i = dn.get(d)
        if i is not None and full[i]:
            x, y = Cs[:, i, k], Cs[:, i, 0]; ok = np.isfinite(x) & np.isfinite(y); br[a] = 2 * (x[ok] > y[ok]).mean() - 1 if ok.sum() >= 30 else np.nan; bu[a] = sh[i, k] / ref[i, k]
    f["br"] = br; E_["bu"] = bu; y = S.c[:, 354] / S.c[:, k + 1] - 1; rows.append((f, E_)); Y.append(y); meta.append(np.full(S.n, k))
SG = list(rows[0][0]); EV = list(rows[0][1]); X1 = np.vstack([np.c_[tuple(f[a] for a in SG)] for f, _ in rows]); X2 = np.vstack([np.c_[tuple(e[a] for a in EV)] for _, e in rows]); Y = np.concatenate(Y); K = np.concatenate(meta); DI = np.tile(np.arange(S.n), 9)
scale = np.tile(sd20, 9); ok = np.isfinite(X1[:, :9]).all(1) & np.isfinite(Y) & np.isfinite(scale) & np.tile(D, 9); yr = np.tile(S.year, 9); X1c = np.clip(np.nan_to_num(X1), -5, 5); T_ = np.clip(Y / scale, -3, 3); pr = np.full(len(Y), np.nan); pl = pr.copy()
for y in sorted(set(S.year)):
    te = ok & (yr == y); tr = ok & (yr != y)
    if te.sum() == 0: continue
    m = RidgeCV(alphas=np.logspace(2, 6, 9), fit_intercept=False).fit(X1c[tr], T_[tr]); pl[te] = m.predict(X1c[te])
    # mirror every row so that up and down are treated the same way
    A = np.r_[np.c_[X1[tr], X2[tr]], np.c_[-X1[tr], X2[tr]]]; B = np.r_[T_[tr], -T_[tr]]
    g_ = [lgb.train(dict(objective="l2", learning_rate=.02, num_leaves=8, min_data_in_leaf=800, feature_fraction=.5, bagging_fraction=.5, bagging_freq=1, lambda_l2=50, verbose=-1, seed=q, num_threads=3), lgb.Dataset(A, B), 150) for q in range(3)]
    Z1, Z2 = np.c_[X1[te], X2[te]], np.c_[-X1[te], X2[te]]; pr[te] = np.mean([(m_.predict(Z1) - m_.predict(Z2)) / 2 for m_ in g_], 0)
print("11 years, each year predicted by a model that never saw it; one trade a day: the first half hour where the predicted move is large enough; basis points to 15:10")
print(f"{'model':>10s} {'share of days':>13s} {'n':>5s} {'gain':>6s} {'SD':>4s} {'t':>5s} {'t net of 2.5':>12s}   2015-17   2018-21  21-Mar24  Mar24-26")
for nm, p in (("linear", pl), ("trees", pr)):
    a = np.abs(p[ok]); print("   correlation with the outcome", f"{np.corrcoef(p[ok], T_[ok])[0,1]:.3f}")
    for qn in (.5, .7, .8, .9, .95):
        th = np.quantile(a, qn); out = np.full(S.n, np.nan); done = np.zeros(S.n, bool)
        for k in (59, 89, 119, 149, 179, 209, 239, 269, 299):
            j = np.flatnonzero(ok & (K == k) & (np.abs(np.nan_to_num(p)) >= th)); j = j[~done[DI[j]]]; out[DI[j]] = np.sign(p[j]) * Y[j] * 1e4; done[DI[j]] = True
        w = np.isfinite(out); x = out[w]; print(f"{nm:>10s} {w.sum()/D.sum():13.0%} {w.sum():5d} {x.mean():+6.1f} {x.std():4.0f} {tstat(x):5.2f} {tstat(x-2.5):12.2f}   " + "  ".join(f"{out[w & (S.period == c)].mean():+8.1f}" for c in range(4)))
np.savez("/lab/edge/m1.npz", pr=pr, pl=pl, K=K, DI=DI, days=S.days)
