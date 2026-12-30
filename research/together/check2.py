from mcf import *
def money(e,x,n,bal,sl):
    lad=max(1,int(bal/1e5)); cap=max(9000,6000*lad); one=65*e
    if n<1 or one>.6*bal or .3*one>cap: return None
    while n and (n*one*.3>cap or n*one>.5*bal): n-=1
    return float(V.net(e,x,sl,65*n)) if n else None
def life(plan,weeks_,sl,start=2e5):
    bal=top=start; bad=0; sit=None; worst=0; tr=0
    for w,wk_ in enumerate(weeks_):
        lost=0
        for day,r in wk_:
            if lost<=-25000 or sit==5*w+day: continue
            L=max(1,int(bal//1e5)); todo=[]
            if r[0]>0 and not(plan and r[6]>0): 
                g=money(r[0],r[1],min(L,10),bal,sl)
                if g is not None: todo.append((r[4],0,g))
            if plan and r[2]>0:
                g=money(r[2],r[3],max(1,int(bal//2e5)),bal,sl); early=[q for q in todo if q[0]<=r[5] and q[2]<=-12000]
                if g is not None and not early: todo.append((r[7],1,g))
            for _,_,g in sorted(todo):
                bal+=g; lost+=g; tr+=1; bad=bad+1 if g<0 else 0
                if bad==4: sit=5*w+day+1; bad=0
                top=max(top,bal); worst=max(worst,1-bal/top)
            if worst>=.3: return bal-start,1,worst,tr
    return bal-start,0,worst,tr
def wks(off,wd,T): return [[(int(wd[i]),T[i]) for i in range(off[j],off[j+1])] for j in range(len(off)-1)]
A=parts(); Tn=Part(N0,"2021-05-24","2026-05-27"); Ps=[p for _,p in A]+[Tn]
for nm,dm in(("all NIFTY",0),("Wed-Fri",4)):
    W=wks(*rows(Ps,dm)); R=random.Random(4); z={0:[],1:[]}
    for _ in range(6000):
        P_=[R.choice(W) for _ in W]; y=[R.choice(P_) for _ in range(50)]
        for k in z: z[k].append(life(k,y,.3))
    a,b=np.array(z[0]),np.array(z[1]); print("second simulator",nm,"v24 mean",round(a[:,0].mean()),"losing",round(100*(a[:,0]<0).mean(),1),"limit",round(100*a[:,1].mean(),1),"| F1 mean",round(b[:,0].mean()),"losing",round(100*(b[:,0]<0).mean(),1),"limit",round(100*b[:,1].mean(),1),"beats",round(100*(b[:,0]>a[:,0]).mean(),1))
print("real order, each year from Rs 2,00,000: v24 / F1 (profit, deepest fall, limit)")
for dm in(0,4):
    print(" all days" if not dm else " 4 to 6 days left only")
    for y in range(2020,2027):
        Q=[]
        for p in Ps: Q.append(p)
        off,wd,T=rows(Q,dm)
        ds=sorted({d for p in Ps for d in np.concatenate([p.date[(p.r[90]["fail"]==0)&(p.r[90]["dte"]>=dm)|((p.r["t"]["fail"]==0)&(p.r["t"]["dte"]>=dm))]])}); assert len(ds)==len(T); m=[i for i,d in enumerate(ds) if d[:4]==str(y)]
        W={}
        for i in m: W.setdefault(dt.date.fromisoformat(ds[i]).toordinal()//7,[]).append((int(wd[i]),T[i]))
        W=[W[k] for k in sorted(W)]; a,b=life(0,W,.3),life(1,W,.3); print("  ",y,len(m),f"v24 {a[0]:8.0f} {100*a[2]:3.0f}% {'LIMIT' if a[1] else ''} | F1 {b[0]:8.0f} {100*b[2]:3.0f}% {'LIMIT' if b[1] else ''}")
p=Ps; both=trend=0
r9=np.concatenate([(q.r[90]["fail"]==0)&(q.vix>12) for q in p]); rt=np.concatenate([q.r["t"]["fail"]==0 for q in p]); yrs=sum(((q.date>="2020-01-01")).sum() for q in p)/248
print("days with a trend lot",rt.sum(),"together with a breakout trade",(r9&rt).sum()); q=Tn; m=(q.r[90]["fail"]==0)&(q.r["t"]["fail"]==0); print("trend lot bought while the breakout trade is still open:",int((m&(q.r["t"]["i"]<q.r[90]["xi"])).sum()),"of",int((q.r["t"]["fail"]==0).sum()))
