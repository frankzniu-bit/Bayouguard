"""Small neural networks that read the raw recent curves of level and rain.

The flood network is trained on made-up action stages as well as the real one ("will the water rise h
feet within 6 hours?", for many h), so every storm rise teaches it, not only the 164 that became floods.

`active` and `weight` are never read in predict: build.py sets them using the next 6 hours.
"""
import warnings

import numpy as np
import pandas as pd
from joblib import Parallel, delayed
from sklearn.neural_network import MLPClassifier, MLPRegressor
from threadpoolctl import threadpool_limits

AIRPORTS = {"IAH": (29.98, -95.36), "HOU": (29.64, -95.28), "SGR": (29.62, -95.66), "DWH": (30.06, -95.55),
            "MCJ": (29.71, -95.40), "LVJ": (29.52, -95.24), "CXO": (30.35, -95.41)}
QUARTER, HOUR = pd.Timedelta(minutes=15), pd.Timedelta(hours=1)
OWN_LAGS = [1, 2, 3, 4, 6, 8, 12, 16, 20, 24, 32, 40, 48, 64, 80, 96]      # quarter hours back
NEAR_LAGS = [2, 4, 8, 12, 24, 48]
RAIN_BLOCKS = [(12, 18), (18, 24), (24, 72), (72, 168)]                    # hours back; the last 12 are read singly
NEIGHBOURS, STAGES_PER_ROW, SEEDS = 3, 3, 8
NET = dict(hidden_layer_sizes=(128, 64), alpha=3.0, batch_size=512, learning_rate_init=2e-3, max_iter=8, tol=0, n_iter_no_change=1000)


def train(kind, X, y, w, seed):
    # One thread per process (two processes run); stopping at 8 passes is deliberate, so no convergence warning.
    with threadpool_limits(1), warnings.catch_warnings():
        warnings.simplefilter("ignore")
        net = kind(**NET, random_state=seed).fit(X, y, sample_weight=w)
    net.coefs_, net.intercepts_ = ([a.astype(np.float64) for a in part] for part in (net.coefs_, net.intercepts_))
    return net


def steps(index, t, size):
    return ((t - index[0]) / size).astype(int).values


def lagged(level, t, names, lags):
    """Level now and at each lag; a gap takes the next more recent reading."""
    i, column = steps(level.index, t, QUARTER), level.columns.get_indexer(names)
    out = np.stack([np.where(i >= k, level.values[np.maximum(i - k, 0), column], np.nan) for k in [0, *lags]], axis=1)
    for k in range(1, out.shape[1]):
        out[:, k] = np.where(np.isnan(out[:, k]), out[:, k - 1], out[:, k])
    return out


def rain_curve(history, rows):
    """Hourly rain at the site: airports that reported, weighted by 1/distance^2."""
    names = [a for a in AIRPORTS if a in history.rain]
    R, i, at = history.rain[names].values, steps(history.rain.index, rows["t"], HOUR), np.array([AIRPORTS[a] for a in names])
    lat, lng = (rows["site"].map(history.sites[c]).values.astype(float)[:, None] for c in ("lat", "lng"))
    W = 1 / ((lat - at[:, 0]) ** 2 + (0.87 * (lng - at[:, 1])) ** 2 + 0.03 ** 2)
    hours = []
    for k in range(RAIN_BLOCKS[-1][1]):
        r = np.where((i >= k)[:, None], R[np.maximum(i - k, 0)], np.nan)
        ok = ~np.isnan(r)
        hours.append((np.where(ok, r, 0) * W).sum(1) / np.maximum((ok * W).sum(1), 1e-9))
    H = np.stack(hours, 1)
    heaviest = np.nan_to_num(R[i]).max(1, keepdims=True)
    return np.sqrt(np.concatenate([H[:, :12]] + [H[:, a:b].sum(1, keepdims=True) for a, b in RAIN_BLOCKS] + [heaviest], 1))


def room(h):
    """The question asked of the flood network: will the water rise h feet?"""
    h = np.maximum(h, 0.01)
    return np.stack([np.arcsinh(h), np.log(h), h / 10], 1)


