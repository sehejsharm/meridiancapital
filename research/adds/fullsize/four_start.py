"""4 lots from the first minute against 1 then 4, same trades, same exits"""
import ulcer as U; from ulcer import *
src=open("ulcer.py").read(); a=src.index("@njit(cache=True)\ndef lots"); b=src.index('NMS=["v24"')
# plan 5: 2 lots for every 1,00,000 from the start (4 lots at 2,00,000), no cap on the lots
new=src[a:b].replace("    if k==3:","    if k==5: return 2*max(1,int(eq/1e5)),0,0\n    if k==3:",1).replace("a,m,eq,sl)","a,m,1e9 if k==5 else eq,sl)",1).replace("cache=True","cache=False"); assert "1e9 if k==5" in new; exec(new)
off,wd,T,A,X0,X1,ds=build(-1,.3); n=len(T); K=np.array([0,2,5]); I=[0,3,0]; NM=["v24 (2 lots)","1 then 4","4 lots from the start"]; sl=.3
M=np.array([[day(k,i,2e5,T,A[c],X0[c],X1[c],sl)[0]+day(k,i,2e5,T,A[c],X0[c],X1[c],sl)[2] for i in range(n)] for k,c in zip(K,I)]); lo=np.array([pnl2(t[0],0.,t[1],t[1],4,0,1e9,sl)[1] for t in T]); print("lots",set(lo))
ad=A[3]>0; low=ad&(T[:,1]<A[3]); big=ad&~low&(M[1]>=20000)
for c,nm in enumerate(NM):
    x=M[c]; B=np.cumsum(x); f=(np.maximum.accumulate(np.r_[0,B])[1:]-B).max(); print(f"{nm:24s} total {x.sum():9.0f} avg {x.mean():6.0f} avg loss {x[x<0].mean():7.0f} worst {x.min():7.0f} fall {f:8.0f} profit/fall {x.sum()/f:.2f} | never +20% {x[~ad].mean():6.0f} ({(~ad).sum()}), turned {x[low].mean():6.0f} ({low.sum()}), ran {x[ad&~low&~big].mean():6.0f}, big {x[big].mean():6.0f} | reached +20% all {x[ad].mean():6.0f} | per 100: {[round(x[q].sum()/n*100) for q in(~ad,low,ad&~low&~big,big)]}")
c=[0,3,0]; R=sims(K,off,wd,T,A[c],X0[c],X1[c],1000000,7,sl)
for c,nm in enumerate(NM): z=R[:,c].astype(float); print(f"{nm:24s} year {z[:,0].mean():8.0f} fall {z[:,1].mean():7.0f} ratio {z[:,0].mean()/z[:,1].mean():.2f} limit {100*z[:,2].mean():.1f}% losing {100*(z[:,0]<0).mean():.1f}%")
def leg(e,x,q): return pnl2(e,0.,x,x,q,0,1e9,0.)[0]
print("the owner's example at 200 a unit: 1 then 4",round(pnl2(200.,240.,220.,220.,1,3,1e9,0.)[0]),"4 lots",round(leg(200.,220.,4)))
