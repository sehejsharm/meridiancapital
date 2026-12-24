import sys; sys.path.insert(0, "/lab/edge")
from t2 import *
Z = sets(); print("previous close taken from the index history:", {s: getattr(T, "fixed", []) for s, T, d in Z if s in ("A1", "A2", "B", "C")})
X = {}
for w in ("trend", "v24", "v24vix"): X[w] = pd.concat([trades(T, d, w).assign(set=s) for s, T, d in Z], ignore_index=True); X[w].to_csv(f"/lab/edge/t2_{w}.csv", index=False)
isA = lambda x: x.set.str.startswith("A"); isD = lambda x: x.set.str.startswith("D")
t_ = X["trend"]; print("\nTREND-DAY ENTRY WITH v24's EXITS, days it was not chosen on"); line("MAIN TEST: A + B + C + D            (mark 95%)", t_, "<- judged"); line("NIFTY alone: A + B                   (mark 80%)", t_[isA(t_) | (t_.set == "B")], "<- judged")
line("A: the old main test's days", t_[isA(t_)]); line("days nobody had opened: B + C", t_[t_.set.isin(["B", "C"])])
for s, nm in (("A1", "NIFTY 2017 to 2020, month-end weeks"), ("A2", "NIFTY Dec 2020 to May 2021"), ("A3", "NIFTY since 28 May 2026"), ("B", "NIFTY 2020, weekly"), ("C", "BANKNIFTY 2020 to May 2021, weekly"), ("D1", "SENSEX since 28 May 2026"), ("D2", "BANKNIFTY since 28 May 2026")): line("   " + s + "  " + nm, t_[t_.set == s])
for w, nm in (("v24", "v24"), ("v24vix", "v24 + VIX above 12")):
    v = X[w]; print("\n" + nm.upper() + ", the same days (shown, not judged)"); line("A + B + C + D", v); line("A + B", v[isA(v) | (v.set == "B")]); line("A", v[isA(v)]); line("B + C", v[v.set.isin(["B", "C"])]); line("D", v[isD(v)])
b = pd.concat([X["v24vix"], t_], ignore_index=True); print("\nONE LOT EACH: v24 + VIX and trend day (shown, not judged)"); line("A + B + C + D", b); line("A + B", b[isA(b) | (b.set == "B")]); line("A", b[isA(b)]); line("B + C", b[b.set.isin(["B", "C"])])
print("\nexits of the trend-day trades:", {E.WHY[k] if hasattr(E, "WHY") else int(k): int(v) for k, v in t_.why.value_counts().items()}); print("side: up", f"{100*t_.p[t_.side>0].mean():+.2f}% on {(t_.side>0).sum()}", "| down", f"{100*t_.p[t_.side<0].mean():+.2f}% on {(t_.side<0).sum()}")
