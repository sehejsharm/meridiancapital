from rules import *; from sklearn.ensemble import HistGradientBoostingRegressor as HG; from sklearn.linear_model import Ridge; from sklearn.preprocessing import StandardScaler; from sklearn.pipeline import make_pipeline
import sys
def ready(s): X=np.nan_to_num(s.X,nan=0,posinf=0,neginf=0).clip(-1e4,1e4); y=100*(s.P[:,0]-s.x[s.tid])/s.e[s.tid]; w=1/np.bincount(s.tid,minlength=s.n)[s.tid]; return X,y,w
def fit(kind,X,y,w):
    if kind=="boost": return HG(max_iter=150,learning_rate=.04,max_leaf_nodes=8,min_samples_leaf=800,l2_regularization=50,random_state=0).fit(X,y,sample_weight=w)
    m=make_pipeline(StandardScaler(),Ridge(alpha=2000)); m.fit(X,y,ridge__sample_weight=w*len(w)/w.sum()); return m
if __name__=="__main__":
    tu=Set(["tuned"]); un=Set(["u2017","u2020","u2021","u2026"]); yr=np.array([int(d[:4]) for d in tu.d]); Xt,yt,wt=ready(tu); Xu,yu,wu=ready(un); keep=un.d<"2026-10-14"; out={}
    for kind in("boost","line"):
        for lab,sub in(("any minute",-9),("only at +10% or more",.10)):
            a=tu.f["g"]>=sub; b=un.f["g"]>=sub; pt=np.full(len(yt),-99.)
            for Y in(2022,2023,2024,2025,2026): tr=a&(yr[tu.tid]<Y); te=a&(yr[tu.tid]==Y); pt[te]=fit(kind,Xt[tr],yt[tr],wt[tr]).predict(Xt[te])
            pu=np.full(len(yu),-99.); m=fit(kind,Xt[a],yt[a],wt[a]); pu[b]=m.predict(Xu[b]); lt=yr>=2022; q=a&(yr[tu.tid]>=2022)
            for th in(0,2,5):
                A=tu.net(tu.fire(pt>th)); B=un.net(un.fire(pu>th)); da=(A-tu.base)[lt]; db=B-un.base; out[(kind,lab,th)]=(A,B)
                print(f"{kind:5s} {lab:20s} sell if edge >{th}%: later years {da.sum():8.0f} (chance better {100*(wb(da,np.unique(tu.wk[lt],return_inverse=True)[1],5000,np.random.default_rng(1))>0).mean():3.0f}%) sold early in {100*(tu.fire(pt>th)>=0)[lt].mean():3.0f}% | unseen {db.sum():8.0f} ({100*(wb(db,un.wk,5000,np.random.default_rng(1))>0).mean():3.0f}%) without the idea's days {db[keep].sum():8.0f}",flush=True)
            print("      link between predicted and real edge: later years %.3f, unseen %.3f"%(np.corrcoef(pt[q],yt[q])[0,1],np.corrcoef(pu[b],yu[b])[0,1]))
    pickle.dump(out,open("model.pkl","wb"))
