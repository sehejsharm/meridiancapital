"""Run a v23 candidate on BANKNIFTY or SENSEX (the lab copies with those markets' real trades), against the same
base (v22 prospect final, v22r.Package) in that market.

    MERIDIAN_LAB_MARKETS=<dir holding lab_BANKNIFTY/ and lab_SENSEX/> \
        python -I v23_cross.py BANKNIFTY path/to/your_module.py "YourRule(x=1)"

The market's own lab, v20, v22g, v22h, v22r and w7_metrics are imported first, so your module's `import lab` etc.
resolve to that market. Prints net, profit factor, Sharpe and worst drawdown for both halves.
"""
import importlib.util
import os
import sys

MARKET, PATH, EXPR = sys.argv[1], sys.argv[2], sys.argv[3]
root = os.environ.get("MERIDIAN_LAB_MARKETS")
if not root:
    raise SystemExit("set MERIDIAN_LAB_MARKETS to the directory that holds lab_BANKNIFTY/ and lab_SENSEX/")
LABDIR = os.path.join(root, f"lab_{MARKET}")
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, LABDIR)
import lab  # noqa: E402,F401
import v20  # noqa: E402,F401
import v22g  # noqa: E402
import v22h  # noqa: E402,F401
import v22r  # noqa: E402
import w7_metrics as M  # noqa: E402,F401
assert os.path.dirname(os.path.abspath(lab.__file__)) == os.path.abspath(LABDIR), "the market lab was not imported"
sys.path.insert(1, HERE)                     # v23 and account from the NIFTY lab, on the market's cached modules
import v23  # noqa: E402

spec = importlib.util.spec_from_file_location("cand_" + MARKET, PATH)
mod = importlib.util.module_from_spec(spec)
spec.loader.exec_module(mod)
rule = eval(EXPR, vars(mod))
T = lab.load()
B, C = lab.run(T, v23.Base()), lab.run(T, rule)
B1, C1 = lab.run(T, v23.Base(), slip=1.0), lab.run(T, rule, slip=1.0)
print(f"{MARKET}: {len(T)} trades, {T[0]['d']} to {T[-1]['d']}")
for name, x, x1 in (("base", B, B1), ("cand", C, C1)):
    s, s1 = v22g.pstats(x), v22g.pstats(x1)
    a, b = v22g.pstats(x, "P1"), v22g.pstats(x, "P2")
    print(f"  {name}: net {s['net']:,.0f} (Rs1 slip {s1['net']:,.0f})  pf {s['pf']:.3f}  sharpe {s['sharpe']:.3f}  "
          f"maxdd {s['maxdd']:,.0f}  | P1 {a['net']:,.0f}  P2 {b['net']:,.0f}")
print("  changed:", v23.changed(C, B))
