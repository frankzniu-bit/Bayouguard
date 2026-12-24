"""Print the fitted physical values per sensor: median over the 5 folds, and the spread of the response time."""
from physics_dev import *
T=[]
for k in range(5):
    tr=R[G!=k]; n=pm.learn_norms(H,tr,H.sites); th=pm.fit(H,n,tr,H.sites); c=pm.constants(np.stack(list(th.values())))
    kh,kc=-1/np.log(c["a"]),-1/np.log(c["ac"])
    # hour the channel peaks after a one-hour burst, with no readings coming in
    peak=[]
    for a,ac in zip(c["a"],c["ac"]):
        s=[1.,0,0]; q=[]
        for _ in range(200):
            o=(1-a)*s[0]; s[0]-=o; s[1]+=o; o=(1-a)*s[1]; s[1]-=o; s[2]=(s[2]+o)*ac; q.append(s[2])
        peak.append(int(np.argmax(q))+1)
    T.append(pd.DataFrame(dict(hill=2*kh,drain=kc,peak_h=peak,runoff_dry=c["c0"],soil_in=c["S"],fade=c["rho"],**{a:c["w"][:,i] for i,a in enumerate(pm.AIRPORTS)}),index=list(th)))
A=pd.concat(T,keys=range(5)); g=A.groupby(level=1)
m=g.median().round(2); m.insert(0,"name",H.sites.name); m["peak_range"]=g.peak_h.min().astype(str)+"-"+g.peak_h.max().astype(str); m["drain_range"]=g.drain.min().round(1).astype(str)+"-"+g.drain.max().round(1).astype(str)
print(m.to_string())
