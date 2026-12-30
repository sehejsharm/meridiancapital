import sys,os; S_="/lab"; os.environ.setdefault("NUMBA_CACHE_DIR",S_+"/numba_cache"); sys.path[:0]=[S_+"/val"]
import engine as V,numpy as np,pickle
FE=["g","best","slip","held","speed","clock","l3","l5","l10","l20","share10","mv","mvz","n5z","n15z","n20sd","rsi","dayz","dmove","range","dip","worst","sincebest","first10","sinceext","dte","iv","call","lead","ivgain","room"]
def panel(st,a,b,worst=-1,rule=None):
    """every minute of every v24 trade between the buy and v24's own sale: what is known at that minute's close, and the next minute's open"""
    dd=st.days.astype(str); days=np.flatnonzero(st.has&(dd>=a)&(dd<=b)); r=V.run(st,V.cfg(WORST=worst,**(rule or {})),days=days); T=[];Rw=[];Xp=[];tid=[];Mn=[]
    for n in np.flatnonzero(r["fail"]==0):
        d=days[n]; i,xi,c,e,sg=int(r["i"][n]),int(r["xi"][n]),int(r["c"][n]),float(r["entry"][n]),int(r["side"][n]); lo=st.d0[d]; N=st.x[lo:xi+1,3]/100; HL=st.x[lo:xi+1,1 if sg>0 else 2]/100; m=st.m[lo:xi+1]; q=st.p[c][m-555]/100.; k0=i-lo; K=xi-lo; pc=st.x[lo-1,3]/100 if lo else N[0]
        C=q[:,3].copy(); H=q[:,1].copy(); Op=q[:,0].copy(); C[k0]=e; H[k0]=e; last=e
        for j in range(k0,K+1):
            if C[j]<0: C[j]=last; H[j]=last; Op[j]=last
            last=C[j]
        rl=np.r_[0,np.diff(np.log(N))]; t=len(T); T.append((dd[d],e,float(r["exit"][n]),int(r["why"][n]),i,xi,sg,int(r["dte"][n]),float(r["iv"][n]) if "iv" in r else np.nan,K-k0))
        bg=np.maximum.accumulate(H[k0:K+1])/e-1; g=C[k0:K+1]/e-1; ext=np.maximum.accumulate(sg*N[k0:K+1]); w0=np.minimum.accumulate(C[k0:K+1])/e-1; ch=st.x[max(lo,i-90):i,3]/100; edge=ch.max() if sg>0 else ch.min(); dl=None
        lb=0; le=0
        for j in range(k0+1,K):
            u=j-k0; held=u; s=max(rl[max(1,j-90):j+1].std(),1e-6)
            if bg[u]>bg[u-1]+1e-12: lb=u
            if ext[u]>ext[u-1]: le=u
            f=lambda z:(C[j]-(C[j-z] if j-z>=k0 else e))/e
            w=N[max(0,j-19):j+1]; dn=np.diff(N[max(0,j-14):j+1])*sg; up=dn[dn>0].sum(); al=np.abs(dn).sum(); mv=sg*(N[j]-N[k0]); day=N[:j+1]; ds=max(day.std(),1e-6)
            f10=(C[lb+k0]-(C[lb+k0-10] if lb>=10 else e))/e
            Rw.append((g[u],bg[u],bg[u]-g[u],held,g[u]/held,m[j]+1-555,f(3),f(5),f(10),f(20),f10/max(bg[u],.01),mv/N[k0]*1e4,mv/N[k0]/(s*held**.5),sg*(N[j]/N[max(0,j-5)]-1)/(s*5**.5),sg*(N[j]/N[max(0,j-15)]-1)/(s*15**.5),sg*(N[j]-w.mean())/max(w.std(),1e-6),up/al if al>0 else .5,sg*(N[j]-day.mean())/ds,sg*(N[j]/pc-1)*1e4,(day.max()-day.min())/N[j]*1e4,(np.maximum.accumulate(C[k0:j+1])-C[k0:j+1]).max()/e,w0[u],u-lb,C[min(j,k0+10)]/e-1,u-le,T[t][7],T[t][8],float(sg>0),sg*(N[j]-edge)/N[j]*1e4,g[u]*e/mv if mv>5 else 0.,909-m[j]))
            Xp.append((Op[j+1]/1.,C[j])); tid.append(t); Mn.append(m[j])
    return dict(T=T,X=np.array(Rw,np.float32),P=np.array(Xp),tid=np.array(tid),m=np.array(Mn))
if __name__=="__main__":
    from concurrent.futures import ProcessPoolExecutor
    jobs={}
    def add(nm,f,sym,a,b): jobs[nm]=(f,sym,a,b,-1); jobs[nm+"|bad"]=(f,sym,a,b,0)
    add("tuned","stN","NIFTY","2021-05-24","2026-05-27"); add("u2017","st17","NIFTY","2017-01-01","2019-12-31"); add("u2020","st20_NIFTY","NIFTY","2020-01-01","2020-12-28"); add("u2021","stN","NIFTY","2020-12-29","2021-05-23"); add("u2026","stN","NIFTY","2026-05-28","2026-12-31")
    if os.path.exists(S_+"/st20_BANKNIFTY/BANKNIFTY.npz"): add("bank","st20_BANKNIFTY","BANKNIFTY","2017-01-01","2026-12-31")
    def go(k): f,s,a,b,w=jobs[k]; return k,panel(V.Store(S_+"/"+f,s),a,b,w)
    import multiprocessing as mp
    with mp.get_context("fork").Pool(4) as p: o=dict(p.map(go,list(jobs),chunksize=1))
    pickle.dump(o,open("panel.pkl","wb")); 
    for k,v in o.items(): print(k,len(v["T"]),"trades",len(v["X"]),"minutes",v["T"][0][0],v["T"][-1][0],"nan",int(np.isnan(v["X"]).sum()))
