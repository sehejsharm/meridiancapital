"""v20 = v19 + the previous-session level exit (k=0.2 x 60-min expected move, from 5 min held). Faithful to the
program: the previous session must have >= 300 minutes, else no level.

    import sys; sys.path.insert(0, LAB); import lab, v20, w7_metrics as M
    base = v20.results()        # (v20, v20 with Rs1 slippage) on lab.load("all")
"""
from __future__ import annotations
import math, os, pickle, sys
HERE = os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0, HERE)
import lab  # noqa: E402
IDXF = os.path.join(os.environ.get("MERIDIAN_LAB_DATA", os.path.join(os.path.dirname(HERE), "hf")), "index_NIFTY.parquet")
CACHE = os.path.join(HERE, "v20_pdlevels.pkl")
MIN_BARS = 300


def pd_levels() -> dict:
    if os.path.exists(CACHE):
        return pickle.load(open(CACHE, "rb"))
    import pandas as pd
    x = pd.read_parquet(IDXF)
    x["hm"] = x.timestamp.dt.strftime("%H:%M")
    x = x.drop_duplicates(["trading_day", "hm"], keep="last")
    x = x[(x.hm >= "09:15") & (x.hm <= "15:30")]
    g = {d: v for d, v in x.groupby("trading_day")}
    days = sorted(g)
    out = {}
    for i, d in enumerate(days[1:], 1):
        p = g[days[i - 1]]
        out[d] = (float(p.high.max()), float(p.low.min()), float(p.sort_values("hm").close.iloc[-1])) if len(p) >= MIN_BARS else None
    pickle.dump(out, open(CACHE, "wb"))
    return out


class V20(lab.V19):
    def __init__(self, k: float = 0.2, N: int = 5):
        super().__init__(sig_k=1.0)
        self.k, self.N = k, N
        self.name = f"v20 (pday k={k} N={N})"
        self._pd = pd_levels()

    def start(self, t, mem):
        super().start(t, mem)
        ce = t["right"] == "CE"; lv = None; L = self._pd.get(t["d"])
        if L is not None:
            v = L[0] if ce else L[1]; es = t["entry_spot"]
            if (t["channel_low"] < v < es) if ce else (es < v < t["channel_high"]):
                lv = v
        iv = t["entry_iv"]
        mem["pd_lv"] = lv
        mem["pd_bb"] = self.k * (iv if iv == iv else 0.15) * t["entry_spot"] * math.sqrt(60 / 375 / 252)

    def pday(self, s):
        lv = s.mem["pd_lv"]
        if lv is None or s.held < self.N or s.hm >= "15:09":
            return None
        sg = 1 if s.t["right"] == "CE" else -1
        return "PDH" if sg * (s.spot - (lv + sg * s.mem["pd_bb"])) <= 0 else None

    def on_close(self, s):
        d = super().on_close(s)
        if d is not None:
            return d
        return self.pday(s)


def rule(k: float = 0.2, N: int = 5) -> V20:
    return V20(k, N)


def results(trades=None):
    t = trades or lab.load("all"); r = rule()
    return lab.run(t, r), lab.run(t, r, slip=1.0)
