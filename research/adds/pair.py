from judge import *
L=pickle.load(open("final.pkl","rb")); wk=lambda G: np.unique([dt.date.fromisoformat(o["d"]).toordinal()//7 for o in G],return_inverse=True)
def pr(nm,G):
    u,k=wk(G); a=np.array([lot(o,2,0) for o in G]); on=np.array([o["vix"]>12 for o in G]).astype(float); r=np.random.default_rng(4).integers(0,len(u),(10000,len(u))); s=lambda x: np.bincount(k,x,len(u))[r].sum(1); t=f"{nm:32s} v24 {a.mean():6.0f}"; A=a[a<0].mean()
    for w,p,q in(("1+3",1,3),("2+2",2,2),("2+3",2,3)):
        b=np.array([lot(o,p,q) for o in G]); bb=b[on>0]; d_=s(b*on)/s(on)-s(a)/s(np.ones(len(a))); t+=f" | {w} no quiet {bb.mean():6.0f} avg loss {bb[bb<0].mean()/A-1:+.0%} more a trade: {100*(d_>0).mean():.1f}%"
    print(t)
G=lambda f:[o for o in L if f(o)]
pr("tuned NIFTY",G(lambda o:o["g"]=="tuned")); pr("unseen NIFTY 20-21, 26",G(lambda o:o["g"]=="unseen")); pr("BNF+SNX",G(lambda o:o["g"]=="other")); pr("new NIFTY 17-20",G(lambda o:o["g"]=="new" and o["sym"]=="N")); pr("new BNF",G(lambda o:o["g"]=="new" and o["sym"]=="B")); pr("NIFTY never tuned",G(lambda o:o["g"]!="tuned" and o["sym"]=="N")); pr("all never tuned",G(lambda o:o["g"]!="tuned")); pr("NIFTY all",G(lambda o:o["sym"]=="N")); pr("NIFTY all 4-6 days",G(lambda o:o["sym"]=="N" and o["dte"]>=4)); pr("NIFTY never tuned 4-6 days",G(lambda o:o["sym"]=="N" and o["dte"]>=4 and o["g"]!="tuned"))
