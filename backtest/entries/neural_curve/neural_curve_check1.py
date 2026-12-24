import sys; sys.path.insert(0,str(__import__('pathlib').Path(__file__).resolve().parents[2]))
import replay,numpy as np,pandas as pd
h,r=replay.load('dev'); L=h.level; H=pd.Timedelta(hours=1)
r['a']=r.site.map(h.sites.action)
P={s:L.columns.get_loc(s) for s in L}; V=L.values
i=((r.t-L.index[0])/pd.Timedelta(minutes=15)).astype(int).values; j=r.site.map(P).values
g=lambda k: V[np.clip(i+k,0,len(V)-1),j]
print('now==level[t]',np.nanmax(abs(g(0)-r.now)),np.isnan(g(0)).sum())
for k in (1,3,6): 
  d=abs(g(4*k)-r[f'y{k}']); print(k,np.nanmax(d),np.isnan(d).sum(),(d>1e-6).sum())
W=np.stack([g(k) for k in range(1,25)],1); m=np.nanmax(W,1); fl=(m>=r.a)
print('now>=action rows',(r.now>=r.a).sum()); print(pd.crosstab(fl,r.flood6)); x=r[(fl!=r.flood6)&(r.now<r.a)]; print(len(x),x.head(20).to_string())
print('missing in window: rows',np.isnan(W).any(1).sum(), 'flood rows',np.isnan(W[r.flood6]).any(1).sum())
# flood kinds
f=replay.floods(r); q=r.loc[f.index].copy(); q['f']=f; q['m']=pd.Series(m,index=r.index)
z=q.groupby('f').agg(site=('site','first'),t0=('t','min'),n=('t','size'),now0=('now','first'),peak=('m','max'),a=('a','first'),y6=('y6','max'),w=('weight','max'))
z['over']=z.peak-z.a; z['jump']=z.a-z.now0
print(z.describe().to_string()); print(z.sort_values('over').head(40).to_string()); print(z.sort_values('jump').tail(15).to_string())
print(z.n.value_counts().to_string())
# spikes: single 15min jumps that revert
D=L.diff(); sp=((D>2)&(D.shift(-1)<-2)); print('spikes',sp.sum()[sp.sum()>0].to_string())
print('max 15min jump',D.max().to_string())
print('flatlined'); print(((L==L.shift(96))&(L.rolling(97).max()==L.rolling(97).min())).mean().round(3).to_string())
# duplicates
print(r.duplicated(['site','t']).sum(), r.groupby('active').weight.unique(), 'flood w40',(r.flood6&(r.weight==40)).sum())
R=h.rain
print('rain NaN by year');print(R.isna().groupby(R.index.year).mean().round(2).to_string())
for l in range(-3,4): print(l, R.corrwith(R['SGR'].shift(l)).round(2).to_dict())
br=L['08074810'].diff(4).clip(lower=0)[::4]; print('brays rise vs rain lag',[(l,round(br.corr(R['MCJ'].reindex(br.index).shift(l)),2)) for l in range(-4,6)])
