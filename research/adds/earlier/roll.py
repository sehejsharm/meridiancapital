"""no redrawing: every real stretch of 50 trading weeks in its real order, each started on 2,00,000"""
from ex2 import *
PL=[("today's 1 then 4",(.2,.2,0,0,.2,99)),("+18%, half way",(.18,.18,.5,0,.18,99)),("+18%, half way, full at +40%",(.18,.18,.5,0,.18,.4)),("+18.5%, half way",(.185,.185,.5,0,.185,99)),("+19%, half way",(.19,.19,.5,0,.19,99)),("+20%, half way",(.2,.2,.5,0,.2,99)),("+20%, full at once",(.2,.2,1,0,.2,99))]
G=[g for _,g in PL]; D,E,X,Y,W,o=paths(G); key=np.array([dt.date.fromisoformat(x).toordinal()//7 for x in D]); off=np.r_[0,np.flatnonzero(np.diff(key))+1,len(D)]
def run(k,Y,X,a,b):
    e=pk=2e5; L=0; rest=-1; dr=0.; hit=0; ww=-1; ws=0.
    for i in range(a,b):
        if key[i]!=ww: ww=key[i]; ws=0.
        if ws<=-25000 or o[i]==rest: continue
        n0,n1,_=plan(k,e,False); g,q=pnl(E[i],Y[i],X[i],n0,n1,e,.3)
        if not q: continue
        e+=g; ws+=g; L=L+1 if g<0 else 0
        if L==4: rest=o[i]+1; L=0
        pk=max(pk,e); dr=max(dr,pk-e)
        if e<=.7*pk: hit=1; break
    return e-2e5,dr,hit
Q={}
for nm,k,y,x in [("v24",0,np.zeros(len(E)),X[0]),("1 then 3",1,Y[0],X[0])]+[(n,2,Y[j],X[j]) for j,(n,_) in enumerate(PL)]:
    R=np.array([run(k,y,x,off[w],off[w+50]) for w in range(len(off)-50)]); Q[nm]=R; s=np.array([D[off[w]] for w in range(len(off)-50)]); un=s>="2020"; print(f"{nm:30s} {len(R)} starts: year {R[:,0].mean():7.0f} fall {R[:,1].mean():6.0f} ratio {R[:,0].mean()/R[:,1].mean():.2f} limit {100*R[:,2].mean():4.1f}% losing {100*(R[:,0]<0).mean():4.1f}% | by start year limit",{y:int(100*R[np.char.startswith(s,y),2].mean()) for y in sorted({a[:4] for a in s})})
