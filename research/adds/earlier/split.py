"""two stops: the first lot keeps its own (its buy price), the added lots get the higher one"""
import sys; sys.argv=["sim.py"]
from sim import *; import ex2
@njit(cache=True)
def pnl2(e,ad,x0,x1,n0,n1,eq,sl):
    q=65.; c=e*q; cap=max(9000.,6000.*max(1,int(eq//1e5)))
    if n0<1 or c>.6*eq or c*.3>cap: return 0.
    n0=min(n0,int(cap//(c*.3)),int(.5*eq//c))
    if n0<1: return 0.
    n1=max(0,min(n1,int(cap//max((ad-e)*q,1e-9)),int((.6*eq-n0*c)//(ad*q)))) if ad>0 and n1>0 else 0
    b=(e+sl)*n0*q+(ad+sl)*n1*q*(n1>0); s=max(x0-sl,.05)*n0*q+(max(x1-sl,.05)*n1*q if n1 else 0.); ex=(b+s)*.0003503; sb=(b+s)*1e-6; br=20.*((3 if x0==x1 else 4) if n1 else 2); return s-b-(br+ex+sb+b*3e-5+s*.0015+.18*(br+ex+sb))
@njit(parallel=True)
def tab2(E,Y,X0,X1,sl):
    U=np.empty((NB,len(E)),np.float32)
    for b in prange(NB):
        eq=(b+.5)/IV; n0,n1,_=plan(2,eq,False)
        for i in range(len(E)): U[b,i]=pnl2(E[i],Y[i],X0[i],X1[i],n0,n1,eq,sl)
    return U
G=[];NMS=[]
for a in(18,19,20):
    for f in(0,25,50,75,100): G.append((a/100,a/100,f/100,0,a/100,99)); NMS.append((a,f))
print("plan (added at, stop of the way to the average) | one stop for all | first lot at its buy price, added lots at the higher stop"); res={}
for p in("all","unseen","sep25","bad"):
    w,sl=(0,.9) if p=="bad" else(-1,.3); D,E,X,Y,W,o=ex2.paths(G,w); k=cut(D,"all" if p=="bad" else p); off,wd=wk(D[k]); Z=weeks_of(len(off)-1,1_000_000,7)
    for g,(a,f) in enumerate(NMS):
        h=NMS.index((a,0)); res[p,a,f]=(line(*years(off,wd,table(2,E[k],Y[g,k],X[g,k],sl),Z)),line(*years(off,wd,tab2(E[k],Y[g,k],X[h,k],X[g,k],sl),Z)))
        if p=="all": res["h",a,f]=(sum(pnl(E[i],Y[g,i],X[g,i],1,3,2e5,sl)[0] for i in range(len(E))),sum(pnl2(E[i],Y[g,i],X[h,i],X[g,i],1,3,2e5,sl) for i in range(len(E))))
for a,f in NMS:
    for u,n in((0,"one stop"),(1,"two stops")): print(f"+{a}% {f:3d}% {n:9s} hist {res['h',a,f][u]:8.0f} "+" | ".join(f"{p} {res[p,a,f][u][0]:7.0f} {res[p,a,f][u][1]:6.0f} {res[p,a,f][u][2]:5.2f} {100*res[p,a,f][u][3]:4.1f}%" for p in("all","unseen","sep25","bad")))
