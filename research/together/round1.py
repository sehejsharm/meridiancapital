from ctx import *
T=Part(N0,"2021-05-24","2026-05-27"); g=cat([T]); d=g["date"]; h=d<"2024-03-22"; one=np.ones(len(d))
f=pd.Series(g["f24"]); rec={}
for n in(10,20,40): q=f.dropna(); rec[n]=q.rolling(n).mean().shift(1).reindex(f.index).to_numpy()
v1=T.leg(90,1); v2=T.leg(90,2); t1=T.leg("t",1); t2=T.leg("t",2); V12=g["vix"]>12
C={"v24, 2 lots":v2,"v24, 1 lot":v1,"v25 alone, 1 lot":t1,"v25 alone, 2 lots":t2,"v24 2 lots, VIX>12":v2*V12,
"A 1+1":v1+t1,"A 1+1, VIX>12":v1*V12+t1,"A 1+2":v1+t2,"A 1+2, VIX>12":v1*V12+t2,"A 2+1":v2+t1,"A 2+1, VIX>12":v2*V12+t1}
for q in(30,45,60,90): o,_=T.late(q); C[f"B 1, +1 after {q}m"]=v1+o; 
o,_=T.late(60); C["B 1, +2 after 60m"]=v1+2*o
for a,b in((60,120),(60,90),(90,150)): C[f"C channels {a}+{b}"]=T.leg(a,1)+T.leg(b,1)
z=g["z"]
for c in(.5,1.): C[f"D 2 if z>{c} else 1"]=np.where(z>c,v2,v1); C[f"D 2 if z>{c} else 0"]=np.where(z>c,v2,0); C[f"D 3 if z>{c} else 1"]=np.where(z>c,T.leg(90,3),v1)
C["D 2 if z>0 else 0"]=np.where(z>0,v2,0)
for n in(10,20,40): C[f"E last {n} worked: 2 else 1"]=np.where(rec[n]>0,v2,v1); C[f"E last {n} worked: 2 else 0"]=np.where(rec[n]>0,v2,0)
b=[score(v2[m],d[m],g["wk"][m]) for m in(h|~h,h,~h)]
print("NIFTY choosing days: rupees a year | profit/swing | avg | trades a year | avg loss | won | deepest fall || halves: year and swing")
for k,x in C.items():
    s=[score(x[m],d[m],g["wk"][m]) for m in(h|~h,h,~h)]; ok=all(a["yr"]>c["yr"] and a["sh"]>c["sh"] for a,c in zip(s,b)); r=s[0]
    print(f"{k:30s} {r['yr']:8.0f} {r['sh']:5.2f} {r['avg']:6.0f} {r['n']:5.0f} {r['loss']:7.0f} {100*r['won']:3.0f}% {r['dd']:8.0f} || {s[1]['yr']:7.0f} {s[1]['sh']:5.2f} | {s[2]['yr']:7.0f} {s[2]['sh']:5.2f} {'PASS' if ok else ''}")
print("z bins of v24's trade: n, avg one lot"); ok=T.r[90]["fail"]==0
for a,c in((-9,-1),(-1,-.5),(-.5,0),(0,.5),(.5,1),(1,1.5),(1.5,2.5),(2.5,99)): m=ok&(z>a)&(z<=c); print("  ",a,c,m.sum(),round(v1[m].mean()))
print("both on the same day, same side:",int(((T.r[90]['fail']==0)&(T.r['t']['fail']==0)&(T.r[90]['side']==T.r['t']['side'])).sum()),"trend trades",int((T.r['t']['fail']==0).sum()),"opposite",int(((T.r[90]['fail']==0)&(T.r['t']['fail']==0)&(T.r[90]['side']!=T.r['t']['side'])).sum()))
