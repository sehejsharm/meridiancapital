from plans import *; import random
L=pickle.load(open("l31.pkl","rb")); N=sorted((o for o in L if o["sym"]=="N"),key=lambda o:o["d"])
def pnl(rule,bal,o):
    lad=max(1,int(bal/100000)); cap=max(9000,6000*lad); c=o["e"]*65
    if c>.6*bal or .3*c>cap: return None
    if rule=="v24": first,more=min(lad,10),0
    else: first,more=(1,1) if bal<2e5 else (1,2) if bal<2.5e5 else (1,3) if bal<4e5 else (2,4) if bal<5e5 else (2,6)
    while first and (first*c*.3>cap or first*c>.5*bal): first-=1
    if not first: return None
    if o["ad"]!=o["ad"]: more=0
    while more and ((o["ad"]-o["e"])*65*more>cap or first*c+more*o["ad"]*65>.6*bal): more-=1
    buy=(o["e"]+.3)*first*65+(o["ad"]+.3)*more*65 if more else (o["e"]+.3)*first*65; sell=max(o["x"]-.3,.05)*(first+more)*65
    ex=.0003503*(buy+sell); sb=1e-6*(buy+sell); br=20*(3 if more else 2); return sell-buy-br-ex-sb-3e-5*buy-.0015*sell-.18*(br+ex+sb)
def life(rule,weeks,start=200000.):
    bal=top=start; bad=0; sit=None; n=0; worst=0
    for w,wk in enumerate(weeks):
        lost=0
        for day,o in wk:
            if lost<=-25000 or sit==5*w+day: continue
            r=pnl(rule,bal,o)
            if r is None: continue
            bal+=r; lost+=r; n+=1; bad=bad+1 if r<0 else 0
            if bad==4: sit=5*w+day+1; bad=0
            top=max(top,bal); worst=max(worst,1-bal/top)
            if worst>=.3: return bal-start,1,worst,n
    return bal-start,0,worst,n
def weeks(G):
    W={}
    for o in G: q=dt.date.fromisoformat(o["d"]); W.setdefault(q.toordinal()//7,[]).append((q.weekday(),o))
    return [W[k] for k in sorted(W)]
print("second simulator, all NIFTY, 1 year"); W=weeks(N); R=random.Random(3); res={"v24":[],"full":[]}
for s in range(10000):
    P=[R.choice(W) for _ in W]; y=[R.choice(P) for _ in range(50)]
    for r in res: res[r].append(life(r,y))
for r,z in res.items(): z=np.array(z); print("  ",r,"mean",round(z[:,0].mean()),"median",round(np.median(z[:,0])),"lose",round(100*(z[:,0]<0).mean(),1),"halt",round(100*z[:,1].mean(),1))
print("real order, each calendar year from Rs 2,00,000 (NIFTY): profit / worst fall % / halted")
for y in range(2020,2027):
    G=[o for o in N if o["d"][:4]==str(y)]; print("  ",y,len(G),*[f"{r}: {a:.0f} / {100*f:.0f}% / {'HALT' if h else '-'}" for r in("v24","full") for a,h,f,n in[life(r,weeks(G))]])
for y0 in("2017","2021"):
    G=[o for o in N if o["d"][:4]>=y0]; print("  straight through from",y0,*[f"{r}: {a:.0f} / worst fall {100*f:.0f}% / halted {h} after {n} trades of {len(G)}" for r in("v24","full") for a,h,f,n in[life(r,weeks(G))]])
