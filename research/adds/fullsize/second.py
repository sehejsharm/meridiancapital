"""the early sale and the buy-back a second time, in plain Python from the minute prices"""
from cut import *
G,d,R,A,B=rows(-1); pr=[]; 
for k,a,b in PARTS:
    q=P_(ST[k],a,b,-1); pr+=[q.st]*int((q.r[90]["fail"]==0).sum())
bad=0
for k in (int(np.flatnonzero((G[:,0]==.5)&(G[:,2]==20)&(G[:,3]==2)&(G[:,4]==0)&(G[:,6]==1))[0]),int(np.flatnonzero((G[:,0]==1)&(G[:,1]==15)&(G[:,3]==0)&(G[:,5]==99)&(G[:,6]==0))[0])):
    share,D,N,mode,g,be,r=G[k]; ne=0; tot=0.
    for t,row in enumerate(R):
        s=pr[t]; i,xi,c=int(row[0]),int(row[1]),int(row[2]); e,x=row[3],row[5]; why=int(row[4]); last=xi-1 if why in(4,5,6) else xi
        bars=[(int(s.m[j]),j,[v/100 for v in s.p[c,s.m[j]-555]]) for j in range(i+1,last+1) if s.p[c,s.m[j]-555,3]>=0]; out=back=0; oj=0
        for m,j,(o,h,l,cl) in bars:
            if j==xi and why in(1,2,3): break
            if D<99 and l<=e*(1-D/100): out=min(o,e*(1-D/100)); oj=j; break
            if mode==2 and m-int(s.m[i])==N and j<xi and cl<e*(1+g/100): out=cl; oj=j; break
        if out and r:
            go=[q for q in bars if q[1]>oj and q[2][1]>=1.2*e and q[0]<=839 and q[1]<last]
            if go: nx=[q for q in bars if q[1]>go[0][1]]; back=nx[0][2][0] if nx else 0
        ne+=abs(out-A[k,t])>1e-6 or abs(back-B[k,t])>1e-6; n1=int(4*share); tot+=65*(4*(x-e)) if not out else 65*((4-n1)*(x-e)+n1*(out-e)+(n1*(x-back) if back else 0))
    print(name(G[k]),"| trades that differ",ne,"of",len(R),"| sold early",(A[k]>0).sum(),"bought back",(B[k]>0).sum(),"| before costs",round(tot),"after costs",round(sum(money(R[t,3],R[t,5],A[k,t],B[k,t],4,int(4*share),.3) for t in range(len(R)))))
