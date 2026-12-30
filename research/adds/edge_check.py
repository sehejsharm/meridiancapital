"""Is the edge real? 1-3 against v24's 2 lots, lots fixed at Rs 2,00,000."""
from plans import *
import levels as a2
L=pickle.load(open("l31.pkl","rb")); rng=np.random.default_rng(5)
wk=lambda o:dt.date.fromisoformat(o["d"]).toordinal()//7
def bs(M,w,nb=20000):
    u,k=np.unique(w,return_inverse=True); s=np.zeros((len(u),M.shape[1])); np.add.at(s,k,M); c=np.bincount(k); g=rng.integers(0,len(u),(nb,len(u))); return s[g].sum(1)/c[g].sum(1)[:,None]
N=[o for o in L if o["sym"]=="N"]; out=[o for o in L if o["set"]!="tuned"]
G_={"All NIFTY":N,"NIFTY tuned":[o for o in N if o["set"]=="tuned"],"NIFTY never tuned":[o for o in N if o["set"]!="tuned"],"NIFTY 4-6 days":[o for o in N if o["dte"]>=4],"BANKNIFTY+SENSEX":[o for o in L if o["sym"]!="N"],"everything never tuned":out,"everything never tuned 4-6 days":[o for o in out if o["dte"]>=4]}
print("1. profit per trade, 90% range, chance above zero (weeks redrawn; same-week trades in other markets kept together)")
for rough in(0,1):
    print(" BAD FILLS" if rough else " NORMAL FILLS")
    for nm,G in G_.items():
        M=np.array([[rupees(o,2,0,rough),rupees(o,1,2,rough),rupees(o,1,0,rough)] for o in G]); M=np.c_[M,M[:,1]-M[:,2],M[:,1]-M[:,0]]; b=bs(M,np.array([wk(o) for o in G])); lo,hi=np.percentile(b,[5,95],0); ch=100*(b>0).mean(0)
        print(f"  {nm:32s} n {len(G):4d} "+" | ".join(f"{t} {M[:,i].mean():5.0f} [{lo[i]:.0f},{hi[i]:.0f}] {ch[i]:.1f}%" for i,t in((0,"v24"),(1,"1-3"),(3,"from added lots"),(4,"1-3 minus v24"))))
print("2. by year, NIFTY: v24 / 1-3 per trade, total"); 
for y in range(2017,2027):
    G=[o for o in N if o["d"][:4]==str(y)]; v=np.array([[rupees(o,2,0),rupees(o,1,2)] for o in G]); print("  ",y,len(G),v.mean(0).round(),v.sum(0).round())
print("3. best trades removed (NIFTY; never tuned NIFTY)")
for nm in("All NIFTY","NIFTY never tuned","everything never tuned"):
    v=np.array([[rupees(o,2,0),rupees(o,1,2)] for o in G_[nm]]); print("  ",nm,{n:[int(np.sort(v[:,j])[:-n].mean()) for j in(0,1)] for n in(5,10,20,30)})
print("4. slippage per side at which the average trade is zero")
import plans as M31
for nm in("All NIFTY","NIFTY never tuned"):
    for a_,b_ in((2,0),(1,2)):
        r=[]
        for s in np.arange(.3,6,.1):
            M31.SLP["N"]=s; r.append(np.mean([rupees(o,a_,b_) for o in G_[nm]]))
        M31.SLP["N"]=.3; r=np.array(r); print("  ",nm,a_,b_,"zero at Rs",round(.3+.1*int(np.argmax(r<0)),1))
print("5. trigger neighbours, 1-3, avg per trade (all NIFTY / NIFTY never tuned)")
tr=[play(S+"/"+f,"NIFTY",a_,b_,X=.2) for f,a_,b_ in(("st17","2017-01-01","2019-12-31"),("st20_NIFTY","2020-01-01","2020-12-28"))]
for X in(.1,.15,.2,.25,.3,.4):
    ad=a2.add(X,"next",839); T=[dict(d=str(B.d[i]),set="tuned" if B.G[i]=="seen" else "unseen",sym="N",e=float(B.e[i]),x=float(a2.px[i]),ad=float(ad[i])) for i in range(len(B.e)) if B.G[i] in("seen","unseenN")]
    for f,a_,b_ in(("st17","2017-01-01","2019-12-31"),("st20_NIFTY","2020-01-01","2020-12-28")): T+=[dict(d=o["d"],set="new",sym="N",e=o["e"],x=o["x"],ad=o["ad"]) for o in play(S+"/"+f,"NIFTY",a_,b_,X=X)]
    v=np.array([rupees(o,1,2) for o in T]); u=np.array([o["set"]!="tuned" for o in T]); print(f"   +{X:.0%}: {v.mean():.0f} / {v[u].mean():.0f} avg loss {v[v<0].mean():.0f}")
print("6. the same extra lots given to random trades instead (same count, bought at the same gain level is impossible, so at the first buy)")
for nm in("All NIFTY","NIFTY never tuned","BANKNIFTY+SENSEX"):
    G=G_[nm]; one=np.array([rupees(o,1,0) for o in G]); th=np.array([rupees(o,3,0,cap=False) for o in G]); has=np.array([o["ad"]==o["ad"] for o in G]); real=np.array([rupees(o,1,2) for o in G]).mean(); r=[]
    for _ in range(20000): m=rng.permutation(has); r.append(np.where(m,th,one).mean())
    print("  ",nm,"1-3",round(real),"random",round(np.mean(r)),"random as good in",round(100*np.mean(np.array(r)>=real),1),"%")
print("7. difference to v24: NIFTY"); v=np.array([[rupees(o,2,0),rupees(o,1,2)] for o in N]); has=np.array([o["ad"]==o["ad"] for o in N])
for nm,m in(("reached +20% in time",has),("did not",~has)): print("  ",nm,m.sum(),v[m].mean(0).round(),"sum",v[m].sum(0).round())
for j,t in((0,"v24"),(1,"1-3")):
    z=v[:,j]; c=np.cumsum(z[np.argsort([o["d"] for o in N])]); print("  ",t,"avg",round(z.mean()),"won",round(100*(z>0).mean()),"avg win",round(z[z>0].mean()),"avg loss",round(z[z<0].mean()),"worst",round(z.min()),"best",round(z.max()),"PF",round(z[z>0].sum()/-z[z<0].sum(),2),"loss over 5000:",int((z<-5000).sum()),"sd",round(z.std()))
z=v[:,1]; u=np.array([rupees(o,1,2) for o in G_["NIFTY never tuned"]]); print("8. trades needed for 95% (one-sided): all",round((1.645*z.std()/z.mean())**2),"never tuned",round((1.645*u.std()/u.mean())**2))
