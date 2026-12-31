"""the same question on every v24 trade since 2017: one-minute candles, four prices each (15 s apart), a look every 15, 30, 60 or 120 s; v24's other exits (failed breakout, previous day, 15:10) end the trade at the same minute for all"""
import sys,os; S_="/lab"; os.environ.setdefault("NUMBA_CACHE_DIR",S_+"/numba_cache"); sys.path[:0]=[S_+"/val"]
import engine as V,numpy as np; from numba import njit,prange
from concurrent.futures import ThreadPoolExecutor
TK=.05
@njit(cache=True)
def one(q,x1,n1,LP,Q,D,ph,order,step,slip):
    """q: the option's minutes from the buy on; x1: the price v24's minute-close exit or 15:10 gets, in minute n1 (or -1)"""
    e=q[0,0]; pk=0.; ex=round(e*.7/TK)*TK; nl=LP*ph; lr=0.; sell=-1.
    for i in range(len(q)):
        if i==n1: return x1-e
        o,h,l,c=q[i,0],q[i,1],q[i,2],q[i,3]
        if o<=0: continue
        up=c>=o
        if order==1: up=not up
        for k in range(4):
            x=o if k==0 else (l if up else h) if k==1 else (h if up else l) if k==2 else c; t=60.*i+15*k+.01
            if sell>=0:
                if t>=sell: return x-slip-e
                continue
            if x<=ex: return (min(ex,o) if k==0 else ex)-slip-e
            if t>=nl:
                nl=t+max(LP-.02,0.); hm=t/60; pg=x/e-1; pk=max(pk,pg); w=.275-.075*min(1.,hm/180); s=-.3
                if pk>=.9: s=pk-min(.1,w)
                elif pk>=.2: s=max(0.,pk-w)
                if pg>=.4 and hm>=180: sell=t+D; continue
                if pg<=s: sell=t+D; continue
                if t-lr>=Q:
                    tr=np.floor(round(e*(1+s)/TK,6))*TK; lr=t
                    if tr>=ex+max(TK,step*e) and tr<x-TK: ex=tr
    return q[len(q)-1,3]-e if q[len(q)-1,3]>0 else x1-e
def trades(f,sym,a,b):
    st=V.Store(S_+"/"+f,sym); dd=st.days.astype(str); days=np.flatnonzero(st.has&(dd>=a)&(dd<=b)); r=V.run(st,V.cfg(),days=days); rn=V.run(st,V.cfg(STOP=9.,W0=99.),days=days) ; O=[]
    for n in np.flatnonzero(r["fail"]==0):
        d=days[n]; i,xi,c=int(r["i"][n]),int(r["xi"][n]),int(r["c"][n]); lo=st.d0[d]; hi=st.d0[d+1] if d+1<len(st.d0) else len(st.x); m=st.m[i+1:hi]; q=st.p[c][m-555]/100.; q=np.where(q<0,-1.,q); q=q[m<910]
        why=V.WHY[int(r["why"][n])]; O.append((dd[d],q,why,xi-i-1,float(r["exit"][n]),float(r["entry"][n])))
    return O
if __name__=="__main__":
    J=dict(tuned=("stN","NIFTY","2021-05-24","2026-05-27"),u2017=("st17","NIFTY","2017-01-01","2019-12-31"),u2020=("st20_NIFTY","NIFTY","2020-01-01","2020-12-28"),u2021=("stN","NIFTY","2020-12-29","2021-05-23"),u2026=("stN","NIFTY","2026-05-28","2026-12-31"))
    try:
        A={k:trades(*v) for k,v in J.items()}
    except Exception as x:
        import traceback; traceback.print_exc(); raise SystemExit
    import collections; print({k:(len(v),collections.Counter(t[2] for t in v).most_common(8)) for k,v in A.items()})
    MC=("REVBRK","SIGBRK","PDH","EOD"); allt=[(k,)+t for k,v in A.items() for t in v]; allt=[t for t in allt if len(t[2]) and t[2][0,0]>0]
    ks=np.array([t[0] for t in allt]); ds=np.array([t[1] for t in allt])
    # v24's minute-close exits are kept where v24 itself ended on one; a trade its price stop ended runs on its prices alone
    def go(LP,Q,order): return np.array([100*one(t[2],t[5],t[4]+1 if t[3] in MC else -1,LP,Q,1.5,.5 if LP else 0.,order,.02,.05)/t[2][0,0] for t in allt])
    r=np.random.default_rng(1); b=r.integers(0,len(allt),(4000,len(allt)))
    for order in(0,1):
        B=go(30.,30.,order); print("order",order,"trades",len(B),"a look every 30 s: %+.2f%% of the price a trade"%B.mean())
        for LP,Q in((15.,15.),(60.,60.),(120.,120.)):
            y=go(LP,Q,order)-B; M=y[b].mean(1); print(f"   look every {LP:3.0f} s: {y.mean():+.3f}% of the price (90% {np.quantile(M,.05):+.3f} to {np.quantile(M,.95):+.3f}) | "+" ".join(f"{k} {y[ks==k].mean():+.2f}" for k in J)+f" | since Sept 2025 {y[ds>='2025-09-01'].mean():+.2f}")
