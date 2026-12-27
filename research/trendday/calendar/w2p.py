"""Idea 4, last part: the best changes of the winning-trade exits, two at a time. Open days only. The check against luck counts every single change and every pair."""
import itertools, sys; sys.path.insert(0, "/lab/v26")
from opn import *
b, res = pd.read_pickle(HF + "v26/w2.pkl"); Ts = load(); FW = {k: base(k, T) for k, T in Ts.items()}; f = lambda k, T: FW[k]
P = {"be25": ("be", dict(BE=.25)), "start22.5": ("w0", dict(W0=.225)), "start25": ("w0", dict(W0=.25)), "flat20": ("w0", dict(W0=.20, W1=.20)), "end25": ("w1", dict(W1=.25)), "end27.5": ("w1", dict(W1=.275)), "run40/15": ("run", dict(RUN_AT=.40, RUN_GAP=.15)), "run60/10": ("run", dict(RUN_AT=.60, RUN_GAP=.10)), "no late take": ("ltp", dict(LTP_LV=99.)), "by 14:30": ("eod", dict(EOD=870)), "by 14:54": ("eod", dict(EOD=894)), "by 15:19": ("eod", dict(EOD=919)), "no prev-day": ("pd", dict(PD_K=-1))}
two = {}
for (n1, (f1, k1)), (n2, (f2, k2)) in itertools.combinations(P.items(), 2):
    if f1 == f2 or {f1, f2} == {"w0", "w1"} and "flat20" in (n1, n2): continue
    two[n1 + " + " + n2] = allsets(Ts, f, **{**k1, **k2})
allr = {**res, **two}; W_ = np.unique(WK(b.date.values))
def weekly(x): return np.bincount(np.searchsorted(W_, WK(x.date.values)), x.p.values, len(W_))
B = weekly(b); D = np.array([weekly(x) - B for x in allr.values()]); nm = list(allr); se = D.std(1, ddof=1) / len(W_) ** .5 + 1e-12; tt = D.mean(1) / se
g = np.random.default_rng(5); C = D - D.mean(1, keepdims=True); mx = np.empty(3000)
for i in range(3000): j = g.integers(0, len(W_), len(W_)); mx[i] = (C[:, j].mean(1) / se).max()
row("v25", b); print(f"\n{len(two)} pairs; best 12 by the steadiness of their gain"); o = [i for i in np.argsort(-tt) if nm[i] in two][:12]
for i in o: row(f"{nm[i][:28]:28s} t{tt[i]:+5.2f}", allr[nm[i]])
print("\nbest 5 pairs by the average"); [row(f"{n[:28]:28s} t{tt[nm.index(n)]:+5.2f}", two[n]) for n in sorted(two, key=lambda n: -two[n].p.mean())[:5]]
print(f"\nagainst luck, all {len(nm)} singles and pairs counted: best t {tt.max():.2f} ({nm[int(tt.argmax())]}); luck alone gives at least that in {np.mean(mx >= tt.max()):.0%} of the draws (mark 5%)")
