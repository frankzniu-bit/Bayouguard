"""Chance of reaching action stage, from the water model's forecast and the size of its past misses."""
import numpy as np
import pandas as pd
from sklearn.linear_model import LogisticRegression
from physics_model import B


class Logit:
    """Logistic regression on what the water model says, one slope per term for all sensors, plus an offset per sensor."""

    def terms(self, f):
        now = f["q"].to_numpy() ** (1 / B)       # fractions of the depth from low water to action stage
        peak = np.maximum(now, np.maximum(f[[f"q{i}" for i in range(1, 7)]].to_numpy().max(1), 0) ** (1 / B))
        L = lambda x, e: np.log(np.asarray(x) + e)
        return np.column_stack([L(peak - now, .02), L(np.maximum(1 - now, 0), .02), np.minimum(peak, 2), L(f["region"], .05),
                                L(f["region3"], .1), L(np.minimum(f["need"], 30), .1)] + [f["site"] == s for s in self.sites])

    def fit(self, f, y, w):
        self.sites = sorted(f["site"].unique())
        X = self.terms(f).astype(float)
        self.m, self.s = X.mean(0), X.std(0)
        self.lr = LogisticRegression(alpha=100, max_iter=2000).fit((X - self.m) / self.s, y, sample_weight=w)
        return self

    def p(self, f):
        return self.lr.predict_proba((self.terms(f) - self.m) / self.s)[:, 1]


class LevelFix:
    """Change in feet = a line in the forecast change, the last hour's change and the last tide cycle's change.
    One line per sensor and horizon, fitted to the smallest absolute error."""
    TIDE = pd.Timedelta(minutes=24 * 60 + 45)       # two lunar tides, on the 15-minute grid

    def terms(self, history, rows, L):
        now = rows["now"].to_numpy()
        col = history.level.columns.get_indexer(rows["site"])
        V = history.level.to_numpy()

        def at(shift):
            i = history.level.index.get_indexer(rows["t"] + shift)
            return np.where(i >= 0, V[i, col], np.nan)
        hour = pd.Timedelta(hours=1)
        rise, base = np.nan_to_num(now - at(-hour)), at(-self.TIDE)
        d = L - now[:, None]
        return [np.column_stack([d[:, j].clip(0), d[:, j].clip(None, 0), rise.clip(0), rise.clip(None, 0),
                                 np.nan_to_num(at(h * hour - self.TIDE) - base).clip(-2, 2)]) for j, h in enumerate((1, 3, 6))]

    def fit(self, history, rows, L):
        X, now, active = self.terms(history, rows, L), rows["now"].to_numpy(), rows["active"].to_numpy()
        self.k = {(s, j): least_abs(X[j][m], rows[f"y{h}"].to_numpy()[m] - now[m])
                  for s in rows["site"].unique() for m in [active & (rows["site"] == s).to_numpy()] for j, h in enumerate((1, 3, 6))}
        return self

    def apply(self, history, rows, L):
        X = self.terms(history, rows, L)
        k = [np.stack([self.k[s, j] for s in rows["site"]]) for j in range(3)]
        return rows["now"].to_numpy()[:, None] + np.column_stack([(X[j] * k[j]).sum(1) for j in range(3)])


def least_abs(X, y, start=(1, 1, 0, 0, 0), ridge=3.0):
    b0 = np.array(start, float)
    b = b0
    for _ in range(30):
        w = 1 / np.maximum(np.abs(y - X @ b), .02)
        b = b0 + np.linalg.solve((X * w[:, None]).T @ X + ridge * np.eye(len(b0)), (X * w[:, None]).T @ (y - X @ b0))
    return b
