"""the same simulated years, 16 combinations at a time. many.py POOL NORMAL|BAD MILLIONS LIST|all"""
import sys; AR=sys.argv[:]; sys.argv=["sim.py"]
from sim import *
K=16; NB=124; IV=1/10000
@njit(parallel=True)
def tabs(E,Y,X,sl):
    n=len(E); U=np.empty((n,NB,K),np.float32)
    for i in prange(n):
        for b in range(NB):
            eq=(b+.5)/IV; n0,n1,_=plan(2,eq,False)
            for k in range(K): U[i,b,k]=pnl(E[i],Y[k,i],X[k,i],n0,n1,eq,sl)[0]
    return U
@njit(parallel=True,fastmath={'contract','arcp','nsz','reassoc','nnan'})
def many(off,wd,U,Z):
    N=len(Z); P=np.empty((N,K),np.float32); F=np.empty((N,K),np.float32); H=np.empty((N,K),np.float32)
    for c in prange(64):
        e=np.empty(K); pk=np.empty(K); dr=np.empty(K); L=np.empty(K); rest=np.empty(K); v=np.empty(K); live=np.empty(K); x=np.empty(K); ix=np.empty(K,np.int64)
        for s in range(c*N//64,(c+1)*N//64):
            for k in range(K): e[k]=pk[k]=2e5; dr[k]=L[k]=0.; rest[k]=-1.; live[k]=1.
            for t in range(50):
                w=Z[s,t]
                for k in range(K): v[k]=0.
                for i in range(off[w],off[w+1]):
                    cd=float(t*5+wd[i]); u=U[i]
                    for k in range(K): ix[k]=int(min(e[k]*IV,NB-1.))*K+k
                    u=u.ravel()
                    for k in range(K): x[k]=u[ix[k]]
                    for k in range(K):
                        y=x[k] if (v[k]>-25000.) else 0.
                        y=y if rest[k]!=cd else 0.
                        y=y*live[k]
                        l=(L[k]+(1. if y<0. else 0.))*(1. if y<=0. else 0.)
                        e[k]+=y; v[k]+=y
                        rest[k]=cd+1. if l>=4. else rest[k]
                        L[k]=0. if l>=4. else l
                        q=max(pk[k],e[k]); pk[k]=q; f=q-e[k]; dr[k]=max(dr[k],f)
                        live[k]=0. if f>=.3*q else live[k]
            for k in range(K): P[s,k]=e[k]-2e5; F[s,k]=dr[k]; H[s,k]=1.-live[k]
    return P,F,H
if __name__=="__main__":
    pool,fl,M,which=AR[1:5]; N=int(float(M)*1e6)//64*64; z=np.load(fl+".npz"); D=z["D"]; E=z["E"]; kp=cut(D,pool); sl=.3 if fl=="normal" else .9; off,wd=wk(D[kp]); Z=weeks_of(len(off)-1,N,7); t0=time.time(); X=z["X"].astype(float); Y=z["Y"].astype(float); R=[]
    for q,e,y,x in refs(-1 if fl=="normal" else 0,sl): r=years(off,wd,table(q,e[kp],y[kp],x[kp],sl),Z); P4=r[0]; R.append(line(*r))
    if which=="all":
        a=np.load("normal.npz"); _,ids,inv=np.unique(np.concatenate([a["X"],a["Y"]],1),axis=0,return_index=True,return_inverse=True); np.savez("distinct.npz",ids=ids,inv=inv.ravel())
    else: ids=np.array(json.load(open(which)))
    for n in range(0,len(ids),K):
        g=ids[n:n+K]; g2=np.r_[g,np.repeat(g[-1:],K-len(g))]; P,F,H=many(off,wd,tabs(E[kp],Y[np.ix_(g2,kp)],X[np.ix_(g2,kp)],sl),Z); m=P.mean(0,dtype=float); f=F.mean(0,dtype=float); q=np.percentile(P[:20000],[5,50,95],axis=0)
        for k in range(len(g)): R.append([m[k],f[k],m[k]/f[k],H[:,k].mean(dtype=float),(P[:,k]<0).mean(),*q[:,k],(P[:,k]>P4).mean()])
        if n in(0,K*10) or n//K%100==99: print(n+len(g),"of",len(ids),f"{time.time()-t0:.0f} s",flush=True)
    np.savez(f"sim_{pool}_{fl}_{which.split('.')[0]}.npz",ids=ids,R=np.array(R),N=N); print(pool,fl,N)
