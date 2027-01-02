"""4 lots from the first minute, with every simple way to lose less on a bad start; against v24 and 1 then 4. Same 1,120 real trades, v24's exits for what is kept."""
import sys,os; S="/lab"; sys.path[:0]=[S+"/early",S+"/full"]
from ex2 import *; import json,datetime as dt
# a rule: share cut, D stop for that share in % (99 none), N minutes, mode (0 none, 1 best gain below g, 2 price below g), g, BE gain that lifts the share's stop to the buy price (99 none), R buy the share back at +20%
def grid():
    G=[(1,99,0,0,0,99,0)]; s3=(.5,.75,1.)
    for s in s3:
        for D in(5,8,10,12,15,18,20,25): G.append((s,D,0,0,0,99,0))
        for N in(10,20,30,45,60,90):
            for g in(2,5,10,15): G.append((s,99,N,1,g,99,0))
            for g in(-5,0,5): G.append((s,99,N,2,g,99,0))
        for b in(5,8,10,12,15): G.append((s,99,0,0,0,b,0))
        for D in(10,15,20):
            for b in(99,10,15):
                for N,m,g in((0,0,0),(30,2,0),(60,1,10)):
                    if b!=99 or m: G.append((s,D,N,m,g,b,0))
    G+=[q[:6]+(1,) for q in G[1:]]
    return np.array(G,float)
def name(q):
    s,D,N,m,g,b,r=q; o="4 lots, sell "+{.5:"2",.75:"3",1.:"all"}[s]; w=[]
    if D<99: w.append(f"at -{D:.0f}%")
    if m: w.append(f"after {N:.0f} min if "+(f"best gain under +{g:.0f}%" if m==1 else f"price under {g:+.0f}%"))
    if b<99: w.append(f"at the buy price once +{b:.0f}% was seen")
    return ("4 lots from the start" if not w else o+" "+" or ".join(w))+(", buy back at +20%" if r else "")
@njit(cache=True)
def early(p,m,i,xi,c,e,why,q,worst):
    """-> price of the early sale (0 none), price of the buy-back (0 none)"""
    D,N,mode,g,b,r=q[1],q[2],int(q[3]),q[4],q[5],q[6]; peak=e; out=0.; back=0.; pend=False; last=xi-1 if why in(4,5,6) else xi; cp=e
    for j in range(i+1,last+1):
        v=p[c,m[j]-555]
        if v[3]<0: continue
        o,h,l,cc=v[0]/100.,v[1]/100.,v[2]/100.,v[3]/100.; end=j==xi and why in(1,2,3)
        if out==0:
            if end: break
            sl=-D/100. if D<99 else -9.
            if b<99 and peak>=e*(1+b/100.): sl=max(sl,0.)
            lv=e*(1+sl)
            if l<=lv and sl>-.3:
                out=min(o,lv)
                if worst>=0: out=min(out,l)
            elif mode and m[j]-m[i]>=N and m[j]-m[i]<N+1 and j<xi:
                if (peak<e*(1+g/100.) and h<e*(1+g/100.)) if mode==1 else cc<e*(1+g/100.): out=cc if worst<0 else l
        elif r and back==0:
            if pend: back=o; pend=False
            elif h>=e*1.2 and m[j]<=839 and j<last and not end: pend=True
        peak=max(peak,h); cp=cc
    return out,back
@njit(parallel=True,cache=True)
def table(p,m,R,G,worst):
    n=len(R); A=np.empty((len(G),n)); B=np.empty((len(G),n))
    for k in prange(len(G)):
        for t in range(n): A[k,t],B[k,t]=early(p,m,int(R[t,0]),int(R[t,1]),int(R[t,2]),R[t,3],int(R[t,4]),G[k],worst)
    return A,B
@njit(cache=True)
def money(e,x,c,b,n,n1,sl):
    """n lots bought at e; n1 of them sold at c (0: no), bought back at b (0: no); the rest and the bought-back lots sold at x"""
    q=65.; B=(e+sl)*n*q; od=2; k=n
    Sx=0.
    if c>0: Sx+=max(c-sl,.05)*n1*q; k=n-n1; od+=1 if n1<n else 0
    if c>0 and b>0: B+=(b+sl)*n1*q; k+=n1; od+=1 if n1<n else 2
    Sx+=max(x-sl,.05)*k*q; ex=(B+Sx)*.0003503; sb=(B+Sx)*1e-6; br=20.*od; return Sx-B-(br+ex+sb+B*3e-5+Sx*.0015+.18*(br+ex+sb))
def rows(worst):
    """entry row, exit row, contract, buy, reason, sale for each trade; date; exits of the kept lots"""
    R=[];d=[];A=[];B=[];G=grid()
    for k,a,b in PARTS:
        q=P_(ST[k],a,b,worst); r=q.r[90]; s=q.st; ok=np.flatnonzero(r["fail"]==0); z=np.stack([r["i"][ok],r["xi"][ok],r["c"][ok],r["entry"][ok],r["why"][ok],r["exit"][ok]],1).astype(float); d+=list(q.date[ok]); R.append(z); u=table(s.p,s.m,z,G,worst); A.append(u[0]); B.append(u[1])
    return G,np.array(d),np.concatenate(R),np.concatenate(A,1),np.concatenate(B,1)
