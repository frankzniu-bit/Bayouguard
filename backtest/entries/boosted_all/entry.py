"""Boosted trees pooled over all sensors, fed own level, rain and every other sensor."""
import numpy as np
import pandas as pd
from sklearn.ensemble import HistGradientBoostingClassifier, HistGradientBoostingRegressor
from threadpoolctl import threadpool_limits

import boosted_all_features as F

CONFIG = dict(groups=("o_", "r_", "s_"), virtual=1, virtual_weight=1, virtual_min=0.2, monotone=True, seeds=3, calm_weight=40, calm_weight_levels=5, flood_weight=1,
              tree=dict(max_iter=300, learning_rate=0.05, max_leaf_nodes=24, min_samples_leaf=100, l2_regularization=20, max_features=0.3),
              levels=True)


class Entry:
    def __init__(self, **changes):
        self.cfg = {**CONFIG, **changes}

    def fit(self, history, rows):
        with threadpool_limits(2):
            self._fit(history, rows)

    def _fit(self, history, rows):
        # `weight` and `active` are decided by the next 6 hours: fine for weighting training rows, never an input.
        c = self.cfg
        self.learned = F.learn_sites(history, rows["t"].dt.year.unique())
        X = self._inputs(history, rows)
        w = np.where(rows["active"], 1.0, c["calm_weight"])
        y = rows["flood6"].values
        ahead = history.level[::-1].rolling(24, min_periods=1).max()[::-1].shift(-1)  # highest level in the next 6 hours
        peak = ahead.stack().reindex(pd.MultiIndex.from_arrays([rows["t"], rows["site"]])).values
        self.flood = []
        for seed in range(c["seeds"]):
            Xs, ys, ws = [X], [y], [w * np.where(y, c["flood_weight"], 1)]
            for k in range(c["virtual"]):
                a, b, d = self._virtual(peak, rows, X, w, np.random.default_rng(100 * seed + k))
                Xs.append(a); ys.append(b); ws.append(d)
            m = HistGradientBoostingClassifier(random_state=seed, early_stopping=False, monotonic_cst=F.signs(X.columns) if c["monotone"] else None, **c["tree"])
            self.flood.append(m.fit(pd.concat(Xs), np.concatenate(ys), sample_weight=np.concatenate(ws)))
        # Ignoring calm hours made every quiet bayou look about to rise half a foot; full weight made storms too timid.
        wl = np.where(rows["active"], 1.0, c["calm_weight_levels"])
        self.rise = {}
        for h in (1, 3, 6) if c["levels"] else ():
            m = HistGradientBoostingRegressor(loss="absolute_error", max_iter=200, learning_rate=0.08, max_leaf_nodes=24, min_samples_leaf=60,
                                              l2_regularization=5, max_features=0.4, early_stopping=False, random_state=0)
            self.rise[h] = m.fit(X, rows[f"y{h}"] - rows["now"], sample_weight=wl)

    def _inputs(self, history, rows):
        X = F.build(history, rows, *self.learned)
        return X[[c for c in X if c.startswith(self.cfg["groups"])]]

    def _virtual(self, peak, rows, X, w, rng):
        """Same storms, lower bars: did the level pass a made-up stage between here and the real one?"""
        room = X["o_gap"].values
        gap = np.maximum(self.cfg["virtual_min"], room * rng.uniform(0, 1, len(room)))  # a tiny gap would count ordinary wobble
        keep = gap < room
        V = F.set_threshold(X, gap)
        return V[keep], (peak - rows["now"].values >= gap)[keep], (w * self.cfg["virtual_weight"])[keep]

    def predict(self, history, rows):
        with threadpool_limits(2):
            X = self._inputs(history, rows)
            out = pd.DataFrame(index=rows.index)
            for h in (1, 3, 6):
                out[f"level{h}"] = rows["now"] + (self.rise[h].predict(X) if self.rise else 0)
            out["p_flood"] = np.mean([m.predict_proba(X)[:, 1] for m in self.flood], axis=0)
            return out
