import sys; sys.path.insert(0, "/lab/edge")
from t2 import *
for fold, sym in (("store_all", "NIFTY"), ("store_all", "SENSEX"), ("store_all", "BANKNIFTY")):
    T = TrendH(fold, sym); C = T.C; nd = len(C.date); A = np.full((nd, 376), np.nan); A[C.day, (C.m - 555).clip(0, 375)] = C.c; k = np.flatnonzero(C.date > "2026-05-13"); cnt = np.isfinite(A[k]).sum(1); first = np.array([np.flatnonzero(np.isfinite(A[i]))[0] if np.isfinite(A[i]).any() else -1 for i in k])
    z0 = np.array([abs(T.z[T.S.d0[i] + 160]) == 0 if T.S.d0[i + 1] - T.S.d0[i] > 160 else True for i in k])
    print(sym, "sessions after 13 May 2026:", len(k), "| fewer than 370 minutes:", [(C.date[i], int(n), int(f)) for i, n, f in zip(k, cnt, first) if n < 370][:20]); print("   first minute not 09:15:", [(C.date[i], int(f)) for i, f in zip(k, first) if f != 0][:20]); print("   signal not computable on:", list(C.date[k][z0])[:40])
    d = [date.fromisoformat(x) for x in C.date[k]]; print("   gaps over 4 days between sessions:", [(str(a), str(b)) for a, b in zip(d, d[1:]) if (b - a).days > 4])
