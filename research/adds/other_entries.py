from legs import *
import levels as a2, legs as a4
# the same rule on other entries (NIFTY, seen years only): 60- and 120-minute channel, at the money, four strikes in
for nm in("lb60_off-2","lb120_off-2","lb90_off0","lb90_off-4"):
    X=pickle.load(open(f"{S}/v27/prep/t_{nm}.pkl","rb")); D_=E.pack(X); x,w,kk=E.sim_all(D_,V21); ee=D_["entry"]; n=len(ee); of=D_["off"]; a=np.full(n,np.nan)
    for i in range(n):
        A=of[i]
        for j in range(max(kk[i],0)+1):
            if D_["hmm"][A+j]>839: break
            if D_["h"][A+j]>=ee[i]*1.2:
                if j+1<=kk[i]: a[i]=D_["o"][A+j+1]
                break
    m=~np.isnan(a); u=np.array([dt.date.fromisoformat(t["d"]).toordinal()//7 for t in X]); f=lambda e_,x_,q: 100*((x_-e_-.6)*q-chg(e_,x_,q))/(e_*q)
    b=f(ee,x,130); z=f(a[m],x[m],65); print(f"{nm:14s} v24 rules n {n} {b.mean():+.2f}% | added lot n {m.sum()} {z.mean():+.2f}% chance {boot(z,u[m]):.0f}%")
