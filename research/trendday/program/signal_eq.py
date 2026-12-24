"""The program's own usual_moves/TrendDay against the frozen rule, every session and every minute from 11:44 to 13:58."""
import sys, os; sys.path.insert(0, "/lab/v25/bench"); from hist import *
sys.path.insert(0, "/lab/val/code"); import program as R
from datetime import timedelta
P = R.load(sys.argv[1]); which = sys.argv[2]; T = TrendH(*{"all": ("store_all", "NIFTY"), "1720": ("store_1720", "NIFTY"), "kg": ("store_kg", "NIFTY")}[which]); C = T.C
D, X, _ = feed(T); n = same = 0; diff = []; none = []; worst = 0.; first_same = trades_ = 0
for q in range(len(C.date)):
    day = str(C.date[q]); k = np.flatnonzero((C.day == q) & (C.m >= 704) & (C.m < 839));
    if not len(k): continue
    fig = P.usual_moves(candles(D, X, day), date.fromisoformat(day)); td = P.TrendDay(date.fromisoformat(day)); td.fig = fig; ref = np.where(T.z[k] >= 1.75, 1, np.where(T.z[k] <= -1.75, -1, 0))
    if fig is None: none.append(day); got = np.zeros(len(k), int); z = np.zeros(len(k))
    else:
        u = np.array([fig["usual"][m - 555] or np.nan for m in C.m[k]]); z = np.nan_to_num((C.c[k] / 100.0 / fig["prev"] - 1) / u); got = np.where(z >= P.TREND_K, 1, np.where(z <= -P.TREND_K, -1, 0))
        for g in (0, len(k) // 2, len(k) - 1):          # the program's own signal(), on the candle itself
            s, mv, x = td.signal(pd.DataFrame({"ts": [pd.Timestamp(day) + pd.Timedelta(minutes=int(C.m[k[g]]))], "close": [C.c[k[g]] / 100.0]})); assert {"C": 1, "P": -1, "": 0}[s] == got[g] and (x is None or abs(x - z[g]) < 1e-9), (day, s, got[g], x, z[g])
    n += len(k); same += int((got == ref).sum()); worst = max(worst, float(np.abs(z - T.z[k]).max()) if fig else 0)
    a, b = np.flatnonzero(ref), np.flatnonzero(got); fa, fb = (int(C.m[k[a[0]]]) * ref[a[0]] if len(a) else 0), (int(C.m[k[b[0]]]) * got[b[0]] if len(b) else 0); trades_ += fa != 0; first_same += fa == fb
    if fa != fb: diff.append((day, fa, fb, round(float(np.abs(z - T.z[k]).max()), 3)))
print(which, "sessions", len(C.date), "| minutes", n, "same", same, "| largest difference in the size", round(worst, 4), "| sessions with a signal", trades_, "| first signal the same on", first_same, "| no figure", none, "\n   different (day, rule's minute, program's minute, size gap):", diff)
