from base import *
px,why,k=E.sim_all(D,V21); v=rs(e,px,2*LOTQ); p=pct(e,px); print({g:int((G==g).sum()) for g in dict.fromkeys(G)}, min(d), max(d))
R={0:"STOP",1:"BE",2:"TRAIL",4:"LATE_TP",5:"REVBRK",6:"SIGBRK",7:"PDH",9:"EOD"}
for n,m in SETS.items():
    q=v[m]; print(f"{n:15s} n={m.sum():4d} avg Rs(2 lots) {q.mean():7.0f}  avg% {p[m].mean():+5.2f} win {100*(q>0).mean():3.0f}% avgW {q[q>0].mean():6.0f} avgL {q[q<0].mean():6.0f} PF {pf(q):.2f} entry {np.median(e[m]):.0f}")
off=D["off"]; o,h,l,c=D["o"],D["h"],D["l"],D["c"]; hm=D["hmm"]
mfe=np.array([max(h[off[i]:off[i]+max(k[i],0)+1].max()/e[i]-1,0) for i in range(len(e))]); eod=np.array([c[off[i]:off[i+1]][hm[off[i]:off[i+1]]<=909][-1]/e[i]-1 for i in range(len(e))]); fm=np.array([h[off[i]:off[i+1]][hm[off[i]:off[i+1]]<=909].max()/e[i]-1 for i in range(len(e))])
ret=px/e-1
for n,m in list(SETS.items())+[("ALL",G!="")]:
    L=m&(v<0); print(f"{n:15s} cost% {np.mean(100*ret[m])-p[m].mean():.2f} | losers whose best was <5%: {100*np.mean(mfe[L]<.05):.0f}%  5-10: {100*np.mean((mfe[L]>=.05)&(mfe[L]<.1)):.0f}% 10-20: {100*np.mean((mfe[L]>=.1)&(mfe[L]<.2)):.0f}% | hold to 15:09 avg {100*eod[m].mean():+.2f}% | day best avg {100*fm[m].mean():.1f}% kept by v24 {100*ret[m].mean():+.2f}")
    print("     exits:",{R[w]:(int((m&(why==w)).sum()),round(float(100*ret[m&(why==w)].mean()),1),round(float(p[m&(why==w)].sum()/m.sum()),2)) for w in R if (m&(why==w)).any()})
# what early exits (REVBRK, SIGBRK, PDH) gained or lost versus keeping only stop/trail/late tp/15:10
px0,why0,k0=E.sim_all(D,E.default(LTP_MODE=1.0,FL_T=0.0,IV_D=9.0,RB_R=-1.,SIG_K=-1.,PD_K=-1.)); x0=pct(e,px0)
print("\nEach exit removed (change in avg % per trade; minus = that exit helps)")
V=dict(FL_T=0.0,IV_D=9.0,LTP_MODE=1.0)
for nm,kw in(("no far-edge exit",dict(RB_R=-1.)),("no too-far-back exit",dict(SIG_K=-1.)),("no yesterday-level exit",dict(PD_K=-1.)),("none of the three",dict(RB_R=-1.,SIG_K=-1.,PD_K=-1.)),("no late take-profit",dict(LTP_LV=9.)),("no runner lock",dict(RUN_AT=99.)),("no breakeven/trail",dict(BE=99.)),("stop 50%",dict(STOP=.5)),("stop 20%",dict(STOP=.2))):
    x,_,_=E.sim_all(D,E.default(**{**V,**kw})); z=pct(e,x)-p
    print(f"  {nm:26s}"," ".join(f"{n[:9]}:{z[m].mean():+5.2f}" for n,m in SETS.items()),f"| all {z.mean():+5.2f} outside-tuned {z[G!='seen'].mean():+5.2f}")
