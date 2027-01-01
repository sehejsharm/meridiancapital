"""v24's trades and the two ways of adding lots, every NIFTY day with option prices, January 2017 to 29 December 2026"""
import sys,os; S="/lab"; os.environ.setdefault("NUMBA_CACHE_DIR",S+"/numba_cache"); sys.path[:0]=[S+"/val",S+"/y1",S+"/x30"]
import engine as V,numpy as np,datetime as dt; from numba import njit,prange
from four import adds,pnl,plan,rnd
ST=dict(a=V.Store(S+"/st17"),b=V.Store(S+"/st20_NIFTY"),c=V.Store(S+"/full/stX"))
NM=["1 then 3","1 then 4","v24"]; PK=(1,2,0)
class P_:
    def __init__(s,st,a,b,worst):
        dd=st.days.astype(str); n=np.diff(st.d0)[:len(dd)]; s.st=st; s.days=np.flatnonzero(st.has&(dd>=a)&(dd<=b)&(n>=300)); s.date=dd[s.days]; s.r={90:V.run(st,V.cfg(LB=90,WORST=worst),days=s.days)}
def load(worst=-1):
    """-> date of every trading day with prices, and a row a trade: entry, exit, price of the added lots (0: none), day number, reason"""
    D=[];T=[]
    for k,a,b in(("a","2017-01-01","2019-12-31"),("b","2020-01-01","2020-12-28"),("c","2020-12-29","2026-12-31")):
        p=P_(ST[k],a,b,worst); r=p.r[90]; ad=adds(p); o=len(D); D+=list(p.date)
        for n in np.flatnonzero(r["fail"]==0): T.append((r["entry"][n],r["exit"][n],ad[n],o+n,r["why"][n],r["dte"][n]))
    return np.array(D),np.array(T,float)
def weeks(D,T):
    d=D[T[:,3].astype(int)]; key=np.array([dt.date.fromisoformat(x).toordinal()//7 for x in d]); off=np.r_[0,np.flatnonzero(np.diff(key))+1,len(T)]; return d,off,np.array([dt.date.fromisoformat(x).weekday() for x in d]),key
def fixed(T,sl,eq=2e5): return np.array([[pnl(t[0],t[2],t[1],*plan(k,eq,False)[:2],eq,sl)[0] for k in PK] for t in T])
