"""Round 4 study runner (Dec 2026): the rupee profit floor for a two-lot position (research/lab/v22r.py).

The owner's ask: once the position shows Rs 5,000 open profit, never end in a loss or with only about Rs 1,000. With two
lots that is Rs 2,500 per lot; every rule here is set in position rupees and divided by two. Real data only.

  MERIDIAN_LAB_DATA=<data> python -I v22r_study.py <out dir> A|B|C|P
    A  plain floor at Rs 5k: keep, ratchet, resting stop or close-confirmed, holding time
    B  threshold near Rs 5k, and staircases
    C  split the two lots: one books at +L per lot, the other rides (v21 or the floor)
    P  plateau: arm x keep x grace minutes, with the owner's gate
Results (JSON) go to <out dir>, outside the repository.
"""
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import lab  # noqa: E402
import v22g  # noqa: E402
import v22r  # noqa: E402
import w7_metrics as M  # noqa: E402

OUT = sys.argv[1]
T = lab.load()
go = lambda rule, slip=0.0: lab.run(T, rule, slip=slip)
b, b1 = go(v22g.Green()), go(v22g.Green(), 1.0)
P1 = v22g.P1_END
sb, sb1 = M.stats(b), M.stats(b1)
def row(name, r, r1, **extra):
    s, s1 = M.stats(r), M.stats(r1)
    sP1, sP2 = v22g.pstats(r, "P1"), v22g.pstats(r, "P2")
    pk = [v22r.peak_seen(t, x) for t, x in zip(T, r)]
    c5 = [x for p, x in zip(pk, r) if p >= 2500]            # position crossed Rs 5k
    c10 = [x for p, x in zip(pk, r) if p >= 5000]           # position crossed Rs 10k
    ch = [(x, y) for x, y in zip(b, r) if abs(x["net"] - y["net"]) > 1e-6]
    return dict(name=name, **extra, net=s["net"], slip1=s1["net"], pf=s["pf"], sh=s["sharpe"], so=s["sortino"], dd=s["maxdd"],
                p1=s["p1"], p2=s["p2"], sh1=sP1["sharpe"], sh2=sP2["sharpe"], s1p1=s1["p1"], s1p2=s1["p2"],
                yrs=sum(s["years"].get(y, 0) > v for y, v in sb["years"].items()), years=s["years"],
                c5=len(c5), loss5=sum(x["net"] < 0 for x in c5), u1k=sum(x["net"] < 500 for x in c5), u2k=sum(x["net"] < 1000 for x in c5),
                c10=len(c10), u4k10=sum(x["net"] < 2000 for x in c10),
                changed=len(ch), better=sum(y["net"] > x["net"] for x, y in ch), worse=sum(y["net"] < x["net"] for x, y in ch),
                gain=sum(y["net"] - x["net"] for x, y in ch if y["net"] > x["net"]), loss=sum(y["net"] - x["net"] for x, y in ch if y["net"] < x["net"]))
out = [row("v21", b, b1)]
def add(name, rule=None, res=None, res1=None, **extra):
    if rule is not None:
        res, res1 = go(rule), go(rule, 1.0)
    out.append(row(name, res, res1, **extra))
    r = out[-1]
    print(f"{name:52} net {r['net']:8.0f} P1 {r['p1']-sb['p1']:+7.0f} P2 {r['p2']-sb['p2']:+7.0f} sh {r['sh']:.3f} dd {r['dd']:7.0f} | 5k: loss {r['loss5']:2} <1k {r['u1k']:2} <2k {r['u2k']:3} | 10k<4k {r['u4k10']:2}", flush=True)
    return res, res1
stage = sys.argv[2]
if stage == "A":     # the plain floor at Rs 5k position: keep, ratchet, mode, holding time
    for keep in (1000, 1250, 1500, 2000, 2500):
        for rat in (0.0, 0.3, 0.4, 0.5):
            for mode in ("stop", "close"):
                for mh in (None, 30, 60):
                    add(f"5k->{keep} r{rat} {mode} held{mh}", v22r.ProfitFloor(T=2500, f=keep / 5000, ratchet=rat, mode=mode, min_held=mh),
                        keep=keep, rat=rat, mode=mode, mh=mh)
if stage == "B":     # threshold near the owner's Rs 5k, and staircases (position rupees)
    for arm in (4000, 4500, 5000, 5500, 6000, 7000):
        for keep in (1000, 1500, 2000):
            add(f"{arm}->{keep}", v22r.ProfitFloor(T=arm / 2, f=keep / arm), arm=arm, keep=keep)
    for st in ([(5000, 1500), (8000, 3000)], [(5000, 1500), (8000, 4000), (12000, 7000)], [(5000, 1000), (10000, 4000)],
               [(5000, 1500), (10000, 5000), (15000, 9000)], [(5000, 2000), (8000, 4000), (12000, 7000)], [(5000, 1000), (7000, 2500), (10000, 5000)]):
        add("stairs " + " ".join(f"{a//1000}k>{k}" for a, k in st), v22r.ProfitFloor(step=[(a / 2, k / 2) for a, k in st]), stairs=str(st))
if stage == "C":     # split the two lots: lot A books at +L per lot, lot B rides; both under the floor (or v21)
    for ride_name, ride in (("v21", None), ("floor 5k->1500", v22r.ProfitFloor(T=2500, f=0.3)), ("floor 5k->1000", v22r.ProfitFloor(T=2500, f=0.2))):
        rr, rr1 = (b, b1) if ride is None else (go(ride), go(ride, 1.0))
        for L in (2500, 3000, 4000, 5000, 6000, 8000):
            add(f"lot A books at +{L} per lot, rest {ride_name}", res=v22r.scale(T, rr, L, 0.5), res1=v22r.scale(T, rr1, L, 0.5, slip=1.0),
                ride=ride_name, L=L)


if stage == "P":
    out = []
    for arm in (4500, 5000, 5500):
        for keep in (1250, 1500, 2000):
            for mh in (None, 10, 15, 20, 25, 30, 40, 45, 60):
                R = v22r.ProfitFloor(T=arm / 2, f=keep / arm, min_held=mh)
                r, r1 = go(R), go(R, 1.0)
                s, s1 = M.stats(r), M.stats(r1)
                ok, why = v22g.gate(b, b1, r, r1)
                pk = [v22r.peak_seen(t, x) for t, x in zip(T, r)]
                c5 = [x for p, x in zip(pk, r) if p >= 2500]
                out.append(dict(arm=arm, keep=keep, mh=mh or 0, net=s["net"], s1=s1["net"], dp1=s["p1"] - sb["p1"], dp2=s["p2"] - sb["p2"],
                                s1dp1=s1["p1"] - sb1["p1"], s1dp2=s1["p2"] - sb1["p2"], sh=s["sharpe"], so=s["sortino"], pf=s["pf"], dd=s["maxdd"],
                                yrs=sum(s["years"].get(y, 0) > v for y, v in sb["years"].items()), loss5=sum(x["net"] < 0 for x in c5),
                                u1k=sum(x["net"] < 500 for x in c5), u15=sum(x["net"] < 750 for x in c5), fired=sum(x["why"] == "FLOOR" for x in r),
                                ok=ok, why=why))
                print(out[-1], flush=True)

json.dump(out, open(os.path.join(OUT, f"v22r_{stage}.json"), "w"))
