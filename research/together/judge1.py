from ctx import *
def legs(p):
    v1,v2,t=p.leg(90,1),p.leg(90,2),p.leg("t",1); o,_=p.late(60); q=p.vix>12; return {"v24, 2 lots":v2,"v24, 2 lots, VIX>12":v2*q,"v24, 3 lots":p.leg(90,3),"trend lot alone":t,"F1":v2*q+t,"F2":(v1+2*o)*q+t,"hold lot alone":o}
def boot(a,b,wk,nb=20000):
    u,k=np.unique(wk,return_inverse=True); A,B_=np.bincount(k,a),np.bincount(k,b); g=np.random.default_rng(2).integers(0,len(u),(nb,len(u))); x,y=A[g],B_[g]; sh=lambda z:z.mean(1)/z.std(1); return 100*(x.sum(1)>0).mean(),100*(x.sum(1)>y.sum(1)).mean(),100*(sh(x)>sh(y)).mean()
def parts(worst=-1,slip=.3): return [("2017-19 month-end",Part(O17,"2017-01-01","2019-12-31",worst,slip)),("2020",Part(O20,"2020-01-01","2020-12-28",worst,slip)),("Dec 20-May 21",Part(N0,"2020-12-29","2021-05-23",worst,slip)),("since 28 May 26",Part(N0,"2026-05-28","2026-12-31",worst,slip))]
def table(nm,Ps):
    g=cat(Ps); L=[legs(p) for p in Ps]; X={k:np.concatenate([l[k] for l in L]) for k in L[0]}; o=np.argsort(g["date"],kind="stable"); d,w=g["date"][o],g["wk"][o]; b=X["v24, 2 lots"][o]; print(f"\n== {nm}: {len(d)} days {d[0]} to {d[-1]}")
    for k,x in X.items():
        x=x[o]; s=score(x,d,w); c=boot(x,b,w); print(f"  {k:22s} total {x.sum():8.0f} avg {s['avg']:6.0f} trades {int((x!=0).sum()):4d} swing {s['sh']:5.2f} loss {s['loss']:6.0f} won {100*s['won']:3.0f}% fall {s['dd']:7.0f} | above zero {c[0]:3.0f}% more than v24 {c[1]:3.0f}% better swing {c[2]:3.0f}%")
if __name__=="__main__":
    P=parts(); table("NIFTY never tuned",[p for _,p in P])
    for n,p in P: table(n,[p])
    P=parts(worst=0,slip=.9); table("NIFTY never tuned, bad fills",[p for _,p in P])
