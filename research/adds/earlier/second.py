"""the exits written a second time in plain Python from the description of the rules, for a few combinations; compares every sale, added price and reason"""
import sys; from ex import *; import json
def sell(s,day,i,side,c,iv,A,B,f,cost,C):
    px=lambda j,k: s.p[c,int(s.m[j])-555,k]/100 if s.p[c,int(s.m[j])-555,3]>=0 else None
    end=int(s.d0[day+1]); close=lambda j: s.x[j,3]/100; buy=px(i,3); spot=close(i); ch=[s.x[j,3]/100 for j in range(i-90,i)]; top,low=max(ch),min(ch); iv=iv if iv==iv else .15
    ref=s.ph[day] if side>0 else s.pl[day]; use=ref==ref and (low<ref<spot if side>0 else spot<ref<top); pad=.2*iv*spot*(60/375/252)**.5; minute=iv/(252*375)**.5
    best=buy; was=False; gain0=0; prevheld=0; lastpx=buy; extra=0; want=False; prev=i
    for j in range(i+1,end):
        t=int(s.m[j])
        if t>909: break
        has=px(j,3) is not None; O,Hi,Lo,Cl=(px(j,0),px(j,1),px(j,2),px(j,3)) if has else (lastpx,)*4; held=t-int(s.m[i]); g=best/buy-1
        if want and has: extra=O; want=False
        stops=[.7*buy]
        if g>=B: stops.append(buy)
        if g>=.2:
            width=.275-.075*min(1,prevheld/180); stops.append(buy*(1+g-width))
            if g>=.9: stops.append(buy*(1+g-min(.1,width)))
        if extra and g>=C and(f or cost):
            avg=(buy+3*extra)/4
            if cost: lots=4*65; sold=bought=avg*lots; fee=(60+(.0003503+1e-6)*(sold+bought))*1.18+3e-5*bought+.0015*sold; stops.append(avg+.6+fee/lots)
            else: stops.append(buy+f*(avg-buy))
        stop=max(stops)
        if Lo<=stop: return min(O,stop),extra,"stop"
        gn=Cl/buy-1
        if held>=180 and not was and gain0>=.4: return Cl,extra,"late"
        if held>=180 and gn>=.4: return 1.4*buy,extra,"late"
        was=held>=180; gain0=gn
        if t<909:
            n=close(j); bad=(n<=low if side>0 else n>=top)
            bad=bad or ((1-n/top) if side>0 else (n/low-1))>=minute*max(1,held)**.5
            bad=bad or (use and held>=5 and side*(n-ref-side*pad)<=0)
            if bad:
                if j+1<end and s.m[j+1]<=924: q=px(j+1,0); return (q if q is not None else Cl),extra,"failed"
                return Cl,extra,"failed"
        if not extra and not want and has and Hi>=buy*(1+A) and t<=839: want=True
        best=max(best,Hi); lastpx=Cl; prevheld=held; prev=j
    return lastpx,extra,"close"
if __name__=="__main__":
    z=np.load("normal.npz"); G=z["G"]; ids=json.loads(sys.argv[1]); n=0; bad=0
    for w in ids:
        o=0; t=0; b0=bad
        for k,a,b in PARTS:
            q=P_(ST[k],a,b,-1); r=q.r[90]
            for u in np.flatnonzero(r["fail"]==0):
                p,ad,why=sell(q.st,int(q.days[u]),int(r["i"][u]),int(r["side"][u]),int(r["c"][u]),float(r["iv"][u]),*G[w]); d=abs(p-z["X"][w,t])>.011 or abs(ad-z["Y"][w,t])>.011; bad+=d; n+=1
                if d and bad<8: print("differs",w,z["D"][t],round(p,2),z["X"][w,t],ad,z["Y"][w,t],why)
                t+=1
        print(w,G[w],"trades",t,"different",bad-b0,flush=True)
