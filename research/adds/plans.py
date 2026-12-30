"""Every real trade with what each lot plan needs: buy, add, sale, and the worst sale of a rough fill; v24's live size limits on Rs 2,00,000."""
from judge import *
import base as B, levels as a2, legs as a4
a=a2.add(.2,"next",839); off=B.D["off"]; lo=B.D["l"]; L=[]
for i in range(len(B.e)):
    k=int(a2.k[i]); w=int(a2.why[i]); x=float(a2.px[i]); g=str(B.G[i])
    L.append(dict(d=str(B.d[i]),set={"seen":"tuned","unseenN":"unseen","BNF":"bnf","SNX":"snx"}[g],sym={"BNF":"B","SNX":"S"}.get(g,"N"),e=float(B.e[i]),x=x,xw=float(min(x,lo[off[i]+k])) if w in(0,1,2) and k>=0 else x,ad=float(a[i]),vix=float(a4.vix[i]),dte=int(B.D["dte"][i])))
def fresh(fold,sym,a_,b_,s):
    st=V.Store(S+"/"+fold,sym); idx={str(q):n for n,q in enumerate(st.days)}
    for o in play(S+"/"+fold,sym,a_,b_):
        D=np.array([idx[o["d"]]]); r=V.run(st,days=D); xi,c=int(r["xi"][0]),int(r["c"][0]); xw=o["x"]
        if r["why"][0] in(0,1,2): xw=min(xw,st.p[c,st.m[xi]-555,2]/100)
        L.append(dict(d=o["d"],set=s,sym="N" if sym=="NIFTY" else "B",e=o["e"],x=o["x"],xw=float(xw),ad=o["ad"],vix=o["vix"],dte=o["dte"]))
fresh("st17","NIFTY","2017-01-01","2019-12-31","new"); fresh("st20_NIFTY","NIFTY","2020-01-01","2020-12-28","new"); fresh("st20_BANKNIFTY","BANKNIFTY","2020-01-01","2021-05-21","newB")
Q={"N":65.,"B":15.,"S":20.}; SLP={"N":.3,"B":1.,"S":1.}
med=lambda s: np.median([o["e"]*Q[s] for o in L if o["sym"]==s]); SC={s:med("N")/med(s) for s in "NBS"}; print("money of one lot, scaled to NIFTY:",{s:round(v,2) for s,v in SC.items()})
def lots(o,n0,n1,cap=True):
    """v24's own limits on Rs 2,00,000: planned loss at the stop 12,000, half the balance at the buy, 60% in all"""
    q=Q[o["sym"]]*SC[o["sym"]]; c=o["e"]*q
    if not cap: return n0,(n1 if o["ad"]==o["ad"] else 0)
    a0=min(n0,int(12000//(c*.3)),int(100000//c)); 
    if a0<1 or o["ad"]!=o["ad"]: return a0,0
    r=(o["ad"]-o["e"])*q; a1=min(n1,int(12000//max(r,1e-9)),int((120000-a0*c)//(o["ad"]*q))); return a0,max(a1,0)
def rupees(o,n0,n1,rough=False,cap=True):
    a0,a1=lots(o,n0,n1,cap)
    if a0<1: return 0.
    q=Q[o["sym"]]*SC[o["sym"]]; sl=SLP[o["sym"]]*(3 if rough else 1); b=(o["e"]+sl)*a0*q+((o["ad"]+sl)*a1*q if a1 else 0); s=max((o["xw"] if rough else o["x"])-sl,.05)*(a0+a1)*q; ex=(b+s)*.0003503; sb=(b+s)*1e-6; br=20*(3 if a1 else 2); return s-b-(br+ex+sb+b*3e-5+s*.0015+.18*(br+ex+sb))
PLANS=[("v24: 2 lots",2,0),("1, then 3 in all",1,2),("1, then 4 in all",1,3),("2, then 3 in all",2,1),("2, then 4 in all",2,2)]
if __name__=="__main__":
    print(len(L)); N=[o for o in L if o["sym"]=="N"]; print("NIFTY",len(N),"buys cut by the size limit:",sum(lots(o,2,0)[0]<2 for o in N),"adds cut (1->4)",sum(o["ad"]==o["ad"] and lots(o,1,3)[1]<3 for o in N),"no buy",sum(lots(o,1,0)[0]<1 for o in N))
    for cap in(False,True):
        print("live size limits" if cap else "fixed lots")
        for nm,a_,b_ in PLANS:
            for q in(0,1):
                G=sorted((o for o in N if not(q and o["vix"]<=12)),key=lambda o:o["d"]); v=np.array([rupees(o,a_,b_,cap=cap) for o in G]); c=np.cumsum(v); print(f"  {nm:18s}{' no quiet' if q else '         '} n {len(v)} avg {v.mean():6.0f} won {100*(v>0).mean():.0f}% avg loss {v[v<0].mean():6.0f} avg win {v[v>0].mean():6.0f} worst {v.min():7.0f} fall {(c-np.maximum.accumulate(np.maximum(c,0))).min():8.0f}")
    pickle.dump(L,open("l31.pkl","wb"))
