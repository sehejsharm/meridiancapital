"""Balance-driven sizing. Lots are chosen from the balance before each buy; v24's own limits move with the balance.
Rules fixed before running: thresholds 2.5 lakh (from the capital study), doubling at 4 and 5 lakh, step-down tested at 2.0 and 1.6 lakh."""
from plans import *
from numba import njit, prange
import sys,json
L=pickle.load(open("l31.pkl","rb"))
NAMES=["v24 as it runs (1 lot per lakh)","1-3 always","1-3, then 1-4 from 2.5L","same, 1-2 under 2.0L","same, 1-2 under 1.6L","1-3/1-4 + 2-6 at 4L, 2-8 at 5L","FULL: 1-2 <2L, 1-3, 1-4 2.5L, 2-6 4L, 2-8 5L"]
@njit(cache=True)
def plan(k,eq):
    if k==0: return min(10,max(1,int(eq//1e5))),0
    if k==1: return 1,2
    if k==3 and eq<200000: return 1,1
    if k==4 and eq<160000: return 1,1
    if k==6 and eq<200000: return 1,1
    if k==5 or k==6:
        if eq>=500000: return 2,6
        if eq>=400000: return 2,4
    return (1,3) if eq>=250000 else (1,2)
@njit(cache=True)
def net(k,eq,e,x,ad,q,sl):
    n0,n1=plan(k,eq); c=e*q; cap=max(9000.,6000.*max(1,int(eq//1e5)))
    if c>.6*eq or c*.3>cap: return 0.,0,0
    a0=min(n0,int(cap//(c*.3)),int(.5*eq//c))
    if a0<1: return 0.,0,0
    a1=0
    if ad==ad and n1>0: a1=max(0,min(n1,int(cap//max((ad-e)*q,1e-9)),int((.6*eq-a0*c)//(ad*q))))
    b=(e+sl)*a0*q+((ad+sl)*a1*q if a1 else 0.); s=max(x-sl,.05)*(a0+a1)*q; ex=(b+s)*.0003503; sb=(b+s)*1e-6; br=20.*(3 if a1 else 2)
    return s-b-(br+ex+sb+b*3e-5+s*.0015+.18*(br+ex+sb)),a0,a1
@njit(cache=True)
def rnd(s): s=(s^(s<<np.uint64(13))); s=(s^(s>>np.uint64(7))); s=(s^(s<<np.uint64(17))); return s
@njit(parallel=True,cache=True)
def sim(off,wd,T,NS,seed,start,weeks,KS,K=7):
    W=len(off)-1; prof=np.empty((NS,K),np.float32); fall=np.empty((NS,K),np.float32); halt=np.zeros((NS,K),np.int8); up=np.zeros((NS,K),np.int8); cnt=np.zeros((NS,K),np.int32)
    for s in prange(NS):
        r=np.uint64(s+1)*np.uint64(11400714819323198485)+np.uint64(seed)*np.uint64(1442695040888963407)
        for _ in range(8): r=rnd(r)
        slot=np.full(W,-1,np.int64); wk=np.empty(weeks,np.int64)
        for t in range(weeks):
            r=rnd(r); j=int((r>>np.uint64(11))%np.uint64(W))
            if slot[j]<0: r=rnd(r); slot[j]=int((r>>np.uint64(11))%np.uint64(W))
            wk[t]=slot[j]
        for k in KS:
            eq=start; pk=eq; dd=0.; lose=0; rest=-1; h=0
            for t in range(weeks):
                ws=0.
                for i in range(off[wk[t]],off[wk[t]+1]):
                    if ws<=-25000. or t*5+wd[i]==rest: continue
                    x,a0,a1=net(k,eq,T[i,0],T[i,1],T[i,2],T[i,3],T[i,4])
                    if a0==0: continue
                    eq+=x; ws+=x; cnt[s,k]+=1
                    if eq>=250000: up[s,k]=1
                    if x<0:
                        lose+=1
                        if lose==4: rest=t*5+wd[i]+1; lose=0
                    else: lose=0
                    pk=max(pk,eq); dd=max(dd,1-eq/pk)
                    if dd>=.30: h=1; break
                if h: break
            prof[s,k]=eq-start; fall[s,k]=dd; halt[s,k]=h
    return prof,fall,halt,up,cnt
def pool(G,rough):
    G=sorted(G,key=lambda o:(o["sym"],o["d"])); key=[(o["sym"],dt.date.fromisoformat(o["d"]).toordinal()//7) for o in G]; off=np.array([0]+[i for i in range(1,len(G)) if key[i]!=key[i-1]]+[len(G)])
    return off,np.array([dt.date.fromisoformat(o["d"]).weekday() for o in G]),np.array([[o["e"],o["xw"] if rough else o["x"],o["ad"],Q[o["sym"]]*SC[o["sym"]],SLP[o["sym"]]*(3 if rough else 1)] for o in G])
N=[o for o in L if o["sym"]=="N"]
ST=[("All NIFTY 2017-26",N,0),("NIFTY never tuned",[o for o in N if o["set"]!="tuned"],0),("NIFTY 4-6 days left",[o for o in N if o["dte"]>=4],0),("BANKNIFTY+SENSEX",[o for o in L if o["sym"]!="N"],0),("Bad fills NIFTY",N,1),("NIFTY since 28 May 2026",[o for o in N if o["d"]>="2026-05-28"],0)]
if __name__=="__main__":
    res=[]; KS=np.arange(7)
    for weeks,NS in((50,1000000),(150,300000)):
        for nm,G,rough in ST:
            if weeks==150 and nm.startswith("NIFTY since"): continue
            p,f,h,u,c=sim(*pool(G,rough),NS,7,200000.,weeks,KS); print(f"\n== {nm} | {weeks} weeks | {NS:,}")
            for k in KS:
                z=p[:,k]; row=dict(st=nm,weeks=weeks,plan=NAMES[k],mean=float(z.mean()),med=float(np.median(z)),p5=float(np.percentile(z,5)),lose=float((z<0).mean()),halt=float(h[:,k].mean()),fall=float(np.median(f[:,k])),beat=float((z>p[:,0]).mean()),up=float(u[:,k].mean())); res.append(row)
                print(f"  {NAMES[k]:32s} mean {row['mean']:8.0f} median {row['med']:8.0f} worst5 {row['p5']:8.0f} lose {100*row['lose']:4.1f}% halt {100*row['halt']:4.1f}% fall {100*row['fall']:4.1f}% beats v24 {100*row['beat']:4.1f}% reached 2.5L {100*row['up']:4.1f}%")
    json.dump(res,open("auto_full.json","w"))
