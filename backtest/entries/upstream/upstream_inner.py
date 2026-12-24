"""Choose settings honestly: score each option only on inner splits of each outer fold's training years."""
import sys
from pathlib import Path
import numpy as np, pandas as pd
sys.path.insert(0, str(Path(__file__).parents[2])); sys.path.insert(0, str(Path(__file__).parent))
import replay
from sklearn.metrics import average_precision_score
from entry import Entry

def inner(H, R, train, kw, parts=4):
    r = R[train]; year = r["t"].dt.year; ps = []
    for part in np.array_split(np.sort(year.unique()), parts):
        e = type("V", (Entry,), kw)(); e.fit(H, r[~year.isin(part)]); ps.append(replay.predict(e, H, r[year.isin(part)]))
    o = pd.concat(ps).loc[r.index]
    a = r["active"]
    return average_precision_score(r["flood6"], o["p_flood"], sample_weight=r["weight"]), (o["level3"] - r["y3"])[a].abs().mean()

if __name__ == "__main__":
    H, R = replay.load("dev"); year = R["t"].dt.year
    for spec in sys.argv[1:]:
        kw = eval(f"dict({spec})")
        s = np.array([inner(H, R, ~year.isin(f), kw) for f in replay.FOLDS])
        print(spec or "base", "inner AP per outer fold", s[:, 0].round(3), "mean", s[:, 0].mean().round(4), "err3", s[:, 1].mean().round(3), flush=True)
