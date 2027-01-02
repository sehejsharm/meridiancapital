from cut import *
G,d,R,A,B=rows(-1); z=np.load(S+"/full/normal.npz"); reach=z["T"][:,2]>0; x=A[[int(np.flatnonzero((G[:,0]==1)&(G[:,1]==D)&(G[:,3]==0)&(G[:,5]==99)&(G[:,6]==0))[0]) for D in(10,15,20)]]>0
won=R[:,5]>R[:,3]*1.2
for n,q in(("reached +20%",reach),("sold above +20%",won)): print(n,q.sum(),"of them first fell 10/15/20%:",[round(100*v[q].mean()) for v in x])
