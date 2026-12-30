"""1,000,000 simulated years per stream. A year = 50 real trading weeks drawn from a redrawn pool (so the edge itself is uncertain too).
All plans live through the same weeks. Rs 2,00,000 at the start, lots fixed, v24's brakes: 4 losses in a row -> next session off, week -25,000, -30% from the top -> no more buys."""
from plans import *
from numba import njit, prange
import json,time,sys
L=pickle.load(open("l31.pkl","rb")); NS=int(sys.argv[1]) if len(sys.argv)>1 else 1_000_000; SEED=int(sys.argv[2]) if len(sys.argv)>2 else 7
P=[(n,a,b,q) for q in(0,1) for n,a,b in PLANS]
def pool(G,rough=False):
    G=sorted(G,key=lambda o:(o["sym"],o["d"])); key=[(o["sym"],dt.date.fromisoformat(o["d"]).toordinal()//7) for o in G]; o_=[0]+[i for i in range(1,len(G)) if key[i]!=key[i-1]]+[len(G)]
    wd=np.array([(dt.date.fromisoformat(o["d"]).weekday()) for o in G]); v=np.array([[np.nan if (q and o["vix"]<=12) else rupees(o,a,b,rough) for n,a,b,q in P] for o in G]); return np.array(o_),wd,v
@njit(cache=True)
def rnd(s): s=(s^(s<<np.uint64(13))); s=(s^(s>>np.uint64(7))); s=(s^(s<<np.uint64(17))); return s
@njit(parallel=True,cache=True)
def sim(off,wd,v,NS,seed,weeks=50):
    W=len(off)-1; K=v.shape[1]; prof=np.empty((NS,K),np.float32); fall=np.empty((NS,K),np.float32); cnt=np.empty((NS,K),np.int16); halt=np.zeros((NS,K),np.int8); run=np.zeros((NS,K),np.int8)
    for s in prange(NS):
        r=np.uint64(s+1)*np.uint64(11400714819323198485)+np.uint64(seed)*np.uint64(1442695040888963407); 
        for _ in range(8): r=rnd(r)
        slot=np.full(W,-1,np.int64); wk=np.empty(weeks,np.int64)
        for t in range(weeks):
            r=rnd(r); j=int((r>>np.uint64(11))%np.uint64(W))
            if slot[j]<0: r=rnd(r); slot[j]=int((r>>np.uint64(11))%np.uint64(W))
            wk[t]=slot[j]
        for k in range(K):
            eq=200000.; pk=eq; dd=0.; n=0; lose=0; off_until=-1; h=0; best=0; cur=0
            for t in range(weeks):
                ws=0.
                for i in range(off[wk[t]],off[wk[t]+1]):
                    x=v[i,k]
                    if x!=x or ws<=-25000.: continue
                    day=t*5+wd[i]
                    if day==off_until: continue
                    eq+=x; ws+=x; n+=1
                    if x<0:
                        lose+=1; cur+=1; best=max(best,cur)
                        if lose==4: off_until=day+1; lose=0
                    else: lose=0; cur=0
                    pk=max(pk,eq); dd=max(dd,1-eq/pk)
                    if dd>=.30: h=1; break
                if h: break
            prof[s,k]=eq-200000.; fall[s,k]=dd; cnt[s,k]=n; halt[s,k]=h; run[s,k]=best
    return prof,fall,cnt,halt,run
N=[o for o in L if o["sym"]=="N"]
ST=[("All NIFTY trades, 2017 to 2026",N,0),("NIFTY days v24 was never tuned on",[o for o in N if o["set"]!="tuned"],0),("NIFTY contracts it can buy today (4 to 6 days left)",[o for o in N if o["dte"]>=4],0),("Other markets: BANKNIFTY and SENSEX",[o for o in L if o["sym"]!="N"],0),("Bad fills: triple slippage, every stop at the worst price of its minute",N,1),("Only the poor stretch since 28 May 2026",[o for o in N if o["d"]>="2026-05-28"],0)]
if __name__=="__main__":
    out=[]
    for nm,G,rough in ST:
        o_,wd,v=pool(G,rough); t0=time.time(); pr,fa,cn,ha,ru=sim(o_,wd,v,NS,SEED); rows=[]
        print(f"\n== {nm}: {len(G)} trades, {len(o_)-1} weeks, {NS:,} years, {time.time()-t0:.0f}s")
        for k,(n,a,b,q) in enumerate(P):
            x=pr[:,k]; base=pr[:,0]; av=x.sum()/cn[:,k].sum(); z=v[:,k]; z=z[~np.isnan(z)]; p5,p50,p95=np.percentile(x,[5,50,95]); H=np.histogram(x,bins=np.arange(-100000,520001,20000))[0]
            row=dict(plan=n,quiet=q,trades=float(cn[:,k].mean()),avg=float(av),bt_avg=float(z.mean()),bt_loss=float(z[z<0].mean()),bt_win=float(z[z>0].mean()),won=float((z>0).mean()),bt_n=len(z),mean=float(x.mean()),p5=float(p5),p50=float(p50),p95=float(p95),lose=float((x<0).mean()),halt=float(ha[:,k].mean()),fall=float(np.median(fa[:,k])),fall95=float(np.percentile(fa[:,k],95)),beat=float((x>base).mean()),beatq=float((x>pr[:,len(PLANS)]).mean()),run=float(np.median(ru[:,k])),run95=float(np.percentile(ru[:,k],95)),hist=[int(h) for h in H])
            rows.append(row); print(f"  {n:17s}{'skip quiet' if q else 'all days  '} trades/yr {row['trades']:4.0f} avg {av:6.0f} | year: mean {x.mean():8.0f} worst5% {p5:8.0f} median {p50:8.0f} best5% {p95:8.0f} | losing year {100*row['lose']:4.1f}% hits -30% {100*row['halt']:4.1f}% typical fall {100*row['fall']:4.1f}% | beats v24 {100*row['beat']:4.1f}% beats v24+skip {100*row['beatq']:4.1f}% | run {row['run']:.0f}/{row['run95']:.0f}")
        out.append(dict(name=nm,n=len(G),rows=rows))
    json.dump(out,open(f"mc_{SEED}.json","w"))
