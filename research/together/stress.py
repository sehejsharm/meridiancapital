from judge1 import *
from judge1 import boot
def all_parts(w=-1,s=.3): P=parts(w,s); return P[:3]+[("tuned",Part(N0,"2021-05-24","2026-05-27",w,s))]+P[3:]
A=all_parts()
def L46(p,key,lots): r=p.r[key]; return p.leg(key,lots)*((r["dte"]>=4)&(r["fail"]==0))
def rep(nm,Ps,f,base):
    g=cat(Ps); a=np.concatenate([f(p) for p in Ps]); b=np.concatenate([base(p) for p in Ps]); o=np.argsort(g["date"],kind="stable"); s=score(a[o],g["date"][o],g["wk"][o]); q=score(b[o],g["date"][o],g["wk"][o]); c=boot(a,b,g["wk"]); print(f"  {nm:34s} v24 {b.sum():8.0f} ({q['avg']:5.0f}, swing {q['sh']:5.2f}, fall {q['dd']:7.0f}) | F1 {a.sum():8.0f} ({s['avg']:5.0f}, swing {s['sh']:5.2f}, fall {s['dd']:7.0f}) trades {int((b!=0).sum())}/{int((a!=0).sum())} | more {c[1]:3.0f}% swing {c[2]:3.0f}% above zero {c[0]:3.0f}%")
F=lambda p:p.leg(90,2)*(p.vix>12)+p.leg("t",1); G=lambda p:p.leg(90,2)
sets={"never tuned":[p for n,p in A if n!="tuned"],"tuned":[p for n,p in A if n=="tuned"],"all NIFTY":[p for _,p in A]}
print("4 to 6 days left only (Wednesday to Friday today)")
F4=lambda p:L46(p,90,2)*(p.vix>12)+L46(p,"t",1); G4=lambda p:L46(p,90,2)
for n,Ps in sets.items(): rep(n,Ps,F4,G4)
rep("since 28 May 2026",[A[-1][1]],F4,G4)
print("parts of it, 4 to 6 days, never tuned / all: VIX rule alone, trend lot alone")
for n in("never tuned","all NIFTY"): rep(n+": VIX rule only",sets[n],lambda p:L46(p,90,2)*(p.vix>12),G4); rep(n+": v24 + trend lot",sets[n],lambda p:L46(p,90,2)+L46(p,"t",1),G4)
print("all days"); 
for n,Ps in sets.items(): rep(n,Ps,F,G)
for n in("never tuned","all NIFTY"): rep(n+": VIX rule only",sets[n],lambda p:p.leg(90,2)*(p.vix>12),G); rep(n+": v24 + trend lot",sets[n],lambda p:p.leg(90,2)+p.leg("t",1),G)
print("VIX limit, never tuned"); 
for q in(11,11.5,12,12.5,13,14): rep(f"VIX>{q}",sets["never tuned"],lambda p:p.leg(90,2)*(p.vix>q)+p.leg("t",1),G)
print("by year: v24 / F1")
g=cat(sets["all NIFTY"]); a=np.concatenate([F(p) for p in sets["all NIFTY"]]); b=np.concatenate([G(p) for p in sets["all NIFTY"]]); y=np.array([d[:4] for d in g["date"]]); print({k:(int(b[y==k].sum()),int(a[y==k].sum())) for k in sorted(set(y))})
print("best days removed, never tuned:"); m=np.concatenate([np.full(len(p.date),n!="tuned") for n,p in A])
for n in(5,10,20): print("  ",n,"v24",int(np.sort(b[m])[:-n].sum()),"F1",int(np.sort(a[m])[:-n].sum()),"| all NIFTY v24",int(np.sort(b)[:-n].sum()),"F1",int(np.sort(a)[:-n].sum()))
print("bad fills"); Bd=all_parts(0,.9); 
rep("all NIFTY",[p for _,p in Bd],F,G); rep("never tuned 4-6",[p for n,p in Bd if n!="tuned"],F4,G4); rep("all NIFTY 4-6",[p for _,p in Bd],F4,G4)
