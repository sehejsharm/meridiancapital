from judge import *
import base as B, levels as a2, legs as a4
N17,N20,B20=pickle.load(open("fresh.pkl","rb")); a=a2.add(.2,"next",839)
L=[dict(d=str(B.d[i]),g={"seen":"tuned","unseenN":"unseen","BNF":"other","SNX":"other"}[str(B.G[i])],e=float(B.e[i]),x=float(a2.px[i]),ad=float(a[i]),vix=float(a4.vix[i]),q=int(B.LOTQ[i]),sl=float(B.SL[i]),sym={"BNF":"B","SNX":"S"}.get(str(B.G[i]),"N"),dte=int(B.D["dte"][i])) for i in range(len(B.e))]
for o in N17+N20: L.append({**o,"g":"new","sym":"N"})
for o in B20: L.append({**o,"g":"new","sym":"B"})
def zz(G,**k): A=[{**o,**k} for o in G if o["ad"]==o["ad"]]; z=np.array([added(o) for o in A]); return z,[o["d"] for o in A]
def ln(nm,G):
    z,dd=zz(G); p=np.array([100*lot(o,2,0)/(o["e"]*2*o["q"]) for o in G]); s,_=zz([{**o,"sl":o["sl"]*3.3} for o in G])
    print(f"{nm:40s} first lots n {len(p):4d} {p.mean():+5.2f}% ({boot(p,[o['d'] for o in G]):5.1f}%) | added lot n {len(z):3d} {z.mean():+5.2f}% ({boot(z,dd):5.1f}%)  3x slippage {s.mean():+5.2f}%  without best 5 {np.sort(z)[:-5].mean():+5.2f}%  won {100*(z>0).mean():.0f}% worst {z.min():.0f}%")
out=[o for o in L if o["g"]!="tuned"]
for nm,G in(("tuned years, NIFTY",[o for o in L if o["g"]=="tuned"]),("never tuned: NIFTY Dec 20-May 21, Jun-Dec 26",[o for o in L if o["g"]=="unseen"]),("never tuned: BANKNIFTY, SENSEX",[o for o in L if o["g"]=="other"]),("new days, one look",[o for o in L if o["g"]=="new"]),("ALL NEVER TUNED",out),("ALL NEVER TUNED, NIFTY only",[o for o in out if o["sym"]=="N"]),("ALL NEVER TUNED, 4-6 days left",[o for o in out if o["dte"]>=4]),("EVERYTHING",L)): ln(nm,G)
def tab(nm,G):
    print("\n==",nm)
    for w,p,q,qt in(("v24: 2 lots",2,0,0),("3 lots from the start",3,0,0),("1 then +1",1,1,0),("1 then +2",1,2,0),("1 then +3",1,3,0),("2 then +2",2,2,0),("2 then +3",2,3,0),("v24, no quiet",2,0,1),("1 then +3, no quiet",1,3,1),("2 then +2, no quiet",2,2,1),("2 then +3, no quiet",2,3,1)):
        H=sorted((o for o in G if not(qt and o["vix"]<=12)),key=lambda o:o["d"]); v=np.array([lot(o,p,q) for o in H]); c=np.cumsum(v); DD=(c-np.maximum.accumulate(np.maximum(c,0))).min()
        run=b=0
        for t in v: run=run+1 if t<0 else 0; b=max(b,run)
        print(f"   {w:22s} n {len(v):4d} total {v.sum():9.0f} avg {v.mean():6.0f} win {100*(v>0).mean():3.0f}% avgW {v[v>0].mean():6.0f} avgL {v[v<0].mean():6.0f} PF {v[v>0].sum()/-v[v<0].sum():.2f} worst {v.min():7.0f} maxDD {DD:8.0f} avg/DD {1e3*v.mean()/-DD:5.1f} mean/sd {v.mean()/v.std():.3f} chance {boot(v,[o['d'] for o in H],4000):.0f}% run {b}")
tab("NIFTY, every day 2017 to Dec 2026",[o for o in L if o["sym"]=="N"]); tab("NIFTY, never tuned on",[o for o in out if o["sym"]=="N"]); tab("NIFTY since 28 May 2026",[o for o in L if o["sym"]=="N" and o["d"]>="2026-05-28"])
pickle.dump(L,open("final.pkl","wb"))
