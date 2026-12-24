import sys; sys.path.insert(0, "/lab/edge")
from t2 import *
from idx2 import nifty, older
hd, H = nifty(); print("history close, first days:", hd[0], H["c"][0][:3])
for f, s in (("store_1720", "NIFTY"), ("store_all", "NIFTY"), ("store_kg", "NIFTY"), ("store_kg", "BANKNIFTY"), ("store_all", "SENSEX"), ("store_all", "BANKNIFTY")):
    T = Trend(f, s); print(f, s, "first index price in the store", T.C.c[:2], "| option price", T.S.args()[0][:2] if False else "")
for nm, T, d in sets():
    k = d[:16]; i = T.S.d0[k] + 160; print(nm, "|signal| at 11:55 on the first 16 sessions:", np.round(np.abs(T.z[i]), 2))
T = [T for s, T, d in sets() if s == "A1"][0]; k = [i for i, x in enumerate(T.C.date) if "2017-07-07" <= x <= "2017-08-04"]; print("Jul 2017:", np.round(np.abs(T.z[T.S.d0[k] + 160]), 2))
