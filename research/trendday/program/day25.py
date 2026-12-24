"""one session, every line: day25.py PROGRAM SET DATE [path|worst] [start] [words to show]"""
import sys; sys.path.insert(0, "/lab/v25/bench"); import prog25 as G; from prog25 import *
src, s, day = sys.argv[1:4]; Angel.path = (sys.argv[4] if len(sys.argv) > 4 else "path") == "path"; start = sys.argv[5] if len(sys.argv) > 5 else "11:40"
T = TrendH(*{"O": ("store_all", "NIFTY"), "A2": ("store_all", "NIFTY"), "A3": ("store_all", "NIFTY"), "A1": ("store_1720", "NIFTY"), "B": ("store_kg", "NIFTY")}[s]); D, X, _ = feed(T, True); Angel.D, Angel.X = D, X; T.S.blocks[:, 1] = T.S.dord[T.S.blocks[:, 0]] + T.S.blocks[:, 2]; d = int(np.flatnonzero(T.C.date.astype(str) == day)[0]); ref = reference(s, T, np.array([d]))[0]; print(ref)
P = R.load(src); api, lines, rows = R.session(P, T.S, d, start); print("\n".join(x[:230] for x in lines if x[9:11] != "  ")); print([{k: o[k] for k in ("transactiontype", "quantity", "ordertype", "status", "averageprice", "tradingsymbol")} for o in api.book][:6])
S = T.S; print("blocks", [(date.fromordinal(int(b[1])).isoformat(), int(b[2]), int(b[3]), int(b[4])) for b in S.blocks[S.b0[d]:S.b0[d + 1]]], "lot", S.lot, "step", S.step)
