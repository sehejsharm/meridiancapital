import random; from montecarlo import *
nm,G,rough=ST[1]; G=sorted(G,key=lambda o:o["d"]); W={}
for o in G: W.setdefault(dt.date.fromisoformat(o["d"]).toordinal()//7,[]).append((dt.date.fromisoformat(o["d"]).weekday(),[None if q and o["vix"]<=12 else rupees(o,a,b,rough) for n,a,b,q in P]))
W=list(W.values()); R=random.Random(5); M=12000; ks=(0,2,7,9); res={k:[] for k in ks}
for s in range(M):
    pool_=[R.choice(W) for _ in W]; yr=[R.choice(pool_) for _ in range(50)]
    for k in ks:
        bal=top=200000; streak=0; rest=None; worst=0; n=0
        for w,week in enumerate(yr):
            wl=0
            for wd_,v in week:
                if v[k] is None or wl<=-25000 or rest==(w*5+wd_): continue
                bal+=v[k]; wl+=v[k]; n+=1; streak=streak+1 if v[k]<0 else 0
                if streak==4: rest=w*5+wd_+1; streak=0
                top=max(top,bal); worst=max(worst,1-bal/top)
                if worst>=.3: break
            if worst>=.3: break
        res[k].append((bal-200000,worst>=.3,n))
j=json.load(open("mc_7.json"))[1]["rows"]
for k in ks:
    a=np.array(res[k],float); print(P[k][0],P[k][3],"second simulator: mean",round(a[:,0].mean()),"halt",round(100*a[:,1].mean(),1),"losing",round(100*(a[:,0]<0).mean(),1),"n",round(a[:,2].mean(),1),"| main:",round(j[k]["mean"]),round(100*j[k]["halt"],1),round(100*j[k]["lose"],1),round(j[k]["trades"],1))
