"""second code: the pattern rule straight from the price store, plain loops, and a plain-Python year simulator"""
import sys,os; S_="/lab"; sys.path[:0]=[S_+"/val",S_+"/y1"]; import engine as V,numpy as np,datetime as dt,random,json
R=[]
for f,a,b in(("st17","2017-01-01","2019-12-31"),("st20_NIFTY","2020-01-01","2020-12-28"),("stN","2020-12-29","2026-12-31")):
    st=V.Store(S_+"/"+f); dd=st.days.astype(str); ds=np.flatnonzero(st.has&(dd>=a)&(dd<=b)); r=V.run(st,V.cfg(),days=ds)
    for n,d in enumerate(ds):
        if r["fail"][n]: continue
        i,xi,c,e=int(r["i"][n]),int(r["xi"][n]),int(r["c"][n]),float(r["entry"][n]); hi=last=e; x=float(r["exit"][n]); px=None
        for j in range(i+1,xi):
            o,h,l,k=[z/100 for z in st.p[c,int(st.m[j])-555]]
            if k>0: hi=max(hi,h); last=k
            if hi>=1.25*e-1e-9 and hi-last>=.03*e-1e-9 and st.m[j]+1<=720:
                q=st.p[c,int(st.m[j+1])-555,0]/100; px=q if q>0 else last; break
        R.append((dd[d],e,x,px or x,px is not None))
def net(e,x,q): b=(e+.3)*q; s=max(x-.3,.05)*q; ex=.0003503*(b+s); sb=1e-6*(b+s); return s-b-(40+ex+sb+3e-5*b+.0015*s+.18*(40+ex+sb))
A=np.array([net(e,x,65) for _,e,x,_,_ in R]); B=np.array([net(e,p,65) for _,e,_,p,_ in R]); F=np.array([z[4] for z in R]); D=(B-A)[F]; print("trades",len(R),"rule fired",F.sum(),"right",(D>0).sum(),"| saved when right",round(D[D>0].mean()),"lost when wrong",round(D[D<0].mean()),"net",round(D.sum()),"one lot"); d=np.array([z[0] for z in R]); un=(d<"2021-05-24")|(d>"2026-05-27"); print("fired unseen",(F&un).sum(),"net",round((B-A)[un].sum()))
s=np.sort(A)[::-1]; print("v24: best 5%% of trades make %.0f%% of all profit; best 10%% %.0f%%"%(100*s[:len(s)//20].sum()/A.sum(),100*s[:len(s)//10].sum()/A.sum())); big=A>=s[len(s)//20]; print("of its best 5%:",big.sum(),"rule would have cut",(big&F&(B<A)).sum(),"costing",round((B-A)[big&F].sum()))
wk={}
for z in R: wk.setdefault(dt.date.fromisoformat(z[0]).toordinal()//7,[]).append(z)
W=list(wk.values()); g=random.Random(5)
def life(Y,rule):
    bal=top=2e5; bad=0; sit=-1; deep=0
    for w,week in enumerate(Y):
        lost=0
        for z in week:
            day=dt.date.fromisoformat(z[0]).weekday()
            if lost<=-25000 or 5*w+day==sit: continue
            e=z[1]; x=z[3] if rule else z[2]; L=max(1,min(10,int(bal/1e5))); cap=max(9000,6000*max(1,int(bal/1e5))); one=65*e
            if one>.6*bal or .3*one>cap: continue
            while L and (L*one*.3>cap or L*one>.5*bal): L-=1
            if not L: continue
            v=net(e,x,65*L); bal+=v; lost+=v; bad=bad+1 if v<0 else 0
            if bad==4: sit=5*w+day+1; bad=0
            top=max(top,bal); deep=max(deep,1-bal/top)
        if deep>=.3: return bal-2e5,1
    return bal-2e5,0
r=[]
for _ in range(9000): P=[g.choice(W) for _ in W]; Y=[g.choice(P) for _ in range(50)]; r.append(life(Y,0)+life(Y,1))
r=np.array(r); print("second year simulator: v24 year %.0f limit %.1f%% | pattern year %.0f limit %.1f%% | pattern beats v24 %.0f%%"%(r[:,0].mean(),100*r[:,1].mean(),r[:,2].mean(),100*r[:,3].mean(),100*(r[:,2]>r[:,0]).mean()))
