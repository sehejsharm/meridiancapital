"""v24's exit against five ways of selling near the top: 1,000,000 simulated years each, same weeks for all, v24's sizing and brakes"""
import sys,os; S_="/lab"; sys.path[:0]=[S_+"/y1",S_+"/x30",S_+"/val",S_+"/peak"]
from rules import *; import back,model as Mo; import four as F4; from scipy.optimize import brentq
NAMES=["v24","your pattern","sell at +25%","best simple rule","sell and buy back","learned model"]
PAT=("B",dict(G=.25,D=.03,T=165)); TOP=("B",dict(G=.4,D=.10,T=105)); BB=(.5,.15,1,0.)
def variants(names,bad):
    s=Set(names,bad); N=[s.base]+[s.net(s.fire(mask(s,*q))) for q in(PAT,("G",dict(G=.25)),TOP)]+[back.go(s,*BB)]
    good=Set(names); o=pickle.load(open("model.pkl","rb"))[("boost","only at +10% or more",0)][0 if names==["tuned"] else 1]; fr=o-good.base; mdl=s.base+fr if not bad else None
    if bad: mdl=s.base+fr-0.                               # same sales; both sides pay the same extra slippage
    return s,np.array(N+[mdl])
def rowset(P,keep,sl):
    """effective one-lot exit price of each variant, as rows for the year simulator"""
    d=np.concatenate([s.d[k] for (s,_),k in zip(P,keep)]); e=np.concatenate([s.e[k] for (s,_),k in zip(P,keep)]); N=np.concatenate([v[:,k] for (_,v),k in zip(P,keep)],1); o=np.argsort(d,kind="stable"); d,e,N=d[o],e[o],N[:,o]
    a=V.net(e,np.full(len(e),1000.),sl,65,V.STT); b=V.net(e,np.full(len(e),1100.),sl,65,V.STT); X=1000+(N-a)/((b-a)/100); X=np.maximum(X,.05); key=[dt.date.fromisoformat(z).toordinal()//7 for z in d]; off=np.array([0]+[i for i in range(1,len(d)) if key[i]!=key[i-1]]+[len(d)]); wd=np.array([dt.date.fromisoformat(z).weekday() for z in d]); R=[]
    for v in range(len(NAMES)): T=np.zeros((len(d),9)); T[:,0]=e; T[:,1]=X[v]; T[:,5]=1e9; T[:,7]=1e9; R.append(T)
    return d,off,wd,R,np.array(key),N
if __name__=="__main__":
    NS=int(sys.argv[1]); seed=int(sys.argv[2]) if len(sys.argv)>2 else 7; U=["u2017","u2020","u2021","u2026"]; out={}
    good=[variants(["tuned"],False),variants(U,False)]; badv=[variants(["tuned"],True),variants(U,True)]
    al=lambda P:[np.ones(s.n,bool) for s,_ in P]; era=[s.d>="2025-09-01" for s,_ in good]; nv=[np.zeros(good[0][0].n,bool),np.ones(good[1][0].n,bool)]; idea=[np.zeros(good[0][0].n,bool),good[1][0].d<"2026-10-14"]
    for nm,P,k,sl in(("All NIFTY",good,al(good),.3),("never tuned on",good,nv,.3),("since the Tuesday expiry",good,era,.3),("bad fills",badv,al(badv),.9)):
        d,off,wd,R,key,N=rowset(P,k,sl); print(f"\n== {nm}: {len(d)} trades {d[0]}..{d[-1]}"); u,kk=np.unique(key,return_inverse=True); I=np.random.default_rng(2).integers(0,len(u),(10000,len(u))); base=None
        for v,T in enumerate(R):
            p,f,h=F4.sim(off,wd,T,NS,seed,sl,1); x=np.array([F4.pnl(T[i,0],0.,T[i,1],2,0,2e5,sl)[0] for i in range(len(T))]); w=np.bincount(kk,x); B=w[I].sum(1); base=(B,p[:,0],x) if v==0 else base; c=np.cumsum(x); chg=np.abs(x-base[2])>1
            z=dict(n=len(x),avg=x.mean(),won=(x>0).mean(),win=x[x>0].mean(),loss=x[x<0].mean(),total=x.sum(),fall=(np.maximum.accumulate(np.maximum(c,0))-c).max(),changed=chg.sum(),right=((x>base[2])&chg).sum()/max(1,chg.sum()),better=(B>base[0]).mean(),year=float(p.mean()),med=float(np.median(p)),lose=float((p<0).mean()),halt=float(h.mean()),beat=float((p[:,0]>base[1]).mean())); out[nm+"|"+NAMES[v]]={a:float(b) for a,b in z.items()}
            print(f"  {NAMES[v]:18s} avg {z['avg']:5.0f} won {100*z['won']:3.0f}% win {z['win']:5.0f} loss {z['loss']:6.0f} total {z['total']:8.0f} fall {z['fall']:7.0f} | sold early {z['changed']:4d}, right {100*z['right']:3.0f}% | better than v24 {100*z['better']:3.0f}% || year {z['year']:7.0f} med {z['med']:7.0f} losing {100*z['lose']:4.1f}% limit {100*z['halt']:4.1f}% beats v24 {100*z['beat']:3.0f}%",flush=True)
    json.dump(out,open(f"mc_{seed}.json","w"))
