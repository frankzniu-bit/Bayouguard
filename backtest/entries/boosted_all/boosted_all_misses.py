"""Which floods are missed, and where false alarms sit. Usage: boosted_all_misses.py oof.pkl"""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parents[2]))
import pandas as pd, replay
from sklearn.metrics import average_precision_score as aps
h, r = replay.load("dev"); o = pd.read_pickle(sys.argv[1]); s = replay.score(r, o); th = s["threshold"]
f = replay.floods(r); x = r.loc[f.index].assign(f=f, p=o.p_flood)
left = (x.groupby("f").t.transform("max") - x.t).dt.total_seconds() / 3600 + 1
g = x.assign(lead=left.where(x.p >= th)).groupby("f").agg(site=("site", "first"), start=("t", "min"), hours=("t", "size"), best=("p", "max"), lead=("lead", "max"), now0=("now", "first"))
g["gap0"] = r.site.map(h.sites.action).loc[f.index].groupby(f).first() - g.now0
print("caught", g.lead.notna().mean(), "3h", (g.lead >= 3).mean(), "threshold", th)
print(g.assign(year=g.start.dt.year, miss=g.lead.isna(), short=~(g.lead >= 3)).pivot_table(index="site", columns="year", values="miss", aggfunc=["sum", "size"], fill_value=0).to_string())
print(g[g.lead.isna()].assign(name=lambda d: d.site.map(h.sites.name)).round(2).to_string())
a = r.assign(p=o.p_flood); fa = a[(a.p >= th) & ~a.flood6]
print("false alarms by weight", fa.groupby("weight").size().to_dict()); print(fa.groupby("site").weight.sum().to_dict())
print("recall by hours before crossing", x.assign(left=left.round(), hit=x.p >= th).groupby("left").hit.mean().round(2).to_dict())
print("AP by site", {k: round(aps(d.flood6, d.p, sample_weight=d.weight), 2) for k, d in a.groupby("site")})
print("AP by year", {int(k): round(aps(d.flood6, d.p, sample_weight=d.weight), 2) for k, d in a.groupby(a.t.dt.year)})