class Entry:
    first_seed = 0

    def place(self, names, level):
        """0 = the sensor's normal level, 1 = its top 0.1%."""
        return ((level - self.base.reindex(names).values) / self.span.reindex(names).values)[:, None]

    def inputs(self, history, rows):
        now = rows["now"].values
        action = rows["site"].map(history.sites["action"]).values.astype(float)
        own = lagged(history.level, rows["t"], rows["site"], OWN_LAGS)
        X = [np.arcsinh(now[:, None] - own[:, 1:]), self.place(rows["site"], now), self.place(rows["site"], action), rain_curve(history, rows)]
        for j in range(NEIGHBOURS):
            name = rows["site"].map({s: near[j] for s, near in self.near.items()}).values
            c = lagged(history.level, rows["t"], name, NEAR_LAGS)
            X += [np.nan_to_num(np.arcsinh(c[:, :1] - c[:, 1:])), np.nan_to_num(self.place(name, c[:, 0]))]
        X.append(np.eye(len(self.sites))[pd.Index(self.sites).get_indexer(rows["site"])])
        return np.concatenate(X, 1), action - now

    def scale(self, X):
        return np.clip((X - self.mean) / self.sd, -6, 6)

    def fit(self, history, rows):
        self.sites = sorted(rows["site"].unique())
        # fit is handed every year's levels; learn constants only from the training years.
        seen = history.level[history.level.index.year.isin(rows["t"].dt.year.unique())]
        self.base = seen.median()
        self.span = (seen.quantile(0.999) - self.base).clip(lower=1)
        # Neighbours: the sensors whose last 3 hours best match this sensor's next 3.
        self.near, back = {}, np.arcsinh(history.level - history.level.shift(12))
        for s, r in rows.groupby("site"):
            x = back.reindex(r["t"]).drop(columns=s)
            x = x.loc[:, x.notna().mean() > 0.6]
            self.near[s] = list(x.corrwith(pd.Series(np.arcsinh(r["y3"] - r["now"]).values, index=x.index)).nlargest(NEIGHBOURS).index)

        X, headroom = self.inputs(history, rows)
        now, w = rows["now"].values, rows["weight"].values.astype(float)
        i, column = steps(history.level.index, rows["t"], QUARTER), history.level.columns.get_indexer(rows["site"])
        rise = np.nanmax(np.stack([history.level.values[np.minimum(i + k, len(history.level) - 1), column] for k in range(1, 25)], 1), 1) - now
        moves = np.arcsinh(rows[["y1", "y3", "y6"]].values - now[:, None])
        self.mean, self.sd = np.average(X, axis=0, weights=np.minimum(w, 5)), X.std(0) + 1e-6

        # Small moves, mostly tides, are thinned to 1 in 3, with weight 3 to compensate.
        small = (rise < 2) & (w == 1) & ~rows["flood6"].values
        keep = ~small | (np.random.default_rng(0).random(len(w)) < 1 / 3)
        w = np.where(small, 3 * w, w)
        X, headroom, w, rise, moves = (a[keep] for a in (X, headroom, w, rise, moves))
        Z = self.scale(X)

        jobs, n = [], len(w)
        for seed in range(self.first_seed, self.first_seed + SEEDS):
            jobs.append((MLPRegressor, Z.astype(np.float32), moves, np.minimum(w, 3), seed))
            rng, asked = np.random.default_rng(100 + seed), []
            for _ in range(STAGES_PER_ROW):
                anywhere = np.exp(rng.uniform(np.log(0.3), np.log(25), n))
                close = np.maximum(rise, 0.3) * np.exp(rng.normal(0, 0.5, n))
                pick = rng.random(n)
                asked.append(np.where(pick < 0.4, headroom, np.where(pick < 0.7, anywhere, close)))
            h = np.concatenate(asked)
            jobs.append((MLPClassifier, np.hstack([np.tile(Z, (STAGES_PER_ROW, 1)), room(h)]).astype(np.float32),
                         np.tile(rise, STAGES_PER_ROW) >= h, np.tile(w, STAGES_PER_ROW), seed))
        nets = Parallel(n_jobs=2)(delayed(train)(*job) for job in jobs)
        self.level_nets, self.flood_nets = nets[::2], nets[1::2]

    def logits(self, history, rows):
        """One column per seed."""
        X, headroom = self.inputs(history, rows)
        p = np.stack([n.predict_proba(np.hstack([self.scale(X), room(headroom)]))[:, 1] for n in self.flood_nets], 1).clip(1e-9, 1 - 1e-9)
        return np.log(p / (1 - p))

    def predict(self, history, rows):
        Z = self.scale(self.inputs(history, rows)[0])
        move = np.mean([np.sinh(n.predict(Z).clip(-5, 5)) for n in self.level_nets], axis=0)
        out = pd.DataFrame(rows["now"].values[:, None] + move, index=rows.index, columns=["level1", "level3", "level6"])
        out["p_flood"] = 1 / (1 + np.exp(-self.logits(history, rows).mean(1)))
        return out
