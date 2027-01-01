"""Ulcer index and Sharpe of the four plans and of 1 then 4 with other stops, on the history and in the same simulated years"""
import sys,os; S="/lab"; sys.path[:0]=[S+"/ulcer"]; os.environ.setdefault("NUMBA_CACHE_DIR",S+"/numba_cache")
import four as F4; from four import *
import importlib; import ex2; import json
@njit(cache=True)
def pnl2(e,ad,x0,x1,n0,n1,eq,sl):
    q=65.; c=e*q; cap=max(9000.,6000.*max(1,int(eq//1e5)))
    if e<=0 or n0<1 or c>.6*eq or c*.3>cap: return 0.,0
    n0=min(n0,int(cap//(c*.3)),int(.5*eq//c))
    if n0<1: return 0.,0
    n1=max(0,min(n1,int(cap//max((ad-e)*q,1e-9)),int((.6*eq-n0*c)//(ad*q)))) if ad>0 and n1>0 else 0
    b=(e+sl)*n0*q+(ad+sl)*n1*q*(n1>0); s=max(x0-sl,.05)*n0*q+(max(x1-sl,.05)*n1*q if n1 else 0.); ex=(b+s)*.0003503; sb=(b+s)*1e-6; br=20.*((3 if x0==x1 else 4) if n1 else 2); return s-b-(br+ex+sb+b*3e-5+s*.0015+.18*(br+ex+sb)),n0+n1
@njit(cache=True)
def lots(k,eq):
    if k==3: return min(10,max(1,int(eq/1e5))),0,max(1,int(eq/2e5))
    return plan(k,eq,False)
@njit(cache=True)
def day(k,i,eq,T,A,X0,X1,sl):
    """-> money of the first and of the second sale of the day, and their lots"""
    a,m,b=lots(k,eq); x1=x2=0.; n1=n2=0
    x1,n1=pnl2(T[i,0],A[i] if k in(1,2) else 0.,X0[i],X1[i],a,m,eq,sl)
    if T[i,2]>0 and b>0 and not(n1>0 and T[i,4]<=T[i,5] and x1<=-12000.): x2,n2=pnl2(T[i,2],0.,T[i,3],T[i,3],b,0,eq,sl)
    return (x1,n1,x2,n2) if T[i,4]<=T[i,7] else (x2,n2,x1,n1)
@njit(parallel=True,cache=True)
def sims(K,off,wd,T,A,X0,X1,NS,seed,sl):
    """profit, deepest fall, limit, ulcer index in %, Sharpe and Sortino of the year's weeks"""
    W=len(off)-1; C=len(K); O=np.empty((NS,C,6),np.float32)
    for s in prange(NS):
        r=np.uint64(s+1)*np.uint64(11400714819323198485)+np.uint64(seed)*np.uint64(1442695040888963407)
        for _ in range(8): r=rnd(r)
        slot=np.full(W,-1,np.int64); wk=np.empty(50,np.int64)
        for t in range(50):
            r=rnd(r); j=int((r>>np.uint64(11))%np.uint64(W))
            if slot[j]<0: r=rnd(r); slot[j]=int((r>>np.uint64(11))%np.uint64(W))
            wk[t]=slot[j]
        for c in range(C):
            eq=pk=2e5; dr=0.; lose=0; rest=-1; h=0; u=0.; last=0; dd=0.; s2=0.; dn=0.
            for t in range(50):
                ws=0.
                for i in range(off[wk[t]],off[wk[t]+1]):
                    z=t*5+wd[i]
                    if h or ws<=-25000. or z==rest: continue
                    ya,na,yb,nb=day(K[c],i,eq,T,A[c],X0[c],X1[c],sl); u+=(z-last)*dd*dd; last=z
                    for g in(0,1):
                        x,n=(ya,na) if g==0 else (yb,nb)
                        if n==0: continue
                        eq+=x; ws+=x
                        if x<0:
                            lose+=1
                            if lose==4: rest=z+1; lose=0
                        else: lose=0
                        pk=max(pk,eq); dr=max(dr,pk-eq)
                        if eq<=.7*pk: h=1
                    dd=100*(1-eq/pk)
                s2+=ws*ws
                if ws<0: dn+=ws*ws
            u+=(250-last)*dd*dd; m=(eq-2e5)/50; O[s,c,0]=eq-2e5; O[s,c,1]=dr; O[s,c,2]=h; O[s,c,3]=np.sqrt(u/250); O[s,c,4]=m/np.sqrt(max(s2/50-m*m,1.))*50**.5; O[s,c,5]=m/np.sqrt(max(dn/50,1.))*50**.5 if dn>50 else 20.
    return O
NMS=["v24","v24 + v25","1 then 3","1 then 4 (add +20%, stop at first buy price)","1 then 4, add +20%, stop half way","1 then 4, add +18%, stop half way","1 then 4, add +20%, stop at the average","1 then 4, add +20%, two stops"]; K=np.array([0,3,1,2,2,2,2,2])
GR=[(.2,.2,0,0,.2,99),(.2,.2,.5,0,.2,99),(.18,.18,.5,0,.18,99),(.2,.2,1,0,.2,99)]
def build(worst,slip):
    Ps=[p for _,p in parts(worst,slip)]; Ps.insert(3,Part(N0,"2021-05-24","2026-05-27",worst,slip)); off,wd,T,key,ds=rows(Ps); ds=np.array(ds); print('weekend sessions with a trade',[(d,int(q)) for d,q in zip(ds,wd) if q>4]); wd=np.where(wd==6,-1,wd); D,E,X,Y,W,o=ex2.paths(GR,worst); ix={d:i for i,d in enumerate(D)}; j=np.array([ix.get(d,-1) for d in ds]); g=lambda V: np.where(j>=0,V[:,np.maximum(j,0)],0.)
    assert np.allclose(T[:,0],g(E[None])[0]) and np.allclose(T[:,1][j>=0],g(X)[0][j>=0]) and np.allclose(T[:,8],g(Y)[0]); print("weeks",len(off)-1,"days",len(ds),"v24 trades",(T[:,0]>0).sum(),"v25",(T[:,2]>0).sum(),"range",ds[0],ds[-1])
    gx,gy=g(X),g(Y); m=[0,0,0,0,1,2,3,0]; A=np.stack([gy[q] for q in m]); X0=np.stack([gx[q] for q in m]); X1=X0.copy(); X1[7]=gx[3]; return off,wd,T,A,X0,X1,ds
def hist(k,T,A,X0,X1,ds,alld,start,grow,sl=.3):
    """daily balance from `start`. grow: lots follow the balance with the brakes, else lots for 2,00,000 and every trade"""
    ix={d:i for i,d in enumerate(ds)}; eq=pk=2e5; lose=0; rest=-1; ws=0.; wkk=None; B=[];hit=""
    for n,d in enumerate(alld):
        if d<start: continue
        w=dt.date.fromisoformat(d).toordinal()//7
        if w!=wkk: wkk=w; ws=0.
        i=ix.get(d,-1)
        if i>=0 and not hit and not(grow and(ws<=-25000 or n==rest)):
            y=day(k,i,eq if grow else 2e5,T,A,X0,X1,sl)
            for g in(0,2):
                if y[g+1]==0: continue
                eq+=y[g]; ws+=y[g]; lose=lose+1 if y[g]<0 else 0
                if lose==4: rest=n+1; lose=0
                pk=max(pk,eq)
                if grow and eq<=.7*pk: hit=d
        B.append(eq)
    B=np.r_[2e5,B]; p=np.maximum.accumulate(B); dd=100*(1-B/p); x=np.diff(B); r=x/B[:-1]
    return dict(end=B[-1],ulcer=(dd[1:]**2).mean()**.5,deep=dd.max(),sh=x.mean()/x.std()*248**.5,shr=r.mean()/r.std()*248**.5,ui_rs=((p-B)[1:]**2).mean()**.5,hit=hit,cagr=(B[-1]/2e5)**(248/len(x))-1,yr=x.sum()/(len(x)/248))
if __name__=="__main__":
    alld=np.load(S+"/full/normal.npz")["D"].astype(str); NS=int(sys.argv[1]); out={}
    for nm,w,sl in(("normal",-1,.3),("bad",0,.9)):
        off,wd,T,A,X0,X1,ds=build(w,sl)
        if nm=="normal":
            for st in("2017-01-01","2020-01-01"):
                for grow in(0,1):
                    print(f"\nhistory from {st}, {'lots follow the balance, brakes on' if grow else 'lots for 2,00,000 all the way, every trade'}")
                    for c,n in enumerate(NMS): h=hist(K[c],T,A[c],X0[c],X1[c],ds,alld,st,grow); out[f"h|{st}|{grow}|{n}"]=h; print(f"  {n:48s} ulcer {h['ulcer']:5.2f}% deepest {h['deep']:5.1f}% sharpe {h['sh']:.2f} (by returns {h['shr']:.2f}) a year {h['yr']:8.0f} end {h['end']:9.0f} swing-fall Rs {h['ui_rs']:7.0f} {h['hit']}")
        for pool,k in(("all",ds>""),("sep25",ds>="2025-09-01"),("unseen",(ds<"2021-05-24")|(ds>"2026-05-27"))):
            if nm=="bad" and pool!="all": continue
            key=np.array([dt.date.fromisoformat(x).toordinal()//7 for x in ds[k]]); o=np.r_[0,np.flatnonzero(np.diff(key))+1,k.sum()]; R=sims(K,o,wd[k],T[k],A[:,k],X0[:,k],X1[:,k],NS,7,sl); print(f"\n{nm} {pool}: {NS} years, {len(o)-1} weeks")
            for c,n in enumerate(NMS):
                z=R[:,c].astype(float); q=dict(year=z[:,0].mean(),fall=z[:,1].mean(),limit=z[:,2].mean(),ulcer=z[:,3].mean(),ulmed=np.median(z[:,3]),ul95=np.percentile(z[:,3],95),sharpe=z[:,4].mean(),sortino=z[:,5].mean(),upi=z[:,0].mean()/2000/z[:,3].mean(),lose=(z[:,0]<0).mean()); out[f"{nm}|{pool}|{n}"]=q; print(f"  {n:48s} ulcer {q['ulcer']:5.2f}% (middle {q['ulmed']:5.2f}, 1 in 20 above {q['ul95']:5.1f}) sharpe {q['sharpe']:5.2f} sortino {q['sortino']:5.2f} year {q['year']:7.0f} fall {q['fall']:6.0f} ratio {q['year']/q['fall']:.2f} limit {100*q['limit']:4.1f}% gain/ulcer {q['upi']:.2f}")
    json.dump(out,open("ulcer.json","w"),default=float)
