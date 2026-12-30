"""All real trades of v24's rules: seen NIFTY, unseen NIFTY, BANKNIFTY, SENSEX. Exits = v24 (engine, live late take-profit)."""
import sys,os,pickle; S="/lab"; sys.path.insert(0,S+"/deep")
from core import *
def other(m):
    T=pickle.load(open(f"{S}/lab_{m}/trades_all.pkl","rb")); L=pickle.load(open(f"{S}/lab_{m}/v20_pdlevels.pkl","rb"))
    for t in T: t["_pdl"]=L.get(t["d"])
    return sorted(T,key=lambda t:t["d"])
C=S+"/x30/all.pkl"
def load():
    if os.path.exists(C): return pickle.load(open(C,"rb"))
    out=[]
    for g,T in(("seen",trades("lab")),("unseenN",trades("before")+trades("after")),("BNF",other("BANKNIFTY")),("SNX",other("SENSEX"))):
        import v20; L=v20.pd_levels()
        for t in T:
            t["g"]=g
            if g=="seen": t["_pdl"]=L.get(t["d"])
            out.append(t)
    pickle.dump(out,open(C,"wb")); return out
T=load(); D=E.pack(T); G=np.array([t["g"] for t in T]); d=np.array([t["d"] for t in T])
wk=np.array([dt.date.fromisoformat(x).toordinal()//7 for x in d]); e=D["entry"]
LOTQ=np.where(G=="BNF",15,np.where(G=="SNX",20,65)); SL=np.where(np.isin(G,["BNF","SNX"]),1.0,.3)
SETS={"seen 21-Mar24":(G=="seen")&(d<"2024-03-22"),"seen Mar24-26":(G=="seen")&(d>="2024-03-22"),"unseen NIFTY":G=="unseenN","BANKNIFTY":G=="BNF","SENSEX":G=="SNX"}
def rs(e_,x,q,sl=None,stt=.0015):
    sl=SL if sl is None else sl; ee,xx=e_+sl,np.maximum(x-sl,.05); return (xx-ee)*q-chg(ee,xx,q,stt)
def pct(e_,x,q=None): q=2*LOTQ if q is None else q; return 100*rs(e_,x,q)/(e_*q)
def boot(v,w,nb=4000,seed=3):
    u,k=np.unique(w,return_inverse=True); s,c=np.bincount(k,v),np.bincount(k); g=np.random.default_rng(seed).integers(0,len(s),(nb,len(s))); m=s[g].sum(1)/c[g].sum(1); return 100*(m>0).mean()
