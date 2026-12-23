"""Best bid and ask with sizes, about every 4 seconds, for strikes within 10 of the money, from recorded sessions
(nagarhimanshu37/nifty-session-logs).   python -I quotes.py <ticks.jsonl.gz> <out.npz>"""
import gzip
import sys

import numpy as np
import orjson

T, Q, exp = [], [], ""
for line in gzip.open(sys.argv[1], "rb"):
    try:
        d = orjson.loads(line)
        ch, spot = d["option_chain"], d["spot"]["ltp"]
        h = d["timestamp"][11:]
        s = int(h[:2]) * 3600 + int(h[3:5]) * 60 + float(h[6:])
    except (KeyError, TypeError, ValueError):
        continue
    if not ch or not spot or not 33300 <= s <= 55800:
        continue
    T.append((s, spot))
    n = len(T) - 1
    for x in ch:
        if abs(x["strike"] - spot) <= 520:
            for r, k in enumerate(("call", "put")):
                y = x[k]
                Q.append((n, x["strike"], r, y["bid"], y["bid_qty"], y["ask"], y["ask_qty"], y["ltp"], y["volume"]))
    exp = ch[0].get("expiry") or exp
np.savez_compressed(sys.argv[2], t=np.array(T), q=np.array(Q, dtype=np.float64), exp=exp)
print(sys.argv[1][-30:], len(T), len(Q), exp)
