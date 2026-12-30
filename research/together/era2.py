"""The four plans since NIFTY's weekly expiry moved to Tuesday (1 September 2025). Profit, profit against risk, and how many of the Wednesday-to-Friday sessions each one trades."""
from four import *
import four as F4
N8=["v24","1 then 3","1 then 4","v24 + v25","1 then 3, no quiet","1 then 4, no quiet","v24, no quiet","v24 + v25, no quiet"]
@njit(cache=True)
def plan8(k,eq,quiet):
    if k==3: return min(10,max(1,int(eq/1e5))),0,max(1,int(eq/2e5))
    if k==7: return plan(3,eq,quiet)
    return plan(k,eq,quiet)
@njit(cache=True)
def life(k,wk,off,wd,T,sl):
    """-> profit, deepest fall in rupees, limit hit, days traded, days offered"""
    eq=200000.; pk=eq; dr=0.; dd=0.; lose=0; rest=-1; tr=0; of=0; h=0
    for t in range(len(wk)):
        ws=0.
        for i in range(off[wk[t]],off[wk[t]+1]):
            of+=1
            if h or ws<=-25000. or t*5+wd[i]==rest: continue
            a,m,b=plan8(k,eq,T[i,6]>0); x1=x2=0.; n1=n2=0
            if T[i,0]>0: x1,n1=pnl(T[i,0],T[i,8],T[i,1],a,m,eq,sl)
            if T[i,2]>0 and b>0 and not(n1>0 and T[i,4]<=T[i,5] and x1<=-12000.): x2,n2=pnl(T[i,2],0.,T[i,3],b,0,eq,sl)
            tr+=(n1+n2)>0; first=T[i,4]<=T[i,7]
            for u in range(2):
                one=(u==0)==first; x=x1 if one else x2; n=n1 if one else n2
                if n==0: continue
                eq+=x; ws+=x
                if x<0:
                    lose+=1
                    if lose==4: rest=t*5+wd[i]+1; lose=0
                else: lose=0
                pk=max(pk,eq); dr=max(dr,pk-eq); dd=max(dd,1-eq/pk)
            if dd>=.30: h=1
    return eq-200000.,dr,h,tr,of,dd
@njit(parallel=True,cache=True)
def mc(off,wd,T,NS,seed,sl,K=8,weeks=50):
    W=len(off)-1; O=np.empty((NS,K,6),np.float32)
    for s in prange(NS):
        r=np.uint64(s+1)*np.uint64(11400714819323198485)+np.uint64(seed)*np.uint64(1442695040888963407)
        for _ in range(8): r=rnd(r)
        slot=np.full(W,-1,np.int64); wk=np.empty(weeks,np.int64)
        for t in range(weeks):
            r=rnd(r); j=int((r>>np.uint64(11))%np.uint64(W))
            if slot[j]<0: r=rnd(r); slot[j]=int((r>>np.uint64(11))%np.uint64(W))
            wk[t]=slot[j]
        for k in range(K): O[s,k]=np.array(life(k,wk,off,wd,T,sl),np.float32)
    return O
def fixed8(T,sl):
    X=np.zeros((len(T),8))
    for i in range(len(T)):
        for k in range(8): a,m,b=plan8(k,2e5,T[i,6]>0); X[i,k]=(pnl(T[i,0],T[i,8],T[i,1],a,m,2e5,sl)[0] if T[i,0]>0 else 0)+(pnl(T[i,2],0.,T[i,3],b,0,2e5,sl)[0] if T[i,2]>0 and b else 0)
    return X
if __name__=="__main__":
    NS=int(sys.argv[1]); seed=int(sys.argv[2]) if len(sys.argv)>2 else 7; out={}
    for nm,w_,sl in(("normal fills",-1,.3),("bad fills",0,.9)):
        p=Part(N0,"2025-09-01","2026-12-31",w_,sl); off,wd,T,wk,ds=rows([p]); X=fixed8(T,sl); W=len(off)-1; full=np.arange(W); wf=np.isin(wd,(2,3,4)); print(f"\n== {nm}: {len(T)} trading days, {W} weeks, {ds[0]}..{ds[-1]}, Wed-Fri {wf.sum()}")
        O=mc(off,wd,T,NS,seed,sl); u,kk=np.unique(wk,return_inverse=True); w=np.stack([np.bincount(kk,X[:,k]) for k in range(8)]); I=np.random.default_rng(2).integers(0,W,(20000,W)); Y=w[:,I]; Bt=Y.sum(2); Sh=Y.mean(2)/Y.std(2)
        for k in range(8):
            x=X[:,k]; t=x[x!=0]; c=np.cumsum(x); fall=(np.maximum.accumulate(np.maximum(c,0))-c).max(); z=O[:,k]; q=life(k,full,off,wd,T,sl); half=[int(x[np.array(ds)<"2026-05-28"].sum()),int(x[np.array(ds)>="2026-05-28"].sum())]
            d=dict(n=len(t),wf=float((x[wf]!=0).mean()),avg=t.mean(),won=(t>0).mean(),loss=t[t<0].mean(),total=x.sum(),fall=fall,swing=w[k].mean()/w[k].std()*50**.5,path=q[0],pathdd=q[5],pathlimit=q[2],pathtr=q[3],year=z[:,0].mean(),med=np.median(z[:,0]),yfall=z[:,1].mean(),ratio=z[:,0].mean()/z[:,1].mean(),lose=(z[:,0]<0).mean(),halt=z[:,2].mean(),traded=z[:,3].sum()/z[:,4].sum(),p5=np.percentile(z[:,0],5),above=(Bt[k]>0).mean(),better=(Bt[k]>Bt[0]).mean(),bsh=(Sh[k]>Sh[0]).mean())
            out[nm+"|"+N8[k]]={a:float(b) for a,b in d.items()}
            print(f"  {N8[k]:20s} n {len(t):3d} WF {100*d['wf']:3.0f}% avg {d['avg']:5.0f} won {100*d['won']:2.0f}% loss {d['loss']:6.0f} total {d['total']:7.0f} fall {fall:7.0f} p/f {x.sum()/fall:5.2f} sharpe {d['swing']:5.2f} (before/after 28 May {half}) | above0 {100*d['above']:3.0f}% >v24 {100*d['better']:3.0f}% sharpe>v24 {100*d['bsh']:3.0f}% || real path {q[0]:7.0f} fall {100*q[5]:3.0f}% limit {int(q[2])} days {int(q[3])}/{int(q[4])} || year {d['year']:7.0f} med {d['med']:7.0f} fall {d['yfall']:6.0f} ratio {d['ratio']:5.2f} losing {100*d['lose']:4.1f}% limit {100*d['halt']:4.1f}% traded {100*d['traded']:4.1f}%")
        for lab,ks in(("four plans that trade every day",(0,1,2,3)),):
            a=np.argmax(Bt[list(ks)],0); b=np.argmax(Sh[list(ks)],0); print("  best of",lab,"| profit",{N8[ks[i]]:f"{100*(a==i).mean():.0f}%" for i in range(4)},"| Sharpe",{N8[ks[i]]:f"{100*(b==i).mean():.0f}%" for i in range(4)})
            m=O[:,list(ks),0]; print("  best profit in the simulated year",{N8[ks[i]]:f"{100*(m.argmax(1)==i).mean():.0f}%" for i in range(4)})
    json.dump(out,open(f"era_{seed}.json","w"))
