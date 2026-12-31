"""many trades to time the exits on: every 15 minutes from 10:15 to 13:45, both sides, every contract on file 2 to 6 days from expiry whose strike is 0 to 200 points in the money"""
import pickle,glob,re,os,numpy as np,datetime as dt; from ev import load
from concurrent.futures import ThreadPoolExecutor
I1,I5=pickle.load(open("ix.pkl","rb")); P=[];Ev=[]; n=0
def one(f):
    b=os.path.basename(f); m=re.match(r"(\d{8})_.*?(\d{5})(CE|PE)_5S_",b); x=load(f); return m,{d:q[["s","open","high","low","close"]].to_numpy(float) for d,q in x.groupby("d")}
fs=sorted({os.path.basename(f):f for f in glob.glob("p/*_5S_*")+glob.glob("../stops/p/*_5S_*") if "INDEX" not in f}.values())
with ThreadPoolExecutor(4) as T: R=list(T.map(one,fs))
off=0; days=sorted(I1)
for m,O in R:
    ex=dt.datetime.strptime(m[1],"%Y%m%d").date(); K=int(m[2]); sg=1 if m[3]=="CE" else -1
    for d,q in O.items():
        q=q[(q[:,0]>=33300)&(q[:,0]<54605)]; dte=(ex-dt.date.fromisoformat(d)).days
        if d not in I1 or not 2<=dte<=6 or len(q)<3000: continue
        i1=I1[d]; hit=[]
        for s in range(36900,49501,900):
            j=np.searchsorted(i1[:,0],s)-1; v=i1[j,4]; itm=sg*(v-K); k=np.searchsorted(q[:,0],s+5)
            if 0<=itm<=200 and k<len(q)-200 and q[k,0]<=s+15: hit.append((off+k,off+len(q),dte,itm,days.index(d)))
        if hit: P.append(q); Ev+=hit; off+=len(q)
np.savez("many.npz",P=np.concatenate(P),E=np.array(Ev)); print("files",len(R),"trades",len(Ev),"days",len({e[4] for e in Ev}))
