from levels import *
def grp(v,m): return " ".join(f"{n[:9]}:{v[m&x].mean():+6.2f}" for n,x in SETS.items())+f" | all {v[m].mean():+.2f} {boot(v[m],wk[m]):.0f}% | outside {v[m&(G!='seen')].mean():+.2f} {boot(v[m&(G!='seen')],wk[m&(G!='seen')]):.0f}%  n {m.sum()}"
def addp(X,cut,fill="next",sl=None,worst=False):
    a=add(X,fill,cut); m=~np.isnan(a); x=px.copy()
    if worst:
        for i in np.flatnonzero(m&np.isin(why,[0,1,2])): x[i]=l[off[i]+k[i]]
    s=SL if sl is None else np.where(np.isin(G,["BNF","SNX"]),3.3,1.0)*sl
    aa=np.where(m,a,1.); return m,np.where(m,100*rs(aa,x,LOTQ,s)/(aa*LOTQ),0.),a
print("MAIN +20%, to 13:59"); m,z,a=addp(.2,839); print(grp(z,m))
print(" Rs1 slippage       ",grp(addp(.2,839,sl=1.0)[1],m)); print(" stops at worst price",grp(addp(.2,839,worst=True)[1],m))
for X in(.15,.2,.25,.3):
    for cut in(839,869,899): q=addp(X,cut); print(f" +{X:.0%} to {cut//60}:{cut%60:02d}",grp(q[1],q[0]))
print("added lot: outcome by exit"); 
for w,nm in {1:"BE",2:"TRAIL",4:"LATE_TP",5:"REVBRK",6:"SIGBRK",7:"PDH",9:"EOD"}.items():
    s=m&(why==w)
    if s.any(): print("  ",nm,s.sum(),round(z[s].mean(),1))
# placebo: same trades (reached +20% before 13:59), added lot bought at a random minute between the add and the exit, or at a random minute of trades still open at the same time
rng=np.random.default_rng(1); idx=np.flatnonzero(m); M0=z[m].mean(); O0=z[m&(G!='seen')].mean()
al=np.flatnonzero(k>=2); tadd=np.array([held[off[i]:off[i+1]][np.flatnonzero(h[off[i]:off[i+1]]>=e[i]*1.2)[0]]+1 for i in idx])
R=[];Ro=[]
for r in range(400):
    pick=rng.permutation(al)[:len(idx)]; t=rng.permutation(tadd); s=[];w=[]
    for i,tt in zip(pick,t):
        A=off[i]; j=int(tt)
        if j<=k[i] and A+j<off[i+1]: s.append(i); w.append(o[A+j])
    s=np.array(s); w=np.array(w); zz=100*((px[s]-SL[s]-w-SL[s])*LOTQ[s]-chg(w+SL[s],px[s]-SL[s],LOTQ[s]))/(w*LOTQ[s]); R.append(zz.mean()); u=G[s]!="seen"; Ro.append(zz[u].mean())
print(f"placebo (a lot added at the same time of holding, any trade still open): mean {np.mean(R):+.2f}, beats main in {100*np.mean(np.array(R)>=M0):.1f}% ; outside {np.mean(Ro):+.2f}, beats in {100*np.mean(np.array(Ro)>=O0):.1f}%")
y=np.array([x[:4] for x in d]); print("by year:",{Y:(int((m&(y==Y)).sum()),round(z[m&(y==Y)].mean(),2)) for Y in sorted(set(y))}); 
print("calls/puts:",{r:(int((m&(D['ce']==(r=='CE'))).sum()),round(z[m&(D['ce']==(r=='CE'))].mean(),2)) for r in("CE","PE")})
wd=np.array([dt.date.fromisoformat(x).weekday() for x in d]); print("weekday:",{w:(int((m&(wd==w)).sum()),round(z[m&(wd==w)].mean(),2)) for w in range(5)}); print("without best 5/10:",[round(np.sort(z[m])[:-n].mean(),2) for n in(5,10,20)])
