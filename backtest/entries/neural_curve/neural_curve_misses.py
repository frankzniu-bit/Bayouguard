"""Which floods the final predictions miss, and proof of referee/data defects."""
import sys; sys.path.insert(0,str(__import__('pathlib').Path(__file__).resolve().parents[2]))
import replay,numpy as np,pandas as pd
from sklearn.metrics import average_precision_score as ap
h,r=replay.load('dev'); o=pd.read_pickle('entries/neural_curve/oof.pkl'); s=replay.score(r,o); th=s['threshold']
f=replay.floods(r); q=r.loc[f.index].assign(f=f,p=o.p_flood,a=lambda d:d.site.map(h.sites.action))
q['left']=(q.groupby('f').t.transform('max')-q.t).dt.total_seconds()/3600+1
z=q.groupby('f').agg(site=('site','first'),t=('t','min'),n=('t','size'),now=('now','first'),pmax=('p','max'),a=('a','first'),y6=('y6','max'))
z['lead']=q[q.p>=th].groupby('f').left.max(); z['year']=z.t.dt.year; z['missed']=z.lead.isna(); z['late']=~(z.lead>=3)
print(th,z.missed.sum()); print(z[z.missed].sort_values(['site','t'])[['site','t','n','now','a','y6','pmax']].round(2).to_string())
print(z.groupby('year')[['missed','late']].agg(['sum','size']).to_string()); print(z.groupby('site')[['missed','late']].agg(['sum','size']).to_string())
z['room']=z.a-z.now; print(z.groupby(pd.cut(z.room,[0,1,5,10,15,25]),observed=True)[['missed','late']].agg(['sum','size']).to_string())
b=pd.cut(o.p_flood,[-1,.01,.05,.1,.2,.4,.6,.8,1]); w=r.weight
print('calibration');print(pd.DataFrame(dict(p=(o.p_flood*w).groupby(b,observed=True).sum()/w.groupby(b,observed=True).sum(),hit=(r.flood6*w).groupby(b,observed=True).sum()/w.groupby(b,observed=True).sum(),n=w.groupby(b,observed=True).sum())).round(3).to_string())
V=h.level.values; i=((r.t-h.level.index[0])/pd.Timedelta(minutes=15)).astype(int).values; j=h.level.columns.get_indexer(r.site)
past=np.nan_to_num(V[i,j]-V[np.maximum(i-24,0),j])
A=np.stack([V[np.minimum(i+k,len(V)-1),j] for k in range(1,25)],1); F=np.nanmax(A,1)-r.now.values; no=past<1
fut=(F>=1)|r.flood6.values
print('rows with <1 ft past rise',no.sum(),'; share rising 1+ ft or flooding next: active',fut[no&r.active].mean(),' calm',fut[no&~r.active].mean(),'; flood rows among them',(r.flood6&no).sum())
cross=A>=r.site.map(h.sites.action).values[:,None]
c=pd.Series((cross.argmax(1)+1)/4,index=r.index).loc[q.index]; err=q.left-c
bad=q[err.abs()>1].assign(err=err)
print('lead off by >1h: rows',len(bad),'floods',bad.f.nunique()); print(bad.groupby('f').agg(site=('site','first'),t=('t','min'),n=('t','size'),emax=('err','max'),emin=('err','min')).to_string())
al=q.p>=th; tl=c.where(al).groupby(q.f).max(); print('caught_3h referee',(z.lead>=3).mean(),' true first crossing 3h+ away',(tl>=3).mean())
again=[(V[max(k-24,0):k+1,m]>=a).any() for k,m,a in zip(((z.t-h.level.index[0])/pd.Timedelta(minutes=15)).astype(int),h.level.columns.get_indexer(z.site),z.a)]
print('floods already at action stage within the prior 6 h',sum(again))
print('rain all missing', h.rain.isna().groupby(h.rain.index.year).mean().eq(1).stack().loc[lambda x:x].index.tolist())
