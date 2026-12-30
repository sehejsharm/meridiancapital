from rules import *
A=Set(["tuned","u2017","u2020","u2021","u2026"]); Q=[("B",dict(G=.25,D=.10,T=135)),("B",dict(G=.2,D=.10,T=135)),("B",dict(G=.25,D=.075,T=135))]
R=fam(); FR=[A.fire(mask(A,*q)) for q in R]; DD=np.array([A.net(f)-A.base for f in FR]); era=A.d>="2025-09-01"; far=A.dte>=4; live=A.d>="2026-10-14"
P=[("since Sept 2025",era),("  of it, up to 13 Oct 2026",era&~live),("  of it, the days the idea came from",live),("before, contracts with 4-6 days left",~era&far),("before, 2-3 days left",~era&~far)]
P+=[(f"  4-6 days left, {y}",~era&far&(np.char.startswith(A.d,y))) for y in("2017","2018","2019","2020","2021","2022","2023","2024","2025")]
for q in Q:
    j=R.index(next(r for r in R if r[0][0]=="B" and r[1]==q[1])); print(R[j]); 
    for nm,k in P: d=DD[j][k]; h=d[np.abs(d)>1]; print(f"   {nm:40s} trades {k.sum():4d} acted {len(h):3d} right {100*(h>0).mean() if len(h) else 0:3.0f}% one lot {d.sum():+8.0f} chance better {100*(wb(d,np.unique(A.wk[k],return_inverse=True)[1],4000,np.random.default_rng(1))>0).mean() if len(h) else 0:3.0f}%")
k=~era&far; print("before Sept 2025 with 4-6 days left: rules better than v24",int((DD[:,k].sum(1)>0).sum()),"of 296 | since Sept 2025",int((DD[:,era].sum(1)>0).sum()),"| both",int(((DD[:,k].sum(1)>0)&(DD[:,era].sum(1)>0)).sum())); b=np.argsort(-DD[:,k].sum(1))[:5]; print("best five there and what they did since:",[(R[i][0],R[i][1],round(DD[i,k].sum()),round(DD[i,era].sum())) for i in b])
