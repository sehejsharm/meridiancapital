"""NIFTY option prices of 24 May 2021 to 27 May 2026 with contracts up to 14 days (the usual store stops at 8), only for the days that also have a contract of 2 to 6 days.
part 0 or 1: every other expiry, so that two processes share the work; 'join' puts them together."""
import sys, numpy as np; SP = "/lab"; part = sys.argv[1]; O = f"{SP}/val/store_d14"
if part == "join":
    z = [np.load(f"{O}/p{i}/NIFTY.npz") for i in (0, 1)]; P = [np.load(f"{O}/p{i}/NIFTY_p.npy") for i in (0, 1)]; W = [np.load(f"{O}/p{i}/NIFTY_v.npy") for i in (0, 1)]; b1 = z[1]["blocks"].copy(); b1[:, 5] += len(P[0]); b = np.vstack([z[0]["blocks"], b1]); b = b[np.lexsort(b.T[::-1])]
    np.savez(f"{O}/NIFTY.npz", **{k: z[0][k] for k in z[0].files if k != "blocks"}, blocks=b); np.save(f"{O}/NIFTY_p.npy", np.concatenate(P)); np.save(f"{O}/NIFTY_v.npy", np.concatenate(W)); print("joined", len(b), "blocks", b[:, 2].min(), "to", b[:, 2].max(), "days"); sys.exit()
z = np.load(f"{SP}/val/store_all/NIFTY.npz"); B = z["blocks"]; D = z["days"].astype(str); need = sorted({D[a] for a, t in zip(B[:, 0], B[:, 2]) if 2 <= t <= 6 and "2021-05-24" <= D[a] <= "2026-05-27"}); lst = ",".join(f"'{q}'" for q in need)
sys.argv = ["store", f"{SP}/val/raw", f"{O}/p{part}", "NIFTY"]; sys.path.insert(0, f"{SP}/val/code"); import store
store.MAX_DTE = 14; store.BAND = 350; store.con.execute("SET threads=2"); o = store.option_sources
def only():
    n = 0
    for x in o():
        if x[0] != "main": return
        n += 1
        if n % 2 == int(part): yield x[0], x[1], f"SELECT * FROM ({x[2]}) WHERE d IN ({lst})", x[3], x[4]
store.option_sources = only; store.main()
