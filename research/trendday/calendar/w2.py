import sys, time, itertools; sys.path.insert(0, "/lab/v26")
from opn import *
Ts = load(); FW = {k: base(k, T) for k, T in Ts.items()}; f = lambda k, T: FW[k]; b = allsets(Ts, f); wk = WK(b.date.values); W_, wi = np.unique(wk, return_inverse=True)
OFFW = 99.0; VAR = {}
def add(n, **kw): VAR[n] = kw
for x in (.10, .15, .25, .30, .40, OFFW): add(f"break-even from {x:.0%}" if x < 9 else "no break-even", BE=x)
for x in (.15, .20, .225, .25, .30, .325, .35, .40, .50): add(f"trail starts {x:.1%} wide", W0=x, W1=min(x, .20))
for x in (.10, .15, .25, .275): add(f"trail ends {x:.1%} wide", W1=x)
for x in (60, 90, 120, 240): add(f"trail narrows over {x} min", WT=x)
for x in (.15, .20, .25, .30): add(f"flat trail {x:.0%}", W0=x, W1=x)
add("no trail (break-even stays)", W0=9., W1=9., RUN_AT=OFFW)
for a in (.40, .50, .60, .75, 1.2, OFFW):
    for g in ((.05, .10, .15, .20) if a < 9 else (.10,)): add(f"runner from {a:.0%}, {g:.0%} behind" if a < 9 else "no runner lock", RUN_AT=a, RUN_GAP=g)
for g in (.05, .15, .20): add(f"runner from 90%, {g:.0%} behind", RUN_GAP=g)
for l in (.20, .30, .40, .50, .60, .80, 1.0):
    for m in (0, 30, 60, 90, 120, 150): add(f"take {l:.0%} from {m} min", LTP_LV=l, LTP_MIN=m)
add("no late take-profit", LTP_LV=OFFW); 
for e in (870, 885, 894, 899, 904, 914, 919, 924): add(f"closed by {e//60}:{e%60:02d}", EOD=e)
add("no previous-day exit", PD_K=-1)
res = {}
for n, kw in VAR.items():
    x = allsets(Ts, f, **kw); res[n] = x
def weekly(x): j = np.searchsorted(W_, WK(x.date.values)); return np.bincount(j, x.p.values, len(W_))
B = weekly(b); D = np.array([weekly(x) - B for x in res.values()]); nm = list(res); tt = D.mean(1) / (D.std(1, ddof=1) / len(W_) ** .5 + 1e-12)
g = np.random.default_rng(5); C = D - D.mean(1, keepdims=True); mx = np.empty(4000)
for i in range(4000): j = g.integers(0, len(W_), len(W_)); s = C[:, j]; mx[i] = (s.mean(1) / (D.std(1, ddof=1) / len(W_) ** .5 + 1e-12)).max()
print("v25's exits:"); row("v25", b); print(f"\n{len(nm)} changes tried, one at a time. Best 14 by the gain over v25's exits, then the worst 4"); o = np.argsort(-tt)
for i in list(o[:14]) + list(o[-4:]): row(f"{nm[i][:29]:29s} t{tt[i]:+5.2f}", res[nm[i]])
print(f"\nreality check: the best gain has t {tt.max():.2f}; luck alone gives at least that in {np.mean(mx >= tt.max()):.0%} of the draws"); print("changes that beat v25's exits at all:", int((D.mean(1) > 0).sum()), "of", len(nm))
pd.to_pickle((b, res), "/lab/v26/w2.pkl")
print("\nneighbourhoods (gain in % of the premium a trade over v25's exits)"); 
for key in ("break-even", "trail starts", "trail ends", "trail narrows", "flat trail", "runner", "take", "closed", "no "):
    print("  " + " | ".join(f"{n.replace(key,'').strip()} {100*D[i].sum()/len(b):+.2f}" for i, n in enumerate(nm) if n.startswith(key)))
