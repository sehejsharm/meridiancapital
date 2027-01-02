from cut import *
z=np.load("scan.npz"); G0=grid(); r=z["yr"]/z["fl"]; top=list(np.argsort(-r)[:7])+[int(np.flatnonzero((G0[:,0]==s)&(G0[:,2]==10)&(G0[:,3]==2)&(G0[:,4]==5)&(G0[:,6]==0))[0]) for s in(.75,)]; pick=[0]+[int(k) for k in top]
res={}
for nm,w,sl in(("normal",-1,.3),("bad",0,.9)):
    G,d,R,A,B=rows(w); off,wd=weeks_(d); Q=np.concatenate([moneys(R,A[pick],B[pick],G[pick],per,sl,12) for per in(1,1.5,2)]); lab=[f"{n} lots: {name(G[k])}" for n in(2,3,4) for k in pick]
    for pool,k in(("all",d>""),("never tuned",(d<"2021-05-24")|(d>"2026-05-27")),("since Sep 2025",d>="2025-09-01")):
        if nm=="bad" and pool!="all": continue
        o,g=weeks_(d[k]); O=years(Q[:,:,k],o,g,300000,7); res[nm+pool]=(O[:,:,0].mean(0)/2e3,O[:,:,0].mean(0)/O[:,:,1].mean(0),100*O[:,:,2].mean(0))
print("profit % a year / profit to fall / limit %:",list(res))
for c,l in enumerate(lab): print(f"{l:92s}"," | ".join(f"{v[0][c]:4.0f}% {v[1][c]:5.2f} {v[2][c]:4.1f}%" for v in res.values()))
