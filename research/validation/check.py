"""Test 0: the compiled engine against the research lab's own simulator (lab.py + v20.py) on its 737 trades.

    MERIDIAN_LAB_DATA=<raw> python -I check.py <store dir> <lab dir with trades_all.pkl>
"""
import sys

sys.path.insert(0, __file__.rsplit("/", 1)[0])
sys.path.insert(0, sys.argv[2])
import engine as E  # noqa: E402
import lab  # noqa: E402
import v20  # noqa: E402

S = E.Store(sys.argv[1])
T = [t for t in lab.load() if t["d"] <= "2026-07-02"]
ref = {t["d"]: (t, r) for t, r in zip(T, lab.run(T, v20.rule(), slip=E.SLIP))}
mine = E.trades(S)
m = {d: j for j, d in enumerate(mine["date"])}
span = [d for d in m if "2021-05-24" <= d <= "2026-07-02"]
only_lab, only_me = sorted(set(ref) - set(m)), sorted(set(span) - set(ref))
bad = []
for d in sorted(set(ref) & set(m)):
    t, r = ref[d]
    j = m[d]
    x = (E.WHY[mine["why"][j]], round(mine["entry"][j] + E.SLIP, 2), round(mine["exit"][j] - E.SLIP, 2))
    if x != (r["why"], r["entry"], r["exit"]) or abs(mine["net"][j] - r["net"]) > 0.01:
        bad.append((d, x, (r["why"], r["entry"], r["exit"])))
print(f"lab {len(ref)} trades, engine {len(span)} in the same span; only lab {only_lab}; only engine {only_me}; different {len(bad)}")
for b in bad[:12]:
    print("  ", b)
