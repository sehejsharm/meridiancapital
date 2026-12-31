"""v24's price exits with its own timing (a look about every 6.5 s, Angel's stop raised at most every 15 s) against quicker ones; real 5-second candles, four prices a candle"""
import os; os.environ.setdefault("NUMBA_CACHE_DIR","../numba_cache")
import numpy as np,sys; from numba import njit,prange
Z=np.load("many.npz"); P,E=Z["P"],Z["E"].astype(np.int64); TK=.05
@njit(cache=True)
def one(P,a,b,LP,JP,Q,D,ph,order,step,slip):
    e=P[a,1]; t0=P[a,0]; pk=0.; ex=round(e*.7/TK)*TK; nl=t0+LP*ph; lr=t0; sell=-1.; why=0; seed=int(ph*1e6)+a
    for i in range(a,b):
        o,h,l,c=P[i,1],P[i,2],P[i,3],P[i,4]; up=c>=o
        if order==1: up=not up
        prev=o
        for q in range(4):
            x=o if q==0 else (l if up else h) if q==1 else (h if up else l) if q==2 else c; t=P[i,0]+1.25*q
            if i==a and q==0: prev=x; continue
            if t>=54600: return x-e,4,t-t0
            if sell>=0:                                        # our own sale is on its way; Angel's stop was cancelled first
                if t>=sell: return x-slip-e,why,t-t0
                continue
            if x<=ex: return (min(ex,o) if q==0 else ex)-slip-e,(0 if ex<e*.999 else 1),t-t0
            if t>=nl:
                seed=(seed*1103515245+12345)%2147483648; nl=t+LP+JP*(seed/2147483648.-.5) if LP>0 else t
                hm=(t-t0)/60; pg=x/e-1
                if pg>pk: pk=pg
                w=.275-.075*min(1.,hm/180); s=-.3
                if pk>=.9: s=pk-min(.1,w)
                elif pk>=.2: s=max(0.,pk-w)
                if pg>=.4 and hm>=180: sell=t+D; why=3; continue
                if pg<=s: sell=t+D; why=2; continue
                if t-lr>=Q:
                    tr=np.floor(round(e*(1+s)/TK,6))*TK; lr=t
                    if tr>=ex+max(TK,step*e) and tr<x-TK: ex=tr
            prev=x
    return P[b-1,4]-e,4,P[b-1,0]-t0
@njit(parallel=True,cache=True)
def run(P,E,LP,JP,Q,D,order,step,slip,K):
    R=np.zeros(len(E)); W=np.zeros((len(E),5))
    for j in prange(len(E)):
        for k in range(K):
            r=one(P,E[j,0],E[j,1],LP,JP,Q,D,(k+.5)/K,order,step,slip); R[j]+=r[0]/K; W[j,r[1]]+=1/K
    return R,W
if __name__=="__main__":
    V=[("v24 as it runs",6.5,2.5,15.,1.5,.02),("price every 6.5 s, stop raised every 5 s",6.5,2.5,5.,1.5,.02),("price every 2.5 s, stop every 15 s",2.5,.5,15.,1.5,.02),("price every 2.5 s, stop every 5 s",2.5,.5,5.,1.5,.02),("price every 2.5 s, stop every 5 s, in 1% steps",2.5,.5,5.,1.5,.01),("live prices, stop every 5 s",0.,0.,5.,1.,.02),("live prices, stop every second, 1% steps",0.,0.,1.,1.,.01),("only the sale quicker by 1 s",6.5,2.5,15.,.5,.02),("price every 13 s, stop every 30 s",13.,3.,30.,1.5,.02)]
    e=P[E[:,0],1]; u,i=np.unique(E[:,4],return_inverse=True); g=np.random.default_rng(5); b=g.integers(0,len(u),(20000,len(u))); n=np.bincount(i); half=u[len(u)//2]
    for order in (0,1):
        print("path inside a candle:",("low first when it rose","high first when it rose")[order]); B=None
        for nm,*v in V:
            R,W=run(P,E,v[0],v[1],v[2],v[3],order,v[4],.05,12)
            if B is None: B=R; print(f"   {nm:50s} {R.mean():+.2f} a unit | ended by first stop {W[:,0].mean():.2f} raised stop at Angel {W[:,1].mean():.2f} own sale {W[:,2].mean():.2f} late target {W[:,3].mean():.2f} close {W[:,4].mean():.2f}"); continue
            y=R-B; M=np.bincount(i,y,len(u))[b].sum(1)/n[b].sum(1); h=E[:,4]<half; print(f"   {nm:50s} {y.mean():+.3f} a unit (90% range {np.quantile(M,.05):+.3f} to {np.quantile(M,.95):+.3f}), better {100*(M>0).mean():.0f}% | halves {y[h].mean():+.3f} {y[~h].mean():+.3f} | trades changed by over 1: {100*(abs(y)>1).mean():.0f}%")
