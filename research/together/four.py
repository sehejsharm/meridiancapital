"""Four plans side by side on NIFTY: v24, 1 then 3, 1 then 4, v24 + v25 (quiet days skipped). Same days, fills and size limits. Lots follow the balance in the same proportion for every plan."""
from judge1 import *; from numba import njit,prange; import json,random
def adds(p,X=.2,cut=839):
    r=p.r[90]; st=p.st; o=np.zeros(len(p.days))
    for n in np.flatnonzero(r["fail"]==0):
        i,xi,c,e=r["i"][n],r["xi"][n],r["c"][n],r["entry"][n]; last=xi-1 if r["why"][n] in(4,5,6) else xi
        for j in range(i+1,last+1):
            if st.m[j]>cut: break
            q=st.p[c,st.m[j]-555]
            if q[3]>=0 and q[1]>=100*e*(1+X):
                k=j+1
                while k<=last and st.p[c,st.m[k]-555,3]<0: k+=1
                if k<=last: o[n]=st.p[c,st.m[k]-555,0]/100
                break
    return o
NM=["v24","1 then 3","1 then 4","v24 + v25","1 then 3, quiet days skipped","1 then 4, quiet days skipped","v24, quiet days skipped"]
@njit(cache=True)
def plan(k,eq,quiet):
    """(lots at the breakout, lots added, trend lots)"""
    L=eq/1e5; v=min(10,max(1,int(L)))
    if k==0: return v,0,0
    if k==3: return (0 if quiet else v),0,max(1,int(L/2))
    if k==6: return (0 if quiet else v),0,0
    if k>=4 and quiet: return 0,0,0
    if k in(1,4): t=min(15,max(2,int(1.5*L))); f=max(1,t//3)
    else: t=min(20,max(2,int(2*L))); f=max(1,t//4)
    return f,t-f,0
@njit(cache=True)
def pnl(e,ad,x,n0,n1,eq,sl):
    q=65.; c=e*q; cap=max(9000.,6000.*max(1,int(eq//1e5)))
    if n0<1 or c>.6*eq or c*.3>cap: return 0.,0
    n0=min(n0,int(cap//(c*.3)),int(.5*eq//c))
    if n0<1: return 0.,0
    if ad>0 and n1>0: n1=max(0,min(n1,int(cap//max((ad-e)*q,1e-9)),int((.6*eq-n0*c)//(ad*q))))
    else: n1=0
    b=(e+sl)*n0*q+(ad+sl)*n1*q*(n1>0); s=max(x-sl,.05)*(n0+n1)*q; ex=(b+s)*.0003503; sb=(b+s)*1e-6; br=20.*(3 if n1 else 2); return s-b-(br+ex+sb+b*3e-5+s*.0015+.18*(br+ex+sb)),n0+n1
@njit(cache=True)
def rnd(s): s=(s^(s<<np.uint64(13))); s=(s^(s>>np.uint64(7))); s=(s^(s<<np.uint64(17))); return s
@njit(parallel=True,cache=True)
def sim(off,wd,T,NS,seed,sl,K=7,weeks=50):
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
                    a,m,b=plan(k,eq,T[i,6]>0); x1=x2=0.; n1=n2=0
                    if T[i,0]>0: x1,n1=pnl(T[i,0],T[i,8],T[i,1],a,m,eq,sl)
                    if T[i,2]>0 and b>0 and not(n1>0 and T[i,4]<=T[i,5] and x1<=-12000.): x2,n2=pnl(T[i,2],0.,T[i,3],b,0,eq,sl)
                    first=T[i,4]<=T[i,7]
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
        a,b=p.r[90],p.r["t"]; oa=(a["fail"]==0)&(a["dte"]>=dmin); ob=(b["fail"]==0)&(b["dte"]>=dmin); ad=adds(p)
        for n in np.flatnonzero(oa|ob): R.append((p.date[n],a["entry"][n] if oa[n] else 0,a["exit"][n],b["entry"][n] if ob[n] else 0,b["exit"][n],a["xi"][n] if oa[n] else 0,b["i"][n] if ob[n] else 10**9,float(p.vix[n]<=12),b["xi"][n] if ob[n] else 10**9,ad[n] if oa[n] else 0))
    R.sort(); key=[dt.date.fromisoformat(r[0]).toordinal()//7 for r in R]; off=np.array([0]+[i for i in range(1,len(R)) if key[i]!=key[i-1]]+[len(R)])
    return off,np.array([dt.date.fromisoformat(r[0]).weekday() for r in R]),np.array([r[1:] for r in R],float),np.array(key),[r[0] for r in R]
def fixed(T,sl):
    """rupees a day at Rs 2,00,000 for each plan"""
    X=np.zeros((len(T),7))
    for i in range(len(T)):
        for k in range(7): a,m,b=plan(k,2e5,T[i,6]>0); X[i,k]=(pnl(T[i,0],T[i,8],T[i,1],a,m,2e5,sl)[0] if T[i,0]>0 else 0)+(pnl(T[i,2],0.,T[i,3],b,0,2e5,sl)[0] if T[i,2]>0 and b else 0)
    return X
def streams():
    A=parts(); q=("2021-05-24","2026-05-27"); Tn=Part(N0,*q); Bd=[p for _,p in parts(0,.9)]+[Part(N0,*q,0,.9)]; nt=[p for _,p in A]; al=nt+[Tn]
    return [("All NIFTY",rows(al),.3),("never seen",rows(nt),.3),("Wed-Fri",rows(al,4),.3),("Wed-Fri never seen",rows(nt,4),.3),("since 28 May 2026",rows([nt[-1]]),.3),("bad fills",rows(Bd),.9),("bad fills Wed-Fri",rows(Bd,4),.9)]
if __name__=="__main__":
    NS=int(sys.argv[1]); out={}
    for nm,(off,wd,T,wk,ds),sl in streams():
        X=fixed(T,sl); print(f"\n== {nm}: {len(T)} days {ds[0]}..{ds[-1]}"); p,f,h=sim(off,wd,T,NS,7,sl); g=np.random.default_rng(2); u,kk=np.unique(wk,return_inverse=True); I=g.integers(0,len(u),(10000,len(u))); w=np.stack([np.bincount(kk,X[:,k]) for k in range(7)]); B=w[:,I].sum(2)
        for k in range(7):
            x=X[:,k]; t=x[x!=0]; c=np.cumsum(x); z=p[:,k]; d=dict(days=len(t),avg=t.mean(),won=(t>0).mean(),loss=t[t<0].mean(),win=t[t>0].mean(),total=x.sum(),fall=(np.maximum.accumulate(np.maximum(c,0))-c).max(),worst=t.min(),better=(B[k]>B[0]).mean(),swing=w[k].mean()/w[k].std()*50**.5,year=float(z.mean()),med=float(np.median(z)),lose=float((z<0).mean()),halt=float(h[:,k].mean()),beat=float((z>p[:,0]).mean())); out[nm+"|"+NM[k]]={a:float(b) for a,b in d.items()}
            print(f"  {NM[k]:29s} n {len(t):4d} avg {d['avg']:5.0f} won {100*d['won']:3.0f}% loss {d['loss']:6.0f} total {d['total']:8.0f} fall {d['fall']:7.0f} worst {d['worst']:7.0f} swing {d['swing']:5.2f} better {100*d['better']:3.0f}% | year {d['year']:7.0f} med {d['med']:7.0f} losing {100*d['lose']:4.1f}% limit {100*d['halt']:4.1f}% beats {100*d['beat']:3.0f}%")
    json.dump(out,open("four.json","w"))
