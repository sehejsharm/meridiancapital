import sys; S="/lab"; sys.path[:0]=[S+"/val",S+"/x30"]
import engine as V, numpy as np, pandas as pd, datetime as dt; from judge import vix
N0=V.Store(S+"/stN"); O17=V.Store(S+"/st17"); O20=V.Store(S+"/st20_NIFTY")
def mat(s):
    A=np.full((len(s.days),375),np.nan); A[s.day,(s.m-555).clip(0,374)]=s.x[:,3]/100; return A
D_=np.r_[O17.days,N0.days].astype(str); M_=np.vstack([mat(O17),mat(N0)]); u,ix=np.unique(D_,return_index=True); M_=M_[ix]; M_=pd.DataFrame(M_.T).ffill().to_numpy().T; full=np.isfinite(M_).sum(1)>=300; IDX=u[full]; C_=M_[full]
PC=np.r_[np.nan,C_[:-1,374]]; R_=C_/PC[:,None]-1; TYP=pd.DataFrame(np.abs(R_)).shift(1).rolling(14,min_periods=10).mean().to_numpy(); Z_=R_/TYP
IR=pd.Series(np.arange(len(IDX)),index=IDX)
class Part:
    """one store's days with everything each idea needs, one lot each leg, slippage slip"""
    def __init__(s,st,a,b,worst=-1,slip=.3):
        s.st=st; dd=st.days.astype(str); s.days=np.flatnonzero(st.has&(dd>=a)&(dd<=b)&np.isin(dd,IDX)); s.date=dd[s.days]; k=IR[s.date].to_numpy(); s.slip=slip; P=lambda **q: V.cfg(WORST=worst,**q)
        s.vix=np.array([vix(d) for d in s.date]); s.r={lb:V.run(st,P(LB=lb),days=s.days) for lb in(60,90,120,150)}
        lo=st.d0[s.days]; fi=np.zeros(len(k),int); fs=np.zeros(len(k),int); s.z=np.full(len(k),np.nan); s.f24=np.full(len(k),np.nan)
        for n,q in enumerate(k):
            w=np.flatnonzero(np.abs(Z_[q,704-555:839-555])>=1.75)
            m=st.m[lo[n]:st.d0[s.days[n]+1]]
            if len(w): j=np.flatnonzero(m==704+w[0]); fi[n]=lo[n]+j[0] if len(j) else 0; fs[n]=int(np.sign(Z_[q,149+w[0]])) if len(j) else 0
            r=s.r[90]
            if r["i"][n]>0 and r["side"][n]: mm=st.m[r["i"][n]]-555; s.z[n]=r["side"][n]*Z_[q,mm]; s.f24[n]=r["side"][n]*(C_[q,354]/C_[q,mm]-1)*1e4
        v=V.run(st,P(TK=1.75),days=s.days,fi=np.where(fs!=0,fi,0),fs=fs); v["fail"]=np.where(fs==0,1,v["fail"]); s.r["t"]=v; s.wk=np.array([(dt.date.fromisoformat(d).toordinal()-1)//7 for d in s.date])
    def leg(s,key,lots=1):
        """rupees a day of one order of `lots`"""
        r=s.r[key]; ok=r["fail"]==0; return np.where(ok,V.net(r["entry"],r["exit"],s.slip,65*np.maximum(lots,1e-9),V.STT) ,0.)*(np.asarray(lots)>0)
    def late(s,T):
        """second lot in the same contract T minutes after the first, at that minute's open, if the first is still open and the index is still outside the edge it broke"""
        r=s.r[90]; st=s.st; o=np.zeros(len(s.days)); has=np.zeros(len(o),bool)
        for n in np.flatnonzero(r["fail"]==0):
            i,xi,c,sg=r["i"][n],r["xi"][n],r["c"][n],r["side"][n]; j=i+T
            if j>=xi: continue
            w=st.x[i-90:i,3]; edge=w.max() if sg>0 else w.min()
            if sg*(st.x[j-1,3]-edge)<=0: continue
            p=st.p[c,st.m[j]-555,0]
            if p<0: p=st.p[c,st.m[j]-556,3]
            if p<=0: continue
            o[n]=V.net(p/100,r["exit"][n],s.slip,65,V.STT); has[n]=1
        return o,has
def cat(L): return {k:np.concatenate([np.asarray(getattr(p,k)) for p in L]) for k in("date","vix","z","f24","wk")}
def score(x,date,wk):
    t=x[x!=0]; c=np.cumsum(x); y=len(x)/248; u,k=np.unique(wk,return_inverse=True); w=np.bincount(k,x); return dict(yr=x.sum()/y,sh=w.mean()/w.std()*50**.5,avg=t.mean(),n=len(t)/y,loss=t[t<0].mean(),won=(t>0).mean(),dd=(np.maximum.accumulate(np.maximum(c,0))-c).max(),wk=w)
