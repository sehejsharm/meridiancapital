"""SENSEX option prices of Mondays and Tuesdays, August 2023 to 27 May 2026, contracts up to 14 days; part 0 or 1, then join"""
import sys, numpy as np, datetime as dt; SP = "/lab"; part = sys.argv[1]; O = f"{SP}/val/store_d14"; S = "SENSEX"
if part == "join":
    z = [np.load(f"{O}/s{i}/{S}.npz") for i in (0, 1)]; P = [np.load(f"{O}/s{i}/{S}_p.npy") for i in (0, 1)]; W = [np.load(f"{O}/s{i}/{S}_v.npy") for i in (0, 1)]; b1 = z[1]["blocks"].copy(); b1[:, 5] += len(P[0]); b = np.vstack([z[0]["blocks"], b1]); b = b[np.lexsort(b.T[::-1])]
    np.savez(f"{O}/{S}.npz", **{k: z[0][k] for k in z[0].files if k != "blocks"}, blocks=b); np.save(f"{O}/{S}_p.npy", np.concatenate(P)); np.save(f"{O}/{S}_v.npy", np.concatenate(W)); print("joined", len(b), "blocks", b[:, 2].min(), "to", b[:, 2].max(), "days"); sys.exit()
D = np.load(f"{SP}/val/store_all/{S}.npz")["days"].astype(str); need = [q for q in D if "2023-08-01" <= q <= "2026-05-27" and dt.date.fromisoformat(q).weekday() < 2]; lst = ",".join(f"'{q}'" for q in need)
sys.argv = ["store", f"{SP}/val/raw", f"{O}/s{part}", S]; sys.path.insert(0, f"{SP}/val/code"); import store
store.MAX_DTE = 14; store.BAND = 900; store.con.execute("SET threads=2"); o = store.option_sources
def only():
    for n, x in enumerate(o()):
        if n % 2 == int(part): yield x[0], x[1], f"SELECT * FROM ({x[2]}) WHERE d IN ({lst})", x[3], min(x[4], "2026-05-27")
store.option_sources = only; store.main()
