"""the settings around the best one, and the references, on many more years"""
import sys; A0=sys.argv[1:]; sys.argv=["sim.py"]
import ex2; import ex; ex.paths=ex2.paths
from sim import *
import json
def go(G,N,pools=("all","unseen","sep25","bad"),names=None):
    out={}
    for p in pools:
        w,sl=(0,.9) if p.startswith("bad") else (-1,.3); D,E,X,Y,W,o=paths(G,w); k=cut(D,{"bad":"all","bad_unseen":"unseen"}.get(p,p)); off,wd=wk(D[k]); Z=weeks_of(len(off)-1,N//64*64,7); R=[]; P4=None
        for q,e,y,x in refs(w,sl): r=years(off,wd,table(q,e[k],y[k],x[k],sl),Z); P4=r[0]; R.append(line(*r))
        for g in range(len(G)): R.append(line(*years(off,wd,table(2,E[k],Y[g,k],X[g,k],sl),Z),P4))
        out[p]=R
    return out
if __name__=="__main__":
    G=[(.2,.2,0,0,.2,99)]+[(a/100,a/100,f/100,0,a/100,c/100) for a in(18,18.5,19) for f in(0,25,50) for c in(9900,22,25,30,35,40)]; r=go(G,200_000); nm=["v24","1 then 3","1 then 4"]+[f"+{100*g[0]:.1f}% {100*g[2]:.0f}% full at {100*g[5]:.0f}" for g in G]
    for i,n in enumerate(nm): print(f"{n:28s}"+"".join(f"| {r[p][i][0]:7.0f} {r[p][i][1]:6.0f} {r[p][i][2]:5.2f} {100*r[p][i][3]:5.1f}%  " for p in r))
