from montecarlo import *
import datetime as dt
rng=np.random.default_rng(3); names=[n for n,a,b in PLANS]
for si,(nm,G,rough) in enumerate(ST):
    G=sorted(G,key=lambda o:o["d"])
    for q in (0,1):
        W={}; tr=[]
        for o in G:
            if q and o["vix"]<=12: continue
            v=[rupees(o,a,b,rough) for n,a,b in PLANS]; tr.append(v); wk=(o["sym"],dt.date.fromisoformat(o["d"]).toordinal()//7); W[wk]=W.get(wk,0)+np.array(v,float)
        T=np.array(tr,float); X=np.array(list(W.values())); n=len(X)
        sh=lambda X:X.mean(0)/X.std(0)*50**.5
        so=lambda X:X.mean(0)/np.sqrt((np.minimum(X,0)**2).mean(0))*50**.5
        cum=np.vstack([np.zeros(5),T.cumsum(0)]); dd=(np.maximum.accumulate(cum,0)-cum).max(0)
        k5=max(1,int(len(X)*.05)); es=-np.sort(X,0)[:k5].mean(0)
        pf=np.where(T>0,T,0).sum(0)/-np.where(T<0,T,0).sum(0)
        B=[]; BD=[]
        for _ in range(20000):
            i=rng.integers(0,n,n); Y=X[i]; B.append(sh(Y)); BD.append(so(Y))
        B=np.array(B); BD=np.array(BD)
        print("\n",nm[:60],"| skip quiet" if q else "| all days","| weeks",n)
        for k in range(5): print(f"  {names[k]:18s} sharpe {sh(X)[k]:.2f} sortino {so(X)[k]:.2f} pf {pf[k]:.2f} profit/worstfall {T[:,k].sum()/dd[k]:.2f} avg/avgloss {T[:,k].mean()/-T[T[:,k]<0,k].mean():.3f} mean/worst5%week {X[:,k].mean()/es[k]:.3f}")
        print("   1-3 beats 1-4 on sharpe %.0f%% sortino %.0f%% | 1-3 beats v24 sharpe %.0f%% | 1-4 beats v24 %.0f%%"%(100*(B[:,1]>B[:,2]).mean(),100*(BD[:,1]>BD[:,2]).mean(),100*(B[:,1]>B[:,0]).mean(),100*(B[:,2]>B[:,0]).mean()))
