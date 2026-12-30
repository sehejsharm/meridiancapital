from four import *
def cost(b,s,orders): x=.0003503*(b+s); y=1e-6*(b+s); z=20*orders; return z+x+y+3e-5*b+.0015*s+.18*(z+x+y)
def trade(e,ad,x,first,more,bal):
    cap=max(9000,6000*max(1,int(bal/1e5))); one=65*e
    if one>.6*bal or .3*one>cap: return None
    while first and (first*one*.3>cap or first*one>.5*bal): first-=1
    if not first: return None
    if not ad: more=0
    while more and (more*65*(ad-e)>cap or first*one+more*65*ad>.6*bal): more-=1
    b=65*(first*(e+.3)+more*(ad+.3)); s=65*(first+more)*max(x-.3,.05); return s-b-cost(b,s,3 if more else 2)
def size(per,bal): t=max(2,int(per*bal/1e5)); f=max(1,int(t/(3 if per==1.5 else 4))); return f,t-f
def life(per,skip,Y):
    bal=top=2e5; bad=0; sit=-1; deep=0
    for w,week in enumerate(Y):
        lost=0
        for day,r in week:
            if lost<=-25000 or 5*w+day==sit or r[0]<=0 or(skip and r[6]>0): continue
            g=trade(r[0],r[8],r[1],*size(per,bal),bal)
            if g is None: continue
            bal+=g; lost+=g; bad=bad+1 if g<0 else 0
            if bad==4: sit=5*w+day+1; bad=0
            top=max(top,bal); deep=max(deep,1-bal/top)
            if deep>=.3: return bal-2e5,1
    return bal-2e5,0
J=json.load(open("four.json")); A=parts(); Ps=[p for _,p in A]+[Part(N0,"2021-05-24","2026-05-27")]
for nm,dm in(("All NIFTY",0),("Wed-Fri",4)):
    off,wd,T,wk,ds=rows(Ps,dm); W=[[(int(wd[i]),T[i]) for i in range(off[j],off[j+1])] for j in range(len(off)-1)]; R=random.Random(9); z={k:[] for k in((1.5,0),(2.,0),(1.5,1),(2.,1))}
    for _ in range(6000):
        P_=[R.choice(W) for _ in W]; Y=[R.choice(P_) for _ in range(50)]
        for k in z: z[k].append(life(*k,Y))
    for (per,sk),v in z.items(): v=np.array(v); n=("1 then 3" if per==1.5 else "1 then 4")+(", quiet days skipped" if sk else ""); m=J[nm+"|"+n]; print(f"{nm:10s} {n:29s} second: year {v[:,0].mean():7.0f} losing {100*(v[:,0]<0).mean():4.1f}% limit {100*v[:,1].mean():4.1f}% | main: {m['year']:7.0f} {100*m['lose']:4.1f}% {100*m['halt']:4.1f}%")
