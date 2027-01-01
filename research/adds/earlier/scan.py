from ex import *
@njit(parallel=True,cache=True)
def money(E,X,Y,n0,n1,eq,sl):
    O=np.empty(X.shape)
    for k in prange(len(X)):
        for t in range(len(E)): O[k,t]=pnl(E[t],Y[k,t],X[k,t],n0,n1,eq,sl)[0]
    return O
def fall(v): c=np.cumsum(v,1); return (np.maximum.accumulate(np.maximum(c,0),1)-c).max(1)
def name(g): return f"add +{100*g[0]:.0f}%, buy-price stop +{100*g[1]:.0f}%, then "+("nothing higher" if g[2]==0 and g[3]==0 else ("whole trade even after costs" if g[3] else {1:"whole trade even"}.get(g[2],f"{100*g[2]:.0f}% of the way"))+(" at once" if abs(g[4]-g[0])<1e-9 else f" at +{100*g[4]:.0f}%"))
if __name__=="__main__":
    G=grid(); R={}
    for nm,w,sl in(("normal",-1,.3),("bad",0,.9)): D,E,X,Y,W,o=paths(G,w); R[nm]=money(E,X,Y,1,3,2e5,sl); np.savez(f"{nm}.npz",D=D,E=E,X=X.astype(np.float32),Y=Y.astype(np.float32),W=W,o=o,M=R[nm].astype(np.float32),G=G)
    M=R["normal"]; Bd=R["bad"]; tu=(D>="2021-05-24")&(D<="2026-05-27"); nw=D>="2025-09-01"; b0=int(np.flatnonzero((G[:,0]==.2)&(G[:,1]==.2)&(G[:,2]==0)&(G[:,3]==0))[0]); F=fall(M); net=M.sum(1)
    S_=dict(net=net,fall=F,ratio=net/F,won=(M>0).mean(1),loss=np.array([v[v<0].mean() for v in M]),tuned=M[:,tu].mean(1),unseen=M[:,~tu].mean(1),new=M[:,nw].mean(1),rt=M[:,tu].sum(1)/fall(M[:,tu]),ru=M[:,~tu].sum(1)/fall(M[:,~tu]),bad=Bd.sum(1),added=(Y>0).mean(1)); np.savez("scan.npz",**S_)
    def row(k): print(f"  {name(G[k]):78s} net {net[k]:8.0f} fall {F[k]:7.0f} ratio {net[k]/F[k]:5.2f} won {100*S_['won'][k]:3.0f}% loss {S_['loss'][k]:6.0f} | avg tuned {S_['tuned'][k]:5.0f} never {S_['unseen'][k]:5.0f} since Sep25 {S_['new'][k]:5.0f} | ratio tuned {S_['rt'][k]:5.2f} never {S_['ru'][k]:5.2f} | bad {S_['bad'][k]:8.0f}")
    print("today's 1 then 4"); row(b0)
    sel=lambda f,co,B=None,C=None: [k for k in range(len(G)) if G[k,2]==f and G[k,3]==co and (abs(G[k,1]-(G[k,0] if B is None else B))<1e-9) and abs(G[k,4]-G[k,0])<1e-9]
    print("\nadd at A, stop to the first buy price at the same moment"); [row(k) for k in sel(0,0)]
    print("\nadd at A, whole trade at break-even at once (average price)"); [row(k) for k in sel(1,0)]
    print("\nadd at A, half way"); [row(k) for k in sel(.5,0)]
    print("\nadd at A, buy-price stop stays at +20%"); [row(k) for k in sel(0,0,.2)]
    for t,v in(("net",net),("ratio",net/F),("never tuned avg",S_["unseen"]),("tuned avg",S_["tuned"]),("bad",S_["bad"]),("since Sep",S_["new"])): print(f"\nbest by {t}; better than today's: {(v>v[b0]).sum()} of {len(G)}"); [row(k) for k in np.argsort(-v)[:5]]
    both=(S_["rt"]>S_["rt"][b0])&(S_["ru"]>S_["ru"][b0]); print("\nbetter on profit/fall in both halves",both.sum(),"and more money in both",(both&(S_["tuned"]>S_["tuned"][b0])&(S_["unseen"]>S_["unseen"][b0])).sum())
