import sys,os; S="/lab"; sys.path.insert(0,S+"/val")
import engine as V, numpy as np, csv, bisect, datetime as dt, pickle
def chg(e,x,q,stt=.0015,orders=2):
    b,s=e*q,x*q; ex=(b+s)*.0003503; sb=(b+s)*1e-6; br=20*orders; return br+ex+sb+b*3e-5+s*stt+.18*(br+ex+sb)
R={r["d"]:float(r["vix_close"]) for r in csv.DictReader(open(S+"/export/data/nifty_daily_vix.csv")) if r["vix_close"] not in("","nan")}; DS=sorted(R)
def vix(d): i=bisect.bisect_left(DS,d); return R[DS[i-1]] if i else np.nan
def play(fold,sym,a,b,X=.2,cut=839):
    s=V.Store(fold,sym); D=np.flatnonzero(s.has&(s.days>=a)&(s.days<=b)); r=V.run(s,days=D); out=[]
    q0,sl=(65,.3) if sym=="NIFTY" else (15,1.0)
    for g in np.flatnonzero(r["fail"]==0):
        i,xi,c,e,x=int(r["i"][g]),int(r["xi"][g]),int(r["c"][g]),float(r["entry"][g]),float(r["exit"][g]); ad=np.nan
        sig=r["why"][g] in(4,5,6); last=xi-1 if sig else xi        # an index exit sells at the open of row xi: the decision was the minute before
        for j in range(i+1,last+1):
            if s.m[j]>cut: break
            p=s.p[c,s.m[j]-555]
            if p[3]>=0 and p[1]>=100*e*(1+X):
                n=j+1
                while n<=last and s.p[c,s.m[n]-555,3]<0: n+=1
                if n<=last: ad=s.p[c,s.m[n]-555,0]/100
                break
        d=str(s.days[r["day"][g]]); out.append(dict(d=d,sym=sym,e=e,x=x,ad=ad,why=V.WHY[r["why"][g]],vix=vix(d),q=q0,sl=sl,dte=int(r["dte"][g]),side=int(r["side"][g]),hm=int(s.m[i]),peak=float(r["peak"][g])))
    return out
def lot(o,L0,L1):
    e,x,a,q,sl=o["e"],o["x"],o["ad"],o["q"],o["sl"]; h=a==a and L1>0; b=(e+sl)*L0*q+((a+sl)*L1*q if h else 0); Q=q*(L0+(L1 if h else 0)); s=max(x-sl,.05)*Q; ex=(b+s)*.0003503; sb=(b+s)*1e-6; br=20*(3 if h else 2); return s-b-(br+ex+sb+b*3e-5+s*.0015+.18*(br+ex+sb))
def added(o): return 100*((o["x"]-o["ad"]-2*o["sl"])*o["q"]-chg(o["ad"]+o["sl"],o["x"]-o["sl"],o["q"]))/(o["ad"]*o["q"])
def boot(v,d,nb=20000):
    w=np.array([dt.date.fromisoformat(z).toordinal()//7 for z in d]); u,k=np.unique(w,return_inverse=True); s,c=np.bincount(k,v),np.bincount(k); g=np.random.default_rng(1).integers(0,len(s),(nb,len(s))); return 100*((s[g].sum(1)/np.maximum(1,c[g].sum(1)))>0).mean()
