from panel import *; import datetime as dt,itertools,json
Z=pickle.load(open("panel.pkl","rb")); ix={k:i for i,k in enumerate(FE)}
class Set:
    def __init__(s,names,bad=False,drop=None):
        q=[Z[n+("|bad" if bad else "")] for n in names]; s.slip=.9 if bad else .3; T=[t for p in q for t in p["T"]]; off=np.cumsum([0]+[len(p["T"]) for p in q]); s.X=np.vstack([p["X"] for p in q]); s.P=np.vstack([p["P"] for p in q]); s.tid=np.concatenate([p["tid"]+o for p,o in zip(q,off)]); s.d=np.array([t[0] for t in T]); s.e=np.array([t[1] for t in T]); s.x=np.array([t[2] for t in T]); s.why=np.array([t[3] for t in T]); s.dte=np.array([t[7] for t in T]); s.n=len(T)
        if drop: k=~((s.d>=drop[0])&(s.d<=drop[1])); s.keep=k
        else: s.keep=np.ones(s.n,bool)
        s.lot=30 if names==["bank"] else 65; s.base=V.net(s.e,s.x,s.slip,s.lot,V.STT); s.wk=np.unique([dt.date.fromisoformat(z).toordinal()//7 for z in s.d],return_inverse=True)[1]; s.start=np.searchsorted(s.tid,np.arange(s.n)); s.f={k:s.X[:,i] for k,i in ix.items()}
    def fire(s,mask):
        """row of the first minute the rule holds in each trade (-1: never)"""
        r=np.flatnonzero(mask); o=np.full(s.n,-1); t,j=np.unique(s.tid[r],return_index=True); o[t]=r[j]; return o
    def net(s,fr): x=np.where(fr>=0,s.P[np.maximum(fr,0),0],s.x); return V.net(s.e,x,s.slip,s.lot,V.STT)
def fam():
    R=[]
    G=(.2,.25,.3,.35,.4,.5,.6); D=(.02,.03,.05,.075,.10)
    for g,d in itertools.product(G,D): R.append(("A slip",dict(G=g,D=d)))
    for g,d,t in itertools.product((.2,.25,.3,.4),D,(105,135,165)): R.append(("B slip, morning",dict(G=g,D=d,T=t)))
    for g,d,h in itertools.product((.2,.25,.3,.4),D,(.4,.6,.8)): R.append(("C surge then slip",dict(G=g,D=d,S=h)))
    for g,k,u in itertools.product((.2,.25,.3,.4),(1.0,1.5,2.0,2.5),(1,2,3)): R.append(("D stretched NIFTY",dict(G=g,K=k,U=u)))
    for g,m in itertools.product(G,(3,5,10,15,20,30,45)): R.append(("E stall",dict(G=g,M=m)))
    for g,q in itertools.product(G,(.5,.6,.7,.8,.9)): R.append(("F keep a share",dict(G=g,Q=q)))
    for g in(.15,.2,.25,.3,.35,.4,.5,.6,.8): R.append(("G sell the touch",dict(G=g)))
    return R
def mask(s,f,p):
    F=s.f; c=f[0]; b=F["best"]>=p["G"]
    if c=="A": return b&(F["slip"]>=p["D"])
    if c=="B": return b&(F["slip"]>=p["D"])&(F["clock"]<=p["T"])
    if c=="C": return b&(F["slip"]>=p["D"])&(F["share10"]>=p["S"])
    if c=="D":                                             # stretched at some minute, then no new extreme for U minutes
        st=(F["g"]>=p["G"])&(F["n20sd"]>=p["K"]); cs=np.maximum.accumulate(np.where(st,np.arange(len(st)),-1)); return (cs>=s.start[s.tid])&(F["sinceext"]>=p["U"])&(F["g"]>=p["G"]*.75)
    if c=="E": return b&(F["sincebest"]>=p["M"])
    if c=="F": return b&(F["g"]<=p["Q"]*F["best"])
    if c=="G": return F["g"]>=p["G"]
def wb(v,wk,n,rng): u=wk.max()+1; w=np.bincount(wk,v,u); I=rng.integers(0,u,(n,u)); return w[I].sum(1)
if __name__=="__main__":
    tu=Set(["tuned"]); un=Set(["u2017","u2020","u2021","u2026"]); R=fam(); print("settings",len(R)); rng=np.random.default_rng(5)
    for nm,s in(("tuned",tu),("unseen",un)):
        pk=np.array([s.f["best"][s.tid==t].max() if (s.tid==t).any() else 0 for t in range(s.n)]); got=s.x/s.e-1; w=pk>=.2; print(nm,"trades",s.n,"v24 total",round(s.base.sum()),"avg",round(s.base.mean()),"| reached +20%:",w.sum(),"their best on average %.0f%%, v24 kept %.0f%%"%(100*pk[w].mean(),100*got[w].mean()),"| sold within 5 points of the best:",f"{100*(pk[w]-got[w]<=.05).mean():.0f}%")
    M=lambda s:np.array([s.net(s.fire(mask(s,f,p))) for f,p in R]); A,B=M(tu),M(un); DA=(A-tu.base); nw=tu.wk.max()+1; W=np.zeros((len(R),nw)); 
    for i in range(len(R)): W[i]=np.bincount(tu.wk,DA[i],nw)
    t=W.mean(1)/(W.std(1,ddof=1)/nw**.5+1e-9); mx=[]
    for _ in range(4000): I=rng.integers(0,nw,nw); q=W[:,I]-W.mean(1,keepdims=True); mx.append((q.mean(1)/(q.std(1)/nw**.5+1e-9)).max())
    mx=np.array(mx); keep=un.d<"2026-10-14"
    for c in sorted({f for f,_ in R}):
        k=[i for i,(f,_) in enumerate(R) if f==c]; bt=k[int(np.argmax(A[k].sum(1)))]; print(f"{c:18s} settings {len(k):3d} better on tuned {np.mean(DA[k].sum(1)>0)*100:3.0f}% on unseen {np.mean((B[k]-un.base).sum(1)>0)*100:3.0f}% | best tuned {R[bt][1]} {A[bt].sum()-tu.base.sum():8.0f} t {t[bt]:.2f} after counting {100*(mx<t[bt]).mean():.0f}% won {100*(A[bt]>0).mean():.0f}% (v24 {100*(tu.base>0).mean():.0f}%) | unseen {B[bt].sum()-un.base.sum():8.0f} without the idea's days {(B[bt]-un.base)[keep].sum():8.0f}")
    o=np.argsort(-t)[:12]; print("top 12 by t:"); 
    for i in o: print("  ",R[i],"tuned +%d t %.2f adj %.2f | unseen %+d"%(DA[i].sum(),t[i],(mx<t[i]).mean(),(B[i]-un.base).sum()))
    o=np.argsort(-(B-un.base).sum(1))[:8]; print("best on unseen (not a choice, only to see whether anything lived there):")
    for i in o: print("  ",R[i],"unseen %+d | tuned %+d"%((B[i]-un.base).sum(),DA[i].sum()))
    pickle.dump((R,A,B,t,mx),open("rules.pkl","wb"))
