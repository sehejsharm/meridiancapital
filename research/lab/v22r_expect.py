"""What the program must reproduce for the v22 package (v22r.Package = v21 + IV_GAIN + the IV-filtered rupee floor).

Backtest equivalence for the program change: on the same trades, the new program's exits must equal v21's on every
trade except the ones listed here, and on these they must equal the package's (reason, minute, price). Per lot; the
floor's rupee amounts scale with the lots held (Rs 2,500 and Rs 625 per lot).

  MERIDIAN_LAB_DATA=<data> python -I v22r_expect.py [out.csv]      (the output stays outside the repository)
"""
import csv
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import lab  # noqa: E402
import v22g  # noqa: E402
import v22r  # noqa: E402

T = lab.load()
base, pkg = lab.run(T, v22g.Green()), lab.run(T, v22r.Package())
rows = []
for t, x, y in zip(T, base, pkg):
    if x["why"] != y["why"] or x["xhm"] != y["xhm"] or abs(x["exit"] - y["exit"]) > 1e-6:
        rows.append(dict(date=str(t["d"])[:10], right=t["right"], strike=t["strike"], entry_time=t["ehm"], entry=t["entry"],
                         entry_iv=round(t["entry_iv"], 4), v21_exit=x["why"], v21_time=x["xhm"], v21_price=x["exit"],
                         v22_exit=y["why"], v22_time=y["xhm"], v22_price=y["exit"]))
print(f"{len(rows)} of {len(T)} trades differ from v21:",
      {k: sum(r["v22_exit"] == k for r in rows) for k in sorted({r["v22_exit"] for r in rows})})
if len(sys.argv) > 1:
    with open(sys.argv[1], "w", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=list(rows[0]))
        w.writeheader()
        w.writerows(rows)
