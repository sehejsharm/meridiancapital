import sys; sys.path.insert(0, "/lab/edge")
from t2 import *
from idx2 import nifty
hd = [str(x) for x in nifty()[0]]; ref = {}
def dates(fold, sym): return [str(x) for x in Trend(fold, sym).C.date]
D = {(f, s): dates(f, s) for f, s in (("store_1720", "NIFTY"), ("store_all", "NIFTY"), ("store_kg", "NIFTY"), ("store_kg", "BANKNIFTY"), ("store_all", "SENSEX"), ("store_all", "BANKNIFTY"))}
def cmp(k, base, a, b, nm):
    x = {d for d in D[k] if a <= d <= b}; y = {d for d in base if a <= d <= b}; print(k, a, b, "| sessions", len(x), "| in", nm, "but not here:", sorted(y - x)[:25], "| only here:", sorted(x - y)[:10])
cmp(("store_1720", "NIFTY"), hd, "2016-12-01", "2020-12-28", "index history"); cmp(("store_all", "NIFTY"), hd, "2020-12-29", "2021-05-24", "index history"); cmp(("store_kg", "NIFTY"), hd, "2020-01-01", "2020-12-28", "index history")
cmp(("store_kg", "BANKNIFTY"), hd, "2020-01-01", "2021-05-24", "NIFTY index history"); cmp(("store_all", "NIFTY"), D[("store_all", "SENSEX")], "2026-05-01", "2026-12-22", "SENSEX"); cmp(("store_all", "SENSEX"), D[("store_all", "NIFTY")], "2026-05-01", "2026-12-22", "NIFTY"); cmp(("store_all", "BANKNIFTY"), D[("store_all", "SENSEX")], "2026-05-01", "2026-12-22", "SENSEX")
