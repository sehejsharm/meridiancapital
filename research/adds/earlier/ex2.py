"""v24's trade with lots added at a best gain of A and a stop that moves to break-even; one pass a trade, every combination"""
import sys,os; S="/lab"; sys.path[:0]=[S+"/full"]
from core import *
import math
@njit(cache=True)
def one(P,i,b,sg,c,chh,chl,lv,iv,x,m,p,A,B,f,cost,C,C2,worst):
    """-> exit price, reason, price of the added lots (0: none), exit row. f: share of the way from the buy price to the average price; cost: 1 = plus costs"""
    e=p[c,m[i]-555,3]/100.; spot=x[i,3]/100.; ivd=iv if iv==iv else .15; sig=ivd/math.sqrt(252.*375.); em=m[i]; buf=P[18]*ivd*spot*math.sqrt(60./375./252.)
    if not (lv==lv and ((chl<lv<spot) if sg>0 else (spot<lv<chh))): lv=math.nan
    peak=e; prev_on=False; prev_g=0.; held_p=0; last=-1; cp=e; ad=0.; pend=False; up=0.; up2=0.
    for j in range(i+1,b):
        if m[j]>P[20]: break
        r=p[c,m[j]-555]
        if r[3]>=0: o,h,l,cc=r[0]/100.,r[1]/100.,r[2]/100.,r[3]/100.
        else: o=h=l=cc=cp
        held=m[j]-em; pg=peak/e-1.
        if pend and r[3]>=0:
            ad=o; pend=False; av=(e+3*ad)/4; up=f*(av/e-1.)
            up2=(av+.6+(60.*1.18+4*65*(2*av*.000351*1.18+av*.00003+av*.0015))/260.)/e-1.
            if cost: up=up2
        sl=-P[7]
        if pg>=B: sl=0.
        if pg>=P[8]:
            w=P[9]+(P[10]-P[9])*min(1.,held_p/P[11]); sl=max(sl,pg-w)
            if pg>=P[12]: sl=max(sl,pg-min(P[13],w))
        if ad>0 and pg>=C and up>0: sl=max(sl,up)
        if ad>0 and pg>=C2 and up2>0: sl=max(sl,up2)
        lvl=e*(1.+sl)
        if l<=lvl:
            px=o if o<lvl else lvl
            why=0 if lvl<e-1e-9 else(1 if lvl<=e+1e-9 else 2)
            if worst>=0:
                n=0
                for g in range(j,b):
                    u=p[c,m[g]-555,2]
                    if u>=0: px=min(px,u/100.)
                    if n>=worst: break
                    n+=1
            return px,why,ad,j
        g=cc/e-1.; on=held>=P[15]
        if on and not prev_on and prev_g>=P[14]: return cc,3,ad,j
        if on and g>=P[14]: return e*(1.+P[14]),3,ad,j
        prev_on,prev_g=on,g
        if m[j]<P[20]:
            s_=x[j,3]/100.; why=-1
            if (s_<=chh-P[16]*(chh-chl)) if sg>0 else (s_>=chl+P[16]*(chh-chl)): why=4
            if why<0:
                wrong=(1.-s_/chh) if sg>0 else (s_/chl-1.)
                if wrong>=P[17]*sig*math.sqrt(max(1.,float(held))): why=5
            if why<0 and lv==lv and held>=P[19] and sg*(s_-(lv+sg*buf))<=0: why=6
            if why>=0:
                if j+1<b and m[j+1]<=924:
                    u=p[c,m[j+1]-555,0]; return (u/100. if u>=0 else cc),why,ad,j+1
                return cc,why,ad,j
        if ad==0 and not pend and r[3]>=0 and h>=e*(1+A) and m[j]<=839: pend=True
        peak=max(peak,h); cp,held_p,last=cc,held,j
    return cp,7,ad,last
@njit(parallel=True,cache=True)
def allof(P,R,G,x,m,d0,p,ph,pl,worst):
    """R: day, entry row, side, contract, iv a trade. G: a row a combination. -> exits and added prices (combinations, trades)"""
    n=len(R); X=np.empty((len(G),n)); Y=np.empty((len(G),n)); W=np.empty((len(G),n),np.int8); ch=np.empty((n,2))
    for t in range(n):
        i=int(R[t,1]); a=b_=x[i-90,3]
        for j in range(i-89,i): a=max(a,x[j,3]); b_=min(b_,x[j,3])
        ch[t,0]=a/100.; ch[t,1]=b_/100.
    for k in prange(len(G)):
        for t in range(n):
            d=int(R[t,0]); sg=int(R[t,2]); z=one(P,int(R[t,1]),d0[d+1],sg,int(R[t,3]),ch[t,0],ch[t,1],ph[d] if sg>0 else pl[d],R[t,4],x,m,p,G[k,0],G[k,1],G[k,2],G[k,3],G[k,4],G[k,5],worst); X[k,t]=z[0]; W[k,t]=z[1]; Y[k,t]=z[2]
    return X,Y,W
PARTS=(("a","2017-01-01","2019-12-31"),("b","2020-01-01","2020-12-28"),("c","2020-12-29","2026-12-31"))
def paths(G,worst=-1):
    """-> date of each trade, buy price, and exits, added prices, reasons for every combination"""
    G=np.asarray(G,float); G=G if G.shape[1]==6 else np.c_[G,np.full(len(G),99.)]; D=[];E=[];X=[];Y=[];W=[];O=[]; o=0
    for k,a,b in PARTS:
        q=P_(ST[k],a,b,worst); r=q.r[90]; s=q.st; ok=np.flatnonzero(r["fail"]==0); R=np.stack([q.days[ok],r["i"][ok],r["side"][ok],r["c"][ok],r["iv"][ok]],1).astype(float)
        z=allof(V.cfg(),R,G,s.x,s.m,s.d0,s.p,s.ph,s.pl,worst); D+=list(q.date[ok]); E.append(r["entry"][ok]); X.append(z[0]); Y.append(z[1]); W.append(z[2]); O.append(ok+o); o+=len(q.days)
    return np.array(D),np.concatenate(E),np.concatenate(X,1),np.concatenate(Y,1),np.concatenate(W,1),np.concatenate(O)
def grid():
    G=[]
    for A in range(10,21):
        for B in(*range(10,21),22,25,30):
            G.append((A,B,0,0,A))
            for C in(A,*[c for c in(*range(11,21),22,25,30,35,40) if c>A]):
                for f,co in((.25,0),(.5,0),(.75,0),(1,0),(1,1)): G.append((A,B,f,co,C))
    G=np.array(G,float); G[:,[0,1,4]]/=100; return G
