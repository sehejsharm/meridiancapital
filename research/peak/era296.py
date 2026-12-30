"""296 ways of selling near the top against v24, 1 then 3, 1 then 4 and v24 + v25, since NIFTY's weekly expiry moved to Tuesday (1 September 2025). Same trades, weeks, fills, size limits and brakes."""
import sys,os; S_="/lab"; sys.path[:0]=[S_+"/y1",S_+"/x30",S_+"/val",S_+"/peak"]
from rules import *; import era2 as E; from era2 import life,plan8,pnl,rnd,rows,Part,N0; from numba import njit,prange
PL=["v24","1 then 3","1 then 4","v24 + v25"]
def tables(XS,e,sl):
    """one lot's result without the two order fees, and the lots v24's size limits allow at each lakh of balance (its balance never falls below a lakh: the 30% limit stops it first)"""
    b=(e+sl)*65; z=np.maximum(XS-sl,.05)*65; U=z-b-(1.18*((b+z)*.0003503+(b+z)*1e-6)+b*3e-5+z*.0015); L=np.arange(11)[:,None]; N=np.minimum(np.maximum(L,1),np.maximum(9000.,6000.*np.maximum(L,1))//(e*65*.3)); assert e.max()<=600.5; return U,N
@njit(cache=True,fastmath=True)
def life1(u,N,days,wdg,wst):
    eq=200000.; pk=eq; dr=0.; lose=0; rest=-1; tr=0; ws=0.; ww=-1
    for q in range(len(days)):
        i=days[q]
        if wst[q]!=ww: ww=wst[q]; ws=0.
        if ws<=-25000. or wdg[q]==rest: continue
        n=N[min(10,int(eq*1e-5)),i]
        if n<1.: continue
        x=u[i]*n-47.2; tr+=1; eq+=x; ws+=x
        if x<0:
            lose+=1
            if lose==4: rest=wdg[q]+1; lose=0
        else: lose=0
        if eq>pk: pk=eq
        else:
            if pk-eq>dr: dr=pk-eq
            if pk-eq>=.30*pk: return eq-200000.,dr,1,tr
    return eq-200000.,dr,0,tr
@njit(parallel=True,cache=True)
def mc(off,wd,T,U1,N1,NS,seed,sl,weeks=50,CH=200):
    W=len(off)-1; R=len(U1); K=4+R; A=np.zeros((CH,K,7)); O=np.empty((NS,4),np.float32); mxd=int((off[1:]-off[:-1]).max())*weeks
    for c in prange(CH):
        B=np.zeros((K,7)); v=np.empty(K); dy=np.empty(mxd,np.int64); wg=np.empty(mxd,np.int64); wt=np.empty(mxd,np.int64)
        for s in range(c*NS//CH,(c+1)*NS//CH):
            r=np.uint64(s+1)*np.uint64(11400714819323198485)+np.uint64(seed)*np.uint64(1442695040888963407)
            for _ in range(8): r=rnd(r)
            slot=np.full(W,-1,np.int64); wk=np.empty(weeks,np.int64); nd=0
            for t in range(weeks):
                r=rnd(r); j=int((r>>np.uint64(11))%np.uint64(W))
                if slot[j]<0: r=rnd(r); slot[j]=int((r>>np.uint64(11))%np.uint64(W))
                wk[t]=slot[j]
                for i in range(off[wk[t]],off[wk[t]+1]): dy[nd]=i; wg[nd]=t*5+wd[i]; wt[nd]=t; nd+=1
            for k in range(K):
                if k<4: p,f,h,n=life(k,wk,off,wd,T,sl)[:4]; O[s,k]=p
                else: p,f,h,n=life1(U1[k-4],N1,dy[:nd],wg[:nd],wt[:nd])
                v[k]=p; B[k,0]+=p; B[k,1]+=f; B[k,2]+=h; B[k,3]+=n/nd; B[k,4]+=p<0
            for k in range(K): B[k,5]+=v[k]>v[0]; B[k,6]+=v[k]>v[2]
        A[c]=B
    return A,O
if __name__=="__main__":
    NS=int(sys.argv[1]); bad=len(sys.argv)>2 and sys.argv[2]=="bad"; seed=int(sys.argv[3]) if len(sys.argv)>3 else 7; sl=.9 if bad else .3
    s=Set(["tuned","u2026"],bad); k=np.flatnonzero(s.d>="2025-09-01"); k=k[np.argsort(s.d[k],kind="stable")]; R=fam(); FR=np.array([s.fire(mask(s,*q)) for q in R]); XA=np.where(FR>=0,s.P[np.maximum(FR,0),0],s.x[None]); XE=np.maximum(XA[:,k],.05)
    p=Part(N0,"2025-09-01","2026-12-31",0 if bad else -1,sl); off,wd,T,wk,ds=rows([p]); assert len(k)==len(T) and list(s.d[k])==list(ds) and np.allclose(s.e[k],T[:,0]) and np.allclose(np.maximum(s.x[k],.05),T[:,1]),"same trades"
    U,inv=np.unique(np.round(XE,4),axis=0,return_inverse=True); inv=inv.ravel(); print("trades",len(T),"weeks",len(off)-1,"rules",len(R),"that differ from each other here",len(U),"| rules that never act here",int((np.abs(XE-T[:,1])<1e-9).all(1).sum()))
    A,O=mc(off,wd,T,*tables(U,T[:,0],sl),NS,seed,sl); M=A.sum(0)/NS; M=np.vstack([M[:4],M[4:][inv]]); names=PL+[f"{c} {q}" for c,q in R]
    X=np.zeros((len(T),4+len(R)))                           # rupees a trade at Rs 2,00,000
    for i in range(len(T)):
        for j in range(4): a,m,b=plan8(j,2e5,False); X[i,j]=pnl(T[i,0],T[i,8],T[i,1],a,m,2e5,sl)[0]+(pnl(T[i,2],0.,T[i,3],b,0,2e5,sl)[0] if T[i,2]>0 and b else 0)
        for j in range(len(R)): X[i,4+j]=pnl(T[i,0],0.,XE[j,i],2,0,2e5,sl)[0]
    u,kk=np.unique(wk,return_inverse=True); nw=len(u); w=np.stack([np.bincount(kk,X[:,j]) for j in range(X.shape[1])]); tot=X.sum(0); sh=w.mean(1)/w.std(1)*50**.5; c=np.cumsum(X,0); fall=(np.maximum.accumulate(np.maximum(c,0),0)-c).max(0)
    I=np.random.default_rng(2).integers(0,nw,(20000,nw)); C=np.zeros((20000,nw),np.float32); [np.add.at(C[b],I[b],1) for b in range(20000)]; BT=C@w.T.astype(np.float32)
    # chance a rule beats v24, after counting all 296
    D=w[4:]-w[0]; se=D.std(1,ddof=1)/nw**.5+1e-9; tt=D.mean(1)/se; mx=((C@(D-D.mean(1,keepdims=True)).T.astype(np.float32)/nw)/se).max(1)
    old=s.d<"2025-09-01"; e_=Set(["u2017","u2020","u2021"],bad); before=np.array([(s.net(FR[j])-s.base)[old].sum()+(e_.net(e_.fire(mask(e_,*q)))-e_.base).sum() for j,q in enumerate(R)]); pick=4+int(np.argmax(before)); far=lambda q:q.dte>=4; bef4=np.array([(s.net(FR[j])-s.base)[old&far(s)].sum()+(e_.net(e_.fire(mask(e_,*q)))-e_.base)[far(e_)].sum() for j,q in enumerate(R)]); pick4=4+int(np.argmax(bef4))
    def line(j,nm=None): m=M[j]; print(f"  {(nm or names[j])[:58]:58s} total {tot[j]:7.0f} avg {X[:,j].mean():5.0f} won {100*(X[:,j]>0).mean():2.0f}% loss {X[X[:,j]<0,j].mean():6.0f} fall {fall[j]:7.0f} sharpe {sh[j]:.2f} | >v24 {100*(BT[:,j]>BT[:,0]).mean():3.0f}% || year {m[0]:7.0f} per fall {m[0]/m[1]:.2f} losing {100*m[4]:4.1f}% limit {100*m[2]:4.1f}% traded {100*m[3]:4.1f}% beats v24 {100*m[5]:3.0f}% beats 1 then 4 {100*m[6]:3.0f}%")
    t0=np.abs(M[0]-M[4+[i for i in range(len(R)) if (np.abs(XE[i]-T[:,1])<1e-9).all()][0]]).max(); print("v24 by both simulators differs by",round(float(t0),6)); print("== ","BAD FILLS" if bad else "normal fills",NS,"years"); [line(j) for j in range(4)]; r=np.arange(4,len(names)); by=r[np.argsort(-M[r,0])]; ra=M[:,0]/M[:,1]; byr=r[np.argsort(-ra[r])]
    print("top 5 rules by simulated year"); [line(j) for j in by[:5]]; print("top 3 by profit against fall"); [line(j) for j in byr[:3]]; print("middle rule"); line(by[len(by)//2]); print("worst rule"); line(by[-1]); print("rule picked on trades before September 2025, +%d there"%before.max()); line(pick); print("   it acted here on",int((np.abs(XE[pick-4]-T[:,1])>1e-9).sum()),"trades"); print("rule picked on 4 to 6 day contracts before September 2025, +%d there"%bef4.max()); line(pick4)
    print("rules ahead of v24 / 1 then 3 / 1 then 4 / v24+v25 in the simulated year:",[int((M[r,0]>M[j,0]+1).sum()) for j in range(4)],"| on profit against fall:",[int((ra[r]>ra[j]+.002).sum()) for j in range(4)],"| of those ahead of v24 here, better before Sept 2025 too:",int(((M[r,0]>M[0,0]+1)&(before>0)).sum()))
    b=by[0]; print("best rule against v24: t %.2f, chance it is real after counting 296: %.0f%%"%(tt[b-4],100*(mx<tt[b-4]).mean()),"| before Sept 2025 one lot made %+d against v24, on 4 to 6 day contracts %+d"%(before[b-4],bef4[b-4]),"| best in resampled periods: 1 then 4 beats the best-looking rule %.0f%%"%(100*(BT[:,2]>BT[:,b]).mean()))
    for c0 in sorted({f for f,_ in R}): q=np.array([4+i for i,(f,_) in enumerate(R) if f==c0]); print(f"   {c0:18s} {len(q):3d} rules: year from {M[q,0].min():7.0f} to {M[q,0].max():7.0f}, middle {np.median(M[q,0]):7.0f}, ahead of v24 {(M[q,0]>M[0,0]+1).sum()}")
    if not bad: print("medians",dict(zip(PL,np.median(O,0).round())))
    pickle.dump(dict(names=names,M=M,tot=tot,sh=sh,before=before,pick=pick),open(f"era296_{'bad' if bad else 'ok'}_{seed}.pkl","wb"))
