"""the finalists on 10,000,000 years"""
import sys; sys.argv=["sim.py"]
from near import go
import ex2,ex,sim; sim.paths=ex2.paths; import near; near.paths=ex2.paths; import json
PL=[("today's 1 then 4",(.2,.2,0,0,.2,99)),("+18%, half way",(.18,.18,.5,0,.18,99)),("+18%, half way, full at +40%",(.18,.18,.5,0,.18,.4)),("+19%, half way",(.19,.19,.5,0,.19,99)),("+18%, full at once",(.18,.18,1,0,.18,99)),("+20%, full at once",(.2,.2,1,0,.2,99)),("+15%, full at once",(.15,.15,1,0,.15,99)),("+15%, buy price",(.15,.15,0,0,.15,99))]
r=near.go([g for _,g in PL],10_000_000); nm=["v24","1 then 3","1 then 4"]+[n for n,_ in PL]; json.dump(dict(names=nm,r={p:[[float(a) for a in l] for l in v] for p,v in r.items()}),open("finals.json","w"))
for p,v in r.items():
    print(p); [print(f"  {n:30s} year {l[0]:7.0f} fall {l[1]:6.0f} ratio {l[2]:.2f} limit {100*l[3]:4.1f}% losing {100*l[4]:4.1f}% bad year {l[5]:7.0f} middle {l[6]:7.0f} good {l[7]:7.0f} beats 1-4 {100*l[8]:.0f}%") for n,l in zip(nm,v)]