@njit(cache=True)
def rnd(x): x^=x<<np.uint64(13); x^=x>>np.uint64(7); x^=x<<np.uint64(17); return x
@njit(parallel=True,cache=True)
def years(Q,off,wd,NS,seed):
    """Q: money of a trade per rule and lots level (per 1,00,000: level L = L lakh), [rule, level, trade] -> profit, deepest fall, limit"""
    W=len(off)-1; C=Q.shape[0]; mxl=Q.shape[1]; O=np.empty((NS,C,3),np.float32)
    for s in prange(NS):
        r=np.uint64(s+1)*np.uint64(11400714819323198485)+np.uint64(seed)*np.uint64(1442695040888963407)
        for _ in range(8): r=rnd(r)
        slot=np.full(W,-1,np.int64); wk=np.empty(50,np.int64)
        for t in range(50):
            r=rnd(r); j=int((r>>np.uint64(11))%np.uint64(W))
            if slot[j]<0: r=rnd(r); slot[j]=int((r>>np.uint64(11))%np.uint64(W))
            wk[t]=slot[j]
        for c in range(C):
            eq=pk=2e5; dr=0.; lose=0; rest=-9; h=0
            for t in range(50):
                ws=0.
                for i in range(off[wk[t]],off[wk[t]+1]):
                    z=t*5+wd[i]
                    if h or ws<=-25000. or z==rest: continue
                    x=Q[c,min(mxl,max(1,int(eq/1e5)))-1,i]; eq+=x; ws+=x
                    if x<0:
                        lose+=1
                        if lose==4: rest=z+1; lose=0
                    else: lose=0
                    pk=max(pk,eq); dr=max(dr,pk-eq)
                    if eq<=.7*pk: h=1
            O[s,c,0]=eq-2e5; O[s,c,1]=dr; O[s,c,2]=h
    return O
@njit(parallel=True,cache=True)
def moneys(R,A,B,G,per,sl,lv):
    """per: lots for each 1,00,000"""
    Q=np.empty((len(G),lv,len(R)),np.float32)
    for k in prange(len(G)):
        for L in range(lv):
            n=max(1,int(per*(L+1))); n1=min(n,max(1,int(round(G[k,0]*n))))
            for t in range(len(R)): Q[k,L,t]=money(R[t,3],R[t,5],A[k,t],B[k,t],n,n1,sl)
    return Q
def weeks_(d):
    key=np.array([dt.date.fromisoformat(x).toordinal()//7 for x in d]); wd=np.array([dt.date.fromisoformat(x).weekday() for x in d]); wd=np.where(wd==6,-1,wd); return np.r_[0,np.flatnonzero(np.diff(key))+1,len(d)],wd
def ref(d,worst,sl,lv=12):
    """v24, 1 then 4, 1 then 4 at +18% half way: money at every level"""
    sys.path.insert(0,S+"/ulcer"); D,E,X,Y,W,o=paths([(.2,.2,0,0,.2,99),(.18,.18,.5,0,.18,99)],worst); assert (D==d).all(); return E,X,Y
YR=2442/248
if __name__=="__main__":
    z=np.load(S+"/full/normal.npz"); G,d,R,A,B=rows(-1); assert np.allclose(R[:,3],z["T"][:,0]) and np.allclose(R[:,5],z["T"][:,1]); off,wd=weeks_(d); print("rules",len(G),"trades",len(d))
    Q=moneys(R,A,B,G,2,.3,12); f=Q[:,1].astype(float); tot=f.sum(1); c=np.cumsum(f,1); fall=(np.maximum.accumulate(np.maximum(c,0),1)-c).max(1); print("4 lots from the start: total",tot[0].round(),"fall",fall[0].round())
    O=years(Q,off,wd,int(sys.argv[1]),7); yr=O[:,:,0].mean(0); fl=O[:,:,1].mean(0); lim=O[:,:,2].mean(0); np.savez("scan.npz",G=G,tot=tot,fall=fall,yr=yr,fl=fl,lim=lim)
    def show(I,t):
        print("\n"+t)
        for k in I: print(f"  {name(G[k]):86s} history {100*tot[k]/2e5/YR:4.0f}% a year, fall {fall[k]:7.0f}, p/f {tot[k]/fall[k]:5.2f} | simulated {yr[k]/2e3:4.0f}% fall {fl[k]:6.0f} ratio {yr[k]/fl[k]:.2f} limit {100*lim[k]:4.1f}%")
    show([0],"as it is"); show(np.argsort(-yr/fl)[:14],"best profit against fall"); show(np.argsort(-tot)[:8],"most profit in the history"); show(np.argsort(lim)[:8],"least often at the limit")
    one=[k for k in range(len(G)) if G[k,6]==0 and G[k,3]==0 and G[k,5]==99 and G[k,0]==1]; show(one,"a tighter stop for all 4 lots"); show([k for k in range(len(G)) if G[k,6]==0 and G[k,3]==0 and G[k,5]==99 and G[k,0]==.75],"sell 3, keep 1")
