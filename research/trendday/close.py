import sys; sys.path.insert(0, "/lab/edge")
from t2 import *
T = Trend("store_all", "NIFTY"); C = T.C; nd = len(C.date); A = np.full((nd, 376), np.nan); A[C.day, (C.m - 555).clip(0, 375)] = C.c; A = pd.DataFrame(A.T).ffill().to_numpy().T
gap = np.abs(np.nanmean(A[:, 345:375], axis=1) / A[:, 374] - 1) * 100; print("last-30-minute average against the 15:29 close, pct: median %.3f, 95%% %.3f, 99%% %.3f, largest %.3f" % (np.nanmedian(gap), *np.nanpercentile(gap, [95, 99]), np.nanmax(gap)))
k = C.date >= "2026-08-03"; print("since 3 Aug 2026: sessions", k.sum(), "| minutes after 15:15 with no change of price:", round(float((np.diff(A[k][:, 361:375], axis=1) == 0).mean()), 3), "| before:", round(float((np.diff(A[~k][:, 361:375], axis=1) == 0).mean()), 3))
day = np.abs(A[1:, 374] / A[:-1, 374] - 1) * 100; print("sessions that moved less than 0.3 pct: %.0f, less than 0.15 pct: %.0f (of 100)" % (100 * np.nanmean(day < .3), 100 * np.nanmean(day < .15)))
