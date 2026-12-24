from physics_dev import *
o=pd.read_pickle("entries/physics/oof.pkl"); r=R; thr=replay.alert_threshold(r,o)
r=r.assign(p=o.p_flood,yr=r.t.dt.year); al=r.p>=thr
print("by site");print(pd.DataFrame({s:dict(name=H.sites.name[s],ap=average_precision_score(g.flood6,g.p,sample_weight=g.weight),n=g.flood6.sum(),expect=round((g.p*g.weight).sum(),1),alerts=(g.weight*(g.p>=thr)).sum()) for s,g in r.groupby("site")}).T.to_string())
f=replay.floods(r); g=r.loc[f.index].assign(f=f,al=al.loc[f.index]); 
last=g.groupby("f").t.transform("max"); g["lead"]=((last-g.t).dt.total_seconds()/3600+1).where(g.al)
e=g.groupby("f").agg(site=("site","first"),t=("t","min"),hrs=("t","size"),lead=("lead","max"),pmax=("p","max"))
e["yr"]=e.t.dt.year; e["miss"]=e.lead.isna()
print(e.groupby("yr").agg(n=("miss","size"),missed=("miss","sum"),lead3=("lead",lambda x:(x>=3).sum())).T)
m=e[e.miss]; m=m.assign(name=m.site.map(H.sites.name)); print(m[["site","name","t","hrs","pmax"]].round(3).to_string())
print(e.assign(name=e.site.map(H.sites.name)).groupby(["site","name"]).agg(n=("miss","size"),missed=("miss","sum"),lead3=("lead",lambda x:(x>=3).sum())).to_string())
print("calibration");b=pd.cut(r.p,[0,.001,.003,.01,.03,.1,.2,.4,.6,.8,1]);print(r.groupby(b,observed=True).apply(lambda z:pd.Series(dict(n=len(z),p=np.average(z.p,weights=z.weight),y=np.average(z.flood6,weights=z.weight)))).round(4))
print({y:round(average_precision_score(z.flood6,z.p,sample_weight=z.weight),3) for y,z in r.groupby("yr") if z.flood6.any()})
