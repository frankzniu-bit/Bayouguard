import sys; sys.path.insert(0,str(__import__('pathlib').Path(__file__).resolve().parents[2]))
import replay,numpy as np,pandas as pd
h,r=replay.load('dev'); L=h.level; V=L.values
i=((r.t-L.index[0])/pd.Timedelta(minutes=15)).astype(int).values; j=r.site.map({s:L.columns.get_loc(s) for s in L}).values
a=r.site.map(h.sites.action).values
B=np.stack([V[np.clip(i-k,0,None),j] for k in range(0,97)],1); F=np.stack([V[np.clip(i+k,0,len(V)-1),j] for k in range(1,25)],1)
R=h.rain.fillna(0).max(axis=1).rolling(24,min_periods=1).sum().reindex(r.t).values
rng=np.nanmax(B[:,:49],1)-np.nanmin(B[:,:49],1); rise=np.nanmax(F,1)-r.now.values
dry=(R==0)&(rng<.1)
act=r.active.values
print('dry-quiet rows active/inactive',(dry&act).sum(),(dry&~act).sum())
for lo,hi in [(-9,.1),(.1,.25),(.25,.5),(.5,1),(1,2),(2,99)]:
  m=(rise>=lo)&(rise<hi); print(lo,hi,'active',(m&act).sum(),'calm',(m&~act).sum(),' dry: ',(m&act&dry).sum(),(m&~act&dry).sum())
print('calm rows: past range max',np.nanmax(rng[~act]),'future rise max',rise[~act].max(), 'headroom min',(a-r.now.values)[~act].min())
# what rule makes active? 
past24=np.nanmax(B,1)-np.nanmin(B,1); fut=np.nanmax(F,1)-np.nanmin(F,1)
print('active min of past3h,12h,24h, fut range quantiles'); 
for nm,x in dict(p3=np.nanmax(B[:,:13],1)-np.nanmin(B[:,:13],1),p12=rng,p24=past24,fut=fut,rain24=R).items(): print(nm,np.nanquantile(x[act],[0,.05,.25,.5]),np.nanquantile(x[~act],[.5,.75,.95,1]))
f=replay.floods(r); q=r.loc[f.index]; first=~f.duplicated().values; ix=r.index.get_indexer(f.index)[first]
for hrs in (6,12,24): print('floods where already at action within prior',hrs,'h:',(np.nanmax(B[ix][:,:hrs*4+1],1)>=a[ix]).sum())
FR=F[r.index.get_indexer(f.index)]; 
# gaps inside runs
g=q.groupby(f).t.apply(lambda s:s.sort_values().diff().max()); print(g.value_counts())
# lead truth: hours from row to first crossing vs referee's
cross=(FR>=a[r.index.get_indexer(f.index)][:,None]).argmax(1)+1
left=(q.groupby(f).t.transform('max')-q.t+pd.Timedelta(hours=1)).dt.total_seconds()/3600
print('referee lead - true lead (h)',pd.Series((left.values-cross/4).round(2)).describe(), ((left.values-cross/4)>1).sum())
print('level missing at -k', [(k,np.isnan(B[:,k]).mean().round(4)) for k in (4,24,48,96)])
print(r[r.active].groupby('site').size().to_dict())
