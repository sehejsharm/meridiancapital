"""the ulcer index a second time: plain Python, a balance for each of the year's 250 sessions"""
import random,statistics as st,datetime as dt,sys; import numpy as np; S="/lab"
src=open(S+"/full/check.py").read(); a=src.index("def cost("); b=src.index('for nm in("1 then 3"'); exec(src[a:b])
z=np.load(S+"/full/normal.npz"); D,T=list(z["D"]),z["T"]; y=np.load(S+"/early/normal.npz"); G=y["G"]; g=int(np.flatnonzero((abs(G[:,0]-.18)<1e-9)&(abs(G[:,1]-.18)<1e-9)&(G[:,2]==.5)&(abs(G[:,4]-.18)<1e-9))[0]); W={}
for i,t in enumerate(T): d=dt.date.fromisoformat(D[int(t[3])]); W.setdefault(d.toordinal()//7,[]).append((-1 if d.weekday()==6 else d.weekday(),t,(t[0],float(y["X"][g,i]),float(y["Y"][g,i]))))
W=list(W.values()); R=random.Random(11); Z={k:[] for k in("v24","1 then 3","1 then 4","new")}
for _ in range(int(sys.argv[1])):
    P={}; Y=[]
    for i in range(50):
        j=R.randrange(len(W))
        if j not in P: P[j]=R.randrange(len(W))
        Y.append(W[P[j]])
    for nm in Z:
        bal=2e5; B=[]; bad=0; sit=-1; stop=False; top=2e5; weeks=[]
        for i,wk in enumerate(Y):
            by={wd:(t,n) for wd,t,n in wk}; lost=0
            for wd in range(-1,6):
                if wd in by and not stop and lost>-25000 and 5*i+wd!=sit:
                    t=by[wd][1] if nm=="new" else by[wd][0]; v=trade(t[0],t[1],t[2],*size("1 then 4" if nm=="new" else nm,bal),bal)
                    if v is not None:
                        bal+=v; lost+=v; bad=bad+1 if v<0 else 0
                        if bad==4: sit=5*i+wd+1; bad=0
                        top=max(top,bal); stop=bal<=.7*top
                if 0<=wd<5 or wd in by: B.append(bal)
            weeks.append(lost)
        q=np.array(B); p=np.maximum(np.maximum.accumulate(q),2e5); Z[nm].append((float(np.sqrt(((100*(1-q/p))**2).mean())),st.fmean(weeks)/st.pstdev(weeks)*50**.5))
for k,v in Z.items(): v=np.array(v); print(k,"ulcer %.2f (+-%.2f) sharpe %.2f"%(v[:,0].mean(),v[:,0].std()/len(v)**.5,v[:,1].mean()))
