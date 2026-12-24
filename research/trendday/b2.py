import sys; sys.path.insert(0, "/lab/edge")
from legs import *
sym = sys.argv[1]; first, last = {"NIFTY": ("2021-05-24", "2026-05-27"), "SENSEX": ("2023-08-01", "2026-05-27")}[sym]
C = Ctx(VAL + "/store_all", sym, first, last); days = C.days; L = Legs(C); S = C.S; sl = SLIPS[sym]
nd = len(C.date); A = np.full((nd, 376), np.nan); A[C.day, (C.m - 555).clip(0, 375)] = C.c; A = pd.DataFrame(A.T).ffill().to_numpy().T; pc = np.r_[np.nan, A[:-1, 374]]; R = A / pc[:, None] - 1
typ = pd.DataFrame(np.abs(R)).shift(1).rolling(14).mean().to_numpy(); Z = R / typ
def entry(k0, k1, q):
    a = np.abs(Z[days][:, k0:k1 + 1]) >= q; hit = a.any(1); k = np.where(hit, a.argmax(1) + k0, -1); F = np.zeros(len(days), int); W = np.zeros(len(days), int); X = np.zeros(len(days), int)
    for a_, d in enumerate(days):
        if k[a_] < 0: continue
        m = S.m[S.d0[d]:S.d0[d + 1]]; j = np.searchsorted(m, 555 + k[a_]); e = np.searchsorted(m, 909, side="right") - 1
        if j < len(m) and m[j] == 555 + k[a_] and e > j: F[a_], W[a_], X[a_] = S.d0[d] + j, int(np.sign(Z[d, k[a_]])), S.d0[d] + e
    return F, W, X
G = [("buy 2 ITM", [("with", -2, 1)]), ("buy 6 ITM", [("with", -6, 1)]), ("sell ATM other side, buy 4 further", [("vs", 0, -1), ("vs", 4, 1)]), ("sell ATM other side, buy 8 further", [("vs", 0, -1), ("vs", 8, 1)]), ("sell 2 ITM other side, buy 6 further", [("vs", -2, -1), ("vs", 4, 1)]),
     ("sell 2 OTM other side, buy 4 further", [("vs", 2, -1), ("vs", 6, 1)]), ("sell 3 OTM other side, buy 6 further", [("vs", 3, -1), ("vs", 9, 1)])]
print(sym, "| first minute with a move since yesterday's close of at least q x typical, held to 15:09, rupees a lot after costs"); print(HEAD)
for k0, q in ((119, 1.0), (119, 1.5), (149, 1.5), (149, 2.0), (209, 1.5)):
    F, W, X = entry(k0, 285, q); print(f"-- from {(555+k0+1)//60}:{(555+k0+1)%60:02d}, q {q}")
    for nm, g in G: line(nm, L.run(days, F, W, X, g, sl)[0], days, C)
