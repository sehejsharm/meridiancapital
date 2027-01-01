"""how much of the best combination is luck: weeks redrawn, every combination counted; and picked on one part, read on the other"""
import numpy as np,json,datetime as dt; from scan import name; from numba import njit,prange
z=np.load("normal.npz"); G=z["G"]; M=z["M"].astype(float); D=z["D"]; q=np.load("distinct.npz") if 0 else None
_,ids=np.unique(np.concatenate([z["X"],z["Y"]],1),axis=0,return_index=True); b0=int(np.flatnonzero((G[:,0]==.2)&(G[:,1]==.2)&(G[:,2]==0)&(G[:,3]==0))[0]); b=int(np.flatnonzero(ids==b0)[0]) if b0 in ids else int(np.flatnonzero((M[ids]==M[b0]).all(1))[0]); M=M[ids]; G=G[ids]
key=np.array([dt.date.fromisoformat(x).toordinal()//7 for x in D]); un=(D<"2021-05-24")|(D>"2026-05-27")
def wk(m): u,ix=np.unique(key[m],return_inverse=True); W=np.zeros((len(u),len(M))); np.add.at(W,ix,M[:,m].T); return W.T
@njit(parallel=True)
def boot(W,I):
    """profit and deepest fall of every plan in every redrawn history"""
    K,n=W.shape; P=np.empty((len(I),K),np.float32); F=np.empty((len(I),K),np.float32); S=np.empty((len(I),K),np.float32)
    for r in prange(len(I)):
        for k in range(K):
            e=pk=f=s=0.
            for t in range(I.shape[1]): x=W[k,I[r,t]]; e+=x; s+=x*x; pk=max(pk,e); f=max(f,pk-e)
            P[r,k]=e; F[r,k]=max(f,1.); m=e/I.shape[1]; S[r,k]=m/np.sqrt(s/I.shape[1]-m*m)
    return P,F,S
if __name__=="__main__":
    for nm,m in(("all trades",np.ones(len(D),bool)),("never tuned on",un),("tuned years",~un)):
        W=wk(m); n=W.shape[1]; I=np.random.default_rng(4).integers(0,n,(1500,n)); P,F,S=boot(W,I); r=np.log(np.maximum(P,1)/F); P0,F0,S0=boot(W,np.arange(n)[None]); print(f"\n== {nm}, {n} weeks")
        for t,V,V0 in(("profit",P,P0),("profit for each rupee of swing",S,S0)):
            d=V-V[:,[b]]; d0=(V0-V0[:,[b]])[0]; sd=d.std(0)+1e-9*abs(V0).max(); o=np.where(sd>1e-6*abs(V0).max(),d0/sd,0); mx=((d-d0)/sd)[:,sd>1e-6*abs(V0).max()].max(1); k=int(o.argmax()); print(f"  {t}: surest better one {name(G[k])}, chance on its own {100*(d[:,k]>0).mean():.0f}%, chance it is luck after counting all {len(ids)}: {100*(mx>=o.max()).mean():.0f}%; better than today's {(d0>0).sum()}")
        md=np.median(P/F,0); k=int(md.argmax()); print("  profit/fall, middle of the redrawn histories: today's %.2f, best %.2f %s, better in %.0f%% of histories; plans above today's %d"%(md[b],md[k],name(G[k]),100*((P/F)[:,k]>(P/F)[:,b]).mean(),(md>md[b]).sum()))
        np.savez("luck_"+nm.split()[0]+".npz",ids=ids,md=md,better=((P/F)>(P/F)[:,[b]]).mean(0),more=(P>P[:,[b]]).mean(0),up=(P>0).mean(0),b=b)
