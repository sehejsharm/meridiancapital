import pickle,numpy as np,datetime as dt; from ev import *
I1,I5=pickle.load(open("ix.pkl","rb")); E,K=pickle.load(open("ev.pkl","rb")); O={}
for k in {k for k in K if k}:
    x=load(g(k)); O[k]={d:q[["s","open","high","low","close"]].to_numpy(float) for d,q in x.groupby("d")}
G=[0,1,2,3,4,6,8,10,12,24]                                   # in 5-second candles
def at(p,s,j):                                                # price traded first at or after s+5j
    i=np.searchsorted(p[:,0],s+5*j); return p[i,1] if i<len(p) and p[i,0]<=s+5*j+10 else np.nan
rng=np.random.default_rng(1)
def show(nm,X,days,unit):
    u,ix=np.unique(days,return_inverse=True); X=X-X[:,:1]; ok=~np.isnan(X).any(1); X=X[ok]; ix=ix[ok]; print(nm,"n",len(X),"days",len(np.unique(ix)))
    sm=np.stack([np.bincount(ix,X[:,j],len(u)) for j in range(X.shape[1])]); n=np.bincount(ix,minlength=len(u)); b=rng.integers(0,len(u),(20000,len(u))); M=sm[:,b].sum(2)/n[b].sum(1)
    for j,k in enumerate(G):
        if j: print(f"   {5*k:4d} s later: mean {X[:,j].mean():+.3f} {unit} (90% range {np.quantile(M[j],.05):+.3f} to {np.quantile(M[j],.95):+.3f}), sd {X[:,j].std():.2f}, dearer {100*(X[:,j]>0).mean():.0f}% cheaper {100*(X[:,j]<0).mean():.0f}%")
sel=[(d,s,sg) for d,s,sg,v in E if d in I5]; show("NIFTY after a breakout minute, points in its direction",np.array([[sg*at(I5[d],s,k) for k in G] for d,s,sg in sel]),np.array([d for d,_,_ in sel]),"pts")
sel=[(d,s,k) for (d,s,sg,v),k in zip(E,K) if k and d in O[k]]; X=np.array([[at(O[k][d],s,j) for j in G] for d,s,k in sel]); D=np.array([d for d,_,_ in sel]); show("the option v24 would buy, all breakouts",X,D,"Rs a unit")
f=np.array([i for i,d in enumerate(D) if i==0 or D[i-1]!=d]); show("the option, first breakout of the day only",X[f],D[f],"Rs a unit"); print("median price",np.nanmedian(X[:,0]))
# the last second-by-second move inside the closing minute: how fast does the price run at the moment of the signal?
Y=np.array([[at(O[k][d],s,j) for j in (-12,-6,-3,-2,-1,0)] for d,s,k in sel]); print("before the close, -60 -30 -15 -10 -5 0 s:",np.round(np.nanmean(Y-Y[:,-1:],0),2))
