"""did each plan also beat v24 on the same kind of contract (4 to 6 days left) before September 2025?"""
from era296 import *
from judge1 import parts
P=[p for _,p in parts()]+[Part(N0,"2021-05-24","2026-05-27")]; off,wd,T,wk,ds=rows(P,4); d=np.array(ds); k=d<"2025-09-01"; X=np.zeros((len(T),4))
for i in range(len(T)):
    for j in range(4): a,m,b=plan8(j,2e5,False); X[i,j]=(pnl(T[i,0],T[i,8],T[i,1],a,m,2e5,.3)[0] if T[i,0]>0 else 0)+(pnl(T[i,2],0.,T[i,3],b,0,2e5,.3)[0] if T[i,2]>0 and b else 0)
u,kk=np.unique(wk[k],return_inverse=True); w=np.stack([np.bincount(kk,X[k,j]) for j in range(4)]); I=np.random.default_rng(2).integers(0,len(u),(20000,len(u))); B=w[:,I].sum(2)
for j in range(4): print(f"before Sept 2025, 4-6 days left: {PL[j]:10s} days {k.sum()} avg {X[k,j][X[k,j]!=0].mean():5.0f} total {X[k,j].sum():7.0f} better than v24 {100*(B[j]>B[0]).mean():3.0f}%")
