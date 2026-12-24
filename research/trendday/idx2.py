"""Index minutes of the older Kaggle set (time stamp = end of the minute). sealed=True is only for the one look before 2015."""
import sys; sys.path.insert(0, "/lab/edge")
from idx import *
OLD = "/lab/fresh/idx2008x"
def older(sym, a, b):
    n = {"NIFTY": "NIFTY_2008_2020.csv", "BANKNIFTY": "BNF_2010_2020.csv"}[sym]
    q = duckdb.connect().execute(f"""SELECT strftime(strptime(Date::varchar,'%Y%m%d'),'%Y-%m-%d') d,(split_part(Time,':',1)::int*60+split_part(Time,':',2)::int-1)::int m,Open o,High h,Low l,Close c
        FROM read_csv('{OLD}/{n}',header=true,columns={{'Instrument':'VARCHAR','Date':'BIGINT','Time':'VARCHAR','Open':'DOUBLE','High':'DOUBLE','Low':'DOUBLE','Close':'DOUBLE'}}) ORDER BY 1,2""").fetchnumpy()
    k = (q["d"].astype(str) >= a) & (q["d"].astype(str) <= b); return table({x: q[x][k] for x in q})
def closed(days): return judged(days) | ((days >= "2020-01-01") & (days < "2021-05-24"))
def bank():
    d1, A = older("BANKNIFTY", "2015-01-01", "2019-12-31"); d2, B = other("BANKNIFTY"); k = d2 >= "2021-05-24"; return np.r_[d1, d2[k]], {a: np.vstack([A[a], B[a][k]]) for a in A}
