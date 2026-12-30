from judge import *
for X in(.15,.25,.3):
    A=[o for q in(("st17","NIFTY","2017-01-01","2019-12-31"),("st20_NIFTY","NIFTY","2020-01-01","2020-12-28"),("st20_BANKNIFTY","BANKNIFTY","2020-01-01","2021-05-21")) for o in play(S+"/"+q[0],*q[1:],X=X) if o["ad"]==o["ad"]]; z=np.array([added(o) for o in A]); print("new days, neighbour",X,len(z),round(z.mean(),2),round(boot(z,[o["d"] for o in A]),1))
