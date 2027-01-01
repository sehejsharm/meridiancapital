"""a billion simulated years: 50 real weeks each, from a pool of the real weeks that is itself redrawn; lots follow the balance, v24's brakes and size limits on. All three plans live through the same weeks.
mc.py POOL NORMAL|BAD MILLIONS [seed] [exact]"""
from core import *; import json,time
BK=2000/3; NB=2600; IV=1/BK; HB=2400
@njit(parallel=True,cache=True)
def table(T,sl):
    U=np.zeros((3,NB,len(T)),np.float32); O=np.zeros((3,NB,len(T)),np.int8); K=(1,2,0)
    for b in prange(NB):
        for k in range(3):
            eq=(b+.5)*BK; n0,n1,_=plan(K[k],eq,False)
            for i in range(len(T)): x,n=pnl(T[i,0],T[i,2],T[i,1],n0,n1,eq,sl); U[k,b,i]=x; O[k,b,i]=n
    return U,O
@njit(parallel=True,cache=True,fastmath={'contract','arcp','nsz','reassoc'})
def run(off,wd,T,U,O,sl,a,NS,seed,exact,KP=3,CH=64):
    """sums: 0 years,1 profit,2 profit^2,3 losing years,4 limit,5 deepest fall rupees,6 deepest fall %,7 trades,8 wins,9 won money,10 lost money,11 losing months,12 losing quarters,13 Sharpe,14 Sortino,15 ahead of v24,16 doubled,17 best month,18 worst month,19 best quarter,20 worst quarter,21 live months,22 live quarters"""
    W=len(off)-1; A=np.zeros((CH,3,24)); MT=np.array([1 if t==49 or (t+1)*12//50!=t*12//50 else 0 for t in range(50)]); H=np.zeros((CH,3,HB),np.int64); G=np.zeros((CH,3,101),np.int64); K=(1,2,0); N=NS//CH; mo=np.array([t*12//50 for t in range(50)])
    for c in prange(CH):
        slot=np.empty(W,np.int32); eq=np.empty(3); pk=np.empty(3); dr=np.empty(3); dd=np.empty(3); ws=np.empty(3); lose=np.empty(3,np.int64); rest=np.empty(3,np.int64); h=np.empty(3,np.int64); s2=np.empty(3); dn=np.empty(3); m0=np.empty(3); q0=np.empty(3); lm=np.empty(3); lq=np.empty(3); bm=np.empty(3); wm=np.empty(3); bq=np.empty(3); wq=np.empty(3); pr=np.empty(3); cnt=np.zeros(3); neg=np.zeros(3); gr=np.zeros(3); loc=np.zeros((3,24))
        for s in range(a+c*N,a+(c+1)*N):
            r=np.uint64(s+1)*np.uint64(11400714819323198485)+np.uint64(seed)*np.uint64(1442695040888963407)
            if r==np.uint64(0): r=np.uint64(88172645463325252)
            for _ in range(8): r=rnd(r)
            slot[:]=-1
            for k in range(KP): eq[k]=pk[k]=2e5; dr[k]=dd[k]=s2[k]=dn[k]=lm[k]=lq[k]=0.; lose[k]=h[k]=0; rest[k]=-1; m0[k]=q0[k]=2e5; bm[k]=bq[k]=-1e18; wm[k]=wq[k]=1e18
            for t in range(50):
                r=rnd(r); j=int((r>>np.uint64(11))%np.uint64(W))
                if slot[j]<0: r=rnd(r); slot[j]=int((r>>np.uint64(11))%np.uint64(W))
                w=slot[j]; i0=off[w]; i1=off[w+1]
                for k in range(KP):
                    if h[k]: continue
                    e=eq[k]; v=0.; L_=lose[k]; rst=rest[k]; p_=pk[k]; d_=dr[k]; g_=dd[k]; nt=0; nn=0; ab=0.
                    for i in range(i0,i1):
                        if v<=-25000. or t*5+wd[i]==rst: continue
                        b=int(e*IV)
                        if exact or b>=NB: n0,n1,_=plan(K[k],e,False); x,n=pnl(T[i,0],T[i,2],T[i,1],n0,n1,e,sl)
                        else:
                            x=float(U[k,b,i]); n=1
                            if x==0.: continue
                        if n==0: continue
                        e+=x; v+=x; ng=1 if x<0 else 0; nt+=1; nn+=ng; ab+=abs(x); L_=(L_+1)*ng
                        if L_==4: rst=t*5+wd[i]+1; L_=0
                        p_=max(p_,e); f=p_-e; d_=max(d_,f); g_=max(g_,f/p_)
                        if f>=.30*p_: h[k]=1; break
                    lose[k]=L_; rest[k]=rst; pk[k]=p_; dr[k]=d_; dd[k]=g_; cnt[k]+=nt; neg[k]+=nn; gr[k]+=ab
                    eq[k]=e; s2[k]+=v*v
                    if v<0: dn[k]+=v*v
                if MT[t]:
                    for k in range(KP):
                        z=eq[k]-m0[k]; m0[k]=eq[k]; lm[k]+=z<0; bm[k]=max(bm[k],z); wm[k]=min(wm[k],z)
                        if t==49 or mo[t+1]//3!=mo[t]//3: z=eq[k]-q0[k]; q0[k]=eq[k]; lq[k]+=z<0; bq[k]=max(bq[k],z); wq[k]=min(wq[k],z)
            for k in range(KP):
                p=eq[k]-2e5; pr[k]=p; L=loc[k]; L[0]+=1; L[1]+=p; L[2]+=p*p; L[3]+=p<0; L[4]+=h[k]; L[5]+=dr[k]; L[6]+=dd[k]; L[11]+=lm[k]; L[12]+=lq[k]; m=p/50; sd=np.sqrt(max(s2[k]/50-m*m,1e-9)); L[13]+=m/sd*50**.5; L[14]+=m/np.sqrt(max(dn[k]/50,1.))*50**.5 if dn[k]>50 else 20.; L[16]+=p>=2e5; L[17]+=bm[k]; L[18]+=wm[k]; L[19]+=bq[k]; L[20]+=wq[k]
                H[c,k,min(HB-1,max(0,int((p+2e5)/1000)))]+=1; G[c,k,min(100,int(dd[k]*100))]+=1
            for k in range(KP): loc[k,15]+=KP==3 and pr[k]>pr[2]
        for k in range(KP): loc[k,7]=cnt[k]; loc[k,8]=cnt[k]-neg[k]; loc[k,9]=(gr[k]+loc[k,1])/2; loc[k,10]=(loc[k,1]-gr[k])/2
        A[c]=loc
    return A.sum(0),H.sum(0),G.sum(0)
def q(H,p): c=np.cumsum(H); return (np.searchsorted(c,p*c[-1])+.5)*1000-2e5
def show(A,H,G):
    o={}
    for k in range(3):
        if A[k,0]==0: continue
        L=A[k]; n=L[0]; o[NM[k]]=dict(years=n,mean=L[1]/n,se=(max(L[2]/n-(L[1]/n)**2,0)/n)**.5,sd=(L[2]/n-(L[1]/n)**2)**.5,med=q(H[k],.5),p1=q(H[k],.01),p5=q(H[k],.05),p25=q(H[k],.25),p75=q(H[k],.75),p95=q(H[k],.95),p99=q(H[k],.99),lose=L[3]/n,limit=L[4]/n,fall=L[5]/n,fallpc=L[6]/n,fall95=int(np.searchsorted(np.cumsum(G[k]),.95*n)),ratio=L[1]/L[5],trades=L[7]/n,won=L[8]/L[7],gross=L[9]/n,lost=L[10]/n,avgwin=L[9]/L[8],avgloss=L[10]/(L[7]-L[8]),avg=(L[9]+L[10])/L[7],pf=-L[9]/L[10],month=L[1]/n/12,quarter=L[1]/n/4,losem=L[11]/n/12,loseq=L[12]/n/4,sharpe=L[13]/n,sortino=L[14]/n,ahead=L[15]/n,doubled=L[16]/n,bestm=L[17]/n,worstm=L[18]/n,bestq=L[19]/n,worstq=L[20]/n)
    return o
if __name__=="__main__":
    pool,fl,M=sys.argv[1],sys.argv[2],float(sys.argv[3]); seed=int(sys.argv[4]) if len(sys.argv)>4 else 7; ex='exact' in sys.argv; KP=2 if 'two' in sys.argv else 3; z=np.load(fl+".npz"); D,T=z["D"],z["T"]; d=D[T[:,3].astype(int)]; k=dict(all=d>"",sep25=d>="2025-09-01",unseen=(d<"2021-05-24")|(d>"2026-05-27"))[pool]; T=T[k]; sl=.3 if fl=="normal" else .9; _,off,wd,_=weeks(D,T); U,O=table(T,sl); nm=f"mc_{pool}_{fl}_{seed}"+("_exact" if ex else ""); tot=int(M*1e6); C=min(tot,25_600_000); A=np.zeros((3,24)); H=np.zeros((3,HB),np.int64); G=np.zeros((3,101),np.int64); a=0; t0=time.time()
    if os.path.exists(nm+".npz") and not ex: y=np.load(nm+".npz"); A,H,G,a=y["A"],y["H"],y["G"],int(y["a"])
    while a<tot:
        n=min(C,tot-a)//64*64
        if n==0: n=64
        x=run(off,wd,T,U,O,sl,a,n,seed,ex,KP); A+=x[0]; H+=x[1]; G+=x[2]; a+=n; np.savez(nm+".t.npz",A=A,H=H,G=G,a=a); os.replace(nm+".t.npz",nm+".npz"); json.dump(show(A,H,G),open(nm+".json","w")); print(nm,f"{a/1e6:.0f} million years, {time.time()-t0:.0f} s",flush=True)
    for p,o in show(A,H,G).items(): print(p,{a:round(float(b),3) for a,b in o.items()})
