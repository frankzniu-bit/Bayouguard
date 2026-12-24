"""Inner-split experiments: water models that skip two year-groups, cached. Not used by entry.py."""
import sys, time, itertools
from pathlib import Path
HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE.parents[1]), str(HERE)]
import numpy as np, pandas as pd, replay, physics_model as pm
from sklearn.metrics import average_precision_score
H, R = replay.load("dev")
G = R["t"].dt.year.map({y: k for k, ys in enumerate(replay.FOLDS) for y in ys}).to_numpy()


def states(tag, **kw):
    """{(i, j): (norms, theta, states of all rows)} for models that never saw groups i and j."""
    res = {}
    for i, j in itertools.combinations(range(5), 2):
        tr = R[(G != i) & (G != j)]
        norms = pm.learn_norms(H, tr, H.sites)
        th = pm.fit(H, norms, tr, H.sites, **kw)
        res[i, j] = norms, th, pm.forecast_rows(H, norms, th, R)
    pd.to_pickle(res, f"{pm.__file__.rsplit('/', 1)[0]}/inner_{tag}.pkl")
    return res


def inner(res, make):
    """Mean over outer folds j of the pooled AP on j's training years, each year predicted unseen."""
    P = {j: np.full(len(R), np.nan) for j in range(5)}
    for (i, j), (norms, th, f) in res.items():
        tr = (G != i) & (G != j)
        p = make(R[tr], f[tr], norms, f[(G == i) | (G == j)])
        q = pd.Series(p, index=R.index[(G == i) | (G == j)])
        P[j][G == i] = q[R.index[G == i]]; P[i][G == j] = q[R.index[G == j]]
    a = [average_precision_score(R["flood6"][G != j], P[j][G != j], sample_weight=R["weight"][G != j]) for j in range(5)]
    return round(float(np.mean(a)), 3), np.round(a, 3)


def level_err(res):
    e = []
    for (i, j), (norms, th, f) in res.items():
        m = ((G == i) | (G == j)) & R["active"].to_numpy()
        lo, ac = np.array([norms[s] for s in R["site"][m]]).T
        up = (R["y3"] - R["now"] >= 2)[m]
        for h in (1, 3, 6):
            d = np.abs(pm.to_level(f[f"q{h}"].to_numpy()[m], lo, ac) - R[f"y{h}"][m])
            e.append((h, d.mean(), d[up].mean()))
    return pd.DataFrame(e, columns=["h", "err", "rising"]).groupby("h").mean().round(3).to_dict("list")
