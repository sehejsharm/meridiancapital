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
from era2 import N8
def run(name,Y):
    bal=top=2e5; bad=0; sit=-1; deep=pc=0; done=offered=0; stop=0
    for w,week in enumerate(Y):
        lost=0
        for day,r in week:
            offered+=1
            if stop or lost<=-25000 or 5*w+day==sit: continue
            L=max(1,min(10,int(bal/1e5))); ev=[]
            f,m=size(1.5,bal) if name=="1 then 3" else size(2.,bal) if name=="1 then 4" else (L,0)
            if r[0]>0:
                g=trade(r[0],r[8],r[1],f,m,bal)
                if g is not None: ev.append((r[4],g))
            if name=="v24 + v25" and r[2]>0 and not(ev and r[4]<=r[5] and ev[0][1]<=-12000):
                g=trade(r[2],0,r[3],max(1,int(bal/2e5)),0,bal)
                if g is not None: ev.append((r[7],g))
            done+=bool(ev)
            for _,g in sorted(ev):
                bal+=g; lost+=g; bad=bad+1 if g<0 else 0
                if bad==4: sit=5*w+day+1; bad=0
                top=max(top,bal); deep=max(deep,top-bal); pc=max(pc,1-bal/top)
            stop=pc>=.3
    return bal-2e5,deep,stop,done,offered
if __name__=="__main__":
    p=Part(N0,"2025-09-01","2026-12-31"); off,wd,T,wk,ds=rows([p]); W=[[(int(wd[i]),T[i]) for i in range(off[j],off[j+1])] for j in range(len(off)-1)]; J=json.load(open("era_7.json")); R=random.Random(21); z={k:[] for k in N8[:4]}
    for _ in range(12000):
        P_=[R.choice(W) for _ in W]; Y=[R.choice(P_) for _ in range(50)]
        for k in z: z[k].append(run(k,Y))
    for k,v in z.items(): v=np.array(v,float); m=J["normal fills|"+k]; print(f"{k:10s} second: year {v[:,0].mean():7.0f} ratio {v[:,0].mean()/v[:,1].mean():.2f} losing {100*(v[:,0]<0).mean():.1f}% limit {100*v[:,2].mean():.1f}% traded {100*v[:,3].sum()/v[:,4].sum():.1f}% | main {m['year']:7.0f} {m['ratio']:.2f} {100*m['lose']:.1f}% {100*m['halt']:.1f}% {100*m['traded']:.1f}% | real order second {run(k,W)[0]:.0f} main {m['path']:.0f}")
    lim={}
    for k in z:                                             # the day the 30% limit is reached in the real order
        for j in range(1,len(W)+1):
            if run(k,W[:j])[2]: lim[k]=ds[off[j]-1]; break
    print("30% limit reached in the week ending",lim)
