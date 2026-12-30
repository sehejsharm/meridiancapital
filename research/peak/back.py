from rules import *; from numba import njit
@njit(cache=True)
def cyc(start,end,best,slip,g,P0,C,e,x,G,D,mxn,buf):
    """legs of one lot: (sum of sales - buys per unit, turnover buy, turnover sell, orders)"""
    n=len(start); o=np.zeros((n,4))
    for t in range(n):
        inn=True; buy=e[t]; ref=0.; k=0; b=e[t]; s=0.; od=1; top=0.
        for r in range(start[t],end[t]):
            top=max(top,best[r])
            if inn:
                if top>=G and top-g[r]>=D and k<mxn: s+=P0[r]; od+=1; inn=False; k+=1; ref=top
            elif g[r]>ref+buf: b+=P0[r]; od+=1; inn=True; top=max(ref,g[r])
        if inn: s+=x[t]; od+=1
        o[t,0]=s-b; o[t,1]=b; o[t,2]=s; o[t,3]=od
    return o
def rup(s,o): q=s.lot; sl=s.slip; b=o[:,1]*q+sl*q*np.ceil(o[:,3]/2); z=o[:,2]*q-sl*q*np.floor(o[:,3]/2); ex=(b+z)*.0003503; sb=(b+z)*1e-6; br=20*o[:,3]; return z-b-(br+ex+sb+b*3e-5+z*.0015+.18*(br+ex+sb))
def go(s,G,D,N,B): return rup(s,cyc(s.start,np.r_[s.start[1:],len(s.X)],s.f["best"].astype(float),s.f["slip"].astype(float),s.f["g"].astype(float),s.P[:,0],s.P[:,1],s.e,s.x,G,D,N,B))
if __name__=="__main__":
    tu=Set(["tuned"]); un=Set(["u2017","u2020","u2021","u2026"]); keep=un.d<"2026-10-14"; print("no-sale check",abs(go(tu,9,.1,1,0)-tu.base).max()); L=[]
    for G,D,N,B in itertools.product((.2,.25,.3,.4,.5),(.02,.03,.05,.075,.1,.15),(1,3,9),(0,.02)): a=go(tu,G,D,N,B)-tu.base; b=go(un,G,D,N,B)-un.base; L.append((G,D,N,B,a.sum(),b.sum(),b[keep].sum(),100*(wb(a,tu.wk,2000,np.random.default_rng(1))>0).mean()))
    L=np.array(L); print("buy back: settings",len(L),"better on tuned",(L[:,4]>0).sum(),"better on unseen",(L[:,5]>0).sum()); print("best five on tuned (gain, slip, times, buffer | tuned, unseen, without the idea's days, chance)"); print(np.round(L[np.argsort(-L[:,4])[:5]],3)); print("best three on unseen"); print(np.round(L[np.argsort(-L[:,5])[:3]],3)); np.save("back.npy",L)
