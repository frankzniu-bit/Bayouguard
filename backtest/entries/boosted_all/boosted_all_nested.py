"""Honest check of the choice of settings: pick the variant on inner folds only, then score its outer fold."""
import itertools, json, sys
from boosted_all_lab import CACHE, E, h, replay  # noqa: F401
import numpy as np, pandas as pd
from sklearn.metrics import average_precision_score as aps
r = pd.read_pickle(replay.DATA / "dev" / "rows.pkl")
T = E.CONFIG["tree"]
VARIANTS = {
    "v6_smallgap_morevirtual": {"virtual": 2, "tree": {**T, "max_leaf_nodes": 8, "min_samples_leaf": 200, "max_iter": 200}},
    "v7_stumpier": {"virtual": 2, "tree": {**T, "max_leaf_nodes": 4, "min_samples_leaf": 500, "max_iter": 200}},
    "v9_biggest_onevirtual": {"tree": {**T, "max_leaf_nodes": 48, "min_samples_leaf": 50}},
    "v10_levels_bigger_onevirtual": {},
}
year = r.t.dt.year
fold = sum(k * year.isin(y).astype(int) for k, y in enumerate(replay.FOLDS))
inner = {}
for name, cfg in VARIANTS.items():
    for a, b in itertools.combinations(range(5), 2):
        e = E.Entry(**{"levels": False, "seeds": 1, **cfg}); e.fit(h, r[~fold.isin([a, b])])
        t = r[fold.isin([a, b])]; p = e.predict(h, t.drop(columns=replay.ANSWERS + replay.HINTS)).p_flood
        inner[name, a, b] = p[fold == b]; inner[name, b, a] = p[fold == a]   # (outer, inner)
    print(name, "done", flush=True)
chosen = []
for k in range(5):
    s = {}
    for name in VARIANTS:
        p = pd.concat([inner[name, k, j] for j in range(5) if j != k])
        s[name] = aps(r.flood6[p.index], p, sample_weight=r.weight[p.index])
    best = max(s, key=s.get); print("outer", k, {n: round(v, 3) for n, v in s.items()}, "->", best)
    chosen.append(pd.read_pickle(CACHE / f"oof_{best}.pkl")[fold == k])
c = pd.concat(chosen).reindex(r.index)
print("nested AP", round(aps(r.flood6, c.p_flood, sample_weight=r.weight), 3))
