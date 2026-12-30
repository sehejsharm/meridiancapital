from base import *
off=D["off"]; o,h,l,c=D["o"],D["h"],D["l"],D["c"]; hm,held=D["hmm"],D["held"]
px,why,k=E.sim_all(D,V21); N=len(e); q2=2*LOTQ; b=rs(e,px,q2); bp=pct(e,px)
def add(X,fill="next",cut=870):
    """second buy when the best price reaches +X; sold with the first (same exit price)"""
    a=np.full(N,np.nan)
    for i in range(N):
        A=off[i]; lv=e[i]*(1+X)
        for j in range(max(k[i],0)+1):
            if hm[A+j]>cut: break
            if h[A+j]>=lv:
                if fill=="next":
                    if j+1<=k[i]: a[i]=o[A+j+1]
                else:                                   # touch: filled at the level, even if the exit comes in the same minute
                    a[i]=max(lv,o[A+j])
                break
    return a
def show(nm,v,mask,w=wk):
    r=[]
    for n,m in SETS.items():
        z=v[m&mask]; r.append(f"{n[:9]}:{z.mean():+6.2f}({len(z)})")
    z=v[mask]; u=v[mask&(G!="seen")]
    print(f"  {nm:22s}"," ".join(r),f"| all {z.mean():+5.2f} P>0 {boot(z,w[mask]):3.0f}% | outside {u.mean():+5.2f} {boot(u,w[mask&(G!='seen')]):3.0f}%")
if __name__=="__main__":
    show("base lot",bp,np.ones(N,bool))
    print("The added lot alone: average % of what IT cost, after charges (at the size of one more lot)")
    for f in("next","touch"):
        print(f)
        for X in(.03,.05,.08,.1,.15,.2,.25,.3,.4,.5,.6,.8):
            a=add(X,f); m=~np.isnan(a); z=np.where(m,pct(np.where(m,a,1),px,LOTQ),0); show(f"add at +{X:.0%}",z,m)
