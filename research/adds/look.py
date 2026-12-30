from judge import *
N17=play(S+"/st17","NIFTY","2017-01-01","2019-12-31"); N20=play(S+"/st20_NIFTY","NIFTY","2020-01-01","2020-12-28"); B20=play(S+"/st20_BANKNIFTY","BANKNIFTY","2020-01-01","2021-05-21")
pickle.dump((N17,N20,B20),open("fresh.pkl","wb"))
def show(nm,L):
    p0=np.array([100*lot(o,2,0)/(o["e"]*2*o["q"]) for o in L]); dd=[o["d"] for o in L]; A=[o for o in L if o["ad"]==o["ad"]]; z=np.array([added(o) for o in A])
    print(f"\n== {nm}: v24 n {len(L)} avg {p0.mean():+.2f}% chance {boot(p0,dd):.0f}%  | ADDED LOT n {len(A)} avg {z.mean():+.2f}% chance {boot(z,[o['d'] for o in A]):.1f}%")
    for w,a,b,qt in(("v24, 2 lots",2,0,0),("v24, no quiet days",2,0,1),("1 then +3",1,3,0),("1 then +3, no quiet",1,3,1),("2 then +2",2,2,0),("2 then +2, no quiet",2,2,1),("2 then +3, no quiet",2,3,1)):
        G=[o for o in L if not(qt and o["vix"]<=12)]; G.sort(key=lambda o:o["d"]); v=np.array([lot(o,a,b) for o in G]); c=np.cumsum(v); print(f"   {w:22s} n {len(v):4d} avg {v.mean():6.0f} win {100*(v>0).mean():3.0f}% avgW {v[v>0].mean():6.0f} avgL {v[v<0].mean():6.0f} PF {v[v>0].sum()/-v[v<0].sum():.2f} worst {v.min():7.0f} maxDD {(c-np.maximum.accumulate(np.maximum(c,0))).min():8.0f} chance {boot(v,[o['d'] for o in G]):.0f}%")
show("NIFTY 2017-2019 (month-end contracts)",N17); show("NIFTY 2020",N20); show("BANKNIFTY 2020 to May 2021",B20); show("NIFTY new days together",N17+N20); show("ALL NEW DAYS",N17+N20+B20)
