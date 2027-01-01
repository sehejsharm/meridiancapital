"""every distinct combination through the same simulated years. sim.py POOL NORMAL|BAD MILLIONS LIST|all"""
from ex import *; import json,time,sys
FAST=sys.argv[3]==".1" if len(sys.argv)>3 else False; NB=124 if FAST else 2600; IV=1/10000 if FAST else 3/2000
@njit(parallel=True,cache=True)
def weeks_of(W,N,seed):
    Z=np.empty((N,50),np.int16)
    for c in prange(64):
        slot=np.empty(W,np.int32)
        for s in range(c*N//64,(c+1)*N//64):
            r=np.uint64(s+1)*np.uint64(11400714819323198485)+np.uint64(seed)*np.uint64(1442695040888963407)
            if r==np.uint64(0): r=np.uint64(88172645463325252)
            for _ in range(8): r=rnd(r)
            slot[:]=-1
            for t in range(50):
                r=rnd(r); j=int((r>>np.uint64(11))%np.uint64(W))
                if slot[j]<0: r=rnd(r); slot[j]=int((r>>np.uint64(11))%np.uint64(W))
                Z[s,t]=slot[j]
    return Z
@njit(parallel=True)
def table(k,E,Y,X,sl):
    U=np.empty((NB,len(E)),np.float32)
    for b in prange(NB):
        eq=(b+.5)/IV; n0,n1,_=plan(k,eq,False)
        for i in range(len(E)): U[b,i]=pnl(E[i],Y[i],X[i],n0,n1,eq,sl)[0]
    return U
@njit(parallel=True,fastmath={'contract','arcp','nsz','reassoc'})
def years(off,wd,U,Z):
    """-> profit, deepest fall in rupees, limit hit, for every year"""
    N=len(Z); P=np.empty(N,np.float32); F=np.empty(N,np.float32); H=np.empty(N,np.bool_)
    for c in prange(64):
        for s in range(c*N//64,(c+1)*N//64):
            e=pk=2e5; dr=0.; L=0; rest=-1; h=False
            for t in range(50):
                w=Z[s,t]; v=0.
                for i in range(off[w],off[w+1]):
                    if v<=-25000. or t*5+wd[i]==rest: continue
                    x=float(U[min(NB-1,int(e*IV)),i]); ng=1 if x<0. else 0; L=(L+ng)*(1 if x<=0. else 0); e+=x; v+=x
                    if L==4: rest=t*5+wd[i]+1; L=0
                    pk=max(pk,e); f=pk-e; dr=max(dr,f)
                    if f>=.30*pk: h=True; break
                if h: break
            P[s]=e-2e5; F[s]=dr; H[s]=h
    return P,F,H
def refs(w,sl):
    """v24, today's 1 then 3, today's 1 then 4"""
    D,E,X,Y,W,o=paths([(.2,.2,0,0,.2)],w); return [(0,E,np.zeros(len(E)),X[0]),(1,E,Y[0],X[0]),(2,E,Y[0],X[0])]
def cut(D,pool):
    return dict(all=D>"",sep25=D>="2025-09-01",unseen=(D<"2021-05-24")|(D>"2026-05-27"),tuned=(D>="2021-05-24")&(D<="2026-05-27"))[pool]
def wk(D):
    key=np.array([dt.date.fromisoformat(x).toordinal()//7 for x in D]); return np.r_[0,np.flatnonzero(np.diff(key))+1,len(D)],np.array([dt.date.fromisoformat(x).weekday() for x in D])
def line(P,F,H,P4=None): return [P.mean(dtype=float),F.mean(dtype=float),P.mean(dtype=float)/F.mean(dtype=float),H.mean(),(P<0).mean(),*np.percentile(P[:1_000_000],[5,50,95]),(P>P4).mean() if P4 is not None else 0]
if __name__=="__main__":
    pool,fl,M,which=sys.argv[1:5]; N=int(float(M)*1e6)//64*64; z=np.load(fl+".npz"); G=z["G"]; D=z["D"]; E=z["E"]; k=cut(D,pool); sl=.3 if fl=="normal" else .9; off,wd=wk(D[k]); Z=weeks_of(len(off)-1,N,7); t0=time.time(); R=[]
    for q,e,y,x in refs(-1 if fl=="normal" else 0,sl): r=years(off,wd,table(q,e[k],y[k],x[k],sl),Z); P4=r[0]; R.append(line(*r))
    R[0][8]=R[1][8]=0; X=z["X"].astype(float); Y=z["Y"].astype(float)
    if which=="all":
        a=np.load("normal.npz"); _,ix,inv=np.unique(np.concatenate([a["X"],a["Y"]],1),axis=0,return_index=True,return_inverse=True); ids=ix; np.savez("distinct.npz",ids=ids,inv=inv.ravel())
    else: ids=np.array(json.load(open(which)))
    for n,g in enumerate(ids):
        R.append(line(*years(off,wd,table(2,E[k],Y[g,k],X[g,k],sl),Z),P4))
        if n in(20,200) or n%1000==999: print(n+1,"of",len(ids),f"{time.time()-t0:.0f} s",flush=True)
    np.savez(f"sim_{pool}_{fl}_{which.split('.')[0]}.npz",ids=ids,R=np.array(R),N=N); print(pool,fl,N); [print("  ",a,[round(float(b),3) for b in r]) for a,r in zip(("v24","1 then 3","1 then 4"),R)]
