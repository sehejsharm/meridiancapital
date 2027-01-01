import ulcer as U; from ulcer import *
import statistics as st
src=open(S+"/full/check.py").read(); a=src.index("def cost("); b=src.index('for nm in("1 then 3"'); exec(src[a:b])
off,wd,T,A,X0,X1,ds=build(-1,.3); N=400; O=sims(K,off,wd,T,A,X0,X1,N,7,.3); W=len(off)-1; M=(1<<64)-1
def xs(s): s^=(s<<13)&M; s^=s>>7; s^=(s<<17)&M; return s
bad=0
for c,nm in((0,"v24"),(2,"1 then 3"),(3,"1 then 4")):
    diff=[];first=None
    for s in range(N):
        r=((s+1)*11400714819323198485+7*1442695040888963407)&M
        for _ in range(8): r=xs(r)
        slot={}; wk=[]
        for t in range(50):
            r=xs(r); j=(r>>11)%W
            if j not in slot: r=xs(r); slot[j]=(r>>11)%W
            wk.append(slot[j])
        bal=top=2e5; ev=[]; lose=0; sit=-1; stop=False
        for i,w in enumerate(wk):
            by={int(wd[q]):q for q in range(off[w],off[w+1])}; lost=0
            for g in range(-1,6):
                if g in by and not stop and lost>-25000 and 5*i+g!=sit:
                    q=by[g]; v=trade(T[q,0],T[q,1],T[q,8],*size(nm,bal),bal)
                    if v is not None:
                        bal+=v; lost+=v; lose=lose+1 if v<0 else 0
                        if lose==4: sit=5*i+g+1; lose=0
                        top=max(top,bal); stop=bal<=.7*top
                if g in by or 0<=g<5: ev.append((5*i+g,bal))
        B=[2e5]*250
        for h_,v_ in ev:
            for m_ in range(max(h_,0),min(250,h_+8)): B[m_]=v_
        for m_ in range(ev[-1][0],250): B[m_]=ev[-1][1]
        x=np.array(B); p=np.maximum(np.maximum.accumulate(x),2e5); ui=float(np.sqrt(((100*(1-x/p))**2).mean())); diff.append((ui-O[s,c,3],bal-2e5-O[s,c,0]))
    d=np.array(diff); print(nm,"years",N,"ulcer differs in",(abs(d[:,0])>.01).sum(),"worst",abs(d[:,0]).max().round(3),"profit differs in",(abs(d[:,1])>1).sum(),"mean of the 400: fast %.2f"%O[:,c,3].mean())
