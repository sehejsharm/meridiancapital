import sys; sys.path.insert(0, "/lab/edge")
from t2 import *
# the same code on the OPEN days must give the numbers of the map, before anything sealed is touched
for k, v in MK.items():
    T = Trend(*v); x = trades(T, T.days, "trend"); y = x if k == "S" else None
    T2 = TrendH(*v); x2 = trades(T2, T2.days, "trend"); print(k, len(x), f"{100*x.p.mean():+.2f}%", "| with history:", len(x2), f"{100*x2.p.mean():+.2f}%")
for s, T, d in sets(): print(s, T.C.sym, "sessions with option prices", len(d), T.C.date[d][0], T.C.date[d][-1], "| with a contract 2-6 days away", sum(((T.S.blocks[T.S.b0[i]:T.S.b0[i+1], 2] >= 2) & (T.S.blocks[T.S.b0[i]:T.S.b0[i+1], 2] <= 6)).any() for i in d), "| signal days not computable", int((np.abs(T.z).reshape(-1)[T.S.d0[d] + 160] == 0).sum()))
