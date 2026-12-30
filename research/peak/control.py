from model import *
tu=Set(["tuned"]); yr=np.array([int(d[:4]) for d in tu.d]); X,y,w=ready(tu); rng=np.random.default_rng(4); a=yr[tu.tid]<2024; b=~a; l=yr>=2024
for noise in(0,20,40,80):                                    # one planted reading that knows a little of how each trade ends
    Z_=np.c_[X,y+rng.normal(0,noise,tu.n)[tu.tid]]; m=fit("boost",Z_[a],y[a],w[a]); p=np.full(len(y),-99.); p[b]=m.predict(Z_[b]); fr=tu.fire(p>5); d=(tu.net(fr)-tu.base)[l]; print("planted reading, link with the truth %.2f:"%np.corrcoef(Z_[b,-1],y[b])[0,1],"model adds %+d to v24's %d, link found %.2f, sold early %.0f%%"%(d.sum(),tu.base[l].sum(),np.corrcoef(p[b],y[b])[0,1],100*(fr[l]>=0).mean()))
