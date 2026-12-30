from legs import *
dte=D["dte"]; now=dte>=4; NW=NF&now
print("### start small / finish big"); W=[("v24, 2 lots",2,[]),("1, +2 at +20%",1,[(.2,2)]),("1, +3 at +20%",1,[(.2,3)]),("1, +4 at +20%",1,[(.2,4)]),("2, +2 at +20%",2,[(.2,2)]),("2, +3 at +20%",2,[(.2,3)])]
for nm,M in(("NIFTY all",NF),("NIFTY, 4-6 days left (what it can trade today)",NW),("  of these unseen",UN&now),("BNF+SNX",OT)):
    print("==",nm)
    for w,a,b in W: v=legs(a,b); print(row(w,v,M)); print(row("    no quiet days",v,M&~quiet))
print("\n### quiet-day level, v24 avg % per trade"); p=pct(e,px)
for q in(11,11.5,12,12.5,13,14): m=vix>q; print(q,{n:round(float(p[M&m].mean()-p[M].mean()),2) for n,M in SETS.items()},"skips",round(1-m.mean(),2))
print("\n### entry time"); t=D["ehm"]
for a,b in((615,645),(645,675),(675,720),(720,780),(780,841)):
    m=(t>=a)&(t<b); print(f"{a//60}:{a%60:02d}-{b//60}:{b%60:02d}",{n:(int((M&m).sum()),round(float(p[M&m].mean()),2)) for n,M in SETS.items()},"all",round(p[m].mean(),2),"outside",round(p[m&(G!='seen')].mean(),2))
print("### days to expiry"); 
for z in range(2,7): m=dte==z; print(z,{n:(int((M&m).sum()),round(float(p[M&m].mean()),2)) for n,M in SETS.items()},"all",round(p[m].mean(),2),"outside",round(p[m&(G!='seen')].mean(),2))
print("### call/put"); 
for z in(True,False): m=D["ce"]==z; print("call" if z else "put",{n:(int((M&m).sum()),round(float(p[M&m].mean()),2)) for n,M in SETS.items()})
print("\n### second try after a losing exit: buy again when NIFTY closes beyond its best close since the first buy, to 13:59")
sc=D["sc"]; iv=D["iv"]; new=[]; src=[]
for i,x in enumerate(T):
    if k[i]<0 or why[i] in(4,9) or (why[i]==2): continue
    A=off[i]; n=off[i+1]-A; sg=1 if D["ce"][i] else -1; s=sg*sc[A:A+n]; best=max(s[:k[i]+1].max(),sg*(D["hi"][i] if sg>0 else D["lo"][i])); worst=s[:k[i]+1].min()
    for j in range(k[i]+1,n-2):
        if hm[A+j]>839: break
        if s[j]>best:
            y={q:(np.asarray(x[q])[j+1:] if isinstance(x[q],np.ndarray) and len(x[q])==n else x[q]) for q in x}; y["entry"]=float(o[A+j+1]); y["ehm"]=x["hm"][j]; y["entry_spot"]=float(sc[A+j]); y["entry_iv"]=float(iv[A+j]); lo90=s[max(0,j-90):j].min()
            y["channel_high"],y["channel_low"]=(best,lo90) if sg>0 else (-lo90,-best); new.append(y); src.append(i); break
        worst=min(worst,s[j])
src=np.array(src); D2=E.pack(new); x2,w2,k2=E.sim_all(D2,V21); e2=D2["entry"]; z=100*((x2-e2-2*SL[src])*2*LOTQ[src]-chg(e2,x2,2*LOTQ[src]))/(e2*2*LOTQ[src])
print(len(src),"second tries of",int((~np.isin(why,[2,4,9])).sum()),"losing exits:",{n:(int(M[src].sum()),round(float(z[M[src]].mean()),2)) for n,M in SETS.items()},"all",round(z.mean(),2),boot(z,wk[src]),"outside",round(z[G[src]!='seen'].mean(),2),boot(z[G[src]!='seen'],wk[src][G[src]!='seen']))
