"""same test with lots that follow the balance in steps of 10,000, straight lots against 1 then 4 at several sizes"""
from cut import *
sys.path.insert(0,S+"/ulcer")
from four import plan
@njit(cache=True)
def two(e,ad,x,n0,n1,sl):
    q=65.; b=(e+sl)*n0*q+((ad+sl)*n1*q if ad>0 else 0.); s=max(x-sl,.05)*(n0+(n1 if ad>0 else 0))*q; ex=(b+s)*.0003503; sb=(b+s)*1e-6; br=20.*(3 if ad>0 and n1>0 else 2); return s-b-(br+ex+sb+b*3e-5+s*.0015+.18*(br+ex+sb))
src=open("cut.py").read(); a=src.index("@njit(parallel=True,cache=True)\ndef years"); b=src.index("@njit(parallel=True,cache=True)\ndef moneys"); exec(src[a:b].replace("int(eq/1e5)","int(eq/1e4)").replace("cache=True","cache=False"))
LV=120
def tab(f): return np.array([f(L*1e4) for L in range(1,LV+1)],np.float32)
out={}
for nm,w,sl in(("normal",-1,.3),("bad",0,.9)):
    G,d,R,A,B=rows(w); D,E,X,Y,W,o=paths([(.2,.2,0,0,.2,99),(.18,.18,.5,0,.18,99)],w); assert (D==d).all() and np.allclose(E,R[:,3]) and np.allclose(X[0],R[:,5]); off,wd=weeks_(d); z=np.zeros(len(d)); k=int(np.flatnonzero((G[:,0]==.5)&(G[:,2]==20)&(G[:,3]==2)&(G[:,4]==0)&(G[:,6]==1))[0])
    T=[]; lab=[]
    for p in(1,1.25,1.5,1.75,2): lab.append(f"{2*p:g} lots from the start"); T.append(tab(lambda eq:[two(e,0.,x,max(1,int(p*eq/1e5+1e-9)),0,sl) for e,x in zip(E,R[:,5])]))
    for j,t in((0,"1 then 4, +20%"),(1,"1 then 4, +18% half way")):
        for m in(1,1.5,2):
            def f(eq,m=m,j=j):
                n=max(1,int(m*eq/2e5+1e-9)); n1=max(1,int(4*m*eq/2e5+1e-9))-n; return [two(e,y,x,n,n1,sl) for e,x,y in zip(E,X[j],Y[j])]
            lab.append(f"{t}, size x{m:g}, no cap"); T.append(tab(f))
    lab.append("4 lots, sell 2 at 20 min if under, buy back"); 
    def f(eq): n=max(1,int(2*eq/1e5+1e-9)); return [money(R[t,3],R[t,5],A[k,t],B[k,t],n,max(1,n//2),sl) for t in range(len(R))]
    T.append(tab(f)); Q=np.stack(T)
    for pool,q in(("all",d>""),("never",(d<"2021-05-24")|(d>"2026-05-27")),("sep25",d>="2025-09-01")):
        if nm=="bad" and pool!="all": continue
        o_,g=weeks_(d[q]); O=years(Q[:,:,q],o_,g,300000,7); out[nm+pool]=(O[:,:,0].mean(0)/2e3,O[:,:,0].mean(0)/O[:,:,1].mean(0),100*O[:,:,2].mean(0))
    if nm=="normal": H=100*Q[:,19].astype(float).sum(1)/2e5/YR; c=np.cumsum(Q[:,19].astype(float),1); F=(np.maximum.accumulate(np.maximum(c,0),1)-c).max(1); pf=Q[:,19].astype(float).sum(1)/F
print("history % a year, profit/fall | then simulated % a year, profit to fall, limit:",list(out))
for c,l in enumerate(lab): print(f"{l:46s} {H[c]:4.0f}% {pf[c]:5.2f} | "+" | ".join(f"{v[0][c]:4.0f}% {v[1][c]:5.2f} {v[2][c]:5.1f}%" for v in out.values()))
