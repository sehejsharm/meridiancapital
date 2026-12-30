from ctx import *
T=Part(N0,"2021-05-24","2026-05-27"); g=cat([T]); d=g["date"]; h=d<"2024-03-22"
v1=T.leg(90,1); v2=T.leg(90,2); t1=T.leg("t",1); Vx=lambda q:g["vix"]>q
b=[score(v2[m],d[m],g["wk"][m]) for m in(h|~h,h,~h)]
def show(k,x):
    s=[score(x[m],d[m],g["wk"][m]) for m in(h|~h,h,~h)]; ok=all(a["yr"]>c["yr"] and a["sh"]>c["sh"] for a,c in zip(s,b)); r=s[0]; print(f"{k:36s} {r['yr']:8.0f} {r['sh']:5.2f} avg {r['avg']:6.0f} loss {r['loss']:7.0f} won {100*r['won']:3.0f}% fall {r['dd']:8.0f} || {s[1]['yr']:7.0f} {s[1]['sh']:5.2f} | {s[2]['yr']:7.0f} {s[2]['sh']:5.2f} {'PASS' if ok else ''}")
show("v24, 2 lots",v2); O={q:T.late(q)[0] for q in(15,20,30,45,60,75,90,120)}
for q in O: show(f"1, +2 after {q}m",v1+2*O[q])
for q in(45,60,75,90): show(f"1, +2 after {q}m, VIX>12",(v1+2*O[q])*Vx(12))
for q in(45,60,75,90): show(f"1, +2 after {q}m, VIX>12, +trend",(v1+2*O[q])*Vx(12)+t1)
for q in(11,11.5,12,12.5,13,14): show(f"2+1 trend, VIX>{q}",v2*Vx(q)+t1)
# hold idea on BANKNIFTY and SENSEX, per cent of the added lot's cost
import base as B, a2
print("lot added after the hold, % of its cost, other markets")
for q in(30,45,60,75,90):
    z=[];w=[];G=[]
    for i,t in enumerate(B.T):
        k=int(a2.k[i])
        if k<=q or q>=len(t["o"]): continue
        sg=1 if t["right"]=="CE" else -1; edge=t["channel_high"] if sg>0 else t["channel_low"]
        if sg*(t["sc"][q-1]-edge)<=0: continue
        a=t["o"][q]; z.append(100*(B.rs(a,a2.px[i],B.LOTQ[i],B.SL[i]))/(a*B.LOTQ[i])); w.append(B.wk[i]); G.append(str(B.G[i]))
    z,w,G=map(np.array,(z,w,G)); m=(G=="BNF")|(G=="SNX"); print("  ",q,"n",m.sum(),round(z[m].mean(),2),f"chance {B.boot(z[m],w[m]):.0f}%","| base lot same markets",round(np.mean(a2.pct(B.e,a2.px,B.LOTQ)[np.isin(B.G,["BNF","SNX"])]),2),"| tuned NIFTY",round(z[G=="seen"].mean(),2))
