"""how the lots follow the balance: the tested ladder against '1 lot and 3 more for every 2,00,000'"""
from cut import *
sys.path.insert(0,S+"/ulcer")
from four import plan
@njit(cache=True)
def two(e,ad,x,n0,n1,sl):
    q=65.; b=(e+sl)*n0*q+((ad+sl)*n1*q if ad>0 else 0.); s=max(x-sl,.05)*(n0+(n1 if ad>0 else 0))*q; ex=(b+s)*.0003503; sb=(b+s)*1e-6; br=20.*(3 if ad>0 and n1>0 else 2); return s-b-(br+ex+sb+b*3e-5+s*.0015+.18*(br+ex+sb))
src=open("/lab/cut/cut.py").read(); a=src.index("@njit(parallel=True,cache=True)\ndef years"); b=src.index("@njit(parallel=True,cache=True)\ndef moneys"); exec(src[a:b].replace("int(eq/1e5)","int(eq/1e4)").replace("cache=True","cache=False"))
LV=120
def tab(f): return np.array([f(L*1e4) for L in range(1,LV+1)],np.float32)
def A_(L): t=min(20,max(2,int(2*L+1e-9))); f=max(1,t//4); return f,t-f
def B_(L): n=max(1,int(L/2+1e-9)); return (n,3*n) if L>=2 else (1,2) if L>=1.5 else (1,1)
def C_(L): n=max(1,int(L/2+1e-9)); return n,3*n
def V_(L): return min(10,max(1,int(L+1e-9))),0
NS=300000
for nm,w,sl in(("normal",-1,.3),("bad",0,.9)):
    D,E,X,Y,W,o=paths([(.2,.2,0,0,.2,99),(.18,.18,.5,0,.18,99)],w); off,wd=weeks_(D); T=[]
    for fn,j in((V_,0),(A_,1),(B_,1),(C_,1)): T.append(tab(lambda eq:[two(e,y if fn is not V_ else 0.,x,*fn(eq/1e5),sl) for e,x,y in zip(E,X[j],Y[j])]))
    Q=np.stack(T)
    for pool,q in(("all years",D>""),("since Sep 2025",D>="2025-09-01"),("never tuned",(D<"2021-05-24")|(D>"2026-05-27"))):
        if nm=="bad" and pool!="all years": continue
        o_,g=weeks_(D[q]); O=years(Q[:,:,q],o_,g,NS,7); print(nm,pool)
        for l,z in zip(("v24","tested ladder: 1+3 at 2L, 1+4 at 2.5L, 1+5 at 3L, 2+6 at 4L; 1+2 under 2L, 1+1 under 1.5L","1+3 from 2L to 4L, then 2+6; 1+2 under 2L, 1+1 under 1.5L","1+3 always, 2+6 from 4L, also under 2L"),O.transpose(1,0,2).astype(float)): print(f"   {l:88s} year {z[:,0].mean()/2e3:4.0f}%  fall {z[:,1].mean():6.0f}  p/f {z[:,0].mean()/z[:,1].mean():.2f}  limit {100*z[:,2].mean():4.1f}%  losing {100*(z[:,0]<0).mean():4.1f}%")
