"""NIFTY's one-minute candles as Angel would serve them: every session of the option store, and, for the sessions the store does not have (before
its first day, Diwali), the index history."""
import sys; sys.path.insert(0, "/lab/edge")
from t2 import *
from datetime import date, datetime, timedelta
def feed(T, ohlc=False):
    """-> the dates and, a session, 375 closes (or 375 x open, high, low, close)"""
    C = T.C; d = C.date.astype(str); k = (C.m >= 555) & (C.m < 930); A = np.full((len(d), 375, 4), np.nan); A[C.day[k], C.m[k] - 555] = C.S.x[k] / 100.0
    hd, H = zhist("NIFTY"); hd = hd.astype(str); have = set(d); new = np.array([x not in have for x in hd]) & (hd <= d[-1])
    D = np.r_[hd[new], d]; X = np.vstack([np.stack([H[q][new] for q in ("o", "h", "l", "c")], axis=2), A]); o = np.argsort(D, kind="stable"); X = X[o]; return (D[o], X if ohlc else X[:, :, 3], None)
def candles(D, X, day, back=36):
    """the closes of the `back` calendar days before day, as the program's frame"""
    a = (date.fromisoformat(day) - timedelta(days=back)).isoformat(); i, j = np.searchsorted(D, a), np.searchsorted(D, day); r, m = np.nonzero(np.isfinite(X[i:j]))
    ts = np.array(D[i:j], "datetime64[D]")[r].astype("datetime64[m]") + (m + 555).astype("timedelta64[m]"); return pd.DataFrame({"ts": ts.astype("datetime64[ns]"), "close": X[i:j][r, m]})
