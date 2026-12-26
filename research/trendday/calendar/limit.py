"""Buy with a limit first, at market if it is not filled: price paid against buying at market at once, on v25's signals of the OPEN days, one-minute prices."""
import sys; sys.path.insert(0,"/lab/edge")
from t2 import *
R=[]
for k,v in MK.items():
    T=TrendH(*v); F,W=T.entry(q=Q,t0=T0,days=T.days); n,p,r=T.run(F,W,days=T.days,**V); ok=np.isfinite(p); c=r["c"][ok]; m=T.S.m[F[ok]]-555; e=r["entry"][ok]; sl=T.C.slip; lot=T.S.lot
    P=np.array([T.S.p[a,b+1:b+7] for a,b in zip(c,m)],float)/100.0; P[P<0]=np.nan; R.append((v[1],e,P,sl,p[ok],r["exit"][ok],lot,T.C.date[T.days][ok].astype(str)))
print("average price paid, % of the premium, against buying at market at once (minus = cheaper) | share filled at the limit | after that, the trade's average result in % (now: 'market')")

base=[]
for sym,e,P,sl,p,xx,lot,d in R:
    o=np.where(np.isfinite(P[:,0,0]),P[:,0,0],e); base.append(E.net(o,xx,sl,lot)/(e*lot))
tot=np.concatenate(base); print(f"{'market at the next minute open':34s} n {len(tot)}  result {100*tot.mean():+.2f}%  t {t(tot):.2f}")
for x in (0,.0025,.005,.01):
    for k in (1,2,3,5):
        D,FL,Y=[],[],[]
        for sym,e,P,sl,p,xx,lot,d in R:
            o=np.where(np.isfinite(P[:,0,0]),P[:,0,0],e); mk=o+sl; lim=np.round((o*(1-x))/.05)*.05; q=P[:,:k]; lo=np.nanmin(np.where(np.isfinite(q[:,:,2]),q[:,:,2],9e9),axis=1); rest=lo<=lim-.05
            last=pd.DataFrame(q[:,:,3]).ffill(axis=1).to_numpy()[:,-1]; last=np.where(np.isfinite(last),last,o); paid=np.where(mk<=lim,mk,np.where(rest,lim,last+sl)); f=(mk<=lim)|rest
            D.append((paid-mk)/e); FL.append(f); Y.append(E.net(paid-sl,xx,sl,lot)/(e*lot))
        D,FL,Y=map(np.concatenate,(D,FL,Y)); print(f"limit {100*x:.2f}% under the price then, {k} min, then market: paid {100*D.mean():+.2f}% (SE {100*D.std()/len(D)**.5:.2f})  filled {FL.mean():.0%}  not filled {100*D[~FL].mean():+.2f}%  result {100*Y.mean():+.2f}% t {t(Y):.2f}")
