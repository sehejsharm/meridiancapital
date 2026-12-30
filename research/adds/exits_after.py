from legs import *
import levels as a2
nq=~quiet
print("### is v24's stop still right once lots are added? 1 lot + 3 at +20%, no quiet days: avg Rs | avg/DD, by group")
def rat(v,m): z=v[m][np.argsort(d[m],kind="stable")]; c=np.cumsum(z); return z.mean(),1e3*z.mean()/-(c-np.maximum.accumulate(np.maximum(c,0))).min()
def withexit(kw,L0,ad):
    global px,why,k
    x,w,kk=E.sim_all(D,E.default(LTP_MODE=1.0,FL_T=0.0,IV_D=9.0,**kw)); s0=(a2.px,a2.why,a2.k); 
    a2.px,a2.why,a2.k=x,w,kk; a4.px,a4.why,a4.k=x,w,kk; v=a4.legs(L0,ad); a2.px,a2.why,a2.k=s0; a4.px,a4.why,a4.k=s0; return v
import legs as a4
for kw in({},dict(BE_OFF=.05),dict(BE_OFF=.1),dict(W0=.2),dict(W0=.235),dict(W0=.325),dict(W0=.375,W1=.275),dict(RUN_AT=.6),dict(RUN_AT=99.),dict(LTP_LV=9.),dict(LTP_LV=.6),dict(STOP=.25),dict(STOP=.35)):
    v=withexit(kw,1,[(.2,3)]); print(f"  {str(kw):30s}"," | ".join(f"{n[:9]} {rat(v,M&nq)[0]:5.0f}/{rat(v,M&nq)[1]:5.1f}" for n,M in SETS.items()))
print("\n### the package year by year, NIFTY, avg Rs a trade"); y=np.array([x[:4] for x in d]); A=legs(2,[]); B1=legs(1,[(.2,3)]); B2=legs(2,[(.2,2)]); B3=legs(2,[(.2,3)])
for Y in sorted(set(y[NF])): m=NF&(y==Y); q=m&nq; print(Y,f"v24 n {m.sum()} {A[m].mean():6.0f} | not quiet n {q.sum()} v24 {A[q].mean():6.0f}  1+3 {B1[q].mean():6.0f}  2+2 {B2[q].mean():6.0f}  2+3 {B3[q].mean():6.0f}")
def streak(z): 
    b=c=0
    for x in z: c=c+1 if x<0 else 0; b=max(b,c)
    return b
print("\n### losing runs and the brakes (fixed lots, NIFTY)"); 
def brakes(v,m):
    i=np.flatnonzero(m); i=i[np.argsort(d[i],kind="stable")]; run=0; skip=0; wkl={}; out=[]; pw=0; sk=0
    for j in i:
        if skip: 
            # sits out the next session: only if this trade is on the very next session (approx: within 4 calendar days)
            if (dt.date.fromisoformat(d[j])-last).days<=4: skip=0; sk+=1; continue
            skip=0
        if wkl.get(wk[j],0)<=-25000: pw+=1; continue
        out.append(v[j]); wkl[wk[j]]=wkl.get(wk[j],0)+v[j]; run=run+1 if v[j]<0 else 0; last=dt.date.fromisoformat(d[j])
        if run==4: skip=1; run=0
    return np.array(out),sk,pw
for nm,v,m in(("v24 2 lots",A,NF),("1+3 not quiet",B1,NF&nq),("2+2 not quiet",B2,NF&nq),("2+3 not quiet",B3,NF&nq)):
    z,sk,pw=brakes(v,m); c=np.cumsum(z); print(f"  {nm:15s} longest losing run {streak(v[m])}  after brakes n {len(z)} avg {z.mean():.0f}  sat out {sk}, week limit {pw}, maxDD {(c-np.maximum.accumulate(np.maximum(c,0))).min():.0f}")
print("\n### luck check: weeks redrawn, NIFTY and all groups. Chance that the package earns more per rupee of ordinary swing (mean/sd) and per trade than v24")
def paired(M,v,n=4000):
    u,kk=np.unique(wk[M],return_inverse=True); a=A[M]; b=np.where(nq[M],v[M],0.); on=nq[M].astype(float); S=lambda x: np.bincount(kk,x,len(u)); r=np.random.default_rng(2).integers(0,len(u),(n,len(u)))
    ma=S(a)[r].sum(1)/S(np.ones(len(a)))[r].sum(1); mb=S(b)[r].sum(1)/S(on)[r].sum(1); sa=np.sqrt(S(a*a)[r].sum(1)/S(np.ones(len(a)))[r].sum(1)-ma**2); sb=np.sqrt(S(b*b)[r].sum(1)/S(on)[r].sum(1)-mb**2)
    return f"more per trade {100*(mb>ma).mean():.0f}%  more per swing {100*(mb/sb>ma/sa).mean():.0f}%  package makes money {100*(mb>0).mean():.0f}%  gain per trade {np.percentile(mb-ma,2.5):.0f} to {np.percentile(mb-ma,97.5):.0f}"
for nm,M in(("NIFTY 878",NF),("NIFTY unseen",UN),("BNF+SNX",OT)):
    for w,v in(("1+3",B1),("2+2",B2)): print(f"  {nm:13s}{w}",paired(M,v))
