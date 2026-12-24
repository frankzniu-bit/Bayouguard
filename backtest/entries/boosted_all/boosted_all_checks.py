import sys; sys.path.insert(0,str(__import__('pathlib').Path(__file__).resolve().parents[2]))
import replay,pandas as pd,numpy as np
h,r=replay.load('dev'); f=replay.floods(r); x=r.loc[f.index].assign(f=f)
act=h.sites.action
for hrs in (6,24,72):
    n=0
    for k,g in x.groupby('f'):
        s=g.site.iloc[0]; t=g.t.min(); w=h.level[s][t-pd.Timedelta(hours=hrs):t]
        n+= (w>=act[s]).any()
    print('floods preceded by above-action within',hrs,'h:',n,'of',f.nunique())
sz=x.groupby('f').size(); print(sz.value_counts().to_dict())
# row on ground: does run end just before crossing?
bad=[]
for k,g in x.groupby('f'):
    s=g.site.iloc[0]; t=g.t.max(); w=h.level[s][t:t+pd.Timedelta(hours=6)].iloc[1:]
    first=(w>=act[s]).idxmax(); lead=(first-t).total_seconds()/3600
    pk=h.level[s][t:t+pd.Timedelta(hours=48)].max()-act[s]
    bad.append((s,g.t.min(),len(g),lead,round(pk,2)))
b=pd.DataFrame(bad,columns='site t n lead peak_over'.split()); print(b[b.lead>1].to_string()); print('peak<0.2ft over',(b.peak_over<.2).sum())
s='08074500';print(h.level[s]['2015-05-25 18:00':'2015-05-26 04:00'].to_string())
print(r[(r.site==s)&(r.t>='2015-05-25 18:00')&(r.t<'2015-05-26 08:00')].to_string())
