from core import *; import json
def stats(D,T,X,k,since="2020-01-01"):
    x=X[:,k]; day=np.zeros(len(D)); day[T[:,3].astype(int)]=x; d=D[T[:,3].astype(int)]; w=x[x>0]; l=x[x<0]; c=np.cumsum(x); pk=np.maximum.accumulate(np.maximum(c,0)); fall=pk-c; i=int(fall.argmax()); j=int(np.argmax(c[:i+1])) if pk[i]>0 else 0; rec=np.flatnonzero(c[i:]>=pk[i]); run=m=0
    for v in x: run=run+1 if v<0 else 0; m=max(m,run)
    o=dict(days=len(D),trades=len(x),per_day=len(x)/len(D),added=float((T[:,2]>0).mean()),won=(x>0).mean(),avg=x.mean(),med=np.median(x),avgwin=w.mean(),avgloss=l.mean(),best=x.max(),worst=x.min(),payoff=-w.mean()/l.mean(),pf=-w.sum()/l.sum(),gross=w.sum(),lost=l.sum(),net=x.sum(),fall=fall.max(),fall_from=d[j],fall_to=d[i],fall_back=d[i+rec[0]] if len(rec) else "not yet",streak=m,sd=x.std())
    for nm,a in(("all",D[0]),("2020",since)):
        y=day[D>=a]; n=len(y); yrs=n/248; u,ix=np.unique(np.array([dt.date.fromisoformat(z).toordinal()//7 for z in D[D>=a]]),return_inverse=True); ww=np.bincount(ix,y); o["sh_"+nm]=y.mean()/y.std()*248**.5; o["so_"+nm]=y.mean()/np.sqrt((np.minimum(y,0)**2).mean())*248**.5; o["shw_"+nm]=ww.mean()/ww.std()*52**.5; o["sow_"+nm]=ww.mean()/np.sqrt((np.minimum(ww,0)**2).mean())*52**.5; o["perday_"+nm]=(y!=0).mean(); o["calmar_"+nm]=y.sum()/yrs/fall.max()
    for nm,f in(("year",lambda z:z[:4]),("quarter",lambda z:z[:4]+" Q"+str((int(z[5:7])+2)//3)),("month",lambda z:z[:7]),("week",lambda z:str(dt.date.fromisoformat(z).toordinal()//7))):
        q={}
        for a,b in zip(D,day): q[f(a)]=q.get(f(a),0)+b
        o[nm]=q; v=np.array([b for a,b in q.items()]); v2=np.array([b for a,b in q.items() if nm=="week" or a>="2020"]); o[nm+"_s"]=dict(n=len(v),mean=v.mean(),best=v.max(),worst=v.min(),up=(v>0).mean(),n2=len(v2),mean2=v2.mean(),med2=np.median(v2),up2=(v2>0).mean(),best2=v2.max(),worst2=v2.min())
    return o
if __name__=="__main__":
    out={}
    for nm,wst,sl in(("normal",-1,.3),("bad",0,.9)):
        D,T=load(wst); X=fixed(T,sl); d=D[T[:,3].astype(int)]; np.savez(nm+".npz",D=D,T=T,X=X); tuned=(d>="2021-05-24")&(d<="2026-05-27"); new=d>="2025-09-01"; _,off,wd,key=weeks(D,T); u,ix=np.unique(key,return_inverse=True); I=np.random.default_rng(2).integers(0,len(u),(20000,len(u))); W=np.stack([np.bincount(ix,X[:,k]) for k in range(3)]); B=W[:,I].sum(2)
        print(f"\n== {nm}: {len(D)} days {D[0]}..{D[-1]}, {len(T)} trades, {len(off)-1} weeks with a trade")
        for k in range(3):
            o=stats(D,T,X,k); o["sure"]=float((B[k]>0).mean()); o["beats"]=float((B[k]>B[2]).mean()); o["unseen_avg"]=X[~tuned,k].mean(); o["unseen_n"]=int((~tuned).sum()); o["unseen_net"]=X[~tuned,k].sum(); o["tuned_avg"]=X[tuned,k].mean(); o["new_avg"]=X[new,k].mean(); o["new_n"]=int(new.sum()); o["new_net"]=X[new,k].sum(); out[nm+"|"+NM[k]]=o; print("\n",NM[k]); [print("   ",a,{p:(round(float(q)) if not isinstance(q,str) else q) for p,q in b.items()} if a=="year" else b if a.endswith("_s") else b) for a,b in o.items() if a not in("month","quarter","week")]
    json.dump(out,open("hist.json","w"),default=float)
