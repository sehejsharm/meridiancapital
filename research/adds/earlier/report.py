import numpy as np,sys; from scan import name
z=np.load("normal.npz"); G=z["G"]; s=np.load("scan.npz"); dz=np.load("distinct.npz"); ids,inv=dz["ids"],dz["inv"]; f=np.where(G[:,3]>0,9,G[:,2])
def q(A,B,F,C): return int(np.flatnonzero((abs(G[:,0]-A)<1e-9)&(abs(G[:,1]-B)<1e-9)&(f==F)&(abs(G[:,4]-C)<1e-9))[0])
import os; R={p:np.load(f"sim_{p}_all.npz")["R"] for p in("all_normal","unseen_normal","sep25_normal","all_bad","tuned_normal") if os.path.exists(f"sim_{p}_all.npz")}; b0=q(.2,.2,0,.2); b=inv[b0]+3
for p,r in R.items():
    a=r[3:]; t=r[b]; print(f"\n== {p}: v24 {r[0][:5].round(3)} 1-3 {r[1][:5].round(3)} 1-4 {r[2][:5].round(3)}"); print("  better than today's on profit/fall",(a[:,2]>t[2]).sum(),"of",len(a),"| also more money",((a[:,2]>t[2])&(a[:,0]>t[0])).sum(),"| also fewer years at the limit",((a[:,2]>t[2])&(a[:,0]>t[0])&(a[:,3]<t[3])).sum())
    for nm,v in(("profit/fall",a[:,2]),("profit",a[:,0])):
        for k in np.argsort(-v)[:4]: print(f"   best {nm}: {name(G[ids[k]]):75s} year {a[k,0]:7.0f} fall {a[k,1]:6.0f} ratio {a[k,2]:.2f} limit {100*a[k,3]:.1f}% losing {100*a[k,4]:.0f}%")
if len(R)>=4:
    def row(k): print(f"{name(G[k]):78s}"," | ".join(f"{R[p][inv[k]+3][0]:7.0f} {R[p][inv[k]+3][1]:6.0f} {R[p][inv[k]+3][2]:5.2f} {100*R[p][inv[k]+3][3]:4.1f}%" for p in R))
    print("\nplan: year, fall, ratio, limit for",list(R)); [row(k) for A in range(10,21) for k in(q(A/100,A/100,0,A/100),q(A/100,A/100,.25,A/100),q(A/100,A/100,.5,A/100),q(A/100,A/100,.75,A/100),q(A/100,A/100,1,A/100),q(A/100,A/100,9,A/100))]
    good=np.ones(len(ids),bool)
    for p in("all_normal","unseen_normal","sep25_normal","all_bad"): a=R[p][3:]; t=R[p][b]; good&=(a[:,2]>t[2])&(a[:,3]<t[3])
    print("\nbetter than today's on profit/fall and fewer limit years in all four views:",good.sum()); g=np.flatnonzero(good); sc=np.min([R[p][3:][g,2]/R[p][b][2] for p in("all_normal","unseen_normal","sep25_normal","all_bad")],0); [row(ids[k]) for k in g[np.argsort(-sc)][:14]]
