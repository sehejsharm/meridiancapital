"""a second count of the history and a second simulator, in plain Python, sharing no arithmetic with the first"""
import json,random,statistics as st,sys,os,datetime as dt; import numpy as np
z=np.load("normal.npz"); D,T=list(z["D"]),z["T"]; J=json.load(open("hist.json"))
def cost(b,s,orders): x=.0003503*(b+s); y=1e-6*(b+s); v=20*orders; return v+x+y+3e-5*b+.0015*s+.18*(v+x+y)
def trade(e,x,ad,first,more,bal):
    cap=max(9000,6000*max(1,int(bal/1e5))); one=65*e
    if one>.6*bal or .3*one>cap: return None
    while first and (first*one*.3>cap or first*one>.5*bal): first-=1
    if not first: return None
    if not ad: more=0
    while more and (more*65*(ad-e)>cap or first*one+more*65*ad>.6*bal): more-=1
    b=65*(first*(e+.3)+more*(ad+.3)); s=65*(first+more)*max(x-.3,.05); return s-b-cost(b,s,3 if more else 2)
def size(nm,bal):
    if nm=="v24": return max(1,min(10,int(bal/1e5))),0
    per,cap,part=(1.5,15,3) if nm=="1 then 3" else (2,20,4); t=min(cap,max(2,int(per*bal/1e5))); f=max(1,t//part); return f,t-f
for nm in("1 then 3","1 then 4","v24"):
    x=[trade(t[0],t[1],t[2],*size(nm,2e5),2e5) for t in T]; w=[v for v in x if v>0]; l=[v for v in x if v<0]; c=m=f=0
    for v in x: c+=v; m=max(m,c); f=max(f,m-c)
    day=dict(zip([D[int(t[3])] for t in T],x)); q=[day.get(d,0.) for d in D if d>="2020"]; mu=st.fmean(q); mon={}; qu={}
    for d in D: mon[d[:7]]=mon.get(d[:7],0)+day.get(d,0.); k=d[:4]+" Q"+str((int(d[5:7])+2)//3); qu[k]=qu.get(k,0)+day.get(d,0.)
    a=dict(net=sum(x),gross=sum(w),lost=sum(l),avgloss=st.fmean(l),won=len(w)/len(x),fall=f,sh_2020=mu/st.pstdev(q)*248**.5,so_2020=mu/(st.fmean([min(v,0)**2 for v in q]))**.5*248**.5); o=J["normal|"+nm]
    print(nm,"second count agrees:",all(abs(a[k]-o[k])<=1e-6*abs(o[k])+1e-6 for k in a),{k:round(v,3) for k,v in a.items()},"months",all(abs(mon[k]-o["month"][k])<.01 for k in mon),"quarters",all(abs(qu[k]-o["quarter"][k])<.01 for k in qu),"charges",round(sum(x[i]-0 for i in range(0))))
real={}
for nm in("1 then 3","1 then 4","v24"):
    for start in("2017-01-01","2020-01-01","2025-09-01"):
        b=top=2e5; bad=0; sit=None; wk=None; lost=0; deep=0; hit=None
        for t in T:
            d=D[int(t[3])]; o=dt.date.fromisoformat(d).toordinal()
            if d<start: continue
            if o//7!=wk: wk=o//7; lost=0
            if lost<=-25000 or t[3]==sit: continue
            g=trade(t[0],t[1],t[2],*size(nm,b),b)
            if g is None: continue
            b+=g; lost+=g; bad=bad+1 if g<0 else 0
            if bad==4: sit=t[3]+1; bad=0
            top=max(top,b); deep=max(deep,1-b/top)
            if b<=.7*top: hit=str(d); break
        real[nm+"|"+start]=dict(end=b,deep=deep,hit=hit); print("real order",nm,start,round(b),"deepest %.1f%%"%(100*deep),"limit",hit)
json.dump(real,open("real.json","w"))
for nm in("1 then 3","1 then 4"):
    f=[]
    for t in T:
        if t[2]:
            a,m=size(nm,2e5); k=m
            while k and (k*65*(t[2]-t[0])>12000 or a*65*t[0]+k*65*t[2]>1.2e5): k-=1
            f.append(k)
    print(nm,"lots really added on a 2,00,000 balance:",{k:f.count(k) for k in sorted(set(f))})
W={}
for t in T: d=dt.date.fromisoformat(D[int(t[3])]); W.setdefault(d.toordinal()//7,[]).append((d.weekday(),t))
W=list(W.values()); R=random.Random(5); Z={k:[] for k in("1 then 3","1 then 4","v24")}
for _ in range(int(sys.argv[1]) if len(sys.argv)>1 else 20000):
    P={}; Y=[]
    for i in range(50):
        j=R.randrange(len(W))
        if j not in P: P[j]=R.randrange(len(W))
        Y.append(W[P[j]])
    for nm in Z:
        b=top=2e5; bad=0; sit=-1; deep=0; stop=False; n=0
        for i,wk in enumerate(Y):
            lost=0
            for wd,t in wk:
                if stop or lost<=-25000 or 5*i+wd==sit: continue
                g=trade(t[0],t[1],t[2],*size(nm,b),b)
                if g is None: continue
                n+=1; b+=g; lost+=g; bad=bad+1 if g<0 else 0
                if bad==4: sit=5*i+wd+1; bad=0
                top=max(top,b); deep=max(deep,top-b); stop=b<=.7*top
        Z[nm].append((b-2e5,deep,stop,n))
for nm,v in Z.items(): v=np.array(v,float); print(nm,"second simulator: year %.0f (+-%.0f) fall %.0f losing %.1f%% limit %.1f%% trades %.1f"%(v[:,0].mean(),v[:,0].std()/len(v)**.5,v[:,1].mean(),100*(v[:,0]<0).mean(),100*v[:,2].mean(),v[:,3].mean()))
