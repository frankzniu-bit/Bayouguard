"""A flood forecast that fits on one page: 6 constants for the chance, 4 for the level. See NOTES.md."""
import numpy as np
import pandas as pd
from scipy.optimize import minimize
from sklearn.linear_model import LogisticRegression

from simple_rules_features import features


def chance_inputs(f):
    room = f["room"] + 0.1
    return np.column_stack([
        np.log(room),
        np.log1p((f["rate"] + f["up_rate"]).clip(0) / room),   # share of the room filling per hour
        np.sqrt(f["rain1"]),
        np.sqrt(f["rain48"]),
        f["waiting"],
    ])


def rise(k, f, hours):
    """Feet gained in `hours`. A rise fades over k[0] hours; falls, rain and upstream water over k[1] hours."""
    fast, slow = (max(abs(x), 0.05) * (1 - np.exp(-hours / max(abs(x), 0.05))) for x in k[:2])
    rate = f["rate"].values
    push = k[2] * f["rain1"].values + k[3] * f["waiting"].clip(0).values
    return rate.clip(0) * fast + (rate.clip(None, 0) + push) * slow


class Entry:
    def fit(self, history, rows):
        f = features(history, rows)

        X = chance_inputs(f)
        mean, sd = X.mean(axis=0), X.std(axis=0)
        model = LogisticRegression(max_iter=500).fit((X - mean) / sd, rows["flood6"], sample_weight=rows["weight"])
        self.weights = model.coef_[0] / sd
        self.base = model.intercept_[0] - self.weights @ mean

        some = np.flatnonzero(rows["active"].values)[::4]
        g = f.iloc[some]
        true = {h: (rows[f"y{h}"] - rows["now"]).values[some] for h in (1, 3, 6)}
        size = {h: np.abs(v).mean() for h, v in true.items()}
        miss = lambda k: sum(np.abs(rise(k, g, h) - true[h]).mean() / size[h] for h in true)
        self.k = minimize(miss, [0.6, 3.5, 0.4, 0.1], method="Nelder-Mead", options=dict(maxiter=400, xatol=1e-3, fatol=1e-5)).x

    def predict(self, history, rows):
        f = features(history, rows)
        out = pd.DataFrame({f"level{h}": rows["now"].values + rise(self.k, f, h) for h in (1, 3, 6)}, index=rows.index)
        out["p_flood"] = 1 / (1 + np.exp(-(self.base + chance_inputs(f) @ self.weights)))
        return out
