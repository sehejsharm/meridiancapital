"""+18%, half way: what if the 3 lots are bought at the touch, or a minute later than tested; lots for 2,00,000; real 1,120 trades"""
import sys,re; S="/lab"; sys.path[:0]=[S+"/early",S+"/full",S+"/ulcer"]
src=open(S+"/early/ex2.py").read()
# the same engine with the moment of the added buy as a setting: LATE=0 next minute's open (as tested), 1 one minute later, -1 at the touch (the level, or the open if above)
src=src.replace("def one(P,i,b,","def one(LATE,P,i,b,").replace("z=one(P,","z=one(LATE,P,").replace("def allof(P,","def allof(LATE,P,").replace("z=allof(V.cfg(),","z=allof(LATE,V.cfg(),").replace("def paths(G,worst=-1):","def paths(G,worst=-1,LATE=0):")
src=src.replace("        if pend and r[3]>=0:\n            ad=o; pend=False;","        if pend and r[3]>=0 and wait>0: wait-=1\n        elif pend and r[3]>=0:\n            ad=o; pend=False;")
src=src.replace("pend=False; up=0.; up2=0.\n","pend=False; up=0.; up2=0.; wait=0\n",1).replace("m[j]<=839: pend=True","m[j]<=839:\n            pend=True; wait=max(0,LATE)\n            if LATE<0:\n                ad=max(o,e*(1+A)); pend=False; av=(e+3*ad)/4; up=f*(av/e-1.); up2=av/e-1.",1)
src=src.replace("cache=True","cache=False"); print("edits",src.count("LATE"),"wait-=1" in src,src.count("wait=0"),"wait=max(0,LATE)" in src); exec(src)
from ulcer import pnl2
import numpy as np
YR=2442/248
def money(E,X,Y,sl): return np.array([pnl2(e,y,x,x,1,3,2e5,sl)[0] for e,x,y in zip(E,X,Y)])
for nm,w,sl in(("normal fills",-1,.3),("bad fills",0,.9)):
    for L,t in((0,"next minute's open (as tested)"),(-1,"at the touch of +18%"),(1,"one minute later"),(2,"two minutes later")):
        D,E,X,Y,W,o=paths([(.18,.18,.5,0,.18,99)],w,L); m=money(E,X[0],Y[0],sl); c=np.cumsum(m); f=(np.maximum.accumulate(np.r_[0,c])[1:]-c).max(); a=Y[0]>0
        print(f"{nm:12s} {t:32s} a year {100*m.sum()/2e5/YR:5.1f}%  avg {m.mean():5.0f}  fall {f:7.0f}  p/f {m.sum()/f:5.2f}  won {100*(m>0).mean():4.1f}%  avg loss {m[m<0].mean():6.0f}  added on {a.sum()} at {100*np.median(Y[0][a]/E[a]-1):.1f}% (middle)")
