from judge1 import *; from numba import njit,prange; import json,random,time
NM=["v24 as it runs","F1: 2+1 at 2L, 1+1 under","F1: no trend lot under 2L","F1 inside 1 lot per lakh","v24, quiet days skipped"]
@njit(cache=True)
def lots(k,eq,dayoff):
    L=max(1,int(eq//1e5)); 
    if k==0: return min(10,L),0
    if k==4: return (0 if dayoff else min(10,L)),0
    t=int(eq//2e5)
    if k==1: a,b=min(10,L),max(1,t)
    elif k==2: a,b=min(10,L),t
    else: a,b=max(1,L-t),t
    return (0 if dayoff else a),b
@njit(cache=True)
def pnl(e,x,n,eq,sl):
    q=65.; c=e*q; cap=max(9000.,6000.*max(1,int(eq//1e5)))
    if n<1 or c>.6*eq or c*.3>cap: return 0.,0
    n=min(n,int(cap//(c*.3)),int(.5*eq//c))
    if n<1: return 0.,0
    b=(e+sl)*n*q; s=max(x-sl,.05)*n*q; ex=(b+s)*.0003503; sb=(b+s)*1e-6; return s-b-(40+ex+sb+b*3e-5+s*.0015+.18*(40+ex+sb)),n
@njit(cache=True)
def rnd(s): s=(s^(s<<np.uint64(13))); s=(s^(s>>np.uint64(7))); s=(s^(s<<np.uint64(17))); return s
@njit(parallel=True,cache=True)
def sim(off,wd,T,NS,seed,sl,K=5,weeks=50):
    W=len(off)-1; prof=np.empty((NS,K),np.float32); fall=np.empty((NS,K),np.float32); halt=np.zeros((NS,K),np.int8)
    for s in prange(NS):
        r=np.uint64(s+1)*np.uint64(11400714819323198485)+np.uint64(seed)*np.uint64(1442695040888963407)
        for _ in range(8): r=rnd(r)
        slot=np.full(W,-1,np.int64); wk=np.empty(weeks,np.int64)
        for t in range(weeks):
            r=rnd(r); j=int((r>>np.uint64(11))%np.uint64(W))
            if slot[j]<0: r=rnd(r); slot[j]=int((r>>np.uint64(11))%np.uint64(W))
            wk[t]=slot[j]
        for k in range(K):
            eq=200000.; pk=eq; dd=0.; lose=0; rest=-1; h=0
            for t in range(weeks):
                ws=0.
                for i in range(off[wk[t]],off[wk[t]+1]):
                    if ws<=-25000. or t*5+wd[i]==rest: continue
                    a,b=lots(k,eq,T[i,6]>0); x1=x2=0.; n1=n2=0
                    if T[i,0]>0 and a>0: x1,n1=pnl(T[i,0],T[i,1],a,eq,sl)
                    if T[i,2]>0 and b>0 and not(n1>0 and T[i,4]<=T[i,5] and x1<=-12000.): x2,n2=pnl(T[i,2],T[i,3],b,eq,sl)
                    first=T[i,4]<=T[i,7]                      # breakout sold before the trend lot?
                    for u in range(2):
                        one=(u==0)==first; x=x1 if one else x2; n=n1 if one else n2
                        if n==0: continue
                        eq+=x; ws+=x
                        if x<0:
                            lose+=1
                            if lose==4: rest=t*5+wd[i]+1; lose=0
                        else: lose=0
                        pk=max(pk,eq); dd=max(dd,1-eq/pk)
                    if dd>=.30: h=1; break
                if h: break
            prof[s,k]=eq-200000.; fall[s,k]=dd; halt[s,k]=h
    return prof,fall,halt
def rows(Ps,dmin=0):
    R=[]
    for p in Ps:
        a,b=p.r[90],p.r["t"]; oa=(a["fail"]==0)&(a["dte"]>=dmin); ob=(b["fail"]==0)&(b["dte"]>=dmin)
        for n in np.flatnonzero(oa|ob): R.append((p.date[n],a["entry"][n] if oa[n] else 0,a["exit"][n],b["entry"][n] if ob[n] else 0,b["exit"][n],a["xi"][n] if oa[n] else 0,b["i"][n] if ob[n] else 10**9,float(p.vix[n]<=12),b["xi"][n] if ob[n] else 10**9))
    R.sort(); key=[dt.date.fromisoformat(r[0]).toordinal()//7 for r in R]; off=np.array([0]+[i for i in range(1,len(R)) if key[i]!=key[i-1]]+[len(R)])
    return off,np.array([dt.date.fromisoformat(r[0]).weekday() for r in R]),np.array([r[1:] for r in R],float)
def streams():
    A=parts(); Tn=Part(N0,"2021-05-24","2026-05-27"); Bd=parts(0,.9)+[("tuned",Part(N0,"2021-05-24","2026-05-27",0,.9))]; nt=[p for _,p in A]; al=nt+[Tn]
    return [("All NIFTY 2017-26",rows(al),.3),("NIFTY never tuned",rows(nt),.3),("Wed-Fri today (4-6 days left)",rows(al,4),.3),("Wed-Fri, never tuned",rows(nt,4),.3),("Since 28 May 2026",rows([nt[-1]]),.3),("Bad fills, all NIFTY",rows([p for _,p in Bd]),.9),("Bad fills, Wed-Fri",rows([p for _,p in Bd],4),.9)]
if __name__=="__main__":
    NS=int(sys.argv[1]) if len(sys.argv)>1 else 1000000; seed=int(sys.argv[2]) if len(sys.argv)>2 else 7; out=[]
    for nm,(off,wd,T),sl in streams():
        p,f,h=sim(off,wd,T,NS,seed,sl); print(f"\n== {nm}: {len(T)} days, {len(off)-1} weeks, {NS:,} years")
        for k in range(5):
            z=p[:,k]; r=dict(st=nm,plan=NM[k],mean=float(z.mean()),med=float(np.median(z)),p5=float(np.percentile(z,5)),lose=float((z<0).mean()),halt=float(h[:,k].mean()),fall=float(np.median(f[:,k])),beat=float((z>p[:,0]).mean())); out.append(r); print(f"  {NM[k]:28s} mean {r['mean']:8.0f} median {r['med']:8.0f} worst5 {r['p5']:8.0f} losing {100*r['lose']:4.1f}% limit {100*r['halt']:4.1f}% fall {100*r['fall']:4.1f}% beats v24 {100*r['beat']:4.1f}%")
    json.dump(out,open(f"mcf_{seed}.json","w"))
