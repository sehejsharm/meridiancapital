import mc as M; from core import *
z=np.load("normal.npz"); D,T,X=z["D"],z["T"],z["X"]; d=D[T[:,3].astype(int)]
print("the trades added in the second half of December:"); [print(d[i],"reason",V.WHY[int(T[i,4])],"buy %.1f add %.1f sell %.1f"%(T[i,0],T[i,2],T[i,1]),"1-3 %.0f 1-4 %.0f v24 %.0f"%tuple(X[i])) for i in np.flatnonzero(d>"2026-12-15")]
for nm,k in(("since Sep 25 up to 15 Dec 26 (as told before)",(d>="2025-09-01")&(d<="2026-12-15")),("to 29 Dec 26",d>="2025-09-01")):
    t=T[k]; _,off,wd,_=weeks(D,t); U,O=M.table(t,.3); A,H,G=M.run(off,wd,t,U,O,.3,0,1_000_000//64*64,7,False,3); o=M.show(A,H,G); print(nm,len(t),{p:(round(v["mean"]),round(v["ratio"],2),round(v["limit"],3)) for p,v in o.items()})
# weeks with a contract v24 could trade but no trade
n=c=0
for k,a,b in(("a","2017-01-01","2019-12-31"),("b","2020-01-01","2020-12-28"),("c","2020-12-29","2026-12-31")):
    p=P_(ST[k],a,b,-1); f=p.r[90]["fail"]; w=np.array([dt.date.fromisoformat(x).toordinal()//7 for x in p.date])
    for u in np.unique(w): g=f[w==u]; n+=(g!=2).any(); c+=(g!=2).any() and not (g==0).any()
print("weeks with a contract to trade",n,"of them without any trade",c)
