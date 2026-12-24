"""The other tests v24 failed, on v25's rule, NIFTY only (v24's market): cross-validation, luck among all settings tried, a minute late, every setting moved at once. Same code and marks as for v24.
    python -I eight.py [number of joint moves]"""
import sys, time, inspect; sys.path.insert(0, "/lab/edge")
import t2; from t2 import *
import stats as X
t_0 = time.time(); src = inspect.getsource(TrendH); a = "R = A / pc[:, None] - 1; ty ="; assert src.count(a) == 1; exec(src.replace(a, "R = A / pc[:, None] - 1; s.RR, s.lk = R, len(k); ty =").replace("super()", "Trend"). replace("Trend.__init__(", "Trend.__init__(s, "), t2.__dict__); TrendH = t2.TrendH
S = [x for x in sets() if x[0] in ("A1", "A2", "A3", "B")]; N = S[1][1]; dt = lambda T: T.C.date[T.days]; S.append(("N", N, N.days[(dt(N) >= "2021-05-24") & (dt(N) <= "2026-05-27")]))
dates = np.concatenate([T.C.date[d].astype(str) for _, T, d in S]); order = np.argsort(dates, kind="stable"); un = np.concatenate([np.full(len(d), k != "N") for k, _, d in S])[order]
ZW = {}
def zw(T, n):
    if (id(T), n) not in ZW: R = T.RR; ty = pd.DataFrame(np.abs(R)).shift(1).rolling(n, min_periods=max(1, round(n * 10 / 14))).mean().to_numpy(); ZW[id(T), n] = np.nan_to_num((R / ty)[T.lk:][T.C.day, (T.C.m - 555).clip(0, 375)])
    return ZW[id(T), n]
def days_net(q=Q, t0=T0, t1=839, n=14, **kw):
    out = []
    for _, T, d in S:
        z = T.z; T.z = zw(T, n); F, W = T.entry(q=q, t0=t0, t1=t1, days=d); r = T.run(F, W, days=d, **{**V, **kw})[0]; T.z = z; out.append(np.nan_to_num(r))
    return np.concatenate(out)[order]
base = days_net(); print(f"NIFTY, {len(base)} sessions, {(base != 0).sum()} trades, {(base[un] != 0).sum()} of them unseen | {time.time()-t_0:.0f}s", flush=True)
late = [days_net(DIN=k).sum() / base.sum() for k in (1, 2, 3)]; lu = [days_net(DIN=k)[un].sum() / base[un].sum() for k in (1, 2, 3)]; print("profit kept when bought at the next open, 1 and 2 minutes after it:", np.round(late, 2), "| unseen", np.round(lu, 2), "(mark: a minute late keeps 0.70)", flush=True)
fam = [(q, t0, t1) for q in (1.4, 1.5, 1.6, 1.7, 1.75, 1.8, 1.9, 2.0, 2.1) for t0 in (674, 689, 704, 719, 734) for t1 in (779, 809, 839, 869)]; D = np.vstack([base] + [days_net(*f) for f in fam]).astype(np.float32)
c = X.cpcv(D[1:]); r = X.reality(D); print(f"{len(fam)} neighbouring settings | cross-validation paths in profit {c['paths_in_profit']:.2f} of {c['paths']}, profit factors {c['path_pf']} | White {r['white_p']:.3f} Hansen {r['spa_p']:.3f} | all {(D[1:].sum(1) > 0).mean():.0%} make money | {time.time()-t_0:.0f}s", flush=True)
L = {**E3.LIVE}; g = np.random.default_rng(3); mv = lambda f, a: 555 + round((a - 555) * f); J = []; m = int(sys.argv[1]) if len(sys.argv) > 1 else 300; end = time.time() + 230
for _ in range(m):
    f = lambda: 1 + g.uniform(-.2, .2); kw = {n: (max(1, round(L[n] * f())) if n in ("LB", "WT", "LTP_MIN", "PD_N") else L[n] * f()) for n in ("LB", "PMAX", "STOP", "BE", "W0", "W1", "WT", "RUN_AT", "RUN_GAP", "LTP_LV", "LTP_MIN", "RB_R", "SIG_K", "PD_K", "PD_N")}
    J.append(days_net(q=Q * f(), t0=mv(f(), T0 + 1) - 1, t1=mv(f(), 840) - 1, n=max(5, round(14 * f())), **kw))
    if time.time() > end: break
J = np.array(J); j = J.sum(1) / base.sum(); ju = J[:, un].sum(1) / base[un].sum(); print(f"every setting moved up to 20% at once, {len(J)} draws: {np.mean(j >= .5):.0%} keep half the profit (mark 90%, v24 53%), {np.mean(j > 0):.0%} make money, middle {np.median(j):.2f} | unseen: {np.mean(ju >= .5):.0%} keep half, {np.mean(ju > 0):.0%} make money, middle {np.median(ju):.2f} | {time.time()-t_0:.0f}s")
