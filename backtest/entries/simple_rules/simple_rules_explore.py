"""Inner-split comparison: each race fold's training years only, split again by year group. No race score."""
import sys; sys.path[:0] = [".", "entries/simple_rules"]
import numpy as np
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import average_precision_score
import replay, simple_rules_features as srf
from entry import chance_inputs

history, rows = replay.load("dev")
year, y, w = rows["t"].dt.year.values, rows["flood6"].values, rows["weight"].values


def inner(X):
    X, res = (X - X.mean(0)) / X.std(0), []
    for k, outer in enumerate(replay.FOLDS):
        train, p = ~np.isin(year, outer), np.zeros(len(y))
        for j, held in enumerate(replay.FOLDS):
            if j != k:
                fit, test = train & ~np.isin(year, held), np.isin(year, held)
                p[test] = LogisticRegression(max_iter=500).fit(X[fit], y[fit], sample_weight=w[fit]).predict_proba(X[test])[:, 1]
        res.append(average_precision_score(y[train], p[train], sample_weight=w[train]))
    return np.mean(res), np.round(res, 3)


if __name__ == "__main__":
    X = {}
    for days in (7, 14, 30, 60, 120):
        srf.DAYS = days
        f = srf.features(history, rows)
        X[days] = chance_inputs(f)
        print("usual level over", days, "days", inner(X[days]))
        X[days][:, 4] = X[days][:, 4].clip(0, 25)
        print("   waiting clipped 0..25", inner(X[days]))
