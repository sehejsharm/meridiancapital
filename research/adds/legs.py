from levels import *
import csv
V={r["date"] if "date" in r else list(r.values())[0]:r for r in csv.DictReader(open("../export/data/nifty_daily_vix.csv"))}
key=[c for c in next(iter(V.values())) if "vix" in c.lower() and "close" in c.lower()] or [c for c in next(iter(V.values())) if "vix" in c.lower()]
days=sorted(x for x in V if V[x][key[0]] not in("","nan")); import bisect
vix=np.array([float(V[days[bisect.bisect_left(days,x)-1]][key[0]]) if bisect.bisect_left(days,x)>0 else np.nan for x in d])
def legs(L0,adds,sl=1.0,worst=False,cut=839):
    """rupees of a trade: L0 lots at the breakout, then (level, lots) buys; one sale. Charges on the real orders (one Rs 20 order each)."""
    x=px.copy()
    if worst:
        s=np.isin(why,[0,1,2]); idx=np.flatnonzero(s); x[idx]=l[off[idx]+k[idx]]
    s=SL*sl; buy=(e+s)*L0*LOTQ; q=np.full(N,float(L0))*LOTQ; no=np.ones(N); 
    for X,n in adds:
        a=add(X,"next",cut); m=~np.isnan(a); buy=buy+np.where(m,(np.where(m,a,0)+s)*n*LOTQ,0); q=q+np.where(m,n*LOTQ,0); no=no+m
    sell=np.maximum(x-s,.05)*q; ex=(buy+sell)*.0003503; sb=(buy+sell)*1e-6; br=20*(no+1)
    return sell-buy-(br+ex+sb+buy*3e-5+sell*.0015+.18*(br+ex+sb))
def row(nm,v,m):
    z=v[m]; o=np.argsort(d[m],kind="stable"); c=np.cumsum(z[o]); DD=(c-np.maximum.accumulate(np.maximum(c,0))).min()
    return f"{nm:34s} n {len(z):4d} avg {z.mean():6.0f} win {100*(z>0).mean():3.0f}% avgW {z[z>0].mean():6.0f} avgL {z[z<0].mean():6.0f} PF {pf(z):.2f} worst {z.min():7.0f} maxDD {DD:8.0f} avg/DD {1e3*z.mean()/-DD:5.1f} t {z.mean()/z.std()*len(z)**.5:4.1f} P {boot(z,wk[m]):3.0f}"
NF=np.isin(G,["seen","unseenN"]); UN=G=="unseenN"; OT=np.isin(G,["BNF","SNX"]); quiet=vix<=12
if __name__=="__main__":
    print(key,np.isnan(vix).sum(), "quiet share",{g:round(float(quiet[G==g].mean()),2) for g in dict.fromkeys(G.tolist())})
    W=[("v24, 2 lots",2,[]),("3 lots at once",3,[]),("2, +1 at +20%",2,[(.2,1)]),("2, +2 at +20%",2,[(.2,2)]),("2, +3 at +20%",2,[(.2,3)]),("1, +1 at +8%",1,[(.08,1)]),("1, +2 at +8%",1,[(.08,2)]),("1, +1 at +20%",1,[(.2,1)]),("1, +2 at +20%",1,[(.2,2)]),("1, +1 at +8%, +1 at +20%",1,[(.08,1),(.2,1)]),("1, +1 at +8%, +2 at +20%",1,[(.08,1),(.2,2)]),("2, +2 at +10%",2,[(.1,2)])]
    for nm,M in(("NIFTY all 878",NF),("NIFTY unseen 141",UN),("BANKNIFTY+SENSEX 567",OT)):
        print("\n==",nm)
        for w,a,b in W: print(row(w,legs(a,b),M))
        for w,a,b in(W[0],W[3]): print(row("not quiet: "+w,legs(a,b),M&~quiet))
        for w,a,b in(W[0],W[3]): print(row("QUIET days: "+w,legs(a,b),M&quiet))
        for w,a,b in(W[0],W[3]): print(row("worst stops: "+w,legs(a,b,worst=True),M))
        for w,a,b in(W[0],W[3]): print(row("3x slippage: "+w,legs(a,b,sl=3.3),M))
