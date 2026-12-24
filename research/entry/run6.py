import sys; sys.path.insert(0, "/lab/val")
from noise import *
N = Ctx(VAL + "/store_old", "NIFTY", "2021-05-24", "2026-05-27"); half = N.date[N.days] < SPLIT
O = [Ctx(VAL + "/store_all", s, None, "2026-05-27") for s in ("SENSEX", "BANKNIFTY")]
b = N.run(*N.entries()); bl = N.run(*N.entries(), DIN=2)[0].sum(); line("v24", b[0], b[1], b[0], bl, half)
for k in (1.0, 1.25, 1.5, 1.75, 2.0):
    for st in ((629,) if k != 1.5 else (584, 599, 614, 629, 644, 659, 689)):
        f, g = noise(N, k, st); n, p, r = N.run(f, g); line(f"noise {k} from {(st+1)//60}:{(st+1)%60:02d}" + (" <- the pick" if (k, st) == (1.5, 629) else ""), n, p, b[0], N.run(f, g, DIN=2)[0].sum(), half)
f, g = noise(N); n, p, r = N.run(f, g); ok = r["ok"]
why = [["stop", "even", "trail", "late", "rev", "failed", "pday", "15:10"][w] for w in r["why"][ok]]; print("exits:", {w: why.count(w) for w in sorted(set(why))}, "| calls", (g[ok] > 0).sum(), "puts", (g[ok] < 0).sum(), "| days with a v24 trade too, same side:", int((ok & b[2]["ok"] & (g == N.entries()[1])).sum()))
for C in O:
    x = C.run(*C.entries()); line(C.sym + " v24", x[0], x[1])
    for k in (1.25, 1.5, 1.75): y = C.run(*noise(C, k)); line(C.sym + f" noise {k}", y[0], y[1], x[0])
