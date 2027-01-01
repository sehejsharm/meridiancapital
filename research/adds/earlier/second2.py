import second,sys; from ex2 import *
g=(.18,.18,.5,0,.18,.4); src=open("second.py").read().split('if __name__')[0].replace("def sell(s,day,i,side,c,iv,A,B,f,cost,C):","def sell(s,day,i,side,c,iv,A,B,f,cost,C,C2):").replace("        stop=max(stops)","        if extra and g>=C2:\n            avg=(buy+3*extra)/4; lots=260; sold=avg*lots; fee=(60+(.0003503+1e-6)*2*sold)*1.18+3e-5*sold+.0015*sold; stops.append(avg+.6+fee/lots)\n        stop=max(stops)"); ns=dict(globals()); exec(src,ns); sell=ns["sell"]
import ex2; D,E,X,Y,W,o=ex2.paths([g]); t=bad=0
for k,a,b in PARTS:
    q=P_(ST[k],a,b,-1); r=q.r[90]
    for u in np.flatnonzero(r["fail"]==0):
        if t%2==int(sys.argv[1]): p,ad,_=sell(q.st,int(q.days[u]),int(r["i"][u]),int(r["side"][u]),int(r["c"][u]),float(r["iv"][u]),*g); bad+=abs(p-X[0,t])>.011 or abs(ad-Y[0,t])>.011
        t+=1
print("two-step rule, trades",t,"half",sys.argv[1],"different",bad)
