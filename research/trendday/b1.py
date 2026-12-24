import sys; sys.path.insert(0, "/lab/edge")
from legs import *
sym = sys.argv[1]; first, last = {"NIFTY": ("2021-05-24", "2026-05-27"), "SENSEX": ("2023-08-01", "2026-05-27")}[sym]
C = Ctx(VAL + "/store_all", sym, first, last); days = C.days; L = Legs(C); S = C.S; sl = SLIPS[sym]
F, W = C.entries(days=days); n0, p0, r = C.run(F, W, days); W = np.where(r["ok"], W, 0); X = np.where(r["ok"], r["xi"], 0)
end = np.array([S.d0[d + 1] - 1 for d in days]); end = np.array([e - np.searchsorted(-S.m[S.d0[d]:e + 1][::-1], -909) for d, e in zip(days, end)]); assert (S.m[end[W != 0]] <= 909).all()
print(sym, first, "to", last, "| v24's own signals, rupees a lot after costs"); print(HEAD); line("v24 itself (bought 2 in the money, its exits)", np.where(r["ok"], n0, np.nan), days, C)
G = [("buy 2 ITM", [("with", -2, 1)]), ("buy 4 ITM", [("with", -4, 1)]), ("buy 6 ITM", [("with", -6, 1)]), ("buy 2 ITM, sell 4 OTM", [("with", -2, 1), ("with", 4, -1)]), ("buy 2 ITM, sell 2 OTM", [("with", -2, 1), ("with", 2, -1)]),
     ("sell ATM other side, buy 4 further", [("vs", 0, -1), ("vs", 4, 1)]), ("sell ATM other side, buy 8 further", [("vs", 0, -1), ("vs", 8, 1)]), ("sell 2 ITM other side, buy 6 further", [("vs", -2, -1), ("vs", 4, 1)]), ("sell 2 OTM other side, buy 4 further", [("vs", 2, -1), ("vs", 6, 1)]),
     ("sell 3 OTM other side, buy 6 further", [("vs", 3, -1), ("vs", 9, 1)]), ("buy 2 ITM + sell 2 OTM other side, wing 8", [("with", -2, 1), ("vs", 2, -1), ("vs", 8, 1)])]
for lab, x in (("v24's exit minute", X), ("held to 15:09", np.where(W != 0, end, 0))):
    print("--", lab)
    for nm, g in G: line(nm, L.run(days, F, W, x, g, sl)[0], days, C)
