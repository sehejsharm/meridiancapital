"""breakouts of v24's 90-minute channel, 10:15 to 13:59, on real NIFTY minutes; the 5-second path after each minute's close"""
import sys,os,json,re,glob,time,datetime as dt,urllib.request as U,urllib.error as UE; import numpy as np,pandas as pd
from concurrent.futures import ThreadPoolExecutor
S=os.path.dirname(os.path.abspath(__file__))+"/.."; f=json.load(open(S+"/stops/files.json")); B="https://huggingface.co/datasets/deep776/FYERS_NSE_NIFTY50_INDEX/resolve/main/"
def g(x):
    o="p/"+x.split("/")[-2][-15:-7]+"_"+x.split("/")[-1]
    if os.path.exists(o): return o
    old=S+"/stops/"+o
    if os.path.exists(old): return old
    for i in range(12):
        try: d=U.urlopen(B+x,timeout=60).read(); open(o+".t","wb").write(d); os.rename(o+".t",o); return o
        except UE.HTTPError as e:
            if e.code!=429: raise
            time.sleep(8)
    raise SystemExit("gave up")
def load(o):
    x=pd.read_parquet(o); t=pd.to_datetime(x.time,unit="s"); x["d"]=t.dt.strftime("%Y-%m-%d"); x["s"]=t.dt.hour*3600+t.dt.minute*60+t.dt.second; return x.drop_duplicates(["d","s"])
def index(k):
    P=[load(g(x)) for x in f if re.search(r"NIFTY50-INDEX_%s_"%k,x)]; x=pd.concat(P).drop_duplicates(["d","s"]).sort_values(["d","s"]); return {d:q[["s","open","high","low","close"]].to_numpy(float) for d,q in x.groupby("d")}
def events(I1,first_only=False):
    E=[]; ds=sorted(I1); al=np.concatenate([np.c_[np.full(len(I1[d]),i),I1[d][:,[0,4]]] for i,d in enumerate(ds)]); al=al[al[:,1]<55800]
    for i,d in enumerate(ds):
        k=np.flatnonzero(al[:,0]==i); last=-1e9
        for j in k:
            s=al[j,1]
            if j<90 or not 36840<=s<50340: continue                 # minute closing from 10:15:00 to 13:59:00
            c=al[j-90:j,2]; v=al[j,2]; sg=1 if v>c.max() else -1 if v<c.min() else 0
            if sg and s-last>=(1e9 if first_only else 900): E.append((d,s+60,sg,v)); 
            if sg: last=s if not first_only else s
    return E
if __name__=="__main__":
    I1=index("1"); I5=index("5S"); print("days 1m",len(I1),"5s",len(I5),min(I5),max(I5),"5s rows a day",np.median([len(v) for v in I5.values()]))
    import pickle; pickle.dump((I1,I5),open("ix.pkl","wb")); E=events(I1); F=events(I1,True); print("breakouts",len(E),"first of the day",len(F))
    ex=sorted({re.search(r"_(\d{8})_\d+$",x.split("/")[-2]).group(1) for x in f}); print(ex)
    need=set(); K=[]
    for d,s,sg,v in E:
        D=dt.date.fromisoformat(d); c=[e for e in ex if 2<=(dt.datetime.strptime(e,"%Y%m%d").date()-D).days<=6]
        if not c: K.append(None); continue
        k=round(v/50)*50-sg*100; r="CE" if sg>0 else "PE"; m=[x for x in f if x.split("/")[-2][-15:-7]==c[0] and re.search(rf"{k}{r}_5S_",x)]
        K.append(m[0] if m else None); need|=set(m)
    print("with an option",sum(k is not None for k in K),"files",len(need)); pickle.dump((E,K),open("ev.pkl","wb"))
    with ThreadPoolExecutor(3) as P: print(len(list(P.map(g,sorted(need)))),"files ready")
