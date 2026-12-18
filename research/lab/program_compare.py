"""Compare program_harness.py exits with the lab: python program_compare.py OUT.json {v21|pkg} [OTHER_OUT.json]

v21 = v22g.Green() (v21), pkg = v22r.Package() (the v22 program). Reason, exit minute and price (within a tick)
per trade; with a second file, whether the two runs are identical."""
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import lab  # noqa: E402
import v22g  # noqa: E402
import v22r  # noqa: E402

MAP = {"STOP": "STOP", "BE": "STOP", "TRAIL": "STOP", "REVBRK": "REVERSE_BRK", "SIGBRK": "FAILED_BRK", "PDH": "PDAY_LOST"}


def key(r):
    return r["why"], r["xhm"], round(r["px"], 4)


def main():
    prog = json.load(open(sys.argv[1]))
    rule = v22g.Green() if sys.argv[2] == "v21" else v22r.Package()
    trades = lab.load()
    ref = lab.run(trades, rule)
    same_why = same_px = same_min = 0
    bad = []
    for t, h, r in zip(trades, prog, ref):
        a = MAP.get(r["why"], r["why"]) == h["why"]
        b = abs(r["exit"] - round(h["px"], 2)) <= 0.05 + 1e-9
        m = r["xhm"] == h["xhm"]
        same_why, same_px, same_min = same_why + a, same_px + b, same_min + m
        if not (a and b and m):
            bad.append((t["d"], t["right"], r["why"], r["xhm"], r["exit"], h["why"], h["xhm"], round(h["px"], 2),
                        round(t["entry_iv"], 4), round(h["iv"] or -1, 4)))
    n = len(trades)
    print(f"{rule.name}: same reason {same_why}/{n}, same exit minute {same_min}/{n}, price within a tick {same_px}/{n}")
    for row in bad:
        print("  DIFF", row)
    if len(sys.argv) > 3:
        other = json.load(open(sys.argv[3]))
        diff = [(h["d"], h["why"], o["why"]) for h, o in zip(prog, other) if key(h) != key(o)]
        print(f"identical to {sys.argv[3]}: {n - len(diff)}/{n}", diff[:5])


if __name__ == "__main__":
    main()
